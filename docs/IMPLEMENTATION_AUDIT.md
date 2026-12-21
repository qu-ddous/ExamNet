# ExamNet — Implementation Audit (Phase 0)

**Date:** 2026-12-21  
**Project Type:** Greenfield Build  
**Target Architecture:** Hybrid Modular Client-Server (Electron + React + TypeScript + Python 3.14 Sidecars)

## 1. Initial Repository Audit

At project initialization, the repository (`c:\Users\mqudd\Documents\GitHub\ExamNet`) contained only `.git` and a 9-byte `README.md`. No existing ExamNet source code was present.

### Status Mapping Against Target Architecture

| Component | Status | Notes |
|---|---|---|
| `examnet_shared` (Protocol, Framing, Schemas, Config, Logging) | Missing → Planned | Exact 10-byte `zfill(10)` TCP framing, UTF-8 JSON envelope, Pydantic contracts |
| `examnet_teacher` (DB, Domain, Excel, TCP Server, UDP Discovery, FastAPI) | Missing → Planned | Authoritative SQLite DB via SQLAlchemy + Alembic, multithreaded TCP server |
| `examnet_student` (TCP Client, UDP Discovery, Recovery, FastAPI) | Missing → Planned | Managed TCP worker, exponential backoff reconnect, local unconfirmed buffer |
| `desktop/` (Electron + React + Vite + Tailwind) | Missing → Planned | Teacher (T01–T10) & Student (S01–S07) views, Indigo/Navy studio UI, preload bridge |
| `samples/` & `scripts/` | Missing → Planned | Valid/invalid Excel banks, sample export, PyInstaller + Electron Builder scripts |
| `tests/` | Missing → Planned | Protocol fragmentation, domain rules, DB transactions, 30+ client concurrency |

## 2. Key Technical Risks & Mitigations

1. **TCP Stream Fragmentation:** Partial reads on 10-byte header or payload. *Mitigation:* Dedicated `recv_exact(sock, n)` loop with socket timeouts and strict payload cap.
2. **SQLite Write Contention under 30+ Clients:** Multiple worker threads writing simultaneously. *Mitigation:* Thread-local SQLAlchemy sessions, WAL mode on local disk, busy timeout, and a serialized write lock for write transactions.
3. **Kiosk Lockdown vs Windows OS Limits:** Normal user-mode apps cannot block `Ctrl+Alt+Del`. *Mitigation:* Implement best-effort Electron fullscreen/always-on-top/shortcut interception, document OS limits honestly, and provide an authenticated Teacher exit path.
4. **Offline Runtime Guarantee:** Zero internet dependency at runtime. *Mitigation:* Bundle all UI assets, icons (Lucide), fonts (system/local), and Python dependencies into local sidecar/installer builds.
