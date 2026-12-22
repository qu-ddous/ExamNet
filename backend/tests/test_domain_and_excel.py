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


def test_violation_pauses_for_teacher_resume_reject_and_explanation_grading(tmp_path: Path):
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
        title="Lockdown + Explanation Test",
        description="",
        question_bank_id=bank["bank_id"],
        question_count=1,
        duration_seconds=120,
        violation_threshold=3,
        require_explanation=True,
        min_explanation_words=5,
    )
    svc.open_registration(exam["id"])
    reg1 = svc.register_student(name="Bilal", roll_number="CS-201", client_ip="10.0.0.5")
    reg2 = svc.register_student(name="Zara", roll_number="CS-202", client_ip="10.0.0.6")
    svc.start_exam(exam["id"])

    # Live progress tracking before violation
    quiz1 = svc.get_or_create_student_quiz(reg1["session_id"])
    a_opt = next(o for o in quiz1.questions[0].options if o.option_text == "A")
    svc.update_progress(
        session_id=reg1["session_id"],
        current_question_index=0,
        answers=[
            AnswerItem(
                question_id=quiz1.questions[0].question_id,
                selected_option_id=a_opt.option_id,
                explanation_text="one two three four five six",
            )
        ],
    )
    live = svc.get_live_candidates(exam["id"])
    b_row = next(c for c in live if c["roll_number"] == "CS-201")
    assert b_row["live_correct_count"] == 1
    assert b_row["answered_count"] == 1

    # Violation pauses exam (no auto-submit)
    v1 = svc.record_violation(
        session_id=reg1["session_id"],
        event_id="e1",
        violation_type="blocked_shortcut",
        client_reported_at="now",
        details={"detail": "Ctrl+C"},
    )
    assert v1["paused"] is True
    assert v1["auto_submitted"] is False

    # Teacher resumes -> status becomes active again
    resumed = svc.resume_session(reg1["session_id"])
    assert resumed["status"] == "active"

    # Second violation -> Teacher rejects -> exam ends & grades saved answers
    svc.record_violation(
        session_id=reg1["session_id"],
        event_id="e2",
        violation_type="window_blur",
        client_reported_at="now",
    )
    rejected = svc.reject_session(reg1["session_id"])
    assert rejected["status"] == "rejected"
    assert rejected["score"] == 1.0
    assert len(rejected["review"]) == 1

    # Reg2 answers right MCQ option BUT insufficient explanation (<5 words) -> graded 0
    quiz2 = svc.get_or_create_student_quiz(reg2["session_id"])
    a_opt2 = next(o for o in quiz2.questions[0].options if o.option_text == "A")
    sub2 = svc.submit_answers(
        session_id=reg2["session_id"],
        exam_id=exam["id"],
        submission_id="sub-short-expl",
        answers=[
            AnswerItem(
                question_id=quiz2.questions[0].question_id,
                selected_option_id=a_opt2.option_id,
                explanation_text="too short",
            )
        ],
    )
    assert sub2["score"] == 0.0
    assert sub2["review"][0]["explanation_valid"] is False

    # Clear database works
    svc.clear_database()
    assert svc.list_exams() == []
