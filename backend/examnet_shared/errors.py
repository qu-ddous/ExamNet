"""Stable machine-readable error codes and domain/protocol exceptions."""

from enum import StrEnum


class ErrorCode(StrEnum):
    INVALID_MESSAGE = "INVALID_MESSAGE"
    UNSUPPORTED_PROTOCOL_VERSION = "UNSUPPORTED_PROTOCOL_VERSION"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    INVALID_REGISTRATION = "INVALID_REGISTRATION"
    DUPLICATE_ROLL_NUMBER = "DUPLICATE_ROLL_NUMBER"
    ATTEMPT_ALREADY_USED = "ATTEMPT_ALREADY_USED"
    EXAM_NOT_OPEN = "EXAM_NOT_OPEN"
    SESSION_UNAUTHORIZED = "SESSION_UNAUTHORIZED"
    LATE_SUBMISSION = "LATE_SUBMISSION"
    INVALID_QUESTION_OR_OPTION = "INVALID_QUESTION_OR_OPTION"
    SUBMISSION_ALREADY_ACCEPTED = "SUBMISSION_ALREADY_ACCEPTED"
    SERVER_BUSY = "SERVER_BUSY"
    PERSISTENCE_FAILURE = "PERSISTENCE_FAILURE"


class ExamNetError(Exception):
    """Base exception carrying a stable ErrorCode."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ProtocolFramingError(ExamNetError):
    """Raised when TCP framing or UTF-8/JSON decoding fails."""

    def __init__(self, message: str, code: ErrorCode = ErrorCode.INVALID_MESSAGE) -> None:
        super().__init__(code, message)
