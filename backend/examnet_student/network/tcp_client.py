"""Managed Student TCP client with heartbeat, reconnect backoff, and recovery state."""

from __future__ import annotations

import json
import logging
import random
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from examnet_shared.errors import ProtocolFramingError
from examnet_shared.framing import recv_frame, send_frame
from examnet_shared.protocol import (
    AnswerItem,
    MessageType,
    ProgressUpdatePayload,
    ProtocolEnvelope,
    ReconnectPayload,
    RegisterPayload,
    SubmitPayload,
    ViolationPayload,
    make_envelope,
)
from examnet_teacher.events import EventBus


@dataclass
class StudentRuntimeState:
    connection_state: str = "disconnected"  # disconnected | connecting | connected | reconnecting | error
    host_ip: str = ""
    tcp_port: int = 9000
    session_id: str | None = None
    session_token: str | None = None
    student_name: str = ""
    roll_number: str = ""
    exam_id: str | None = None
    exam_title: str = ""
    exam_status: str = "idle"
    session_status: str = "unregistered"  # unregistered | waiting | active | submitted | auto_submitted
    quiz: dict[str, Any] | None = None
    local_answers: dict[str, str | None] = field(default_factory=dict)  # question_id -> option_id (unconfirmed)
    local_explanations: dict[str, str] = field(default_factory=dict)  # question_id -> explanation_text
    current_question_index: int = 0
    pause_reason: str | None = None
    answers_confirmed_by_server: bool = False
    submission_status: str = "none"  # none | submitting | accepted | rejected | pending_confirmation
    submission_result: dict[str, Any] | None = None
    pending_submission_id: str | None = None
    violation_count: int = 0
    violation_threshold: int = 3
    remaining_seconds: int = 0
    deadline_utc: str | None = None
    last_error: str | None = None
    last_error_code: str | None = None


