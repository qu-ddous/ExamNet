# Root Cause Analysis (RCA)

## Issue 1: Slow Teacher & Student Sidecar Startup (4.5s–11.6s)
- **Evidence:** `baseline_benchmarks.json` (`teacher_cold_ms: 11614.0`, `teacher_warm_ms: 4523.6`, `student_cold_ms: 4879.99`).
- **Root Cause:** `backend/examnet_teacher/questions/excel_io.py` imports `pandas` at top level, which is imported eagerly by `exam_service.py` -> `api/app.py` before FastAPI/Uvicorn can bind the local port.
- **Impact & Priority:** **High** — Delays Teacher Dashboard readiness on every launch.
- **Proposed Solution:** Lazy-import `pandas` and `openpyxl` inside `validate_excel_question_bank()` and `export_results_to_file()` so boot only loads FastAPI, Pydantic, and SQLAlchemy core.

## Issue 2: Sequential Quiz Broadcast Bottleneck at 30–50 Clients (1.68s–1.81s)
- **Evidence:** `baseline_benchmarks.json` (`quiz_delivery_total_ms: 1683.28` at 30 clients, `1807.43` at 50 clients).
- **Root Cause:** `TeacherTCPServer.broadcast_quiz_to_waiting_sessions()` loops over every connected session, calling `get_or_create_student_quiz(sid)` (which opens a separate `write_session()` + `flush()` + `commit()` per student) and sending sequentially.
- **Impact & Priority:** **High** — Noticeable delay when starting an exam for a full classroom.
- **Proposed Solution:** Add a batched `prepare_quizzes_for_sessions(exam_id, session_ids)` method that builds all `SessionQuestionOrder` and `SessionOptionOrder` rows in **one** SQLite write transaction using `add_all()`, then dispatches TCP `QUIZ` frames in parallel using a bounded `ThreadPoolExecutor`.

## Issue 3: Concurrent Submission Write Contention (2.44s–3.05s p95 at 30–50 Clients)
- **Evidence:** `baseline_benchmarks.json` (`sub_total_ms: 3489.85` at 30 clients, `3961.76` at 50 clients).
- **Root Cause:** `_grade_and_persist_locked()` issues individual `session.add(StudentAnswer(...))` calls and `session.flush()`, while `DatabaseManager` uses SQLite's default 2 MB cache and file-backed temp store.
- **Impact & Priority:** **Medium-High** — Increases tail latency when 30–50 students submit simultaneously.
- **Proposed Solution:** Pre-generate UUIDs in Python, batch inserts via `session.add_all()`, and enable `PRAGMA cache_size=-16000;` + `PRAGMA temp_store=MEMORY;` on SQLite connections.

## Issue 4: 1-Second `_deadline_watcher` Polling SQLite Even When Idle
- **Evidence:** `backend/examnet_teacher/api/app.py` `_deadline_watcher()` calls `exam_service.get_active_or_open_exam()` every 1.0s unconditionally.
- **Root Cause:** No in-memory active-exam state flag to short-circuit when no exam is `running`.
- **Impact & Priority:** **Low-Medium** — Unnecessary periodic SQLite read queries when idle.
- **Proposed Solution:** Track `_has_running_exam` / cached active exam metadata in `ExamService` (invalidated on exam state transitions) so `_deadline_watcher` does zero SQLite I/O when no exam is running.
