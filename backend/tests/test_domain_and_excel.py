"""Tests for Excel validation, randomization grading, violations, deadlines, and idempotency."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

from examnet_shared.errors import ErrorCode, ExamNetError
from examnet_shared.protocol import AnswerItem
from examnet_teacher.application.exam_service import ExamService
from examnet_teacher.database.models import Exam
from examnet_teacher.database.session import DatabaseManager
from examnet_teacher.events import EventBus


def _make_excel(path: Path, rows: list[dict]) -> Path:
    df = pd.DataFrame(rows)
    df.to_excel(path, index=False, engine="openpyxl")
    return path


def _setup_service(tmp_path: Path) -> ExamService:
    db = DatabaseManager(tmp_path / "test_examnet.db")
    db.init_schema()
    return ExamService(db=db, event_bus=EventBus())


def test_excel_validation_catches_invalid_rows_and_imports_valid(tmp_path: Path):
    svc = _setup_service(tmp_path)
    xlsx = _make_excel(
        tmp_path / "bank.xlsx",
        [
            {
                "Question": "What does TCP guarantee?",
                "OptionA": "Unordered delivery",
                "OptionB": "Reliable ordered byte stream",
                "OptionC": "Broadcast only",
                "OptionD": "Zero latency",
                "Answer": "B",
            },
            {
                "Question": "",  # invalid: empty question
                "OptionA": "1",
                "OptionB": "2",
                "OptionC": "3",
                "OptionD": "4",
                "Answer": "A",
            },
            {
                "Question": "Which port is HTTP?",
                "OptionA": "80",
                "OptionB": "22",
                "OptionC": "443",
                "OptionD": "53",
                "Answer": "Z",  # invalid answer key
            },
            {
                "Question": "What is 2 + 2?",
                "OptionA": "3",
                "OptionB": "4",
                "OptionC": "5",
                "OptionD": "6",
                "Answer": "b",
            },
        ],
    )

    report = svc.preview_excel(xlsx)
    assert report.total_rows == 4
    assert len(report.valid_rows) == 2
    assert len(report.errors) == 2
    assert report.errors[0].row_number == 3
    assert report.errors[1].row_number == 4

    imported = svc.import_excel(xlsx, bank_name="Networks Quiz")
    assert imported["valid_rows"] == 2
    assert imported["invalid_rows"] == 2


def test_randomization_never_leaks_answer_key_and_grades_accurately(tmp_path: Path):
    svc = _setup_service(tmp_path)
    xlsx = _make_excel(
        tmp_path / "q.xlsx",
        [
            {
                "Question": f"Question {i}?",
                "OptionA": f"A{i}",
                "OptionB": f"B{i}",
                "OptionC": f"C{i}",
                "OptionD": f"D{i}",
                "Answer": "C",
            }
            for i in range(5)
        ],
    )
    bank = svc.import_excel(xlsx)
    exam = svc.create_exam(
        title="Midterm",
        description="Test",
        question_bank_id=bank["bank_id"],
        question_count=5,
        duration_seconds=300,
        shuffle_questions=True,
        shuffle_options=True,
    )
    svc.open_registration(exam["id"])
    reg = svc.register_student(name="Sara", roll_number="CS-101", client_ip="192.168.1.10")
    svc.start_exam(exam["id"])

    quiz = svc.get_or_create_student_quiz(reg["session_id"])
    raw_json = quiz.model_dump_json()
    assert "is_correct" not in raw_json
    assert "correct_key" not in raw_json

    # Duplicate roll number rejected
    with pytest.raises(ExamNetError) as dup_exc:
        svc.register_student(name="Sara Clone", roll_number="cs-101", client_ip="192.168.1.11")
    assert dup_exc.value.code == ErrorCode.DUPLICATE_ROLL_NUMBER

    # Answer all questions with the canonical 'C' option text (regardless of shuffled display_position)
    answers = []
    for q in quiz.questions:
        c_opt = next(o for o in q.options if o.option_text.startswith("C"))
        answers.append(AnswerItem(question_id=q.question_id, selected_option_id=c_opt.option_id))

    res1 = svc.submit_answers(
        session_id=reg["session_id"],
        exam_id=exam["id"],
        submission_id="sub-123",
        answers=answers,
    )
    assert res1["correct_count"] == 5
    assert res1["score"] == 5.0

    # Idempotent retry with same submission_id returns identical result without double grading
    res2 = svc.submit_answers(
        session_id=reg["session_id"],
        exam_id=exam["id"],
        submission_id="sub-123",
        answers=answers,
    )
    assert res2 == res1


def test_third_violation_auto_submits_and_late_submission_rejected(tmp_path: Path):
    svc = _setup_service(tmp_path)
    xlsx = _make_excel(
        tmp_path / "q2.xlsx",
        [
            {
                "Question": "Q1",
                "OptionA": "A",
                "OptionB": "B",
                "OptionC": "C",
                "OptionD": "D",
                "Answer": "A",
            }
        ],
    )
    bank = svc.import_excel(xlsx)
    exam = svc.create_exam(
        title="Lockdown Test",
        description="",
        question_bank_id=bank["bank_id"],
        question_count=1,
        duration_seconds=120,
        violation_threshold=3,
    )
    svc.open_registration(exam["id"])
    reg1 = svc.register_student(name="Bilal", roll_number="CS-201", client_ip="10.0.0.5")
    reg2 = svc.register_student(name="Zara", roll_number="CS-202", client_ip="10.0.0.6")
    svc.start_exam(exam["id"])

    v1 = svc.record_violation(session_id=reg1["session_id"], event_id="e1", violation_type="focus_lost", client_reported_at="now")
    assert v1["violation_count"] == 1
    assert not v1["auto_submitted"]

    # Duplicate event_id should not increment
    v1_dup = svc.record_violation(session_id=reg1["session_id"], event_id="e1", violation_type="focus_lost", client_reported_at="now")
    assert v1_dup["violation_count"] == 1

    v2 = svc.record_violation(session_id=reg1["session_id"], event_id="e2", violation_type="alt_tab", client_reported_at="now")
    assert v2["violation_count"] == 2
    assert not v2["auto_submitted"]

    v3 = svc.record_violation(session_id=reg1["session_id"], event_id="e3", violation_type="window_blur", client_reported_at="now")
    assert v3["violation_count"] == 3
    assert v3["auto_submitted"] is True

    # Force deadline into the past for reg2 and verify late submission is rejected
    with svc.db.write_session() as s:
        db_exam = s.get(Exam, exam["id"])
        db_exam.deadline_utc = datetime.now(timezone.utc) - timedelta(seconds=10)

    with pytest.raises(ExamNetError) as late_exc:
        svc.submit_answers(
            session_id=reg2["session_id"],
            exam_id=exam["id"],
            submission_id="late-1",
            answers=[],
        )
    assert late_exc.value.code == ErrorCode.LATE_SUBMISSION