class StudentTCPClient:
    """Owns the Student TCP connection, heartbeat, reconnects, and local recovery buffer."""

    def __init__(
        self,
        event_bus: EventBus,
        recovery_path: Path | None = None,
        socket_timeout: float = 15.0,
        heartbeat_interval: float = 8.0,
        logger: logging.Logger | None = None,
    ) -> None:
        self.event_bus = event_bus
        self.recovery_path = recovery_path
        self.socket_timeout = socket_timeout
        self.heartbeat_interval = heartbeat_interval
        self.logger = logger or logging.getLogger("examnet_student.tcp")

        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._state = StudentRuntimeState()
        self._sock: socket.socket | None = None
        self._stop_event = threading.Event()
        self._recv_thread: threading.Thread | None = None
        self._hb_thread: threading.Thread | None = None
        self._pending_responses: dict[str, tuple[threading.Event, dict[str, Any]]] = {}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            s = self._state
            return {
                "connection_state": s.connection_state,
                "host_ip": s.host_ip,
                "tcp_port": s.tcp_port,
                "session_id": s.session_id,
                "student_name": s.student_name,
                "roll_number": s.roll_number,
                "exam_id": s.exam_id,
                "exam_title": s.exam_title,
                "exam_status": s.exam_status,
                "session_status": s.session_status,
                "quiz": s.quiz,
                "local_answers": dict(s.local_answers),
                "local_explanations": dict(s.local_explanations),
                "current_question_index": s.current_question_index,
                "pause_reason": s.pause_reason,
                "answers_confirmed_by_server": s.answers_confirmed_by_server,
                "submission_status": s.submission_status,
                "submission_result": s.submission_result,
                "violation_count": s.violation_count,
                "violation_threshold": s.violation_threshold,
                "remaining_seconds": s.remaining_seconds,
                "deadline_utc": s.deadline_utc,
                "last_error": s.last_error,
                "last_error_code": s.last_error_code,
            }

    def test_connection(self, host_ip: str, tcp_port: int, timeout: float = 3.0) -> dict[str, Any]:
        try:
            with socket.create_connection((host_ip, tcp_port), timeout=timeout):
                return {"reachable": True, "host_ip": host_ip, "tcp_port": tcp_port}
        except OSError as exc:
            return {"reachable": False, "host_ip": host_ip, "tcp_port": tcp_port, "error": str(exc)}

    def connect_and_register(
        self,
        *,
        host_ip: str,
        tcp_port: int,
        name: str,
        roll_number: str,
    ) -> dict[str, Any]:
        self.disconnect()
        with self._lock:
            self._state = StudentRuntimeState(
                connection_state="connecting",
                host_ip=host_ip.strip(),
                tcp_port=tcp_port,
                student_name=name.strip(),
                roll_number=roll_number.strip(),
            )

        self._open_socket(host_ip.strip(), tcp_port)
        self._start_workers()

        req = make_envelope(
            MessageType.REGISTER,
            RegisterPayload(name=name, roll_number=roll_number),
        )
        resp = self._send_and_wait(req, timeout=8.0)
        if resp.get("type") == MessageType.ERROR:
            err = resp.get("payload", {})
            with self._lock:
                self._state.last_error = err.get("message", "Registration rejected")
                self._state.last_error_code = err.get("code", "INVALID_REGISTRATION")
                self._state.connection_state = "error"
            self.disconnect(keep_error=True)
            raise RuntimeError(f"{self._state.last_error_code}: {self._state.last_error}")

        return self.snapshot()

    def select_answer(
        self,
        question_id: str,
        option_id: str | None,
        explanation_text: str | None = None,
        current_question_index: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if self._state.session_status in ("submitted", "auto_submitted", "rejected", "paused_violation"):
                return self.snapshot()
            if question_id:
                self._state.local_answers[question_id] = option_id
                if explanation_text is not None:
                    self._state.local_explanations[question_id] = explanation_text
            if current_question_index is not None:
                self._state.current_question_index = max(0, current_question_index)
            self._state.answers_confirmed_by_server = False
            self._save_recovery_locked()
            token = self._state.session_token
            cur_idx = self._state.current_question_index
            answers = [
                AnswerItem(
                    question_id=qid,
                    selected_option_id=oid,
                    explanation_text=self._state.local_explanations.get(qid),
                )
                for qid, oid in self._state.local_answers.items()
            ]
        if token and self._state.connection_state == "connected":
            try:
                self._send_raw(
                    make_envelope(
                        MessageType.PROGRESS_UPDATE,
                        ProgressUpdatePayload(current_question_index=cur_idx, answers=answers),
                        session_token=token,
                    )
                )
            except OSError:
                pass
        return self.snapshot()

    def set_current_question(self, current_question_index: int) -> dict[str, Any]:
        return self.select_answer("", None, current_question_index=current_question_index)

    def report_violation(self, violation_type: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            if not self._state.session_token or self._state.session_status in ("submitted", "auto_submitted"):
                return self.snapshot()
            token = self._state.session_token

        msg = make_envelope(
            MessageType.VIOLATION,
            ViolationPayload(violation_type=violation_type, details=details or {}),
            session_token=token,
        )
        try:
            self._send_and_wait(msg, timeout=5.0)
        except Exception:
            pass
        return self.snapshot()

    def submit_exam(self, is_auto_submit: bool = False, reason: str | None = None) -> dict[str, Any]:
        with self._lock:
            if self._state.submission_status == "accepted" and self._state.submission_result:
                return self.snapshot()
            if not self._state.session_id or not self._state.exam_id or not self._state.session_token:
                raise RuntimeError("No active registered session to submit")
            sub_id = self._state.pending_submission_id or str(uuid4())
            self._state.pending_submission_id = sub_id
            self._state.submission_status = "submitting"
            answers = [
                AnswerItem(
                    question_id=qid,
                    selected_option_id=oid,
                    explanation_text=self._state.local_explanations.get(qid),
                )
                for qid, oid in self._state.local_answers.items()
            ]
            payload = SubmitPayload(
                submission_id=sub_id,
                exam_id=self._state.exam_id,
                session_id=self._state.session_id,
                answers=answers,
                is_auto_submit=is_auto_submit,
                reason=reason,
            )
            token = self._state.session_token

        self.event_bus.publish("student.state_changed", self.snapshot())
        msg = make_envelope(MessageType.SUBMIT, payload, session_token=token)
        try:
            resp = self._send_and_wait(msg, timeout=10.0)
            if resp.get("type") == MessageType.ERROR:
                err = resp.get("payload", {})
                with self._lock:
                    self._state.submission_status = "rejected"
                    self._state.last_error = err.get("message", "Submission rejected")
                    self._state.last_error_code = err.get("code")
                self.event_bus.publish("student.state_changed", self.snapshot())
                raise RuntimeError(self._state.last_error)
        except TimeoutError:
            with self._lock:
                self._state.submission_status = "pending_confirmation"
            self.event_bus.publish("student.state_changed", self.snapshot())
            raise
        except OSError:
            with self._lock:
                self._state.submission_status = "pending_confirmation"
            self.event_bus.publish("student.state_changed", self.snapshot())
            raise

        return self.snapshot()

    def disconnect(self, keep_error: bool = False) -> None:
        self._stop_event.set()
        if self._sock:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._recv_thread and self._recv_thread.is_alive() and self._recv_thread is not threading.current_thread():
            self._recv_thread.join(timeout=2.0)
        if self._hb_thread and self._hb_thread.is_alive() and self._hb_thread is not threading.current_thread():
            self._hb_thread.join(timeout=2.0)
        self._recv_thread = None
        self._hb_thread = None
        if not keep_error:
            with self._lock:
                self._state.connection_state = "disconnected"

    def _open_socket(self, host_ip: str, tcp_port: int) -> None:
        sock = socket.create_connection((host_ip, tcp_port), timeout=self.socket_timeout)
        sock.settimeout(self.socket_timeout)
        self._sock = sock
        self._stop_event.clear()
        with self._lock:
            self._state.connection_state = "connected"
            self._state.last_error = None
            self._state.last_error_code = None

    def _start_workers(self) -> None:
        self._recv_thread = threading.Thread(target=self._recv_loop, name="StudentTCPRecv", daemon=True)
        self._hb_thread = threading.Thread(target=self._heartbeat_loop, name="StudentTCPHeartbeat", daemon=True)
        self._recv_thread.start()
        self._hb_thread.start()

    def _send_raw(self, envelope: dict[str, Any]) -> None:
        with self._send_lock:
            if not self._sock:
                raise ConnectionError("Not connected to Teacher server")
            send_frame(self._sock, envelope)

    def _send_and_wait(self, envelope: dict[str, Any], timeout: float = 8.0) -> dict[str, Any]:
        msg_id = envelope["message_id"]
        ev = threading.Event()
        holder: dict[str, Any] = {}
        with self._lock:
            self._pending_responses[msg_id] = (ev, holder)
        try:
            self._send_raw(envelope)
            if not ev.wait(timeout=timeout):
                raise TimeoutError("Timed out waiting for Teacher server acknowledgement")
            return holder["response"]
        finally:
            with self._lock:
                self._pending_responses.pop(msg_id, None)

    def _recv_loop(self) -> None:
        while not self._stop_event.is_set():
            sock = self._sock
            if not sock:
                break
            try:
                raw = recv_frame(sock)
            except socket.timeout:
                continue
            except (ConnectionError, OSError, ProtocolFramingError) as exc:
                if self._stop_event.is_set():
                    break
                self.logger.warning("TCP connection interrupted (%s); attempting reconnect", exc)
                self._handle_disconnect_and_reconnect()
                continue

            self._handle_incoming(raw)

    def _handle_incoming(self, raw: dict[str, Any]) -> None:
        try:
            env = ProtocolEnvelope.model_validate(raw)
        except Exception:
            return

        with self._lock:
            p = env.payload
            if env.type == MessageType.ACK:
                action = p.get("action")
                if action == "REGISTER":
                    self._state.session_id = p.get("session_id")
                    self._state.session_token = p.get("session_token")
                    self._state.exam_id = p.get("exam_id")
                    self._state.exam_title = p.get("exam_title", "")
                    self._state.exam_status = p.get("exam_status", "registration_open")
                    self._state.session_status = p.get("session_status", "waiting")
                elif action == "VIOLATION":
                    self._state.violation_count = int(p.get("violation_count", self._state.violation_count))
                    self._state.violation_threshold = int(p.get("threshold", self._state.violation_threshold))
                    if p.get("paused"):
                        self._state.session_status = "paused_violation"
                        self._state.pause_reason = p.get("pause_reason") or "Violation detected"
                elif action == "SUBMIT":
                    self._state.submission_status = "accepted"
                    self._state.answers_confirmed_by_server = True
                    self._state.session_status = p.get("status", "submitted")
                    self._state.submission_result = p
                    self._clear_recovery()

            elif env.type == MessageType.SESSION_RESUMED:
                self._state.session_status = "active"
                self._state.pause_reason = None
                if p.get("deadline_utc"):
                    self._state.deadline_utc = p.get("deadline_utc")
                if p.get("remaining_seconds") is not None:
                    self._state.remaining_seconds = int(p.get("remaining_seconds"))

            elif env.type == MessageType.SESSION_REJECTED:
                self._state.session_status = "rejected"
                self._state.submission_status = "accepted"
                self._state.answers_confirmed_by_server = True
                self._state.submission_result = p
                self._state.pause_reason = p.get("reason")
                self._clear_recovery()

            elif env.type == MessageType.QUIZ:
                self._state.quiz = p
                self._state.exam_id = p.get("exam_id", self._state.exam_id)
                self._state.exam_title = p.get("exam_title", self._state.exam_title)
                self._state.exam_status = "running"
                self._state.session_status = "active"
                self._state.remaining_seconds = int(p.get("remaining_seconds", 0))
                self._state.deadline_utc = p.get("deadline_utc")
                self._state.violation_threshold = int(p.get("violation_threshold", 3))

            elif env.type == MessageType.HEARTBEAT_ACK:
                self._state.exam_status = p.get("exam_status", self._state.exam_status)
                incoming_status = p.get("session_status", self._state.session_status)
                # Do not switch UI to 'active' before QUIZ payload arrives
                if incoming_status != "active" or self._state.quiz is not None:
                    self._state.session_status = incoming_status
                if incoming_status == "active":
                    self._state.pause_reason = None
                self._state.remaining_seconds = int(p.get("remaining_seconds", self._state.remaining_seconds))
                if p.get("deadline_utc"):
                    self._state.deadline_utc = p.get("deadline_utc")
                # Fallback: if server says exam is running but QUIZ hasn't arrived yet, request SESSION_RESUME/QUIZ
                if self._state.exam_status == "running" and self._state.quiz is None and self._state.session_token:
                    try:
                        self._send_raw(
                            make_envelope(
                                MessageType.RECONNECT,
                                ReconnectPayload(
                                    session_id=self._state.session_id or "",
                                    roll_number=self._state.roll_number,
                                ),
                                session_token=self._state.session_token,
                            )
                        )
                    except OSError:
                        pass
                # Fallback: if server already graded/rejected this session, pull full result + review
                if (
                    incoming_status in ("submitted", "auto_submitted", "rejected")
                    and self._state.submission_result is None
                    and self._state.session_token
                ):
                    try:
                        self._send_raw(
                            make_envelope(
                                MessageType.SUBMISSION_STATUS,
                                {},
                                session_token=self._state.session_token,
                            )
                        )
                    except OSError:
                        pass

            elif env.type == MessageType.SUBMISSION_STATUS:
                if p.get("result"):
                    self._state.submission_status = "accepted"
                    self._state.answers_confirmed_by_server = True
                    self._state.session_status = p.get("exam_status", "submitted")
                    self._state.submission_result = p["result"]
                    self._state.pause_reason = None
                    self._clear_recovery()

            elif env.type == MessageType.EXTEND_TIME:
                if p.get("deadline_utc"):
                    self._state.deadline_utc = p.get("deadline_utc")
                self._state.remaining_seconds += int(p.get("add_seconds", 0))

            elif env.type == MessageType.FINISH_EXAM:
                self._state.exam_status = "finished"
                if self._state.session_status not in ("submitted", "auto_submitted", "rejected"):
                    self._state.session_status = "auto_submitted"
                    self._state.submission_status = "accepted"
                if self._state.submission_result is None and self._state.session_token:
                    try:
                        self._send_raw(
                            make_envelope(
                                MessageType.SUBMISSION_STATUS,
                                {},
                                session_token=self._state.session_token,
                            )
                        )
                    except OSError:
                        pass
                if self._state.session_status not in ("submitted", "auto_submitted"):
                    self._state.session_status = "auto_submitted"
                    self._state.submission_status = "accepted"

            elif env.type == MessageType.SESSION_RESUME:
                self._state.exam_status = p.get("exam_status", self._state.exam_status)
                self._state.session_status = p.get("session_status", self._state.session_status)
                self._state.violation_count = int(p.get("violation_count", self._state.violation_count))
                if p.get("result"):
                    self._state.submission_status = "accepted"
                    self._state.answers_confirmed_by_server = True
                    self._state.submission_result = p["result"]

            elif env.type == MessageType.SERVER_SHUTDOWN:
                self._state.last_error = "Teacher server shut down"
                self._state.connection_state = "disconnected"

            pending = self._pending_responses.get(env.correlation_id or "")

        if pending:
            ev, holder = pending
            holder["response"] = raw
            ev.set()

        self.event_bus.publish("student.state_changed", self.snapshot())

    def _heartbeat_loop(self) -> None:
        while not self._stop_event.wait(self.heartbeat_interval):
            with self._lock:
                token = self._state.session_token
                conn_state = self._state.connection_state
                answered_count = sum(1 for v in self._state.local_answers.values() if v is not None)
            if not token or conn_state != "connected":
                continue
            try:
                self._send_raw(
                    make_envelope(
                        MessageType.HEARTBEAT,
                        {"answered_count": answered_count},
                        session_token=token,
                    )
                )
            except OSError:
                pass

    def _handle_disconnect_and_reconnect(self) -> None:
        with self._lock:
            has_session = bool(self._state.session_id and self._state.session_token)
            host = self._state.host_ip
            port = self._state.tcp_port
            sid = self._state.session_id
            token = self._state.session_token
            roll = self._state.roll_number
            self._state.connection_state = "reconnecting" if has_session else "disconnected"
        self.event_bus.publish("student.state_changed", self.snapshot())

        if not has_session or not host:
            self._stop_event.set()
            return

        backoff = 1.0
        while not self._stop_event.is_set():
            time.sleep(backoff + random.uniform(0.0, 0.4))
            if self._stop_event.is_set():
                break
            try:
                sock = socket.create_connection((host, port), timeout=self.socket_timeout)
                sock.settimeout(self.socket_timeout)
                self._sock = sock
                with self._lock:
                    self._state.connection_state = "connected"
                    self._state.last_error = None
                self._send_raw(
                    make_envelope(
                        MessageType.RECONNECT,
                        ReconnectPayload(session_id=sid or "", roll_number=roll),
                        session_token=token,
                    )
                )
                self.event_bus.publish("student.state_changed", self.snapshot())
                return
            except OSError:
                backoff = min(backoff * 1.8, 12.0)

    def _save_recovery_locked(self) -> None:
        if not self.recovery_path:
            return
        try:
            self.recovery_path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "session_id": self._state.session_id,
                "local_answers": self._state.local_answers,
                "confirmed": False,
            }
            self.recovery_path.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

    def _clear_recovery(self) -> None:
        if self.recovery_path and self.recovery_path.exists():
            try:
                self.recovery_path.unlink()
            except OSError:
                pass
