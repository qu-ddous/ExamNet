# Project Baseline Audit — ExamNet

**Audit Date:** 2026-12-24  
**Repository:** `c:\Users\mqudd\Documents\GitHub\ExamNet`  
**Product:** ExamNet — Offline Multi-Client Secure Quiz System (CSC-334)

## 1. Inspected Architecture & Structure

- `backend/examnet_shared/`: Shared protocol constants (`PROTOCOL_VERSION=1`, TCP `9000`, UDP `9001`, `DEFAULT_MAX_PAYLOAD_BYTES=2MB`), exact 10-byte ASCII `zfill(10)` framing (`framing.py`), Pydantic message schemas (`protocol.py`), stable `ErrorCode`s (`errors.py`), UDP LAN discovery (`discovery.py`), rotating logging (`logging_config.py`), and runtime config (`config.py`).
- `backend/examnet_teacher/`: SQLAlchemy ORM models (`models.py`), SQLite WAL + serialized `RLock` manager (`session.py`), Alembic migration (`0001_initial_schema.py`), Pandas/OpenPyXL Excel validator & CSV/XLSX exporter (`excel_io.py`), domain & grading service (`exam_service.py`), multithreaded TCP server (`tcp_server.py`), internal pub/sub `EventBus` (`events.py`), and loopback-only FastAPI bridge (`127.0.0.1:18421`, `api/app.py`).
- `backend/examnet_student/`: Managed TCP client worker with heartbeat & exponential-backoff reconnect (`tcp_client.py`) and loopback-only FastAPI bridge (`127.0.0.1:18422`, `api/app.py`).
- `desktop/`: Electron main/preload (`electron/main.ts`, `electron/preload.ts`), React + TypeScript + Vite + Tailwind UI (`TeacherApp.tsx`, `StudentApp.tsx`, `StudioShell.tsx`, `MetricCard.tsx`), and Electron Builder packaging config (`package.json`).
- `scripts/`: `build_sidecars.ps1` (PyInstaller `--onedir`), `start_teacher.ps1`, `start_student.ps1`.
- `samples/`: `sample_question_bank_valid.xlsx`, `sample_question_bank_with_errors.xlsx`, `sample_question_bank_50_mixed.xlsx`, `sample_results_export.xlsx`, `sample_results_export.csv`.

## 2. Baseline Feature Status

| Area | Status | Notes |
|---|---|---|
| Exact 10-byte `zfill(10)` TCP framing & fragmented reads | Implemented & Verified | Covered by `test_protocol_framing.py` |
| Multithreaded Teacher TCP server (`SO_EXCLUSIVEADDRUSE`, bounded `max_clients=50`) | Implemented & Verified | Covered by `test_additional_coverage.py` & `test_tcp_integration_and_concurrency.py` |
| UDP LAN discovery + manual IP/port fallback | Implemented & Verified | Covered by `test_udp_discovery_loopback` |
| SQLite WAL + Alembic initial migration + Backup/Restore/Clear | Implemented & Verified | Covered by `test_edit_question_backup_restore_and_exports` |
| Excel import with row-level validation & CSV/XLSX export | Implemented & Verified | Covered by `test_domain_and_excel.py` |
| Per-student question/option randomization & bank sampling | Implemented & Verified | Answer keys never sent in `QUIZ` |
| Live candidate tracking, violation pause/resume/reject, explanation grading | Implemented & Verified | Covered by `test_domain_and_excel.py` |
| Server-authoritative deadline watcher & Student result review | Implemented & Verified | 1s `_deadline_watcher` in `examnet_teacher/api/app.py` |
| Standalone PyInstaller `--onedir` sidecars & NSIS/Portable EXEs | Built | Located in `desktop/sidecars/` and `desktop/release/` |
| Physical multi-PC clean-machine LAN test | Not Executed in Automated Harness | Requires separate physical Windows machines |

## 3. Documentation vs. Implementation Conflicts Found

1. **TCP Server Auto-Start:** `docs/02_ARCHITECTURE.md` and `docs/08_BUILD_AND_DEPLOYMENT.md` describe the Teacher manually starting the TCP listener after UI load. In `backend/examnet_teacher/api/app.py`, the server was intentionally enhanced to auto-start TCP (`9000`) and UDP (`9001`) during sidecar `lifespan` boot while retaining manual Start/Stop controls in Dashboard and LAN & Network.
2. **Violation Policy:** `docs/01_PRODUCT_BLUEPRINT.md` originally specified auto-submit on the 3rd violation. By explicit user requirement, ExamNet was updated so violations immediately pause the student session (preserving remaining time) for Teacher Resume or Reject, while auto-submit occurs on exam timeout or Teacher Finish/Reject.
3. **Unused Frontend Dependency:** `@tanstack/react-query` is listed in `desktop/package.json` while `TeacherApp.tsx` and `StudentApp.tsx` use direct typed `fetch` + WebSocket state.

## 4. Baseline Test Status

- **Command:** `backend\.venv\Scripts\python.exe -m pytest backend\tests -v`
- **Result:** **12 passed, 0 failed** in `13.40s` (logged in `evidence/baseline_pytest.log`).
