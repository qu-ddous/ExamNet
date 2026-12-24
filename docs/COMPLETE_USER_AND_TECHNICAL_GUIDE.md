# ExamNet — Complete System & User Documentation

**Product:** ExamNet — Offline Multi-Client Secure Quiz System  
**Course:** CSC-334 — Parallel and Distributed Computing  
**Version:** 1.0.0  
**Platform:** Windows Desktop (100% Offline Local LAN — Ethernet, Switch/Router, or Wi-Fi)

---

## 1. Product Overview

ExamNet is a standalone, offline Windows desktop examination system consisting of two role-specific applications:
- **ExamNet Teacher (`ExamNet-Teacher-Setup-1.0.0.exe` / `ExamNet-Teacher-Portable-1.0.0.exe`):** Hosts the authoritative multithreaded TCP exam server, UDP LAN discovery responder, SQLite database, Excel question-bank importer, live candidate monitor, grading engine, and CSV/XLSX result exporter.
- **ExamNet Student (`ExamNet-Student-Setup-1.0.0.exe` / `ExamNet-Student-Portable-1.0.0.exe`):** Connects to the Teacher host over the local LAN, registers the candidate, waits in the waiting room, enters full-screen kiosk exam mode automatically when the exam starts, syncs live progress, handles violation pauses/resumptions, and displays the graded score and answer review upon completion.

Both executables bundle their own Python 3.14 sidecar (`--onedir` PyInstaller layout for instant `<0.5s` startup) and require **no Python, Node.js, or internet connection** on target machines.

---

## 2. System Architecture

```mermaid
flowchart LR
  subgraph TeacherPC["Teacher Host PC (Windows)"]
    TUI["Electron + React UI"] <-->|"Loopback HTTP/WS (127.0.0.1:18421 + Token)"| TAPI["FastAPI Local Bridge"]
    TAPI --> TSVC["ExamService (Domain & Grading)"]
    TSVC --> TDB[("SQLite DB (WAL + Write Lock)")]
    TSVC <--> TTCP["Multithreaded TCP Server (:9000, SO_EXCLUSIVEADDRUSE)"]
    TUDP["UDP Discovery Responder (:9001)"]
  end

  subgraph StudentPC["Student PCs (1..30+ on LAN)"]
    STCP["Student TCP Client Worker"] <-->|"Loopback HTTP/WS (127.0.0.1:18422 + Token)"| SUI["Electron + React Kiosk UI"]
    SUDP["UDP Discovery Probe"]
  end

  STCP <==>|"TCP + 10-byte zfill(10) UTF-8 JSON"| TTCP
  SUDP -.->|"LAN Broadcast Discovery Only"| TUDP
```

### Process Boundaries & Security
- **Electron Main Process (`desktop/electron/main.ts`):** Manages window lifecycle, cleans up any stale sidecar process (`taskkill`), allocates a free loopback port (`18421` / `18422`), generates a per-launch `EXAMNET_LOCAL_TOKEN`, spawns the bundled Python sidecar, enforces best-effort kiosk mode, and handles the Teacher Exit shortcut (`Ctrl+Shift+Q`).
- **Preload Bridge (`desktop/electron/preload.ts`):** Exposes a narrow `window.examnet` API with `contextIsolation: true`, `nodeIntegration: false`, and `sandbox: true`.
- **Python Sidecars:**
  - `examnet_teacher.api.app`: Auto-starts `TeacherTCPServer` on port `9000` and `UdpDiscoveryResponder` on port `9001` at boot, plus a 1-second `_deadline_watcher` background task that automatically finishes and grades running exams when `deadline_utc` expires.
  - `examnet_student.api.app`: Manages `StudentTCPClient`, heartbeat loop, exponential-backoff reconnect, and local recovery state (`recovery_state.json`).

---

## 3. Network Protocol (`examnet_shared`)

