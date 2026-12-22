# ExamNet — Technical Architecture & Engineering Report

## 1. System Architecture

ExamNet uses a **Hybrid Modular Client-Server Architecture** with separate OS processes for the Electron/React desktop UI and the Python 3.14 backend sidecars.

```mermaid
flowchart LR
  subgraph TeacherPC["Teacher Host PC (Windows)"]
    TUI["Electron + React UI"] <-->|"Loopback HTTP/WS (127.0.0.1:18421 + Token)"| TAPI["FastAPI Local Bridge"]
    TAPI --> TSVC["ExamService (Domain & Grading)"]
    TSVC --> TDB[("SQLite DB (WAL + Write Lock)")]
    TSVC <--> TTCP["Multithreaded TCP Server (:9000)"]
    TUDP["UDP Discovery Responder (:9001)"]
  end

  subgraph StudentPC["Student PCs (1..30+ on LAN)"]
    STCP["Student TCP Client Worker"] <-->|"Loopback HTTP/WS (127.0.0.1:18422 + Token)"| SUI["Electron + React Kiosk UI"]
    SUDP["UDP Discovery Probe"]
  end

  STCP <==>|"TCP + 10-byte zfill(10) UTF-8 JSON"| TTCP
  SUDP -.->|"LAN Broadcast Discovery Only"| TUDP
```

## 2. Threading & Concurrency Model

- **Teacher TCP Server (`TeacherTCPServer`):**
  - Dedicated `TeacherTCPAcceptLoop` thread accepts incoming sockets up to `max_clients` (default `50`, rejecting excess clients with `SERVER_BUSY`).
  - Each accepted client runs on a dedicated `TCPWorker-conn-N` thread owning its socket read loop and a per-connection `threading.Lock` (`send_lock`) so concurrent replies and broadcasts (`QUIZ`, `EXTEND_TIME`, `FINISH_EXAM`, `SERVER_SHUTDOWN`) never interleave frames.
- **SQLite Concurrency (`DatabaseManager`):**
  - Short-lived per-unit-of-work SQLAlchemy sessions (`read_session()` / `write_session()`).
  - SQLite configured with `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, and `PRAGMA busy_timeout=5000`, with write transactions serialized through a `threading.RLock`.
- **Student TCP Client (`StudentTCPClient`):**
  - Dedicated `StudentTCPRecv` and `StudentTCPHeartbeat` threads with bounded exponential-backoff reconnect (`RECONNECT` -> `SESSION_RESUME`).

## 3. TCP Framing Protocol

Every LAN message uses UTF-8 JSON preceded by an exact 10-byte ASCII zero-filled byte-length header (`str(len(payload)).zfill(10).encode("ascii")`). Receivers use `recv_exact(sock, 10)` followed by `recv_exact(sock, payload_length)` to handle arbitrarily fragmented TCP deliveries and coalesced frames.

## 4. Security & Documented Windows Limitations

- **Authoritative Server:** Answer keys never leave the Teacher host; `QuizPayload` contains only stable `question_id`/`option_id` values and shuffled `display_position`s.
- **Idempotency & Replay:** `SUBMIT` carries a unique `submission_id` (`idempotency_key`); `VIOLATION` carries a unique `event_id`.
- **Windows User-Mode Kiosk Limits:** A normal user-mode Windows application cannot block `Ctrl+Alt+Del` or guarantee OS-level containment on unmanaged student PCs. ExamNet provides best-effort fullscreen, always-on-top, focus-loss detection, shortcut interception (`Alt+F4`, `Ctrl+C/V/X/R/W`, `F5/F11/F12`), and a documented Teacher Exit (`Ctrl+Shift+Q`, PIN `2468`) without permanently modifying Windows Registry or Group Policy.
