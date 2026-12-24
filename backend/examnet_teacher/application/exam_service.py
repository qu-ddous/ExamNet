"""Authoritative Teacher application service & domain rules for ExamNet."""

from __future__ import annotations

import hashlib
import json
import random
import secrets
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from examnet_shared.errors import ErrorCode, ExamNetError
from examnet_shared.protocol import (
    AnswerItem,
    QuizOptionDTO,
    QuizPayload,
    QuizQuestionDTO,
)
from examnet_teacher.database.models import (
    AuditLog,
    ConnectionLog,
    Exam,
    ExamQuestion,
    ExamResult,
    ExamSession,
    Option,
    Question,
    QuestionBank,
    SessionOptionOrder,
    SessionQuestionOrder,
    Student,
    StudentAnswer,
    Submission,
    Violation,
)
from examnet_teacher.database.session import DatabaseManager
from examnet_teacher.events import EventBus
from examnet_teacher.questions.excel_io import (
    ExcelValidationReport,
    export_results_to_file,
    validate_excel_question_bank,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _normalize_roll(roll_number: str) -> str:
    return " ".join(roll_number.strip().upper().split())


class ExamService:
    """Thread-safe application layer coordinating Teacher domain rules and persistence."""

    def __init__(self, db: DatabaseManager, event_bus: EventBus) -> None:
        self.db = db
        self.event_bus = event_bus
        self._state_lock = threading.Lock()
        self._has_running_exam: bool | None = None

    # ------------------------------------------------------------------
    # Question Bank & Excel Import
    # ------------------------------------------------------------------

    def preview_excel(self, file_path: Path) -> ExcelValidationReport:
        return validate_excel_question_bank(file_path)

    def import_excel(self, file_path: Path, bank_name: str | None = None) -> dict[str, Any]:
        report = validate_excel_question_bank(file_path)
        if not report.is_valid_structure:
            raise ExamNetError(
                ErrorCode.INVALID_MESSAGE,
                f"Missing required columns: {', '.join(report.missing_columns)}",
            )
        if len(report.valid_rows) == 0:
            raise ExamNetError(
                ErrorCode.INVALID_MESSAGE,
                "No valid MCQ rows found in the uploaded Excel file.",
            )

        name = (bank_name or file_path.stem).strip() or "Imported Question Bank"
        with self.db.write_session() as session:
            bank = QuestionBank(
                name=name,
                source_filename=file_path.name,
                import_status="partial" if report.errors else "valid",
                total_rows=report.total_rows,
                valid_rows=len(report.valid_rows),
                invalid_rows=len(report.errors),
            )
            session.add(bank)
            session.flush()

            for row in report.valid_rows:
                q = Question(question_bank_id=bank.id, question_text=row.question_text, active=True)
                session.add(q)
                session.flush()
                for key in ("A", "B", "C", "D"):
                    session.add(
                        Option(
                            question_id=q.id,
                            option_text=row.options[key],
                            display_key=key,
                            is_correct=(key == row.correct_key),
                        )
                    )

            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="question_bank.imported",
                    entity_type="question_bank",
                    entity_id=bank.id,
                    details_json=json.dumps(
                        {
                            "name": name,
                            "valid_rows": len(report.valid_rows),
                            "invalid_rows": len(report.errors),
                        }
                    ),
                )
            )
            bank_id = bank.id

        self.event_bus.publish(
            "question_bank.imported",
            {"bank_id": bank_id, "name": name, "valid_rows": len(report.valid_rows)},
        )
        return {
            "bank_id": bank_id,
            "name": name,
            "total_rows": report.total_rows,
            "valid_rows": len(report.valid_rows),
            "invalid_rows": len(report.errors),
            "errors": [
                {"row_number": e.row_number, "reason": e.reason, "suggestion": e.suggestion}
                for e in report.errors
            ],
        }

    def list_question_banks(self) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            banks = session.scalars(
                select(QuestionBank).order_by(QuestionBank.imported_at.desc())
            ).all()
            return [
                {
                    "id": b.id,
                    "name": b.name,
                    "source_filename": b.source_filename,
                    "imported_at": _ensure_utc(b.imported_at).isoformat(),
                    "import_status": b.import_status,
                    "total_rows": b.total_rows,
                    "valid_rows": b.valid_rows,
                    "invalid_rows": b.invalid_rows,
                }
                for b in banks
            ]

    def get_bank_questions(self, bank_id: str) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            questions = session.scalars(
                select(Question)
                .where(Question.question_bank_id == bank_id)
                .options(selectinload(Question.options))
                .order_by(Question.created_at.asc())
            ).all()
            return [
                {
                    "id": q.id,
                    "question_text": q.question_text,
                    "active": q.active,
                    "options": [
                        {
                            "id": o.id,
                            "display_key": o.display_key,
                            "option_text": o.option_text,
                            "is_correct": o.is_correct,
                        }
                        for o in sorted(q.options, key=lambda x: x.display_key)
                    ],
                }
                for q in questions
            ]

    def toggle_question_active(self, question_id: str, active: bool) -> dict[str, Any]:
        with self.db.write_session() as session:
            q = session.get(Question, question_id)
            if not q:
                raise ExamNetError(ErrorCode.INVALID_QUESTION_OR_OPTION, "Question not found")
            q.active = active
            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="question.toggled",
                    entity_type="question",
                    entity_id=question_id,
                    details_json=json.dumps({"active": active}),
                )
            )
            return {"id": q.id, "active": q.active}

    def edit_question(
        self,
        question_id: str,
        *,
        question_text: str,
        options: dict[str, str],
        correct_key: str,
    ) -> dict[str, Any]:
        clean_q = question_text.strip()
        clean_key = correct_key.strip().upper()
        if not clean_q:
            raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Question text cannot be empty")
        if clean_key not in {"A", "B", "C", "D"}:
            raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Correct key must be A, B, C, or D")
        for k in ("A", "B", "C", "D"):
            if not options.get(k, "").strip():
                raise ExamNetError(ErrorCode.INVALID_MESSAGE, f"Option {k} cannot be empty")

        with self.db.write_session() as session:
            q = session.scalars(
                select(Question).where(Question.id == question_id).options(selectinload(Question.options))
            ).first()
            if not q:
                raise ExamNetError(ErrorCode.INVALID_QUESTION_OR_OPTION, "Question not found")
            q.question_text = clean_q
            for opt in q.options:
                if opt.display_key in options:
                    opt.option_text = options[opt.display_key].strip()
                    opt.is_correct = opt.display_key == clean_key
            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="question.edited",
                    entity_type="question",
                    entity_id=question_id,
                )
            )
            return {"id": q.id, "question_text": q.question_text, "correct_key": clean_key}

    def delete_question_bank(self, bank_id: str) -> None:
        with self.db.write_session() as session:
            bank = session.get(QuestionBank, bank_id)
            if not bank:
                raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Question bank not found")
            session.delete(bank)
            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="question_bank.deleted",
                    entity_type="question_bank",
                    entity_id=bank_id,
                )
            )

    # ------------------------------------------------------------------
    # Exam Lifecycle
    # ------------------------------------------------------------------

    def create_exam(
        self,
        *,
        title: str,
        description: str,
        question_bank_id: str,
        question_count: int,
        duration_seconds: int,
        shuffle_questions: bool = True,
        shuffle_options: bool = True,
        violation_threshold: int = 3,
        auto_submit_on_violation_threshold: bool = False,
        allow_reconnect: bool = True,
        require_explanation: bool = False,
        min_explanation_words: int = 20,
    ) -> dict[str, Any]:
        if not title.strip():
            raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Exam title is required")
        if duration_seconds < 30:
            raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Duration must be at least 30 seconds")

        with self.db.write_session() as session:
            active_questions = session.scalars(
                select(Question)
                .where(Question.question_bank_id == question_bank_id, Question.active.is_(True))
                .order_by(Question.created_at.asc())
            ).all()
            if not active_questions:
                raise ExamNetError(
                    ErrorCode.INVALID_MESSAGE,
                    "Selected question bank has no active questions",
                )
            selected = active_questions[: min(question_count, len(active_questions))]

            exam = Exam(
                title=title.strip(),
                description=description.strip(),
                duration_seconds=duration_seconds,
                status="ready",
                violation_threshold=max(0, violation_threshold),
                auto_submit_on_violation_threshold=False,
                require_explanation=require_explanation,
                min_explanation_words=max(1, min_explanation_words),
                shuffle_questions=shuffle_questions,
                shuffle_options=shuffle_options,
                allow_reconnect=allow_reconnect,
                question_bank_id=question_bank_id,
            )
            session.add(exam)
            session.flush()

            for idx, q in enumerate(selected):
                session.add(
                    ExamQuestion(
                        exam_id=exam.id,
                        question_id=q.id,
                        canonical_position=idx,
                        marks=1.0,
                    )
                )

            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="exam.created",
                    entity_type="exam",
                    entity_id=exam.id,
                    details_json=json.dumps(
                        {"title": exam.title, "question_count": len(selected), "duration_seconds": duration_seconds}
                    ),
                )
            )
            exam_id = exam.id

        return self.get_exam(exam_id)

    def list_exams(self) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            exams = session.scalars(select(Exam).order_by(Exam.created_at.desc())).all()
            return [self._serialize_exam(session, e) for e in exams]

    def get_exam(self, exam_id: str) -> dict[str, Any]:
        with self.db.read_session() as session:
            exam = session.get(Exam, exam_id)
            if not exam:
                raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Exam not found")
            return self._serialize_exam(session, exam)

    def get_active_or_open_exam(self) -> dict[str, Any] | None:
        with self._state_lock:
            if self._has_running_exam is False:
                return None
        with self.db.read_session() as session:
            exam = session.scalars(
                select(Exam)
                .where(Exam.status.in_(["running", "registration_open"]))
                .order_by(Exam.updated_at.desc())
            ).first()
            if not exam:
                with self._state_lock:
                    self._has_running_exam = False
                return None
            with self._state_lock:
                self._has_running_exam = True
            return self._serialize_exam(session, exam)

    def _serialize_exam(self, session, exam: Exam) -> dict[str, Any]:
        q_count = len(
            session.scalars(select(ExamQuestion.id).where(ExamQuestion.exam_id == exam.id)).all()
        )
        sessions = session.scalars(
            select(ExamSession).where(ExamSession.exam_id == exam.id)
        ).all()
        now = _utcnow()
        deadline = _ensure_utc(exam.deadline_utc)
        remaining = 0
        if exam.status == "running" and deadline:
            remaining = max(0, int((deadline - now).total_seconds()))
        elif exam.status in ("ready", "registration_open", "draft"):
            remaining = exam.duration_seconds

        return {
            "id": exam.id,
            "title": exam.title,
            "description": exam.description,
            "duration_seconds": exam.duration_seconds,
            "remaining_seconds": remaining,
            "status": exam.status,
            "violation_threshold": exam.violation_threshold,
            "auto_submit_on_violation_threshold": exam.auto_submit_on_violation_threshold,
            "require_explanation": exam.require_explanation,
            "min_explanation_words": exam.min_explanation_words,
            "shuffle_questions": exam.shuffle_questions,
            "shuffle_options": exam.shuffle_options,
            "allow_reconnect": exam.allow_reconnect,
            "question_bank_id": exam.question_bank_id,
            "question_count": q_count,
            "registered_count": len(sessions),
            "connected_count": sum(1 for s in sessions if s.connection_status == "connected"),
            "active_count": sum(1 for s in sessions if s.status == "active"),
            "submitted_count": sum(1 for s in sessions if s.status in ("submitted", "auto_submitted")),
            "started_at": _ensure_utc(exam.started_at).isoformat() if exam.started_at else None,
            "deadline_utc": deadline.isoformat() if deadline else None,
            "finished_at": _ensure_utc(exam.finished_at).isoformat() if exam.finished_at else None,
        }

    def open_registration(self, exam_id: str) -> dict[str, Any]:
        with self.db.write_session() as session:
            # Close any other registration_open exam
            others = session.scalars(
                select(Exam).where(Exam.status == "registration_open", Exam.id != exam_id)
            ).all()
            for o in others:
                o.status = "ready"

            exam = session.get(Exam, exam_id)
            if not exam:
                raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Exam not found")
            if exam.status not in ("ready", "registration_open"):
                raise ExamNetError(ErrorCode.EXAM_NOT_OPEN, f"Cannot open registration from state '{exam.status}'")
            exam.status = "registration_open"
            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="exam.registration_opened",
                    entity_type="exam",
                    entity_id=exam.id,
                )
            )
        with self._state_lock:
            self._has_running_exam = True
        self.event_bus.publish("exam.registration_opened", {"exam_id": exam_id})
        return self.get_exam(exam_id)

    def start_exam(self, exam_id: str) -> dict[str, Any]:
        now = _utcnow()
        with self.db.write_session() as session:
            exam = session.get(Exam, exam_id)
            if not exam:
                raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Exam not found")
            if exam.status not in ("ready", "registration_open"):
                raise ExamNetError(ErrorCode.EXAM_NOT_OPEN, f"Cannot start exam from state '{exam.status}'")

            deadline = now + timedelta(seconds=exam.duration_seconds)
            exam.status = "running"
            exam.started_at = now
            exam.deadline_utc = deadline

            waiting_sessions = session.scalars(
                select(ExamSession).where(ExamSession.exam_id == exam_id, ExamSession.status == "waiting")
            ).all()
            for s in waiting_sessions:
                s.status = "active"
                s.deadline_snapshot = deadline

            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="exam.started",
                    entity_type="exam",
                    entity_id=exam.id,
                    details_json=json.dumps({"deadline_utc": deadline.isoformat()}),
                )
            )

        with self._state_lock:
            self._has_running_exam = True
        self.event_bus.publish("exam.started", {"exam_id": exam_id, "deadline_utc": deadline.isoformat()})
        return self.get_exam(exam_id)

    def extend_exam_time(self, exam_id: str, add_seconds: int) -> dict[str, Any]:
        if add_seconds <= 0 or add_seconds > 7200:
            raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Extension must be between 1 and 7200 seconds")
        with self.db.write_session() as session:
            exam = session.get(Exam, exam_id)
            if not exam or exam.status != "running" or not exam.deadline_utc:
                raise ExamNetError(ErrorCode.EXAM_NOT_OPEN, "Exam is not currently running")
            new_deadline = _ensure_utc(exam.deadline_utc) + timedelta(seconds=add_seconds)
            exam.deadline_utc = new_deadline
            exam.duration_seconds += add_seconds

            sessions = session.scalars(
                select(ExamSession).where(ExamSession.exam_id == exam_id)
            ).all()
            for s in sessions:
                s.deadline_snapshot = new_deadline

            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="exam.extended",
                    entity_type="exam",
                    entity_id=exam.id,
                    details_json=json.dumps({"add_seconds": add_seconds, "deadline_utc": new_deadline.isoformat()}),
                )
            )

        self.event_bus.publish(
            "exam.extended",
            {"exam_id": exam_id, "add_seconds": add_seconds, "deadline_utc": new_deadline.isoformat()},
        )
        return self.get_exam(exam_id)

    def finish_exam(self, exam_id: str) -> dict[str, Any]:
        now = _utcnow()
        with self.db.write_session() as session:
            exam = session.get(Exam, exam_id)
            if not exam:
                raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Exam not found")
            if exam.status == "finished":
                return self._serialize_exam(session, exam)

            exam.status = "finished"
            exam.finished_at = now

            # Auto-grade any active/waiting sessions that didn't submit as unsubmitted/auto_submitted
            pending_sessions = session.scalars(
                select(ExamSession).where(
                    ExamSession.exam_id == exam_id,
                    ExamSession.status.in_(["waiting", "active"]),
                )
            ).all()
            for s in pending_sessions:
                self._grade_and_persist_locked(
                    session=session,
                    exam=exam,
                    exam_session=s,
                    submission_id=f"teacher-finish-{s.id}",
                    answers=[],
                    is_auto_submit=True,
                    reason="exam_finished_by_teacher",
                    bypass_deadline=True,
                )

            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="exam.finished",
                    entity_type="exam",
                    entity_id=exam.id,
                )
            )

        with self._state_lock:
            self._has_running_exam = None
        self.event_bus.publish("exam.finished", {"exam_id": exam_id})
        return self.get_exam(exam_id)

    # ------------------------------------------------------------------
    # Student Registration, Session Auth, & Quiz Delivery
    # ------------------------------------------------------------------

    def register_student(
        self,
        *,
        name: str,
        roll_number: str,
        client_ip: str,
        exam_id: str | None = None,
    ) -> dict[str, Any]:
        norm_roll = _normalize_roll(roll_number)
        clean_name = " ".join(name.strip().split())
        if not norm_roll or not clean_name:
            raise ExamNetError(ErrorCode.INVALID_REGISTRATION, "Name and roll number are required")

        with self.db.write_session() as session:
            if exam_id:
                exam = session.get(Exam, exam_id)
            else:
                exam = session.scalars(
                    select(Exam)
                    .where(Exam.status.in_(["registration_open", "running"]))
                    .order_by(Exam.updated_at.desc())
                ).first()

            if not exam or exam.status not in ("registration_open", "running"):
                raise ExamNetError(
                    ErrorCode.EXAM_NOT_OPEN,
                    "No exam is currently open for registration on this server.",
                )

            student = session.scalars(select(Student).where(Student.roll_number == norm_roll)).first()
            if not student:
                student = Student(roll_number=norm_roll, display_name=clean_name)
                session.add(student)
                session.flush()
            else:
                student.display_name = clean_name

            existing_session = session.scalars(
                select(ExamSession).where(
                    ExamSession.exam_id == exam.id,
                    ExamSession.student_id == student.id,
                )
            ).first()
            if existing_session:
                if existing_session.status in ("submitted", "auto_submitted"):
                    raise ExamNetError(
                        ErrorCode.ATTEMPT_ALREADY_USED,
                        f"Roll number '{norm_roll}' has already completed this exam.",
                    )
                raise ExamNetError(
                    ErrorCode.DUPLICATE_ROLL_NUMBER,
                    f"Roll number '{norm_roll}' is already registered for this exam.",
                )

            raw_token = secrets.token_urlsafe(32)
            token_hash = _hash_token(raw_token)
            initial_status = "active" if exam.status == "running" else "waiting"

            exam_session = ExamSession(
                exam_id=exam.id,
                student_id=student.id,
                session_token_hash=token_hash,
                status=initial_status,
                connection_status="connected",
                client_ip=client_ip,
                deadline_snapshot=exam.deadline_utc,
            )
            session.add(exam_session)
            session.flush()

            session.add(
                ConnectionLog(
                    session_id=exam_session.id,
                    event_type="registered",
                    ip_address=client_ip,
                    reason_code="OK",
                )
            )
            session.add(
                AuditLog(
                    actor_type="student",
                    actor_id=norm_roll,
                    action="student.registered",
                    entity_type="exam_session",
                    entity_id=exam_session.id,
                    details_json=json.dumps({"name": clean_name, "ip": client_ip}),
                )
            )
            sid = exam_session.id
            eid = exam.id
            etitle = exam.title
            estatus = exam.status

        self.event_bus.publish(
            "student.registered",
            {
                "session_id": sid,
                "exam_id": eid,
                "roll_number": norm_roll,
                "student_name": clean_name,
                "client_ip": client_ip,
                "status": initial_status,
            },
        )
        return {
            "session_id": sid,
            "session_token": raw_token,
            "exam_id": eid,
            "exam_title": etitle,
            "exam_status": estatus,
            "session_status": initial_status,
            "roll_number": norm_roll,
            "student_name": clean_name,
        }

    def authenticate_session(self, session_token: str | None) -> dict[str, Any]:
        if not session_token:
            raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Missing session token")
        token_hash = _hash_token(session_token)
        with self.db.read_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.session_token_hash == token_hash)
                .options(selectinload(ExamSession.student), selectinload(ExamSession.exam))
            ).first()
            if not es:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Invalid session token")
            return {
                "session_id": es.id,
                "exam_id": es.exam_id,
                "student_id": es.student_id,
                "roll_number": es.student.roll_number,
                "student_name": es.student.display_name,
                "status": es.status,
                "violation_count": es.violation_count,
                "exam_status": es.exam.status,
            }

    def reconnect_session(
        self,
        *,
        session_token: str,
        session_id: str,
        roll_number: str,
        client_ip: str,
    ) -> dict[str, Any]:
        token_hash = _hash_token(session_token)
        norm_roll = _normalize_roll(roll_number)
        with self.db.write_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id, ExamSession.session_token_hash == token_hash)
                .options(
                    selectinload(ExamSession.student),
                    selectinload(ExamSession.exam),
                    selectinload(ExamSession.result),
                )
            ).first()
            if not es or es.student.roll_number != norm_roll:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Session credentials do not match")
            if not es.exam.allow_reconnect:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Reconnect is disabled for this exam")

            es.connection_status = "connected"
            es.client_ip = client_ip
            es.last_seen_at = _utcnow()
            es.disconnected_at = None
            if es.exam.status == "running" and es.status == "waiting":
                es.status = "active"
                es.deadline_snapshot = es.exam.deadline_utc

            session.add(
                ConnectionLog(
                    session_id=es.id,
                    event_type="reconnected",
                    ip_address=client_ip,
                    reason_code="OK",
                )
            )
            result_data = None
            if es.result:
                result_data = {
                    "status": es.result.status,
                    "score": es.result.score,
                    "total_marks": es.result.total_marks,
                    "graded_at": _ensure_utc(es.result.graded_at).isoformat(),
                }

            payload = {
                "session_id": es.id,
                "exam_id": es.exam_id,
                "exam_title": es.exam.title,
                "exam_status": es.exam.status,
                "session_status": es.status,
                "violation_count": es.violation_count,
                "violation_threshold": es.exam.violation_threshold,
                "result": result_data,
            }

        self.event_bus.publish(
            "client.reconnected",
            {"session_id": session_id, "client_ip": client_ip, "roll_number": norm_roll},
        )
        return payload

    def mark_disconnected(self, session_id: str, reason_code: str = "SOCKET_CLOSED") -> None:
        with self.db.write_session() as session:
            es = session.get(ExamSession, session_id)
            if not es:
                return
            es.connection_status = "disconnected"
            es.disconnected_at = _utcnow()
            session.add(
                ConnectionLog(
                    session_id=es.id,
                    event_type="disconnected",
                    ip_address=es.client_ip,
                    reason_code=reason_code,
                )
            )
        self.event_bus.publish("client.disconnected", {"session_id": session_id, "reason": reason_code})

    def update_heartbeat(self, session_id: str, answered_count: int | None = None) -> dict[str, Any]:
        with self.db.write_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id)
                .options(selectinload(ExamSession.exam))
            ).first()
            if not es:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Session not found")
            es.last_seen_at = _utcnow()
            es.connection_status = "connected"
            if answered_count is not None and es.status == "active":
                es.answered_count = max(0, answered_count)
            now = _utcnow()
            deadline = _ensure_utc(es.exam.deadline_utc)
            remaining = max(0, int((deadline - now).total_seconds())) if deadline and es.exam.status == "running" else 0
            return {
                "server_utc": now.isoformat().replace("+00:00", "Z"),
                "exam_status": es.exam.status,
                "session_status": es.status,
                "remaining_seconds": remaining,
                "deadline_utc": deadline.isoformat().replace("+00:00", "Z") if deadline else None,
            }

    def prepare_quizzes_for_sessions(self, exam_id: str, session_ids: list[str]) -> dict[str, QuizPayload]:
        """Batch-build randomized QuizPayloads for all waiting sessions in one SQLite transaction."""
        if not session_ids:
            return {}
        result: dict[str, QuizPayload] = {}
        with self.db.write_session() as session:
            exam = session.get(Exam, exam_id)
            if not exam or exam.status != "running":
                return {}

            valid_sessions = session.scalars(
                select(ExamSession).where(
                    ExamSession.id.in_(session_ids),
                    ExamSession.exam_id == exam_id,
                )
            ).all()
            if not valid_sessions:
                return {}
            valid_sids = [s.id for s in valid_sessions]

            exam_questions = session.scalars(
                select(ExamQuestion)
                .where(ExamQuestion.exam_id == exam.id)
                .options(selectinload(ExamQuestion.question).selectinload(Question.options))
                .order_by(ExamQuestion.canonical_position.asc())
            ).all()
            q_by_id = {eq.question_id: eq.question for eq in exam_questions}
            target_count = len(exam_questions)

            all_bank_qs = []
            if exam.question_bank_id:
                all_bank_qs = session.scalars(
                    select(Question)
                    .where(Question.question_bank_id == exam.question_bank_id, Question.active.is_(True))
                    .options(selectinload(Question.options))
                ).all()
                for q in all_bank_qs:
                    q_by_id[q.id] = q

            existing_q_orders = session.scalars(
                select(SessionQuestionOrder)
                .where(SessionQuestionOrder.session_id.in_(valid_sids))
                .order_by(SessionQuestionOrder.display_position.asc())
            ).all()
            q_orders_by_sid: dict[str, list[SessionQuestionOrder]] = {}
            for qo in existing_q_orders:
                q_orders_by_sid.setdefault(qo.session_id, []).append(qo)

            existing_opt_orders = session.scalars(
                select(SessionOptionOrder)
                .where(SessionOptionOrder.session_id.in_(valid_sids))
                .order_by(SessionOptionOrder.display_position.asc())
            ).all()
            opt_orders_by_sq: dict[tuple[str, str], list[SessionOptionOrder]] = {}
            for oo in existing_opt_orders:
                opt_orders_by_sq.setdefault((oo.session_id, oo.question_id), []).append(oo)

            new_rows: list[Any] = []
            now = _utcnow()
            deadline = _ensure_utc(exam.deadline_utc) or now
            remaining = max(0, int((deadline - now).total_seconds()))
            deadline_iso = deadline.isoformat().replace("+00:00", "Z")

            for sid in valid_sids:
                s_q_orders = q_orders_by_sid.get(sid)
                if not s_q_orders:
                    if len(all_bank_qs) > target_count and target_count > 0:
                        q_ids = [q.id for q in random.sample(all_bank_qs, target_count)]
                    else:
                        q_ids = [eq.question_id for eq in exam_questions]
                        if exam.shuffle_questions:
                            random.shuffle(q_ids)

                    s_q_orders = []
                    for q_pos, qid in enumerate(q_ids):
                        qo_obj = SessionQuestionOrder(
                            session_id=sid, question_id=qid, display_position=q_pos
                        )
                        new_rows.append(qo_obj)
                        s_q_orders.append(qo_obj)

                        opts = list(q_by_id[qid].options)
                        if exam.shuffle_options:
                            random.shuffle(opts)
                        else:
                            opts.sort(key=lambda o: o.display_key)
                        s_opt_list: list[SessionOptionOrder] = []
                        for o_pos, opt in enumerate(opts):
                            oo_obj = SessionOptionOrder(
                                session_id=sid,
                                question_id=qid,
                                option_id=opt.id,
                                display_position=o_pos,
                            )
                            new_rows.append(oo_obj)
                            s_opt_list.append(oo_obj)
                        opt_orders_by_sq[(sid, qid)] = s_opt_list

                quiz_questions: list[QuizQuestionDTO] = []
                for qo in s_q_orders:
                    q = q_by_id[qo.question_id]
                    opt_map = {o.id: o for o in q.options}
                    dto_options = [
                        QuizOptionDTO(
                            option_id=oo.option_id,
                            display_position=oo.display_position,
                            option_text=opt_map[oo.option_id].option_text,
                        )
                        for oo in opt_orders_by_sq.get((sid, q.id), [])
                        if oo.option_id in opt_map
                    ]
                    quiz_questions.append(
                        QuizQuestionDTO(
                            question_id=q.id,
                            display_position=qo.display_position,
                            question_text=q.question_text,
                            options=dto_options,
                        )
                    )

                result[sid] = QuizPayload(
                    exam_id=exam.id,
                    exam_title=exam.title,
                    instructions=exam.description,
                    session_id=sid,
                    duration_seconds=exam.duration_seconds,
                    remaining_seconds=remaining,
                    deadline_utc=deadline_iso,
                    violation_threshold=exam.violation_threshold,
                    require_explanation=exam.require_explanation,
                    min_explanation_words=exam.min_explanation_words,
                    questions=quiz_questions,
                )

            if new_rows:
                session.add_all(new_rows)
        return result

    def get_or_create_student_quiz(self, session_id: str) -> QuizPayload:
        """Build or load the student's randomized quiz WITHOUT any answer keys."""
        with self.db.write_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id)
                .options(selectinload(ExamSession.exam))
            ).first()
            if not es:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Session not found")
            exam = es.exam
            if exam.status != "running":
                raise ExamNetError(ErrorCode.EXAM_NOT_OPEN, "Exam has not started yet")

            existing_q_order = session.scalars(
                select(SessionQuestionOrder)
                .where(SessionQuestionOrder.session_id == session_id)
                .order_by(SessionQuestionOrder.display_position.asc())
            ).all()

            exam_questions = session.scalars(
                select(ExamQuestion)
                .where(ExamQuestion.exam_id == exam.id)
                .options(selectinload(ExamQuestion.question).selectinload(Question.options))
                .order_by(ExamQuestion.canonical_position.asc())
            ).all()
            q_by_id = {eq.question_id: eq.question for eq in exam_questions}

            if not existing_q_order:
                # If question bank has more active questions than exam question_count, sample distinct subset per student
                all_bank_qs = []
                if exam.question_bank_id:
                    all_bank_qs = session.scalars(
                        select(Question)
                        .where(Question.question_bank_id == exam.question_bank_id, Question.active.is_(True))
                        .options(selectinload(Question.options))
                    ).all()
                target_count = len(exam_questions)
                if len(all_bank_qs) > target_count and target_count > 0:
                    chosen_qs = random.sample(all_bank_qs, target_count)
                    q_ids = [q.id for q in chosen_qs]
                    for q in chosen_qs:
                        q_by_id[q.id] = q
                else:
                    q_ids = [eq.question_id for eq in exam_questions]
                    if exam.shuffle_questions:
                        random.shuffle(q_ids)

                for q_pos, qid in enumerate(q_ids):
                    session.add(
                        SessionQuestionOrder(
                            session_id=session_id,
                            question_id=qid,
                            display_position=q_pos,
                        )
                    )
                    opts = list(q_by_id[qid].options)
                    if exam.shuffle_options:
                        random.shuffle(opts)
                    else:
                        opts.sort(key=lambda o: o.display_key)
                    for o_pos, opt in enumerate(opts):
                        session.add(
                            SessionOptionOrder(
                                session_id=session_id,
                                question_id=qid,
                                option_id=opt.id,
                                display_position=o_pos,
                            )
                        )
                session.flush()
                existing_q_order = session.scalars(
                    select(SessionQuestionOrder)
                    .where(SessionQuestionOrder.session_id == session_id)
                    .order_by(SessionQuestionOrder.display_position.asc())
                ).all()

            option_orders = session.scalars(
                select(SessionOptionOrder)
                .where(SessionOptionOrder.session_id == session_id)
                .order_by(SessionOptionOrder.display_position.asc())
            ).all()
            opts_by_q: dict[str, list[SessionOptionOrder]] = {}
            for oo in option_orders:
                opts_by_q.setdefault(oo.question_id, []).append(oo)

            quiz_questions: list[QuizQuestionDTO] = []
            for qo in existing_q_order:
                q = q_by_id[qo.question_id]
                opt_map = {o.id: o for o in q.options}
                dto_options = [
                    QuizOptionDTO(
                        option_id=oo.option_id,
                        display_position=oo.display_position,
                        option_text=opt_map[oo.option_id].option_text,
                    )
                    for oo in opts_by_q.get(q.id, [])
                    if oo.option_id in opt_map
                ]
                quiz_questions.append(
                    QuizQuestionDTO(
                        question_id=q.id,
                        display_position=qo.display_position,
                        question_text=q.question_text,
                        options=dto_options,
                    )
                )

            now = _utcnow()
            deadline = _ensure_utc(exam.deadline_utc) or now
            remaining = max(0, int((deadline - now).total_seconds()))

            return QuizPayload(
                exam_id=exam.id,
                exam_title=exam.title,
                instructions=exam.description,
                session_id=session_id,
                duration_seconds=exam.duration_seconds,
                remaining_seconds=remaining,
                deadline_utc=deadline.isoformat().replace("+00:00", "Z"),
                violation_threshold=exam.violation_threshold,
                require_explanation=exam.require_explanation,
                min_explanation_words=exam.min_explanation_words,
                questions=quiz_questions,
            )

    # ------------------------------------------------------------------
    # Live Progress, Violations (Pause/Resume/Reject)
    # ------------------------------------------------------------------

    def update_progress(
        self,
        *,
        session_id: str,
        current_question_index: int,
        answers: list[AnswerItem],
    ) -> dict[str, Any]:
        with self.db.write_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id)
                .options(selectinload(ExamSession.exam), selectinload(ExamSession.student))
            ).first()
            if not es:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Session not found")
            if es.status in ("submitted", "auto_submitted", "rejected"):
                return {"answered_count": es.answered_count}

            es.current_question_index = max(0, current_question_index)
            es.last_seen_at = _utcnow()

            exam_questions = session.scalars(
                select(ExamQuestion)
                .where(ExamQuestion.exam_id == es.exam_id)
                .options(selectinload(ExamQuestion.question).selectinload(Question.options))
            ).all()
            valid_q_map: dict[str, Question] = {eq.question_id: eq.question for eq in exam_questions}

            # Include per-student sampled questions from SessionQuestionOrder
            sq_orders = session.scalars(
                select(SessionQuestionOrder).where(SessionQuestionOrder.session_id == session_id)
            ).all()
            if sq_orders:
                sq_qids = [sq.question_id for sq in sq_orders]
                sampled_qs = session.scalars(
                    select(Question)
                    .where(Question.id.in_(sq_qids))
                    .options(selectinload(Question.options))
                ).all()
                valid_q_map = {q.id: q for q in sampled_qs}

            existing_answers = {
                sa.question_id: sa
                for sa in session.scalars(
                    select(StudentAnswer).where(StudentAnswer.session_id == session_id)
                ).all()
            }

            for item in answers:
                if item.question_id not in valid_q_map:
                    continue
                sa = existing_answers.get(item.question_id)
                if not sa:
                    sa = StudentAnswer(
                        session_id=session_id,
                        question_id=item.question_id,
                        selected_option_id=item.selected_option_id,
                        explanation_text=item.explanation_text,
                    )
                    session.add(sa)
                    existing_answers[item.question_id] = sa
                else:
                    sa.selected_option_id = item.selected_option_id
                    sa.explanation_text = item.explanation_text
                    sa.received_at = _utcnow()

            answered = 0
            live_correct = 0
            live_incorrect = 0
            for qid, q_obj in valid_q_map.items():
                sa = existing_answers.get(qid)
                if not sa or sa.selected_option_id is None:
                    continue
                answered += 1
                correct_opt = next((o for o in q_obj.options if o.is_correct), None)
                expl_ok = True
                if es.exam.require_explanation:
                    words = len((sa.explanation_text or "").split())
                    expl_ok = words >= es.exam.min_explanation_words
                if correct_opt and correct_opt.id == sa.selected_option_id and expl_ok:
                    live_correct += 1
                else:
                    live_incorrect += 1

            es.answered_count = answered
            es.live_correct_count = live_correct
            es.live_incorrect_count = live_incorrect
            roll = es.student.roll_number

        self.event_bus.publish(
            "student.progress_updated",
            {
                "session_id": session_id,
                "roll_number": roll,
                "current_question_index": current_question_index,
                "answered_count": answered,
                "live_correct_count": live_correct,
                "live_incorrect_count": live_incorrect,
            },
        )
        return {
            "current_question_index": current_question_index,
            "answered_count": answered,
        }

    def record_violation(
        self,
        *,
        session_id: str,
        event_id: str,
        violation_type: str,
        client_reported_at: str,
        details: dict[str, Any] | None = None,
        pending_answers: list[AnswerItem] | None = None,
    ) -> dict[str, Any]:
        with self.db.write_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id)
                .options(selectinload(ExamSession.exam), selectinload(ExamSession.student))
            ).first()
            if not es:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Session not found")

            # Deduplicate repeated event IDs
            existing = session.scalars(
                select(Violation).where(Violation.session_id == session_id, Violation.event_id == event_id)
            ).first()
            if existing:
                return {
                    "session_id": session_id,
                    "violation_count": es.violation_count,
                    "threshold": es.exam.violation_threshold,
                    "paused": es.status == "paused_violation",
                    "pause_reason": es.pause_reason,
                    "auto_submitted": False,
                    "duplicate": True,
                }

            es.violation_count += 1
            new_count = es.violation_count
            detail_str = str((details or {}).get("detail", "")).strip()
            reason_label = f"{violation_type}: {detail_str}" if detail_str else violation_type
            session.add(
                Violation(
                    session_id=session_id,
                    event_id=event_id,
                    type=violation_type,
                    client_reported_at=client_reported_at,
                    count_after_event=new_count,
                    details_json=json.dumps(details or {}),
                )
            )

            # Pause student exam immediately on violation and freeze their remaining time
            paused = False
            if es.status == "active":
                es.status = "paused_violation"
                es.pause_reason = reason_label
                deadline = _ensure_utc(es.exam.deadline_utc)
                if deadline:
                    es.paused_remaining_seconds = max(0, int((deadline - _utcnow()).total_seconds()))
                paused = True

            roll = es.student.roll_number
            threshold = es.exam.violation_threshold

        self.event_bus.publish(
            "violation.recorded",
            {
                "session_id": session_id,
                "roll_number": roll,
                "violation_type": violation_type,
                "pause_reason": reason_label,
                "paused": paused,
                "violation_count": new_count,
                "threshold": threshold,
            },
        )

        return {
            "session_id": session_id,
            "violation_count": new_count,
            "threshold": threshold,
            "paused": paused,
            "pause_reason": reason_label if paused else None,
            "auto_submitted": False,
            "duplicate": False,
        }

    def resume_session(self, session_id: str) -> dict[str, Any]:
        remaining_sec: int | None = None
        new_deadline_iso: str | None = None
        with self.db.write_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id)
                .options(selectinload(ExamSession.student), selectinload(ExamSession.exam))
            ).first()
            if not es:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Session not found")
            if es.status == "paused_violation":
                es.status = "active"
                es.pause_reason = None
                if es.paused_remaining_seconds is not None:
                    remaining_sec = es.paused_remaining_seconds
                    new_dl = _utcnow() + timedelta(seconds=remaining_sec)
                    es.deadline_snapshot = new_dl
                    new_deadline_iso = new_dl.isoformat().replace("+00:00", "Z")
                    # Ensure server exam deadline also allows this resumed student to finish
                    exam_dl = _ensure_utc(es.exam.deadline_utc)
                    if exam_dl and new_dl > exam_dl:
                        es.exam.deadline_utc = new_dl
                es.paused_remaining_seconds = None
                session.add(
                    AuditLog(
                        actor_type="teacher",
                        action="session.resumed",
                        entity_type="exam_session",
                        entity_id=session_id,
                    )
                )
            roll = es.student.roll_number

        self.event_bus.publish("session.resumed", {"session_id": session_id, "roll_number": roll})
        return {
            "session_id": session_id,
            "status": "active",
            "remaining_seconds": remaining_sec,
            "deadline_utc": new_deadline_iso,
        }

    def reject_session(self, session_id: str) -> dict[str, Any]:
        with self.db.write_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id)
                .options(selectinload(ExamSession.exam), selectinload(ExamSession.student))
            ).first()
            if not es:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Session not found")
            if es.status in ("submitted", "auto_submitted", "rejected"):
                existing_sub = session.scalars(
                    select(Submission).where(Submission.session_id == session_id)
                ).first()
                if existing_sub:
                    return json.loads(existing_sub.result_snapshot)

            snapshot = self._grade_and_persist_locked(
                session=session,
                exam=es.exam,
                exam_session=es,
                submission_id=f"teacher-reject-{session_id}",
                answers=[],
                is_auto_submit=False,
                final_status_override="rejected",
                reason=es.pause_reason or "rejected_by_teacher",
                bypass_deadline=True,
            )
            roll = es.student.roll_number

        self.event_bus.publish(
            "session.rejected",
            {"session_id": session_id, "roll_number": roll, "score": snapshot["score"]},
        )
        return snapshot

    # ------------------------------------------------------------------
    # Idempotent Submission & Server-Authoritative Grading
    # ------------------------------------------------------------------

    def submit_answers(
        self,
        *,
        session_id: str,
        exam_id: str,
        submission_id: str,
        answers: list[AnswerItem],
        is_auto_submit: bool = False,
        reason: str | None = None,
    ) -> dict[str, Any]:
        with self.db.write_session() as session:
            es = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id, ExamSession.exam_id == exam_id)
                .options(selectinload(ExamSession.exam), selectinload(ExamSession.student))
            ).first()
            if not es:
                raise ExamNetError(ErrorCode.SESSION_UNAUTHORIZED, "Invalid session or exam ID")

            # Idempotency check
            existing_sub = session.scalars(
                select(Submission).where(
                    Submission.session_id == session_id,
                    Submission.idempotency_key == submission_id,
                )
            ).first()
            if existing_sub:
                return json.loads(existing_sub.result_snapshot)

            if es.status in ("submitted", "auto_submitted"):
                raise ExamNetError(
                    ErrorCode.SUBMISSION_ALREADY_ACCEPTED,
                    "Exam submission has already been accepted for this session.",
                )

            exam = es.exam
            now = _utcnow()
            deadline = _ensure_utc(exam.deadline_utc)
            if exam.status != "running":
                raise ExamNetError(ErrorCode.EXAM_NOT_OPEN, "Exam is not currently accepting submissions")
            if deadline and now > deadline:
                raise ExamNetError(
                    ErrorCode.LATE_SUBMISSION,
                    "Submission rejected: server exam deadline has expired.",
                )

            result_snapshot = self._grade_and_persist_locked(
                session=session,
                exam=exam,
                exam_session=es,
                submission_id=submission_id,
                answers=answers,
                is_auto_submit=is_auto_submit,
                reason=reason,
                bypass_deadline=False,
            )
            roll = es.student.roll_number

        self.event_bus.publish(
            "submission.completed",
            {
                "session_id": session_id,
                "exam_id": exam_id,
                "roll_number": roll,
                "status": result_snapshot["status"],
                "score": result_snapshot["score"],
                "total_marks": result_snapshot["total_marks"],
            },
        )
        return result_snapshot

    def _grade_and_persist_locked(
        self,
        *,
        session,
        exam: Exam,
        exam_session: ExamSession,
        submission_id: str,
        answers: list[AnswerItem],
        is_auto_submit: bool,
        reason: str | None,
        bypass_deadline: bool,
        final_status_override: str | None = None,
    ) -> dict[str, Any]:
        exam_questions = session.scalars(
            select(ExamQuestion)
            .where(ExamQuestion.exam_id == exam.id)
            .options(selectinload(ExamQuestion.question).selectinload(Question.options))
            .order_by(ExamQuestion.canonical_position.asc())
        ).all()

        # Build valid_q_map from student's issued SessionQuestionOrder if present (supports per-student bank sampling)
        sq_orders = session.scalars(
            select(SessionQuestionOrder)
            .where(SessionQuestionOrder.session_id == exam_session.id)
            .order_by(SessionQuestionOrder.display_position.asc())
        ).all()
        if sq_orders:
            sq_qids = [sq.question_id for sq in sq_orders]
            sampled_qs = {
                q.id: q
                for q in session.scalars(
                    select(Question)
                    .where(Question.id.in_(sq_qids))
                    .options(selectinload(Question.options))
                ).all()
            }
            valid_q_map: dict[str, tuple[Question, float]] = {
                sq.question_id: (sampled_qs[sq.question_id], 1.0)
                for sq in sq_orders
                if sq.question_id in sampled_qs
            }
        else:
            valid_q_map = {eq.question_id: (eq.question, eq.marks) for eq in exam_questions}

        existing_saved = {
            sa.question_id: sa
            for sa in session.scalars(
                select(StudentAnswer).where(StudentAnswer.session_id == exam_session.id)
            ).all()
        }

        answer_by_q: dict[str, tuple[str | None, str | None]] = {
            qid: (sa.selected_option_id, sa.explanation_text)
            for qid, sa in existing_saved.items()
        }
        for item in answers:
            if item.question_id not in valid_q_map:
                raise ExamNetError(
                    ErrorCode.INVALID_QUESTION_OR_OPTION,
                    f"Question '{item.question_id}' does not belong to this exam",
                )
            q_obj, _marks = valid_q_map[item.question_id]
            if item.selected_option_id is not None:
                valid_opt_ids = {o.id for o in q_obj.options}
                if item.selected_option_id not in valid_opt_ids:
                    raise ExamNetError(
                        ErrorCode.INVALID_QUESTION_OR_OPTION,
                        f"Option '{item.selected_option_id}' is not valid for question '{item.question_id}'",
                    )
            answer_by_q[item.question_id] = (item.selected_option_id, item.explanation_text)

        final_status = final_status_override or ("auto_submitted" if is_auto_submit else "submitted")
        sub = Submission(
            session_id=exam_session.id,
            idempotency_key=submission_id,
            accepted=True,
            status=final_status,
            result_snapshot="{}",
        )
        session.add(sub)
        session.flush()

        correct_count = 0
        incorrect_count = 0
        unanswered_count = 0
        score = 0.0
        total_marks = 0.0
        answered_count = 0
        review_items: list[dict[str, Any]] = []

        new_answers: list[StudentAnswer] = []
        for qid, (q_obj, marks) in valid_q_map.items():
            total_marks += marks
            sel_opt_id, expl_text = answer_by_q.get(qid, (None, None))
            opt_map = {o.id: o for o in q_obj.options}
            correct_opt = next((o for o in q_obj.options if o.is_correct), None)
            sel_opt = opt_map.get(sel_opt_id) if sel_opt_id else None

            words_count = len((expl_text or "").split())
            explanation_valid = (not exam.require_explanation) or (words_count >= exam.min_explanation_words)
            is_q_correct = False

            if sel_opt_id is None:
                unanswered_count += 1
            else:
                answered_count += 1
                if correct_opt and correct_opt.id == sel_opt_id and explanation_valid:
                    correct_count += 1
                    score += marks
                    is_q_correct = True
                else:
                    incorrect_count += 1

            review_items.append(
                {
                    "question_id": qid,
                    "question_text": q_obj.question_text,
                    "selected_option_text": sel_opt.option_text if sel_opt else None,
                    "correct_option_text": correct_opt.option_text if correct_opt else "",
                    "is_correct": is_q_correct,
                    "explanation_text": expl_text,
                    "explanation_valid": explanation_valid,
                    "explanation_words": words_count,
                }
            )

            sa = existing_saved.get(qid)
            if sa:
                sa.selected_option_id = sel_opt_id
                sa.explanation_text = expl_text
                sa.submission_id = sub.id
                sa.received_at = _utcnow()
            else:
                new_answers.append(
                    StudentAnswer(
                        session_id=exam_session.id,
                        question_id=qid,
                        selected_option_id=sel_opt_id,
                        explanation_text=expl_text,
                        submission_id=sub.id,
                    )
                )
        if new_answers:
            session.add_all(new_answers)

        exam_session.status = final_status
        exam_session.pause_reason = None
        exam_session.answered_count = answered_count
        exam_session.live_correct_count = correct_count
        exam_session.live_incorrect_count = incorrect_count

        result = ExamResult(
            exam_id=exam.id,
            session_id=exam_session.id,
            correct_count=correct_count,
            incorrect_count=incorrect_count,
            unanswered_count=unanswered_count,
            score=score,
            total_marks=total_marks,
            status=final_status,
        )
        session.add(result)

        snapshot = {
            "submission_id": submission_id,
            "session_id": exam_session.id,
            "exam_id": exam.id,
            "status": final_status,
            "correct_count": correct_count,
            "incorrect_count": incorrect_count,
            "unanswered_count": unanswered_count,
            "score": score,
            "total_marks": total_marks,
            "require_explanation": exam.require_explanation,
            "min_explanation_words": exam.min_explanation_words,
            "reason": reason,
            "review": review_items,
        }
        sub.result_snapshot = json.dumps(snapshot)

        session.add(
            AuditLog(
                actor_type="system" if is_auto_submit else "student",
                actor_id=exam_session.id,
                action=f"submission.{final_status}",
                entity_type="submission",
                entity_id=sub.id,
                details_json=json.dumps({"score": score, "total_marks": total_marks, "reason": reason}),
            )
        )
        return snapshot

    # ------------------------------------------------------------------
    # Live Monitoring, Results, Exports & Logs
    # ------------------------------------------------------------------

    def get_live_candidates(self, exam_id: str) -> list[dict[str, Any]]:
        with self.db.read_session() as session:
            exam = session.get(Exam, exam_id)
            if not exam:
                return []
            total_q = len(
                session.scalars(select(ExamQuestion.id).where(ExamQuestion.exam_id == exam_id)).all()
            )
            sessions = session.scalars(
                select(ExamSession)
                .where(ExamSession.exam_id == exam_id)
                .options(selectinload(ExamSession.student))
                .order_by(ExamSession.connected_at.asc())
            ).all()
            now = _utcnow()
            deadline = _ensure_utc(exam.deadline_utc)
            remaining = max(0, int((deadline - now).total_seconds())) if deadline and exam.status == "running" else exam.duration_seconds

            return [
                {
                    "session_id": s.id,
                    "student_name": s.student.display_name,
                    "roll_number": s.student.roll_number,
                    "client_ip": s.client_ip,
                    "connection_status": s.connection_status,
                    "exam_status": s.status,
                    "answered_count": s.answered_count,
                    "total_questions": total_q,
                    "current_question_index": s.current_question_index,
                    "live_correct_count": s.live_correct_count,
                    "live_incorrect_count": s.live_incorrect_count,
                    "pause_reason": s.pause_reason,
                    "remaining_seconds": 0 if s.status in ("submitted", "auto_submitted", "rejected") else remaining,
                    "violation_count": s.violation_count,
                    "last_seen_at": _ensure_utc(s.last_seen_at).isoformat(),
                }
                for s in sessions
            ]

    def get_candidate_detail(self, session_id: str) -> dict[str, Any]:
        with self.db.read_session() as session:
            s = session.scalars(
                select(ExamSession)
                .where(ExamSession.id == session_id)
                .options(selectinload(ExamSession.student), selectinload(ExamSession.result))
            ).first()
            if not s:
                raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Candidate session not found")

            violations = session.scalars(
                select(Violation)
                .where(Violation.session_id == session_id)
                .order_by(Violation.occurred_at_server.desc())
            ).all()
            conn_logs = session.scalars(
                select(ConnectionLog)
                .where(ConnectionLog.session_id == session_id)
                .order_by(ConnectionLog.occurred_at.desc())
            ).all()

            q_orders = session.scalars(
                select(SessionQuestionOrder)
                .where(SessionQuestionOrder.session_id == session_id)
                .order_by(SessionQuestionOrder.display_position.asc())
            ).all()
            saved_answers = {
                sa.question_id: sa
                for sa in session.scalars(
                    select(StudentAnswer).where(StudentAnswer.session_id == session_id)
                ).all()
            }
            sq_qids = [qo.question_id for qo in q_orders]
            exam_qs = (
                {
                    q.id: q
                    for q in session.scalars(
                        select(Question)
                        .where(Question.id.in_(sq_qids))
                        .options(selectinload(Question.options))
                    ).all()
                }
                if sq_qids
                else {}
            )
            question_tracking = []
            for qo in q_orders:
                q_obj = exam_qs.get(qo.question_id)
                if not q_obj:
                    continue
                sa = saved_answers.get(qo.question_id)
                correct_opt = next((o for o in q_obj.options if o.is_correct), None)
                is_corr = bool(sa and sa.selected_option_id and correct_opt and sa.selected_option_id == correct_opt.id)
                question_tracking.append(
                    {
                        "display_position": qo.display_position,
                        "question_text": q_obj.question_text,
                        "is_current": qo.display_position == s.current_question_index,
                        "answered": bool(sa and sa.selected_option_id is not None),
                        "is_correct": is_corr,
                        "explanation_words": len((sa.explanation_text or "").split()) if sa else 0,
                    }
                )

            return {
                "session_id": s.id,
                "student_name": s.student.display_name,
                "roll_number": s.student.roll_number,
                "client_ip": s.client_ip,
                "connection_status": s.connection_status,
                "exam_status": s.status,
                "pause_reason": s.pause_reason,
                "current_question_index": s.current_question_index,
                "live_correct_count": s.live_correct_count,
                "live_incorrect_count": s.live_incorrect_count,
                "violation_count": s.violation_count,
                "connected_at": _ensure_utc(s.connected_at).isoformat(),
                "last_seen_at": _ensure_utc(s.last_seen_at).isoformat(),
                "question_tracking": question_tracking,
                "violations": [
                    {
                        "id": v.id,
                        "type": v.type,
                        "count_after_event": v.count_after_event,
                        "occurred_at": _ensure_utc(v.occurred_at_server).isoformat(),
                    }
                    for v in violations
                ],
                "connection_logs": [
                    {
                        "id": c.id,
                        "event_type": c.event_type,
                        "ip_address": c.ip_address,
                        "reason_code": c.reason_code,
                        "occurred_at": _ensure_utc(c.occurred_at).isoformat(),
                    }
                    for c in conn_logs
                ],
                "result": (
                    {
                        "score": s.result.score,
                        "total_marks": s.result.total_marks,
                        "correct_count": s.result.correct_count,
                        "incorrect_count": s.result.incorrect_count,
                        "unanswered_count": s.result.unanswered_count,
                        "status": s.result.status,
                    }
                    if s.result
                    else None
                ),
            }

    def get_exam_results(self, exam_id: str) -> dict[str, Any]:
        with self.db.read_session() as session:
            exam = session.get(Exam, exam_id)
            if not exam:
                raise ExamNetError(ErrorCode.INVALID_MESSAGE, "Exam not found")
            sessions = session.scalars(
                select(ExamSession)
                .where(ExamSession.exam_id == exam_id)
                .options(selectinload(ExamSession.student), selectinload(ExamSession.result))
                .order_by(ExamSession.connected_at.asc())
            ).all()

            rows = []
            scores = []
            submitted = 0
            auto_submitted = 0
            for s in sessions:
                r = s.result
                if s.status == "submitted":
                    submitted += 1
                elif s.status == "auto_submitted":
                    auto_submitted += 1
                if r:
                    scores.append(r.score)
                rows.append(
                    {
                        "session_id": s.id,
                        "roll_number": s.student.roll_number,
                        "student_name": s.student.display_name,
                        "status": r.status if r else s.status,
                        "correct_count": r.correct_count if r else 0,
                        "incorrect_count": r.incorrect_count if r else 0,
                        "unanswered_count": r.unanswered_count if r else 0,
                        "score": r.score if r else 0.0,
                        "total_marks": r.total_marks if r else 0.0,
                        "violation_count": s.violation_count,
                        "graded_at": _ensure_utc(r.graded_at).isoformat() if r else None,
                    }
                )

            avg_score = round(sum(scores) / len(scores), 2) if scores else 0.0
            return {
                "exam_id": exam.id,
                "exam_title": exam.title,
                "total_candidates": len(sessions),
                "submitted_count": submitted,
                "auto_submitted_count": auto_submitted,
                "average_score": avg_score,
                "results": rows,
            }

    def export_exam_results(self, exam_id: str, output_path: Path, fmt: str = "xlsx") -> Path:
        data = self.get_exam_results(exam_id)
        export_results_to_file(data["results"], output_path, fmt=fmt)
        with self.db.write_session() as session:
            session.add(
                AuditLog(
                    actor_type="teacher",
                    action="results.exported",
                    entity_type="exam",
                    entity_id=exam_id,
                    details_json=json.dumps({"path": str(output_path), "format": fmt}),
                )
            )
        return output_path

    def get_logs(self, limit: int = 100) -> dict[str, Any]:
        with self.db.read_session() as session:
            audits = session.scalars(
                select(AuditLog).order_by(AuditLog.occurred_at.desc()).limit(limit)
            ).all()
            conns = session.scalars(
                select(ConnectionLog).order_by(ConnectionLog.occurred_at.desc()).limit(limit)
            ).all()
            return {
                "audit_logs": [
                    {
                        "id": a.id,
                        "actor_type": a.actor_type,
                        "actor_id": a.actor_id,
                        "action": a.action,
                        "entity_type": a.entity_type,
                        "entity_id": a.entity_id,
                        "occurred_at": _ensure_utc(a.occurred_at).isoformat(),
                        "details": a.details_json,
                    }
                    for a in audits
                ],
                "connection_logs": [
                    {
                        "id": c.id,
                        "session_id": c.session_id,
                        "event_type": c.event_type,
                        "ip_address": c.ip_address,
                        "reason_code": c.reason_code,
                        "occurred_at": _ensure_utc(c.occurred_at).isoformat(),
                    }
                    for c in conns
                ],
            }

    def get_submission_snapshot(self, session_id: str) -> dict[str, Any] | None:
        with self.db.read_session() as session:
            sub = session.scalars(
                select(Submission)
                .where(Submission.session_id == session_id)
                .order_by(Submission.received_at.desc())
            ).first()
            if not sub:
                return None
            return json.loads(sub.result_snapshot)

    def clear_database(self) -> None:
        self.db.clear_all_data()
        with self._state_lock:
            self._has_running_exam = False
        self.event_bus.publish("database.cleared", {})