### 3.1 Exact 10-Byte TCP Framing (`framing.py`)
Every TCP message is UTF-8 encoded JSON preceded by a **10-byte ASCII decimal byte-length header** zero-padded on the left (`str(len(payload)).zfill(10).encode("ascii")`).
- Maximum payload cap: `2 MB` (`DEFAULT_MAX_PAYLOAD_BYTES = 2 * 1024 * 1024`).
- `recv_exact(sock, n)` loops until all `n` bytes arrive, handling arbitrary TCP stream fragmentation and coalesced messages.

### 3.2 Message Envelope (`protocol.py`)
```json
{
  "protocol_version": 1,
  "message_id": "uuid",
  "type": "REGISTER",
  "sent_at_utc": "2026-12-24T05:00:00Z",
  "correlation_id": "optional-uuid",
  "session_token": "present-after-registration",
  "payload": {}
}
```

### 3.3 Supported Message Types
| Message Type | Direction | Purpose |
|---|---|---|
| `REGISTER` | Student → Teacher | Register candidate (`name`, `roll_number`) |
| `ACK` | Teacher → Student | Confirm `REGISTER`, `VIOLATION`, or `SUBMIT` (with graded score & review) |
| `ERROR` | Teacher → Student | Machine-readable `ErrorCode` + safe message |
| `QUIZ` | Teacher → Student | Randomized questions/options, `remaining_seconds`, `require_explanation`, `min_explanation_words` (never includes answer keys) |
| `PROGRESS_UPDATE` | Student → Teacher | Syncs `current_question_index`, selected options, and `explanation_text` live |
| `VIOLATION` | Student → Teacher | Reports focus loss / blocked shortcut; pauses exam immediately on Teacher server |
| `SESSION_RESUMED` | Teacher → Student | Resumes a paused student from their frozen remaining time |
| `SESSION_REJECTED` | Teacher → Student | Ends a paused student's exam, grades saved answers, and sends result + review |
| `SUBMIT` | Student → Teacher | Idempotent final submission (`submission_id`, `answers`, `is_auto_submit`) |
| `SUBMISSION_STATUS` | Student ↔ Teacher | Pulls final graded result snapshot if `FINISH_EXAM` / `SESSION_REJECTED` push was missed |
| `HEARTBEAT` / `HEARTBEAT_ACK` | Student ↔ Teacher | Keeps connection alive, syncs `remaining_seconds`, `exam_status`, and `session_status` |
| `RECONNECT` / `SESSION_RESUME` | Student ↔ Teacher | Re-attaches an existing session after socket drop |
| `TIME_SYNC` | Student ↔ Teacher | Explicit server time sync |
| `EXTEND_TIME` | Teacher → Student | Broadcasts added exam time and updated `deadline_utc` |
| `FINISH_EXAM` | Teacher → Student | Broadcasts exam completion when time expires or Teacher finishes exam |
| `SERVER_SHUTDOWN` | Teacher → Student | Notifies connected clients on graceful server stop |

### 3.4 Error Codes (`errors.py`)
`INVALID_MESSAGE`, `UNSUPPORTED_PROTOCOL_VERSION`, `PAYLOAD_TOO_LARGE`, `INVALID_REGISTRATION`, `DUPLICATE_ROLL_NUMBER`, `ATTEMPT_ALREADY_USED`, `EXAM_NOT_OPEN`, `SESSION_UNAUTHORIZED`, `LATE_SUBMISSION`, `INVALID_QUESTION_OR_OPTION`, `SUBMISSION_ALREADY_ACCEPTED`, `SERVER_BUSY`, `PERSISTENCE_FAILURE`.

---

## 4. Database Schema (`examnet_teacher/database/`)

Authoritative SQLite database stored locally on the Teacher host (`%LOCALAPPDATA%\ExamNet\teacher\examnet_teacher.db`), configured with:
- `PRAGMA foreign_keys=ON`
- `PRAGMA journal_mode=WAL`
- `PRAGMA synchronous=NORMAL`
- `PRAGMA busy_timeout=5000`
- Serialized write transactions via `threading.RLock` (`DatabaseManager.write_session()`).

