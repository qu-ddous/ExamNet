"""Additional coverage tests: UDP discovery, TCP reconnect, SERVER_BUSY, backup/restore, exports, edit_question."""

from __future__ import annotations

import socket
from pathlib import Path

import pandas as pd

from examnet_shared.discovery import UdpDiscoveryResponder, discover_teacher_hosts
from examnet_shared.errors import ErrorCode
from examnet_shared.framing import recv_frame, send_frame
from examnet_shared.protocol import MessageType, ReconnectPayload, RegisterPayload, make_envelope
from examnet_teacher.application.exam_service import ExamService
from examnet_teacher.database.session import DatabaseManager
from examnet_teacher.events import EventBus
from examnet_teacher.network.tcp_server import TeacherTCPServer


def _seed_exam(tmp_path: Path):
    db = DatabaseManager(tmp_path / "extra.db")
    db.init_schema()
    svc = ExamService(db=db, event_bus=EventBus())
    xlsx = tmp_path / "bank.xlsx"
    pd.DataFrame(
        [
            {
                "Question": "Capital of France?",
                "OptionA": "Berlin",
                "OptionB": "Paris",
                "OptionC": "Rome",
                "OptionD": "Madrid",
                "Answer": "B",
            }
        ]
    ).to_excel(xlsx, index=False, engine="openpyxl")
    bank = svc.import_excel(xlsx)
    exam = svc.create_exam(
        title="Extra Coverage Exam",
        description="",
        question_bank_id=bank["bank_id"],
        question_count=1,
        duration_seconds=300,
    )
    svc.open_registration(exam["id"])
    return db, svc, bank["bank_id"], exam["id"]


def test_udp_discovery_loopback():
    responder = UdpDiscoveryResponder(
        udp_port=19011,
        tcp_port=9000,
        status_provider=lambda: {"exam_title": "Discovery Quiz", "exam_status": "registration_open"},
    )
    responder.start()
    try:
        hosts = discover_teacher_hosts(udp_port=19011, timeout_seconds=1.0)
        assert any(h.tcp_port == 9000 and h.exam_title == "Discovery Quiz" for h in hosts)
    finally:
        responder.stop()


def test_tcp_reconnect_time_sync_and_server_busy(tmp_path: Path):
    db, svc, _bank_id, exam_id = _seed_exam(tmp_path)
    server = TeacherTCPServer(exam_service=svc, host="127.0.0.1", port=0, max_clients=1)
    server.start()
    port = server.bound_port
    try:
        # 1. Register student 1
        s1 = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        send_frame(
            s1,
            make_envelope(MessageType.REGISTER, RegisterPayload(name="Amna", roll_number="CS-501")),
        )
        ack = recv_frame(s1)
        assert ack["type"] == MessageType.ACK
        sid = ack["payload"]["session_id"]
        token = ack["payload"]["session_token"]

        # 2. Exceed max_clients=1 -> second client receives SERVER_BUSY
        s2 = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        busy_msg = recv_frame(s2)
        assert busy_msg["type"] == MessageType.ERROR
        assert busy_msg["payload"]["code"] == ErrorCode.SERVER_BUSY
        s2.close()

        # 3. Close student 1 socket and reconnect with session_token
        s1.close()
        svc.start_exam(exam_id)

        s1_re = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        send_frame(
            s1_re,
            make_envelope(
                MessageType.RECONNECT,
                ReconnectPayload(session_id=sid, roll_number="CS-501"),
                session_token=token,
            ),
        )
        resumed = recv_frame(s1_re)
        assert resumed["type"] == MessageType.SESSION_RESUME
        assert resumed["payload"]["session_status"] == "active"
        quiz = recv_frame(s1_re)
        assert quiz["type"] == MessageType.QUIZ

        # 4. TIME_SYNC works
        send_frame(s1_re, make_envelope(MessageType.TIME_SYNC, {}, session_token=token))
        ts = recv_frame(s1_re)
        assert ts["type"] == MessageType.TIME_SYNC
        assert "remaining_seconds" in ts["payload"]
        s1_re.close()
    finally:
        server.stop()
        db.close()


def test_edit_question_backup_restore_and_exports(tmp_path: Path):
    db, svc, bank_id, exam_id = _seed_exam(tmp_path)
    try:
        questions = svc.get_bank_questions(bank_id)
        qid = questions[0]["id"]
        edited = svc.edit_question(
            qid,
            question_text="Capital of Germany?",
            options={"A": "Berlin", "B": "Paris", "C": "Rome", "D": "Madrid"},
            correct_key="A",
        )
        assert edited["correct_key"] == "A"

        # Register & finish exam to generate result export
        svc.register_student(name="Usman", roll_number="CS-601", client_ip="127.0.0.1")
        svc.start_exam(exam_id)
        svc.finish_exam(exam_id)

        xlsx_out = svc.export_exam_results(exam_id, tmp_path / "res.xlsx", fmt="xlsx")
        csv_out = svc.export_exam_results(exam_id, tmp_path / "res.csv", fmt="csv")
        assert xlsx_out.exists()
        assert csv_out.exists()

        df_xlsx = pd.read_excel(xlsx_out)
        df_csv = pd.read_csv(csv_out)
        assert len(df_xlsx) == 1
        assert df_csv.iloc[0]["roll_number"] == "CS-601"

        # Backup & restore
        backup_path = db.backup_to(tmp_path / "backup.db")
        assert backup_path.exists()
        db.restore_from(backup_path)
    finally:
        db.close()
