"""Runtime configuration and local AppData paths for ExamNet."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from pydantic import BaseModel, Field


def default_data_dir(role: str) -> Path:
    """Return writable per-user AppData directory on Windows (or fallback)."""
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    path = base / "ExamNet" / role
    path.mkdir(parents=True, exist_ok=True)
    return path


class TeacherConfig(BaseModel):
    host_bind: str = "0.0.0.0"
    tcp_port: int = Field(default=9000, ge=1024, le=65535)
    udp_discovery_port: int = Field(default=9001, ge=1024, le=65535)
    udp_discovery_enabled: bool = True
    max_clients: int = Field(default=50, ge=1, le=200)
    socket_timeout_seconds: float = 15.0
    heartbeat_timeout_seconds: float = 35.0
    local_api_host: str = "127.0.0.1"
    local_api_port: int = Field(default=18421, ge=1024, le=65535)
    local_api_token: str = Field(default_factory=lambda: os.environ.get("EXAMNET_LOCAL_TOKEN") or secrets.token_urlsafe(32))
    data_dir: Path = Field(default_factory=lambda: default_data_dir("teacher"))
    teacher_exit_pin: str = "2468"


class StudentConfig(BaseModel):
    local_api_host: str = "127.0.0.1"
    local_api_port: int = Field(default=18422, ge=1024, le=65535)
    local_api_token: str = Field(default_factory=lambda: os.environ.get("EXAMNET_LOCAL_TOKEN") or secrets.token_urlsafe(32))
    udp_discovery_port: int = Field(default=9001, ge=1024, le=65535)
    socket_timeout_seconds: float = 15.0
    heartbeat_interval_seconds: float = 8.0
    data_dir: Path = Field(default_factory=lambda: default_data_dir("student"))
    teacher_exit_pin: str = "2468"