### Tables (`models.py` & `alembic/versions/0001_initial_schema.py`)
1. `question_banks` — Imported Excel workbooks (`name`, `source_filename`, `total_rows`, `valid_rows`, `invalid_rows`)
2. `questions` — Canonical questions (`question_text`, `active`)
3. `options` — Four options per question (`display_key` A–D, `option_text`, `is_correct`)
4. `exams` — Exam configuration (`title`, `duration_seconds`, `status`, `require_explanation`, `min_explanation_words`, `shuffle_questions`, `shuffle_options`, `deadline_utc`)
5. `exam_questions` — Canonical exam-to-question mapping
6. `students` — Normalized `roll_number` (unique) and `display_name`
7. `exam_sessions` — Per-student session (`session_token_hash`, `status`, `connection_status`, `client_ip`, `current_question_index`, `answered_count`, `live_correct_count`, `live_incorrect_count`, `pause_reason`, `paused_remaining_seconds`, `violation_count`)
8. `session_question_order` — Per-student randomized/sampled question order
9. `session_option_order` — Per-student randomized option order
10. `student_answers` — Saved/submitted selections and `explanation_text`
11. `submissions` — Idempotent submission records (`idempotency_key`, `result_snapshot`)
12. `violations` — Deduplicated violation events (`event_id`, `type`, `count_after_event`)
13. `exam_results` — Final graded scores (`correct_count`, `incorrect_count`, `unanswered_count`, `score`, `total_marks`)
14. `audit_logs` — Internal audit trail (kept hidden from UI)
15. `connection_logs` — Socket connect/disconnect/reconnect history

---

## 5. Teacher Application Guide (`TeacherApp.tsx`)

1. **Dashboard:** Displays TCP server status, connected sockets, registered/active/submitted counts, active exam summary, and live activity feed.
2. **Question Banks (Excel Import & Editor):**
   - Upload `.xlsx` / `.xls` with required columns: `Question`, `OptionA`, `OptionB`, `OptionC`, `OptionD`, `Answer` (`A`/`B`/`C`/`D`).
   - Preview shows valid/invalid row counts and exact row-level errors (never silently skips invalid rows).
   - Inspect questions, toggle Active/Disabled, edit question text/options/answer inline (`Edit`), or delete banks (with confirmation).
   - Sample files in `samples/`: `sample_question_bank_valid.xlsx`, `sample_question_bank_with_errors.xlsx`, `sample_question_bank_50_mixed.xlsx`.
3. **Exam Control:**
   - Create an exam by choosing title, instructions, question bank, question count, duration (minutes), shuffle options, and optional **Require written explanation per question** (default minimum `20` words).
   - Click **Open Registration** → **Start Exam Now** → optionally **+5 Min Time** or **Finish Exam** (with confirmation).
   - When the bank has more active questions than the exam's question count (e.g., 10 questions from a 50-question bank), each student receives a distinct random subset and order.
4. **Live Monitor:**
   - Tracks every student in real time: `Roll No`, `Candidate Name`, `IP Address`, `Connection`, `Exam Status`, `Current Q` (`Q3/10`), `Progress` (`3/10`), `Live Score` (`2✓ 1✗`), `Remaining`, and `Violations`.
   - When a student triggers a violation, their row highlights as `PAUSED (VIOLATION)` with the exact reason, and **Resume** / **Reject** buttons appear:
     - **Resume:** Unlocks the student's exam from their exact frozen remaining time and question.
     - **Reject:** Immediately ends and grades the student's saved answers and sends their result.
   - Click **Inspect** to view per-question live tracking and violation history.
5. **Results & Export:** View summary statistics and export graded results to **CSV** or **Excel (.xlsx)**.
6. **LAN & Network:** View detected Teacher LAN IPs with one-click **Copy**, configure TCP port (`9000` default) and UDP Auto-Discovery (`9001`), and follow the offline LAN/Firewall checklist.
7. **Settings & Backup:** Create SQLite Backup, Restore Backup, Clear Database (with confirmation), view Teacher Exit PIN (`2468`), and inspect the **Server Live Console**.

