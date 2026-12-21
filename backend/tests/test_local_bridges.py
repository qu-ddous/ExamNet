"""Integration test for Teacher & Student FastAPI local bridges + StudentTCPClient."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from examnet_shared.config import StudentConfig, TeacherConfig
from examnet_student.api.app import create_student_app
from examnet_teacher.api.app import create_teacher_app


def test_teacher_and_student_fastapi_bridges(tmp_path: Path):
    t_cfg = TeacherConfig(
        data_dir=tmp_path / "teacher_data",
        tcp_port=19055,
        udp_discovery_enabled=False,
        local_api_token="t-secret",
    )
    t_app = create_teacher_app(t_cfg)

    s_cfg = StudentConfig(
        data_dir=tmp_path / "student_data",
        local_api_token="s-secret",
    )
    s_app = create_student_app(s_cfg)

    with TestClient(t_app) as t_client, TestClient(s_app) as s_client:
        t_headers = {"X-ExamNet-Token": "t-secret"}
        s_headers = {"X-ExamNet-Token": "s-secret"}

        # Unauthorized check
        assert t_client.get("/dashboard/snapshot").status_code == 401
        assert s_client.get("/state").status_code == 401

        # Start Teacher TCP server
        start_res = t_client.post("/server/start", headers=t_headers)
        assert start_res.status_code == 200
        tcp_port = start_res.json()["tcp_port"]
        assert start_res.json()["tcp_running"] is True

        # Import Excel question bank
        xlsx = tmp_path / "sample.xlsx"
        pd.DataFrame(
            [
                {
                    "Question": "Which protocol is connection-oriented?",
                    "OptionA": "UDP",
                    "OptionB": "TCP",
                    "OptionC": "ICMP",
                    "OptionD": "ARP",
                    "Answer": "B",
                }
            ]
        ).to_excel(xlsx, index=False, engine="openpyxl")

        with open(xlsx, "rb") as f:
            imp = t_client.post(
                "/question-banks/import",
                headers=t_headers,
                files={"file": ("sample.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            )
        assert imp.status_code == 200
        bank_id = imp.json()["bank_id"]

        # Create & open registration
        exam_res = t_client.post(
            "/exams",
            headers=t_headers,
            json={
                "title": "CSC-334 Quiz",
                "description": "Local bridge test",
                "question_bank_id": bank_id,
                "question_count": 1,
                "duration_seconds": 120,
            },
        )
        assert exam_res.status_code == 200
        exam_id = exam_res.json()["id"]
        assert t_client.post(f"/exams/{exam_id}/open-registration", headers=t_headers).status_code == 200

        # Student tests connection and registers
        conn_test = s_client.post(
            "/test-connection",
            headers=s_headers,
            json={"host_ip": "127.0.0.1", "tcp_port": tcp_port},
        )
        assert conn_test.json()["reachable"] is True

        reg_res = s_client.post(
            "/register",
            headers=s_headers,
            json={"host_ip": "127.0.0.1", "tcp_port": tcp_port, "name": "Hamza", "roll_number": "BSCS-09"},
        )
        assert reg_res.status_code == 200
        assert reg_res.json()["session_status"] == "waiting"

        # Teacher starts exam -> Student receives QUIZ over TCP
        assert t_client.post(f"/exams/{exam_id}/start", headers=t_headers).status_code == 200
        import time

        for _ in range(20):
            st = s_client.get("/state", headers=s_headers).json()
            if st["session_status"] == "active" and st["quiz"]:
                break
            time.sleep(0.1)

        st = s_client.get("/state", headers=s_headers).json()
        assert st["session_status"] == "active"
        assert len(st["quiz"]["questions"]) == 1
        q = st["quiz"]["questions"][0]
        b_opt = next(o for o in q["options"] if o["option_text"] == "TCP")

        # Student selects and submits
        s_client.post(
            "/answers/select",
            headers=s_headers,
            json={"question_id": q["question_id"], "option_id": b_opt["option_id"]},
        )
        sub_res = s_client.post("/submit", headers=s_headers, json={"is_auto_submit": False})
        assert sub_res.status_code == 200
        assert sub_res.json()["submission_status"] == "accepted"
        assert sub_res.json()["submission_result"]["score"] == 1.0

        # Teacher results check
        res_summary = t_client.get(f"/exams/{exam_id}/results", headers=t_headers).json()
        assert res_summary["submitted_count"] == 1
        assert res_summary["average_score"] == 1.0
