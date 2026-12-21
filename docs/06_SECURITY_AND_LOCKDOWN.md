# 06 — Security, Anti-Cheating and Windows Limitations

## 1. Security posture

ExamNet is designed for a controlled offline LAN. Offline does not mean trusted: any LAN participant may attempt to connect, send malformed messages or impersonate a client. The Teacher server must validate every request and remain authoritative.

## 2. Trust boundaries

- Student PC and Student UI are untrusted.
- Student-reported violation events are untrusted observations, not cryptographic proof.
- Teacher host is authoritative for exam state, deadlines, grading and answer keys.
- Local UI bridge must accept requests only from the local application context and require a per-launch token or equivalent protection.
- Network messages must be authenticated to a registered session after initial registration.

## 3. Required protections

- Strict Pydantic/schema validation for local API and network messages.
- Length limits for names, roll numbers, strings, arrays and payloads.
- Maximum connection count and bounded work queues.
- Socket read/write timeouts.
- Per-session authorization and connection binding.
- Opaque, high-entropy session tokens; store token hashes on Teacher host where practical.
- Idempotency keys for submissions and violation event IDs.
- Never send answer keys, correctness flags or internal grading data to Student clients.
- Avoid secrets and answer payloads in logs.
- Restrict local API to `127.0.0.1`; do not bind it to `0.0.0.0`.
- Electron `contextIsolation: true`, `nodeIntegration: false`, restrictive preload API and appropriate content security policy.
- Optional TLS for TCP traffic if certificate provisioning and offline trust management are implemented and tested.

## 4. Six specified anti-cheating subsystems

1. **Kiosk screen lockdown:** Full-screen, topmost window; use Electron/Windows-supported behaviours. `overrideredirect=True` is a Tkinter-specific example, not an Electron requirement.
2. **Focus-out/window switch penalty:** Detect supported focus changes, warn candidate and report event. Default third violation auto-submits.
3. **Keyboard/clipboard restriction:** Intercept/block common shortcuts such as Alt+F4, Alt+Tab, Windows key, copy/paste only to the extent permitted by the OS and application framework. Document bypasses and platform differences.
4. **Question/option randomization:** Per-student order with stable IDs and correct server-side grading.
5. **Server-authoritative timer:** Server enforces deadline and rejects late submissions; client displays synchronized countdown and attempts auto-submit at zero.
6. **Single-session enforcement:** Reject duplicate roll numbers and second attempts according to server-side policy; bind session to its authenticated connection/session token.

## 5. Windows limitations — mandatory honest documentation

A normal user-mode Windows desktop application cannot reliably block Ctrl+Alt+Del or guarantee that a determined user cannot escape the application. Do not claim otherwise. Some shortcuts and focus changes cannot be reliably intercepted in every Windows configuration. A true managed kiosk environment may require Windows Assigned Access, Shell Launcher, Group Policy or device-management configuration performed by an administrator. Those are deployment-level controls, not something the application should silently or permanently change.

For this project:
- Implement best-effort application-level kiosk behaviour.
- Do not alter registry, Group Policy, shell settings or OS security settings permanently.
- Provide a documented Teacher exit method requiring a deliberate authenticated action.
- Ensure application crash or forced shutdown does not leave the desktop permanently locked.
- Keep invigilation necessary and document limitations in the report/README.

## 6. Privacy and data minimization

Collect only name, roll number, connection details and exam data needed for the assessment. Avoid webcam, microphone, biometric or unrelated device surveillance. Define retention and deletion rules for candidate and event records.

## 7. Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate registration | Atomic server-side uniqueness/attempt check |
| Forged submission | Session authentication, stable IDs and server validation |
| Replay/retry | Idempotency keys and duplicate detection |
| Malformed/oversized message | Strict framing/schema and payload limits |
| Student attempts to read answer key | Never transmit answer key; server-only grading |
| Client clock manipulation | Server deadline authority |
| Network disconnect | Explicit reconnect and reconciliation policy |
| Local API abuse | Loopback binding, per-launch token and narrow API |
| SQLite write contention | Short transactions and controlled writes |
| Kiosk escape | Best-effort restrictions, documented OS limitations and invigilation |

## 8. Security acceptance

Security is not accepted based on appearance. Tests must verify that Student payloads contain no answer keys, unauthorized session actions fail, duplicate submissions are idempotent, late submissions are rejected, malformed messages are safely handled, local API is loopback-only and Teacher exit always works.
