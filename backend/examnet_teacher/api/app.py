"""Loopback-only FastAPI + WebSocket bridge for the Teacher Electron UI."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from examnet_shared.config import TeacherConfig
from examnet_shared.discovery import UdpDiscoveryResponder, get_local_lan_ips
from examnet_shared.errors import ExamNetError
from examnet_shared.firewall import add_firewall_rules, ensure_firewall_rules_on_startup
from examnet_shared.logging_config import setup_logging
from examnet_teacher.application.exam_service import ExamService
from examnet_teacher.database.session import DatabaseManager
from examnet_teacher.events import EventBus
from examnet_teacher.network.tcp_server import TeacherTCPServer


class CreateExamRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    question_bank_id: str
    question_count: int = Field(ge=1, le=500)
    duration_seconds: int = Field(ge=30, le=28800)
    shuffle_questions: bool = True
    shuffle_options: bool = True
    violation_threshold: int = Field(default=3, ge=0, le=20)
    auto_submit_on_violation_threshold: bool = False
    allow_reconnect: bool = True
    require_explanation: bool = False
    min_explanation_words: int = Field(default=20, ge=1, le=500)


class ToggleQuestionRequest(BaseModel):
    active: bool


class EditQuestionRequest(BaseModel):
    question_text: str = Field(min_length=1, max_length=4000)
    options: dict[str, str]
    correct_key: str = Field(pattern="^[A-Da-d]$")


class ExtendTimeRequest(BaseModel):
    add_seconds: int = Field(ge=30, le=7200)


class ServerConfigRequest(BaseModel):
    tcp_port: int = Field(ge=1024, le=65535)
    udp_discovery_enabled: bool = True
    max_clients: int = Field(default=50, ge=1, le=200)


class BackupRequest(BaseModel):
    target_path: str | None = None


def create_teacher_app(config: TeacherConfig | None = None) -> FastAPI:
    cfg = config or TeacherConfig()
    logger = setup_logging(cfg.data_dir / "logs", "teacher-service")
    db = DatabaseManager(cfg.data_dir / "examnet_teacher.db")
    db.init_schema()
    event_bus = EventBus()
    exam_service = ExamService(db=db, event_bus=event_bus)
    tcp_server = TeacherTCPServer(
        exam_service=exam_service,
        host=cfg.host_bind,
        port=cfg.tcp_port,
        max_clients=cfg.max_clients,
        socket_timeout=cfg.socket_timeout_seconds,
        logger=logger,
    )

    def _discovery_meta() -> dict[str, str | None]:
        active = exam_service.get_active_or_open_exam()
        return {
            "exam_title": active["title"] if active else None,
            "exam_status": active["status"] if active else "idle",
        }

    udp_responder = UdpDiscoveryResponder(
        udp_port=cfg.udp_discovery_port,
        tcp_port=cfg.tcp_port,
        status_provider=_discovery_meta,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logger.info("Teacher sidecar starting on 127.0.0.1:%s", cfg.local_api_port)
        try:
            tcp_server.start()
            if cfg.udp_discovery_enabled:
                udp_responder.start()
            event_bus.publish("server.health_changed", {"tcp_running": True, "tcp_port": tcp_server.bound_port})
        except OSError as exc:
            logger.warning("Could not auto-start TCP/UDP on boot: %s", exc)

        async def _deadline_watcher():
            while True:
                await asyncio.sleep(1.0)
                try:
                    active = exam_service.get_active_or_open_exam()
                    if active and active["status"] == "running" and active["remaining_seconds"] <= 0:
                        exam_service.finish_exam(active["id"])
                        tcp_server.broadcast_finish_exam(active["id"])
                except Exception:
                    pass

        watcher_task = asyncio.create_task(_deadline_watcher())
        asyncio.get_running_loop().run_in_executor(
            None, ensure_firewall_rules_on_startup, "teacher", cfg.tcp_port, cfg.udp_discovery_port
        )
        yield
        watcher_task.cancel()
        logger.info("Teacher sidecar shutting down")
        udp_responder.stop()
        tcp_server.stop()
        db.close()

    app = FastAPI(title="ExamNet Teacher Local Bridge", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "app://."],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.cfg = cfg
    app.state.db = db
    app.state.exam_service = exam_service
    app.state.tcp_server = tcp_server
    app.state.udp_responder = udp_responder
    app.state.event_bus = event_bus

    def verify_token(x_examnet_token: str | None = Header(default=None)) -> None:
        if os.environ.get("EXAMNET_DEV_NO_AUTH") == "1":
            return
        if x_examnet_token != cfg.local_api_token:
            raise HTTPException(status_code=401, detail="Unauthorized local API request")

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "role": "teacher",
            "version": "1.0.0",
            "tcp_running": tcp_server.is_running,
            "tcp_port": tcp_server.bound_port if tcp_server.is_running else cfg.tcp_port,
            "udp_enabled": cfg.udp_discovery_enabled,
            "connected_sockets": tcp_server.active_connection_count(),
            "data_dir": str(cfg.data_dir),
        }

    @app.get("/network/interfaces", dependencies=[Depends(verify_token)])
    def list_interfaces() -> dict[str, Any]:
        return {
            "interfaces": get_local_lan_ips(),
            "tcp_port": tcp_server.bound_port if tcp_server.is_running else cfg.tcp_port,
            "udp_discovery_port": cfg.udp_discovery_port,
            "udp_discovery_enabled": cfg.udp_discovery_enabled,
            "tcp_running": tcp_server.is_running,
        }

    @app.post("/network/firewall-allow", dependencies=[Depends(verify_token)])
    def allow_firewall() -> dict[str, Any]:
        return add_firewall_rules("teacher", tcp_port=cfg.tcp_port, udp_port=cfg.udp_discovery_port)

    @app.post("/server/start", dependencies=[Depends(verify_token)])
    def start_server(body: ServerConfigRequest | None = None) -> dict[str, Any]:
        if body:
            cfg.tcp_port = body.tcp_port
            cfg.udp_discovery_enabled = body.udp_discovery_enabled
            cfg.max_clients = body.max_clients
            tcp_server.port = body.tcp_port
            tcp_server.max_clients = body.max_clients
            udp_responder.tcp_port = body.tcp_port
        tcp_server.start()
        if cfg.udp_discovery_enabled:
            udp_responder.start()
        event_bus.publish("server.health_changed", {"tcp_running": True, "tcp_port": tcp_server.bound_port})
        return health()

    @app.post("/server/stop", dependencies=[Depends(verify_token)])
    def stop_server() -> dict[str, Any]:
        udp_responder.stop()
        tcp_server.stop()
        event_bus.publish("server.health_changed", {"tcp_running": False})
        return health()

    @app.get("/dashboard/snapshot", dependencies=[Depends(verify_token)])
    def dashboard_snapshot() -> dict[str, Any]:
        active_exam = exam_service.get_active_or_open_exam()
        candidates = exam_service.get_live_candidates(active_exam["id"]) if active_exam else []
        return {
            "server": health(),
            "interfaces": get_local_lan_ips(),
            "active_exam": active_exam,
            "candidates": candidates,
            "recent_events": event_bus.recent(25),
            "question_banks": exam_service.list_question_banks(),
            "exams": exam_service.list_exams(),
        }

    # --- Question Banks & Excel ---

    @app.post("/question-banks/preview", dependencies=[Depends(verify_token)])
    async def preview_excel(file: UploadFile = File(...)) -> dict[str, Any]:
        suffix = Path(file.filename or "upload.xlsx").suffix or ".xlsx"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await file.read())
            tmp_path = Path(tmp.name)
        try:
            report = exam_service.preview_excel(tmp_path)
            return {
                "filename": file.filename,
                "detected_columns": report.detected_columns,
                "missing_columns": report.missing_columns,
                "total_rows": report.total_rows,
                "valid_count": len(report.valid_rows),
                "invalid_count": len(report.errors),
                "preview_rows": [
                    {
                        "row_number": r.row_number,
                        "question_text": r.question_text,
                        "options": r.options,
                        "correct_key": r.correct_key,
                    }
                    for r in report.valid_rows[:15]
                ],
                "errors": [
                    {"row_number": e.row_number, "reason": e.reason, "suggestion": e.suggestion}
                    for e in report.errors
                ],
            }
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.post("/question-banks/import", dependencies=[Depends(verify_token)])
    async def import_excel(
        file: UploadFile = File(...),
        bank_name: str | None = Query(default=None),
    ) -> dict[str, Any]:
        suffix = Path(file.filename or "upload.xlsx").suffix or ".xlsx"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await file.read())
            tmp_path = Path(tmp.name)
        try:
            return exam_service.import_excel(tmp_path, bank_name=bank_name or Path(file.filename or "Bank").stem)
        except ExamNetError as exc:
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.get("/question-banks", dependencies=[Depends(verify_token)])
    def list_banks() -> list[dict[str, Any]]:
        return exam_service.list_question_banks()

    @app.get("/question-banks/{bank_id}/questions", dependencies=[Depends(verify_token)])
    def list_bank_questions(bank_id: str) -> list[dict[str, Any]]:
        return exam_service.get_bank_questions(bank_id)

    @app.patch("/questions/{question_id}", dependencies=[Depends(verify_token)])
    def toggle_question(question_id: str, body: ToggleQuestionRequest) -> dict[str, Any]:
        try:
            return exam_service.toggle_question_active(question_id, body.active)
        except ExamNetError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc

    @app.put("/questions/{question_id}", dependencies=[Depends(verify_token)])
    def edit_question(question_id: str, body: EditQuestionRequest) -> dict[str, Any]:
        try:
            return exam_service.edit_question(
                question_id,
                question_text=body.question_text,
                options=body.options,
                correct_key=body.correct_key,
            )
        except ExamNetError as exc:
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc

    @app.delete("/question-banks/{bank_id}", dependencies=[Depends(verify_token)])
    def delete_bank(bank_id: str) -> dict[str, str]:
        try:
            exam_service.delete_question_bank(bank_id)
            return {"status": "deleted"}
        except ExamNetError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc

    # --- Exams ---

    @app.get("/exams", dependencies=[Depends(verify_token)])
    def list_exams() -> list[dict[str, Any]]:
        return exam_service.list_exams()

    @app.post("/exams", dependencies=[Depends(verify_token)])
    def create_exam(body: CreateExamRequest) -> dict[str, Any]:
        try:
            return exam_service.create_exam(**body.model_dump())
        except ExamNetError as exc:
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc

    @app.post("/exams/{exam_id}/open-registration", dependencies=[Depends(verify_token)])
    def open_registration(exam_id: str) -> dict[str, Any]:
        try:
            return exam_service.open_registration(exam_id)
        except ExamNetError as exc:
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc

    @app.post("/exams/{exam_id}/start", dependencies=[Depends(verify_token)])
    def start_exam(exam_id: str) -> dict[str, Any]:
        try:
            exam = exam_service.start_exam(exam_id)
            tcp_server.broadcast_quiz_to_waiting_sessions(exam_id)
            return exam
        except ExamNetError as exc:
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc

    @app.post("/exams/{exam_id}/extend", dependencies=[Depends(verify_token)])
    def extend_exam(exam_id: str, body: ExtendTimeRequest) -> dict[str, Any]:
        try:
            exam = exam_service.extend_exam_time(exam_id, body.add_seconds)
            if exam.get("deadline_utc"):
                tcp_server.broadcast_time_extension(exam_id, exam["deadline_utc"], body.add_seconds)
            return exam
        except ExamNetError as exc:
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc

    @app.post("/exams/{exam_id}/finish", dependencies=[Depends(verify_token)])
    def finish_exam(exam_id: str) -> dict[str, Any]:
        try:
            exam = exam_service.finish_exam(exam_id)
            tcp_server.broadcast_finish_exam(exam_id)
            return exam
        except ExamNetError as exc:
            raise HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message}) from exc

    # --- Live Monitor & Results ---

    @app.get("/exams/{exam_id}/candidates", dependencies=[Depends(verify_token)])
    def live_candidates(exam_id: str) -> list[dict[str, Any]]:
        return exam_service.get_live_candidates(exam_id)

    @app.get("/sessions/{session_id}", dependencies=[Depends(verify_token)])
    def candidate_detail(session_id: str) -> dict[str, Any]:
        try:
            return exam_service.get_candidate_detail(session_id)
        except ExamNetError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc

    @app.post("/sessions/{session_id}/resume", dependencies=[Depends(verify_token)])
    def resume_session(session_id: str) -> dict[str, Any]:
        try:
            res = exam_service.resume_session(session_id)
            tcp_server.send_session_resumed(session_id, res)
            return res
        except ExamNetError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc

    @app.post("/sessions/{session_id}/reject", dependencies=[Depends(verify_token)])
    def reject_session(session_id: str) -> dict[str, Any]:
        try:
            res = exam_service.reject_session(session_id)
            tcp_server.send_session_rejected(session_id, res)
            return res
        except ExamNetError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc

    @app.post("/database/clear", dependencies=[Depends(verify_token)])
    def clear_database() -> dict[str, str]:
        exam_service.clear_database()
        return {"status": "cleared"}

    @app.get("/exams/{exam_id}/results", dependencies=[Depends(verify_token)])
    def exam_results(exam_id: str) -> dict[str, Any]:
        try:
            return exam_service.get_exam_results(exam_id)
        except ExamNetError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc

    @app.get("/exams/{exam_id}/export", dependencies=[Depends(verify_token)])
    def export_results(exam_id: str, fmt: str = Query(default="xlsx", pattern="^(xlsx|csv)$")):
        export_dir = cfg.data_dir / "exports"
        out_path = export_dir / f"exam_results_{exam_id[:8]}.{fmt}"
        try:
            exam_service.export_exam_results(exam_id, out_path, fmt=fmt)
            media = (
                "text/csv"
                if fmt == "csv"
                else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            return FileResponse(path=out_path, filename=out_path.name, media_type=media)
        except ExamNetError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc

    @app.get("/logs", dependencies=[Depends(verify_token)])
    def get_logs(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        return exam_service.get_logs(limit=limit)

    @app.post("/backup", dependencies=[Depends(verify_token)])
    def backup_db(body: BackupRequest | None = None) -> dict[str, str]:
        target = (
            Path(body.target_path)
            if body and body.target_path
            else cfg.data_dir / "backups" / "examnet_backup.db"
        )
        saved = db.backup_to(target)
        return {"backup_path": str(saved)}

    @app.post("/restore", dependencies=[Depends(verify_token)])
    def restore_db(body: BackupRequest | None = None) -> dict[str, str]:
        source = (
            Path(body.target_path)
            if body and body.target_path
            else cfg.data_dir / "backups" / "examnet_backup.db"
        )
        try:
            db.restore_from(source)
            return {"restored_from": str(source)}
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket, token: str | None = Query(default=None)):
        if os.environ.get("EXAMNET_DEV_NO_AUTH") != "1" and token != cfg.local_api_token:
            await websocket.close(code=4401)
            return
        await websocket.accept()
        q = event_bus.subscribe()
        try:
            while True:
                try:
                    ev = await asyncio.to_thread(q.get, True, 1.0)
                    await websocket.send_text(json.dumps(ev.to_dict()))
                except Exception:
                    # Send keepalive ping or check socket
                    await asyncio.sleep(0.05)
        except WebSocketDisconnect:
            pass
        finally:
            event_bus.unsubscribe(q)

    return app


def main() -> None:
    import uvicorn

    cfg = TeacherConfig(
        local_api_port=int(os.environ.get("EXAMNET_TEACHER_API_PORT", "18421")),
        tcp_port=int(os.environ.get("EXAMNET_TCP_PORT", "9000")),
    )
    app = create_teacher_app(cfg)
    uvicorn.run(app, host=cfg.local_api_host, port=cfg.local_api_port, log_level="warning")


if __name__ == "__main__":
    main()
