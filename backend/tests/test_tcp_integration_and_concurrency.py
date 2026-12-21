"""End-to-end TCP server + 35-client concurrency integration test."""

from __future__ import annotations

import concurrent.futures
import socket
from pathlib import Path

import pandas as pd

from examnet_shared.framing import recv_frame, send_frame
from examnet_shared.protocol import AnswerItem, MessageType, RegisterPayload, SubmitPayload, make_envelope
from examnet_teacher.application.exam_service import ExamService
from examnet_teacher.database.session import DatabaseManager
from examnet_teacher.events import EventBus
from examnet_teacher.network.tcp_server import TeacherTCPServer


def test_35_concurrent_students_tcp_lifecycle(tmp_path: Path):
    db = DatabaseManager(tmp_path / "concurrent.db")
    db.init_schema()
    bus = EventBus()
    svc = ExamService(db=db, event_bus=bus)

    xlsx = tmp_path / "bank.xlsx"
    pd.DataFrame(
        [
            {
                "Question": f"Concurrent Q{i}",
                "OptionA": f"OptA-{i}",
                "OptionB": f"OptB-{i}",
                "OptionC": f"OptC-{i}",
                "OptionD": f"OptD-{i}",
                "Answer": "A",
            }
            for i in range(4)
        ]
    ).to_excel(xlsx, index=False, engine="openpyxl")

    bank = svc.import_excel(xlsx)
    exam = svc.create_exam(
        title="Concurrency Exam",
        description="35 clients",
        question_bank_id=bank["bank_id"],
        question_count=4,
        duration_seconds=300,
    )
    svc.open_registration(exam["id"])

    server = TeacherTCPServer(exam_service=svc, host="127.0.0.1", port=0, max_clients=50)
    server.start()
    port = server.bound_port

    try:
        # Step 1: 35 students connect and register concurrently
        clients: list[tuple[socket.socket, str, str]] = []

        def register_one(idx: int):
            sock = socket.create_connection(("127.0.0.1", port), timeout=10.0)
            send_frame(
                sock,
                make_envelope(
                    MessageType.REGISTER,
                    RegisterPayload(name=f"Student {idx}", roll_number=f"ROLL-{idx:03d}"),
                ),
            )
            ack = recv_frame(sock)
            assert ack["type"] == MessageType.ACK
            return sock, ack["payload"]["session_id"], ack["payload"]["session_token"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            clients = list(pool.map(register_one, range(35)))

        assert server.active_connection_count() == 35

        # Step 2: Teacher starts exam and broadcasts QUIZ to all 35 waiting clients
        svc.start_exam(exam["id"])
        sent_count = server.broadcast_quiz_to_waiting_sessions(exam["id"])
        assert sent_count == 35

        # Step 3: All 35 students receive QUIZ, verify no answer keys, and submit concurrently
        def take_and_submit(item: tuple[socket.socket, str, str]):
            sock, sid, token = item
            quiz_msg = recv_frame(sock)
            assert quiz_msg["type"] == MessageType.QUIZ
            assert "is_correct" not in str(quiz_msg)
            questions = quiz_msg["payload"]["questions"]
            assert len(questions) == 4

            answers = []
            for q in questions:
                a_opt = next(o for o in q["options"] if o["option_text"].startswith("OptA-"))
                answers.append(AnswerItem(question_id=q["question_id"], selected_option_id=a_opt["option_id"]))

            send_frame(
                sock,
                make_envelope(
                    MessageType.SUBMIT,
                    SubmitPayload(
                        submission_id=f"sub-{sid}",
                        exam_id=exam["id"],
                        session_id=sid,
                        answers=answers,
                    ),
                    session_token=token,
                ),
            )
            sub_ack = recv_frame(sock)
            assert sub_ack["type"] == MessageType.ACK
            assert sub_ack["payload"]["score"] == 4.0
            sock.close()
            return sub_ack["payload"]["score"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            scores = list(pool.map(take_and_submit, clients))

        assert len(scores) == 35
        assert all(s == 4.0 for s in scores)

        results = svc.get_exam_results(exam["id"])
        assert results["total_candidates"] == 35
        assert results["submitted_count"] == 35
        assert results["average_score"] == 4.0
    finally:
        server.stop()
        db.close()
