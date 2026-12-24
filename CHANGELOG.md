# Changelog

## v1.0.0 — 2026-12-24
- Initial greenfield release of ExamNet Offline Multi-Client Secure Quiz System.
- Implemented exact 10-byte `zfill(10)` UTF-8 JSON TCP framing, multithreaded Teacher TCP server (`SO_EXCLUSIVEADDRUSE`), Student TCP client with reconnect, and optional UDP LAN discovery.
- Implemented SQLite persistence (SQLAlchemy + Alembic), Excel question-bank validation/import, per-student randomization/sampling without answer-key leakage, live candidate progress & score tracking, violation pause with Teacher Resume/Reject & frozen timer, optional written explanation grading (min 20 words), server deadline auto-submit, post-submission Student Answer Review, and CSV/XLSX export.
- Implemented Electron + React + Tailwind desktop UI in a Midnight Navy & Royal Indigo studio theme with instant `--onedir` PyInstaller sidecars and standalone Teacher/Student Windows `.exe` installers.
- Verified with 12 automated pytest tests (including 35-client concurrency) and TypeScript/Vite/Electron production builds.
