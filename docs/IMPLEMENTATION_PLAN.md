# ExamNet — Implementation Plan

## Phase 1: Foundation & Shared Contracts
- Initialize `backend/` (Python venv, `requirements.txt`, `pyproject.toml`) and `desktop/` (Electron + React + Vite + Tailwind).
- Implement `examnet_shared`: config, structured logging, error codes, protocol envelope, message schemas, and exact 10-byte `zfill(10)` framing.

## Phase 2: Network Core (TCP Server, TCP Client, UDP Discovery)
- Implement multithreaded `TeacherTCPServer` with bounded client pool, per-connection send locks, heartbeat/timeout handling, and graceful shutdown.
- Implement `StudentTCPClient` with managed worker thread, command queue, and bounded exponential backoff reconnect.
- Implement optional UDP LAN broadcast discovery responder/scanner + manual IP/port fallback.

## Phase 3: Persistence & Domain Rules
- Implement SQLAlchemy models (`exams`, `question_banks`, `questions`, `options`, `exam_questions`, `students`, `exam_sessions`, `session_question_order`, `session_option_order`, `student_answers`, `submissions`, `violations`, `exam_results`, `audit_logs`, `connection_logs`) and Alembic migrations.
- Implement domain services: Excel importer/validator (`Pandas` + `OpenPyXL`), stable randomization mapping, atomic registration, server-authoritative timer, violation threshold (default 3 → auto-submit), idempotent submission & grading, and CSV/XLSX export.

## Phase 4 & 5: Teacher & Student Sidecar Bridges
- Implement loopback-only (`127.0.0.1`) FastAPI + WebSocket bridges with per-launch token auth for both Teacher and Student sidecars.
- Wire internal event bus so Teacher Live Monitor updates in real time and refreshes snapshot on WebSocket reconnect.

## Phase 6: Electron + React Desktop UIs
- Build Electron main process (sidecar spawning, role selection, best-effort kiosk lockdown, authenticated Teacher exit) and narrow `preload.ts`.
- Build React UI with Midnight Navy / Royal Indigo studio layout (matching the requested desktop studio structure with distinct non-teal colors) covering Teacher T01–T10 and Student S01–S07.

## Phase 7 & 8: Verification, Packaging & Documentation
- Run full pytest suite including fragmentation, malformed payloads, duplicate registration, idempotency, answer-key isolation, late submission, 3rd-violation auto-submit, and 30+ concurrent client load test.
- Run TypeScript/Vite production build and Electron packaging scripts.
- Finalize `README.md`, `CHANGELOG.md`, and sample Excel files.
