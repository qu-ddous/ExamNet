# Changelog

## v1.0.0 — 2026-12-21
- Initial greenfield release of ExamNet Offline Multi-Client Secure Quiz System.
- Implemented exact 10-byte `zfill(10)` UTF-8 JSON TCP framing, multithreaded Teacher TCP server, Student TCP client with reconnect, and optional UDP LAN discovery.
- Implemented SQLite persistence (SQLAlchemy + Alembic), Excel question-bank validation/import, per-student randomization without answer-key leakage, violation threshold auto-submit, idempotent grading, and CSV/XLSX export.
- Implemented Electron + React + Tailwind desktop UI in a Midnight Navy & Royal Indigo studio theme for Teacher (T01–T10) and Student (S01–S07) workflows.
- Verified with 9 automated pytest tests (including 35-client concurrency) and TypeScript/Vite production build.
