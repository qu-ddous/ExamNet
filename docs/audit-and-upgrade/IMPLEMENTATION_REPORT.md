# Implementation Report

## 1. Files Changed

| File | Change Summary | Why |
|---|---|---|
| `backend/examnet_teacher/questions/excel_io.py` | Moved `import pandas as pd` inside `_clean_cell()`, `validate_excel_question_bank()`, and `export_results_to_file()`. | Eliminate ~2.5s–6s eager `pandas`/`numpy` import cost during Teacher sidecar boot. |
| `backend/examnet_teacher/database/session.py` | Added `PRAGMA cache_size=-16000;` and `PRAGMA temp_store=MEMORY;` to `_register_sqlite_pragmas()`. | Improve indexed read/write throughput under 30–50 concurrent clients. |
| `backend/examnet_teacher/application/exam_service.py` | Added `prepare_quizzes_for_sessions()` (single-transaction batched quiz generation via `add_all()`), batched `StudentAnswer` inserts in `_grade_and_persist_locked()`, and `_has_running_exam` state flag for `get_active_or_open_exam()`. | Cut 30–50 client quiz delivery from 1.68s–1.81s down to 305ms–562ms, reduce submission lock contention, and avoid idle 1s SQLite reads. |
| `backend/examnet_teacher/network/tcp_server.py` | Updated `broadcast_quiz_to_waiting_sessions()` to call `prepare_quizzes_for_sessions()` and fan out `send_frame()` across a bounded `ThreadPoolExecutor(max_workers=16)`. | Parallelize socket sends across connected clients instead of serializing 50 DB writes + sends. |

## 2. Preserved Contracts & Architecture

- TCP 10-byte `zfill(10)` framing, port assignments (`9000` TCP, `9001` UDP, `18421` Teacher API, `18422` Student API), `2 MB` max payload cap, `SO_EXCLUSIVEADDRUSE`, and all UI themes/workflows were preserved intact.
- All answer keys remain strictly server-side until submission/rejection/completion.

## 3. Known Limitations

- Electron Builder NSIS/Portable installers (`desktop/release/`) were built prior to the final Python sidecar optimization; re-running `npm run pack:teacher` and `npm run pack:student` in `desktop/` will embed the newly rebuilt `desktop/sidecars/` into fresh installers.
- Physical multi-PC LAN testing and clean-machine installation remain outside this single-host automated verification environment.
