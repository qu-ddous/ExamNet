"""Loopback-only FastAPI + WebSocket bridge for the Student Electron UI."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from examnet_shared.config import StudentConfig
from examnet_shared.discovery import discover_teacher_hosts
from examnet_shared.firewall import add_firewall_rules, ensure_firewall_rules_on_startup
from examnet_shared.logging_config import setup_logging
from examnet_student.network.tcp_client import StudentTCPClient
from examnet_teacher.events import EventBus


class ConnectTestRequest(BaseModel):
    host_ip: str = Field(min_length=1, max_length=128)
    tcp_port: int = Field(default=9000, ge=1024, le=65535)


class RegisterRequest(BaseModel):
    host_ip: str = Field(min_length=1, max_length=128)
    tcp_port: int = Field(default=9000, ge=1024, le=65535)
    name: str = Field(min_length=1, max_length=120)
    roll_number: str = Field(min_length=1, max_length=64)


class SelectAnswerRequest(BaseModel):
    question_id: str = Field(default="", max_length=128)
    option_id: str | None = Field(default=None, max_length=128)
    explanation_text: str | None = Field(default=None, max_length=5000)
    current_question_index: int | None = Field(default=None, ge=0)


class ViolationReportRequest(BaseModel):
    violation_type: str = Field(min_length=1, max_length=64)
    details: dict[str, Any] = Field(default_factory=dict)


class SubmitExamRequest(BaseModel):
    is_auto_submit: bool = False
    reason: str | None = None


class TeacherExitRequest(BaseModel):
    pin: str = Field(min_length=1, max_length=32)


def create_student_app(config: StudentConfig | None = None) -> FastAPI:
    cfg = config or StudentConfig()
    logger = setup_logging(cfg.data_dir / "logs", "student-agent")
    event_bus = EventBus()
    client = StudentTCPClient(
        event_bus=event_bus,
        recovery_path=cfg.data_dir / "recovery_state.json",
        socket_timeout=cfg.socket_timeout_seconds,
        heartbeat_interval=cfg.heartbeat_interval_seconds,
        logger=logger,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logger.info("Student sidecar starting on 127.0.0.1:%s", cfg.local_api_port)
        asyncio.get_running_loop().run_in_executor(
            None, ensure_firewall_rules_on_startup, "student", 9000, cfg.udp_discovery_port
        )
        yield
        logger.info("Student sidecar shutting down")
        client.disconnect()

    app = FastAPI(title="ExamNet Student Local Bridge", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "app://."],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def verify_token(x_examnet_token: str | None = Header(default=None)) -> None:
        if os.environ.get("EXAMNET_DEV_NO_AUTH") == "1":
            return
        if x_examnet_token != cfg.local_api_token:
            raise HTTPException(status_code=401, detail="Unauthorized local API request")

    @app.get("/health")
    def health() -> dict[str, Any]:
        snap = client.snapshot()
        return {
            "status": "ok",
            "role": "student",
            "version": "1.0.0",
            "connection_state": snap["connection_state"],
            "session_status": snap["session_status"],
        }

    @app.post("/discover", dependencies=[Depends(verify_token)])
    def discover() -> dict[str, Any]:
        hosts = discover_teacher_hosts(udp_port=cfg.udp_discovery_port, timeout_seconds=1.5)
        return {
            "hosts": [
                {
                    "host_ip": h.host_ip,
                    "tcp_port": h.tcp_port,
                    "server_name": h.server_name,
                    "exam_title": h.exam_title,
                    "exam_status": h.exam_status,
                }
                for h in hosts
            ]
        }

    @app.post("/test-connection", dependencies=[Depends(verify_token)])
    def test_connection(body: ConnectTestRequest) -> dict[str, Any]:
        return client.test_connection(body.host_ip, body.tcp_port)

    @app.post("/firewall-allow", dependencies=[Depends(verify_token)])
    def allow_firewall() -> dict[str, Any]:
        return add_firewall_rules("student", tcp_port=9000, udp_port=cfg.udp_discovery_port)

    @app.post("/register", dependencies=[Depends(verify_token)])
    def register(body: RegisterRequest) -> dict[str, Any]:
        try:
            return client.connect_and_register(
                host_ip=body.host_ip,
                tcp_port=body.tcp_port,
                name=body.name,
                roll_number=body.roll_number,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/state", dependencies=[Depends(verify_token)])
    def get_state() -> dict[str, Any]:
        return client.snapshot()

    @app.post("/answers/select", dependencies=[Depends(verify_token)])
    def select_answer(body: SelectAnswerRequest) -> dict[str, Any]:
        return client.select_answer(
            body.question_id,
            body.option_id,
            explanation_text=body.explanation_text,
            current_question_index=body.current_question_index,
        )

    @app.post("/violations/report", dependencies=[Depends(verify_token)])
    def report_violation(body: ViolationReportRequest) -> dict[str, Any]:
        return client.report_violation(body.violation_type, body.details)

    @app.post("/submit", dependencies=[Depends(verify_token)])
    def submit(body: SubmitExamRequest | None = None) -> dict[str, Any]:
        try:
            return client.submit_exam(
                is_auto_submit=body.is_auto_submit if body else False,
                reason=body.reason if body else None,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/disconnect", dependencies=[Depends(verify_token)])
    def disconnect() -> dict[str, str]:
        client.disconnect()
        return {"status": "disconnected"}

    @app.post("/teacher-exit/verify", dependencies=[Depends(verify_token)])
    def verify_teacher_exit(body: TeacherExitRequest) -> dict[str, bool]:
        if body.pin.strip() != cfg.teacher_exit_pin:
            raise HTTPException(status_code=403, detail="Invalid Teacher Exit PIN")
        return {"authorized": True}

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket, token: str | None = Query(default=None)):
        if os.environ.get("EXAMNET_DEV_NO_AUTH") != "1" and token != cfg.local_api_token:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        q = event_bus.subscribe()
        try:
            await websocket.send_text(
                json.dumps({"event_type": "student.state_changed", "payload": client.snapshot()})
            )
            while True:
                try:
                    ev = await asyncio.to_thread(q.get, True, 1.0)
                    await websocket.send_text(json.dumps(ev.to_dict()))
                except Exception:
                    await asyncio.sleep(0.05)
        except WebSocketDisconnect:
            pass
        finally:
            event_bus.unsubscribe(q)

    return app


def main() -> None:
    import uvicorn

    cfg = StudentConfig(
        local_api_port=int(os.environ.get("EXAMNET_STUDENT_API_PORT", "18422")),
    )
    app = create_student_app(cfg)
    uvicorn.run(app, host=cfg.local_api_host, port=cfg.local_api_port, log_level="warning")


if __name__ == "__main__":
    main()