---

## 6. Student Application Guide (`StudentApp.tsx`)

1. **Locate Teacher Server & Register:**
   - Click **Discover Teacher Host (UDP)** or enter the Teacher's LAN IP and TCP port (`9000`) manually.
   - Click **Test Connection** for an instant animated status popup.
   - Enter Full Name and Roll Number and click **Connect & Enter Waiting Room**. Errors (exam not open, duplicate roll number, unreachable server) appear in a clear animated popup.
2. **Waiting Room:** Waits for the Teacher to start the exam and transitions automatically into the exam screen as soon as the Teacher clicks **Start Exam Now** (includes a **Console** toggle for live diagnostics).
3. **Active Exam & Kiosk Mode:**
   - Enters full-screen always-on-top kiosk mode automatically.
   - Shows Question Palette (answered, flagged, current), Clear Selection, Flag for Review, server-synchronized countdown, and optional **Written Explanation** box with live word counter.
   - **Violation Pause:** Any detected focus loss (`window_blur`) or blocked shortcut pauses the exam immediately and freezes the timer until the Teacher clicks **Resume** or **Reject**.
   - **Auto-Submit on Timeout:** When time reaches `00:00` (enforced by both server deadline watcher and client countdown), the exam submits automatically.
4. **Result & Answer Review:** Displays Total Score, Correct/Incorrect/Unanswered counts, and a full question-by-question **Your Answer vs Correct Answer** review.
5. **Teacher Exit:** Press **`Ctrl + Shift + Q`** (or click **Teacher Exit**) and enter PIN **`2468`** to safely exit kiosk mode.

---

## 7. Security & Documented Windows Limitations

- Answer keys are stored only on the Teacher host and are **never** sent in `QUIZ` payloads. Answer review is returned only after a session is permanently submitted/rejected/finished.
- **Windows User-Mode Limits:** A standard user-mode Windows application cannot block `Ctrl+Alt+Del` or guarantee OS-level containment on unmanaged student PCs. ExamNet implements best-effort fullscreen, always-on-top, focus-loss detection, and shortcut interception (`Alt+F4`, `Ctrl+C/V/X/R/W/A/P/U`, `F5`, `F11`, `F12`) without modifying Windows Registry or Group Policy permanently. Invigilation remains required.

---

## 8. Offline LAN, Ethernet, Wi-Fi & Firewall Setup

- **Supported Topologies:** Direct Ethernet, Ethernet switch/modem/router, local Wi-Fi, mobile hotspot, or mixed Ethernet + Wi-Fi — **with or without internet**.
- **Windows Firewall (Teacher PC):** Allow inbound **TCP port `9000`** (and **UDP port `9001`** for auto-discovery) on Private networks.
- **Wi-Fi Client Isolation:** If public/campus Wi-Fi blocks device-to-device UDP broadcasts, enter the Teacher IP manually or use a local router/hotspot/Ethernet switch.

---

## 9. Build, Packaging & Automated Tests

### Build Standalone Installers
```powershell
# 1. Build instant --onedir Python sidecars into desktop\sidecars\
.\scripts\build_sidecars.ps1

# 2. Build Teacher and Student Windows installers & portable EXEs into desktop\release\
Set-Location desktop
npm run pack:teacher
npm run pack:student
```

### Automated Verification
- **Backend (`pytest`):** `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` — **12/12 passing** (protocol framing/fragmentation, malformed payloads, Excel validation, per-student randomization & grading, violation pause/resume/reject + explanation word-count grading, UDP discovery, TCP reconnect, `SERVER_BUSY`, backup/restore, CSV/XLSX export, FastAPI local bridges, and 35-client concurrent TCP lifecycle).
- **Frontend (`npm run build`):** TypeScript check, Vite production bundle, and Electron main/preload compilation pass with exit code `0`.
