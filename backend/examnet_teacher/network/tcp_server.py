"""Multithreaded Teacher TCP exam server with bounded clients and per-connection send locks."""

from __future__ import annotations

import concurrent.futures
import logging
import socket
import threading
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from examnet_shared import PROTOCOL_VERSION
from examnet_shared.errors import ErrorCode, ExamNetError, ProtocolFramingError
from examnet_shared.framing import recv_frame, send_frame
from examnet_shared.protocol import (
    ErrorPayload,
    MessageType,
    ProgressUpdatePayload,
    ProtocolEnvelope,
    ReconnectPayload,
    RegisterPayload,
    SubmitPayload,
    ViolationPayload,
    make_envelope,
)
from examnet_teacher.application.exam_service import ExamService


@dataclass
class ClientConnection:
    conn_id: str
    sock: socket.socket
    ip_address: str
    send_lock: threading.Lock = field(default_factory=threading.Lock)
    session_id: str | None = None
    session_token: str | None = None
    thread: threading.Thread | None = None

    def send(self, message: dict[str, Any]) -> bool:
        with self.send_lock:
            try:
                send_frame(self.sock, message)
                return True
            except OSError:
                return False


class TeacherTCPServer:
    """Explicit multithreaded TCP server hosting the ExamNet protocol."""

    def __init__(
        self,
        exam_service: ExamService,
        host: str = "0.0.0.0",
        port: int = 9000,
        max_clients: int = 50,
        socket_timeout: float = 20.0,
        logger: logging.Logger | None = None,
    ) -> None:
        self.exam_service = exam_service
        self.host = host
        self.port = port
        self.max_clients = max_clients
        self.socket_timeout = socket_timeout
        self.logger = logger or logging.getLogger("examnet_teacher.tcp")

        self._stop_event = threading.Event()
        self._server_sock: socket.socket | None = None
        self._accept_thread: threading.Thread | None = None
        self._clients_lock = threading.RLock()
        self._clients: dict[str, ClientConnection] = {}
        self._session_to_conn: dict[str, str] = {}
        self._conn_seq = 0

    @property
    def is_running(self) -> bool:
        return self._accept_thread is not None and self._accept_thread.is_alive() and not self._stop_event.is_set()

    @property
    def bound_port(self) -> int:
        if self._server_sock:
            return int(self._server_sock.getsockname()[1])
        return self.port

    def active_connection_count(self) -> int:
        with self._clients_lock:
            return len(self._clients)

    def start(self) -> None:
        if self.is_running:
            return
        self._stop_event.clear()
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.settimeout(0.5)
        srv.bind((self.host, self.port))
        srv.listen(max(32, self.max_clients))
        self._server_sock = srv
        self._accept_thread = threading.Thread(
            target=self._accept_loop, name="TeacherTCPAcceptLoop", daemon=True
        )
        self._accept_thread.start()
        self.logger.info("Teacher TCP server listening on %s:%s", self.host, self.bound_port)

    def stop(self) -> None:
        self._stop_event.set()
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None

        with self._clients_lock:
            conns = list(self._clients.values())

        shutdown_msg = make_envelope(MessageType.SERVER_SHUTDOWN, {"reason": "server_stopping"})
        for conn in conns:
            conn.send(shutdown_msg)
            try:
                conn.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                conn.sock.close()
            except OSError:
                pass

        for conn in conns:
            if conn.thread and conn.thread.is_alive() and conn.thread is not threading.current_thread():
                conn.thread.join(timeout=2.0)

        if self._accept_thread and self._accept_thread.is_alive():
            self._accept_thread.join(timeout=2.0)
        self._accept_thread = None

        with self._clients_lock:
            self._clients.clear()
            self._session_to_conn.clear()
        self.logger.info("Teacher TCP server stopped")

    def _accept_loop(self) -> None:
        assert self._server_sock is not None
        while not self._stop_event.is_set():
            try:
                client_sock, addr = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            client_sock.settimeout(self.socket_timeout)
            ip = str(addr[0])
            with self._clients_lock:
                if len(self._clients) >= self.max_clients:
                    err = make_envelope(
                        MessageType.ERROR,
                        ErrorPayload(
                            code=ErrorCode.SERVER_BUSY,
                            message="Exam server is at maximum capacity.",
                            retryable=True,
                        ),
                    )
                    try:
                        send_frame(client_sock, err)
                    except OSError:
                        pass
                    client_sock.close()
                    continue

                self._conn_seq += 1
                conn_id = f"conn-{self._conn_seq}"
                conn = ClientConnection(conn_id=conn_id, sock=client_sock, ip_address=ip)
                t = threading.Thread(
                    target=self._handle_client,
                    args=(conn,),
                    name=f"TCPWorker-{conn_id}",
                    daemon=True,
                )
                conn.thread = t
                self._clients[conn_id] = conn
                t.start()

    def _handle_client(self, conn: ClientConnection) -> None:
        try:
            while not self._stop_event.is_set():
                try:
                    raw = recv_frame(conn.sock)
                except socket.timeout:
                    continue
                except (ConnectionError, OSError):
                    break
                except ProtocolFramingError as exc:
                    conn.send(
                        make_envelope(
                            MessageType.ERROR,
                            ErrorPayload(code=exc.code, message=exc.message, retryable=False),
                        )
                    )
                    break

                self._dispatch_message(conn, raw)
        finally:
            self._cleanup_connection(conn)

    def _cleanup_connection(self, conn: ClientConnection) -> None:
        with self._clients_lock:
            self._clients.pop(conn.conn_id, None)
            if conn.session_id and self._session_to_conn.get(conn.session_id) == conn.conn_id:
                self._session_to_conn.pop(conn.session_id, None)
        try:
            conn.sock.close()
        except OSError:
            pass
        if conn.session_id:
            self.exam_service.mark_disconnected(conn.session_id, reason_code="TCP_CLOSED")

    def _dispatch_message(self, conn: ClientConnection, raw: dict[str, Any]) -> None:
        try:
            env = ProtocolEnvelope.model_validate(raw)
        except ValidationError as exc:
            conn.send(
                make_envelope(
                    MessageType.ERROR,
                    ErrorPayload(code=ErrorCode.INVALID_MESSAGE, message=f"Invalid envelope: {exc.errors()[0]['msg']}"),
                )
            )
            return

        if env.protocol_version != PROTOCOL_VERSION:
            conn.send(
                make_envelope(
                    MessageType.ERROR,
                    ErrorPayload(
                        code=ErrorCode.UNSUPPORTED_PROTOCOL_VERSION,
                        message=f"Unsupported protocol version {env.protocol_version}",
                    ),
                    correlation_id=env.message_id,
                )
            )
            return

        try:
            if env.type == MessageType.REGISTER:
                self._on_register(conn, env)
            elif env.type == MessageType.RECONNECT:
                self._on_reconnect(conn, env)
            elif env.type == MessageType.HEARTBEAT:
                self._on_heartbeat(conn, env)
            elif env.type == MessageType.TIME_SYNC:
                self._on_time_sync(conn, env)
            elif env.type == MessageType.SUBMISSION_STATUS:
                self._on_submission_status(conn, env)
            elif env.type == MessageType.PROGRESS_UPDATE:
                self._on_progress_update(conn, env)
            elif env.type == MessageType.VIOLATION:
                self._on_violation(conn, env)
            elif env.type == MessageType.SUBMIT:
                self._on_submit(conn, env)
            elif env.type == MessageType.EXAM_STATUS:
                self._on_exam_status(conn, env)
            else:
                conn.send(
                    make_envelope(
                        MessageType.ERROR,
                        ErrorPayload(code=ErrorCode.INVALID_MESSAGE, message=f"Unsupported message type {env.type}"),
                        correlation_id=env.message_id,
                    )
                )
        except ExamNetError as exc:
            conn.send(
                make_envelope(
                    MessageType.ERROR,
                    ErrorPayload(code=exc.code, message=exc.message, retryable=False),
                    correlation_id=env.message_id,
                )
            )
        except ValidationError as exc:
            conn.send(
                make_envelope(
                    MessageType.ERROR,
                    ErrorPayload(code=ErrorCode.INVALID_MESSAGE, message=f"Invalid payload: {exc.errors()[0]['msg']}"),
                    correlation_id=env.message_id,
                )
            )
        except Exception as exc:
            self.logger.exception("Unexpected error handling %s", env.type)
            conn.send(
                make_envelope(
                    MessageType.ERROR,
                    ErrorPayload(code=ErrorCode.PERSISTENCE_FAILURE, message="Internal server error", retryable=True),
                    correlation_id=env.message_id,
                )
            )

    def _on_register(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        req = RegisterPayload.model_validate(env.payload)
        reg = self.exam_service.register_student(
            name=req.name,
            roll_number=req.roll_number,
            client_ip=conn.ip_address,
            exam_id=req.exam_id,
        )
        conn.session_id = reg["session_id"]
        conn.session_token = reg["session_token"]
        with self._clients_lock:
            self._session_to_conn[reg["session_id"]] = conn.conn_id

        conn.send(
            make_envelope(
                MessageType.ACK,
                {
                    "action": "REGISTER",
                    "session_id": reg["session_id"],
                    "session_token": reg["session_token"],
                    "exam_id": reg["exam_id"],
                    "exam_title": reg["exam_title"],
                    "exam_status": reg["exam_status"],
                    "session_status": reg["session_status"],
                    "roll_number": reg["roll_number"],
                    "student_name": reg["student_name"],
                },
                correlation_id=env.message_id,
            )
        )

        # If exam is already running, immediately deliver the randomized QUIZ
        if reg["exam_status"] == "running":
            quiz = self.exam_service.get_or_create_student_quiz(reg["session_id"])
            conn.send(make_envelope(MessageType.QUIZ, quiz))

    def _on_reconnect(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        if not env.session_token:
            raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Missing session token")
        req = ReconnectPayload.model_validate(env.payload)
        res = self.exam_service.reconnect_session(
            session_token=env.session_token,
            session_id=req.session_id,
            roll_number=req.roll_number,
            client_ip=conn.ip_address,
        )
        conn.session_id = req.session_id
        conn.session_token = env.session_token
        with self._clients_lock:
            self._session_to_conn[req.session_id] = conn.conn_id

        conn.send(
            make_envelope(
                MessageType.SESSION_RESUME,
                res,
                correlation_id=env.message_id,
            )
        )
        if res["exam_status"] == "running" and res["session_status"] == "active":
            quiz = self.exam_service.get_or_create_student_quiz(req.session_id)
            conn.send(make_envelope(MessageType.QUIZ, quiz))

    def _require_authenticated_session(self, conn: ClientConnection, env: ProtocolEnvelope) -> str:
        token = env.session_token or conn.session_token
        auth = self.exam_service.authenticate_session(token)
        if conn.session_id and conn.session_id != auth["session_id"]:
            raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Session mismatch on connection")
        conn.session_id = auth["session_id"]
        conn.session_token = token
        return auth["session_id"]

    def _on_heartbeat(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        session_id = self._require_authenticated_session(conn, env)
        answered_count = env.payload.get("answered_count")
        hb = self.exam_service.update_heartbeat(
            session_id,
            answered_count=int(answered_count) if isinstance(answered_count, int) else None,
        )
        conn.send(make_envelope(MessageType.HEARTBEAT_ACK, hb, correlation_id=env.message_id))

    def _on_time_sync(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        session_id = self._require_authenticated_session(conn, env)
        hb = self.exam_service.update_heartbeat(session_id)
        conn.send(make_envelope(MessageType.TIME_SYNC, hb, correlation_id=env.message_id))

    def _on_submission_status(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        session_id = self._require_authenticated_session(conn, env)
        snap = self.exam_service.get_submission_snapshot(session_id)
        detail = self.exam_service.get_candidate_detail(session_id)
        conn.send(
            make_envelope(
                MessageType.SUBMISSION_STATUS,
                {
                    "session_id": session_id,
                    "exam_status": detail["exam_status"],
                    "result": snap or detail["result"],
                },
                correlation_id=env.message_id,
            )
        )

    def _on_progress_update(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        session_id = self._require_authenticated_session(conn, env)
        req = ProgressUpdatePayload.model_validate(env.payload)
        self.exam_service.update_progress(
            session_id=session_id,
            current_question_index=req.current_question_index,
            answers=req.answers,
        )

    def _on_violation(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        session_id = self._require_authenticated_session(conn, env)
        req = ViolationPayload.model_validate(env.payload)
        outcome = self.exam_service.record_violation(
            session_id=session_id,
            event_id=req.event_id,
            violation_type=req.violation_type,
            client_reported_at=req.client_reported_at,
            details=req.details,
        )
        conn.send(
            make_envelope(
                MessageType.ACK,
                {"action": "VIOLATION", **outcome},
                correlation_id=env.message_id,
            )
        )

    def _on_submit(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        session_id = self._require_authenticated_session(conn, env)
        req = SubmitPayload.model_validate(env.payload)
        if req.session_id != session_id:
            raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Submission session_id does not match authenticated session")
        result = self.exam_service.submit_answers(
            session_id=session_id,
            exam_id=req.exam_id,
            submission_id=req.submission_id,
            answers=req.answers,
            is_auto_submit=req.is_auto_submit,
            reason=req.reason,
        )
        conn.send(
            make_envelope(
                MessageType.ACK,
                {"action": "SUBMIT", **result},
                correlation_id=env.message_id,
            )
        )

    def _on_exam_status(self, conn: ClientConnection, env: ProtocolEnvelope) -> None:
        self._require_authenticated_session(conn, env)
        exam = self.exam_service.get_active_or_open_exam()
        conn.send(
            make_envelope(
                MessageType.EXAM_STATUS,
                {"exam": exam},
                correlation_id=env.message_id,
            )
        )

    # ------------------------------------------------------------------
    # Teacher Broadcasts to Connected Students
    # ------------------------------------------------------------------

    def broadcast_quiz_to_waiting_sessions(self, exam_id: str) -> int:
        with self._clients_lock:
            items = [(sid, self._clients.get(cid)) for sid, cid in self._session_to_conn.items()]

        valid_items = [(sid, conn) for sid, conn in items if conn is not None]
        if not valid_items:
            return 0

        quizzes = self.exam_service.prepare_quizzes_for_sessions(
            exam_id, [sid for sid, _ in valid_items]
        )

        def _send_one(pair: tuple[str, ClientConnection]) -> int:
            sid, conn = pair
            quiz = quizzes.get(sid)
            if not quiz:
                return 0
            return 1 if conn.send(make_envelope(MessageType.QUIZ, quiz)) else 0

        with concurrent.futures.ThreadPoolExecutor(max_workers=min(16, len(valid_items))) as pool:
            return sum(pool.map(_send_one, valid_items))

    def broadcast_time_extension(self, exam_id: str, deadline_utc: str, add_seconds: int) -> int:
        with self._clients_lock:
            conns = list(self._clients.values())
        msg = make_envelope(
            MessageType.EXTEND_TIME,
            {"exam_id": exam_id, "deadline_utc": deadline_utc, "add_seconds": add_seconds},
        )
        return sum(1 for c in conns if c.send(msg))

    def broadcast_finish_exam(self, exam_id: str) -> int:
        with self._clients_lock:
            conns = list(self._clients.values())
        msg = make_envelope(MessageType.FINISH_EXAM, {"exam_id": exam_id})
        return sum(1 for c in conns if c.send(msg))

    def send_session_resumed(self, session_id: str, resume_data: dict[str, Any] | None = None) -> bool:
        with self._clients_lock:
            cid = self._session_to_conn.get(session_id)
            conn = self._clients.get(cid) if cid else None
        if not conn:
            return False
        payload = {"session_id": session_id}
        if resume_data:
            if resume_data.get("remaining_seconds") is not None:
                payload["remaining_seconds"] = resume_data["remaining_seconds"]
            if resume_data.get("deadline_utc"):
                payload["deadline_utc"] = resume_data["deadline_utc"]
        return conn.send(make_envelope(MessageType.SESSION_RESUMED, payload))

    def send_session_rejected(self, session_id: str, result_snapshot: dict[str, Any]) -> bool:
        with self._clients_lock:
            cid = self._session_to_conn.get(session_id)
            conn = self._clients.get(cid) if cid else None
        if not conn:
            return False
        return conn.send(make_envelope(MessageType.SESSION_REJECTED, result_snapshot))
