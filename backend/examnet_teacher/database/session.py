"""SQLite engine, session factory, WAL configuration, and serialized write lock."""

from __future__ import annotations

import shutil
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from examnet_teacher.database.models import Base


class DatabaseManager:
    """Manages SQLite engine, per-unit-of-work sessions, and serialized write lock."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self.engine: Engine = create_engine(
            f"sqlite:///{self.db_path.as_posix()}",
            connect_args={"check_same_thread": False, "timeout": 15.0},
            future=True,
        )
        self._register_sqlite_pragmas()
        self._SessionLocal = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)

    def _register_sqlite_pragmas(self) -> None:
        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()

    def init_schema(self) -> None:
        """Create tables if they do not exist (Alembic-compatible baseline)."""
        Base.metadata.create_all(bind=self.engine)

    @contextmanager
    def read_session(self) -> Iterator[Session]:
        """Provide a short-lived read-only SQLAlchemy session."""
        session = self._SessionLocal()
        try:
            yield session
        finally:
            session.close()

    @contextmanager
    def write_session(self) -> Iterator[Session]:
        """Serialize SQLite write transactions across threads with automatic commit/rollback."""
        with self._write_lock:
            session = self._SessionLocal()
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

    def backup_to(self, target_path: Path) -> Path:
        """Create a consistent SQLite backup using sqlite3.Connection.backup."""
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with self._write_lock:
            src_conn = sqlite3.connect(self.db_path.as_posix())
            dst_conn = sqlite3.connect(target_path.as_posix())
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()
        return target_path

    def restore_from(self, backup_path: Path) -> None:
        """Restore database from a verified SQLite backup file."""
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup file not found: {backup_path}")
        with self._write_lock:
            self.engine.dispose()
            shutil.copy2(backup_path, self.db_path)

    def close(self) -> None:
        self.engine.dispose()
