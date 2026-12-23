"""Versioned protocol message envelope and typed payload schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from examnet_shared import PROTOCOL_VERSION


class MessageType(StrEnum):
    # Required by specification
    REGISTER = "REGISTER"
    ACK = "ACK"
    ERROR = "ERROR"
    QUIZ = "QUIZ"
    VIOLATION = "VIOLATION"
    SUBMIT = "SUBMIT"

    # Recommended operational & reliability types
    HEARTBEAT = "HEARTBEAT"
    HEARTBEAT_ACK = "HEARTBEAT_ACK"
    EXAM_STATUS = "EXAM_STATUS"
    TIME_SYNC = "TIME_SYNC"
    SUBMISSION_STATUS = "SUBMISSION_STATUS"
    RECONNECT = "RECONNECT"
    SESSION_RESUME = "SESSION_RESUME"
    EXTEND_TIME = "EXTEND_TIME"
    FINISH_EXAM = "FINISH_EXAM"
    SERVER_SHUTDOWN = "SERVER_SHUTDOWN"
    PROGRESS_UPDATE = "PROGRESS_UPDATE"
    SESSION_RESUMED = "SESSION_RESUMED"
    SESSION_REJECTED = "SESSION_REJECTED"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ProtocolEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol_version: int = Field(default=PROTOCOL_VERSION, ge=1)
    message_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    type: MessageType
    sent_at_utc: str = Field(default_factory=utc_now_iso, min_length=1, max_length=64)
    correlation_id: str | None = Field(default=None, max_length=128)
    session_token: str | None = Field(default=None, max_length=256)
    payload: dict[str, Any] = Field(default_factory=dict)


class RegisterPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    roll_number: str = Field(min_length=1, max_length=64)
    exam_id: str | None = Field(default=None, max_length=128)

    @field_validator("name", "roll_number")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class ReconnectPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=128)
    roll_number: str = Field(min_length=1, max_length=64)


class QuizOptionDTO(BaseModel):
    """Student-safe option DTO. Never contains is_correct."""

    model_config = ConfigDict(extra="forbid")

    option_id: str = Field(min_length=1, max_length=128)
    display_position: int = Field(ge=0)
    option_text: str = Field(min_length=1, max_length=2000)


class QuizQuestionDTO(BaseModel):
    """Student-safe question DTO. Never contains answer key."""

    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1, max_length=128)
    display_position: int = Field(ge=0)
    question_text: str = Field(min_length=1, max_length=4000)
    options: list[QuizOptionDTO] = Field(min_length=2, max_length=10)


class QuizPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exam_id: str
    exam_title: str
    instructions: str = ""
    session_id: str
    duration_seconds: int = Field(gt=0)
    remaining_seconds: int = Field(ge=0)
    deadline_utc: str
    violation_threshold: int = Field(ge=0, default=3)
    require_explanation: bool = False
    min_explanation_words: int = Field(ge=0, default=20)
    questions: list[QuizQuestionDTO]


class ViolationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    violation_type: str = Field(min_length=1, max_length=64)
    client_reported_at: str = Field(default_factory=utc_now_iso, max_length=64)
    details: dict[str, Any] = Field(default_factory=dict)


class AnswerItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question_id: str = Field(min_length=1, max_length=128)
    selected_option_id: str | None = Field(default=None, max_length=128)
    explanation_text: str | None = Field(default=None, max_length=5000)


class ProgressUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_question_index: int = Field(ge=0, default=0)
    answers: list[AnswerItem] = Field(default_factory=list, max_length=500)


class SubmitPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128)
    exam_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)
    answers: list[AnswerItem] = Field(default_factory=list, max_length=500)
    client_submitted_at: str = Field(default_factory=utc_now_iso, max_length=64)
    is_auto_submit: bool = False
    reason: str | None = Field(default=None, max_length=128)


class ErrorPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    retryable: bool = False


def make_envelope(
    msg_type: MessageType,
    payload: dict[str, Any] | BaseModel | None = None,
    *,
    correlation_id: str | None = None,
    session_token: str | None = None,
) -> dict[str, Any]:
    """Build a validated protocol envelope dictionary ready for TCP framing."""
    payload_dict = payload.model_dump() if isinstance(payload, BaseModel) else (payload or {})
    env = ProtocolEnvelope(
        type=msg_type,
        correlation_id=correlation_id,
        session_token=session_token,
        payload=payload_dict,
    )
    return env.model_dump()
