# ExamNet — Offline Multi-Client Secure Quiz System

**Course:** CSC-334 — Parallel and Distributed Computing  
**Architecture:** Hybrid Modular Client-Server (Electron + React + TypeScript + Python 3.14 Sidecars)  
**Network:** 100% Offline Local LAN (TCP with exact 10-byte `zfill(10)` framing + optional UDP discovery)

## Documentation

- **Complete Guide (Everything in One Place):** [docs/COMPLETE_USER_AND_TECHNICAL_GUIDE.md](docs/COMPLETE_USER_AND_TECHNICAL_GUIDE.md)
- **Technical Architecture Report:** [docs/TECHNICAL_REPORT.md](docs/TECHNICAL_REPORT.md)
- **Specifications:** `docs/01_PRODUCT_BLUEPRINT.md` through `docs/08_BUILD_AND_DEPLOYMENT.md`

## Features

- **Teacher Station (`examnet-teacher-service` + Electron UI):**
  - Import and validate Excel (`.xlsx`) question banks with row-level error reporting (`Question`, `OptionA`–`OptionD`, `Answer`).
  - Create and configure exams (duration, question count, per-student question/option shuffle, violation threshold defaulting to `3` with auto-submit).
  - Multithreaded TCP server (`0.0.0.0:9000` default) supporting 30+ concurrent Student connections with bounded workers and per-connection send locks.
  - Optional UDP LAN discovery responder (`9001`) + manual IP/port fallback.
  - Authoritative SQLite database (SQLAlchemy, WAL mode, serialized write lock, backup API).
  - Live Candidate Monitor (connection state, progress, remaining time, violation count, detail drawer) & one-click CSV/XLSX result export.
- **Student Client (`examnet-student-agent` + Electron UI):**
  - UDP Teacher host discovery + manual IP/port + TCP reachability diagnostics.
  - Atomic server-verified registration (rejects duplicate roll numbers and unauthorized second attempts).
  - Waiting room, focused full-screen exam interface, question palette, server-synchronized countdown, and explicit distinction between local selection and server-confirmed submission (`ACK`).
  - Bounded exponential-backoff reconnect with local unconfirmed recovery buffer.
  - Best-effort kiosk lockdown + documented Teacher Exit (`Ctrl+Shift+Q`, default PIN `2468`) without permanent OS modifications.

## Quick Start (Development)

### 1. Run Backend Tests (including 35-client concurrency test)
```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

### 2. Build & Launch Desktop App
```powershell
# Terminal 1: Start Vite dev server
Set-Location desktop
npm run dev:vite

# Terminal 2: Launch Electron (Role Selector, or pass --role=teacher / --role=student)
Set-Location desktop
npm run dev:electron
```

### 3. Package Standalone Offline Sidecars & Windows Installers
```powershell
# 1. Build Python sidecar executables
.\scripts\build_sidecars.ps1

# 2. Build Electron + React production bundle and Windows installers
Set-Location desktop
npm run pack:teacher
npm run pack:student
```

## Offline LAN & Windows Firewall Setup

1. Connect the Teacher PC and Student PCs to the same local Ethernet switch or Wi-Fi router (internet not required).
2. On the Teacher host, allow inbound **TCP port 9000** (and **UDP port 9001** if using auto-discovery) in Windows Defender Firewall.
3. Start the Teacher TCP server in the **Dashboard** or **LAN & Network** tab and share the displayed LAN IP and port with students.

## Honest Windows Security Limitations

A normal user-mode Windows desktop application cannot intercept the Windows Secure Attention Sequence (`Ctrl+Alt+Del`) or guarantee complete OS-level containment on unmanaged student-owned PCs. ExamNet implements best-effort application-level fullscreen, always-on-top, focus-loss detection, and shortcut interception (`Alt+F4`, `Ctrl+C/V/X/R/W`, `F5`, `F11`, `F12`), without modifying Windows Registry, Group Policy, or system shell settings permanently. Invigilation remains required during examinations.
