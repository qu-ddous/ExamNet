# Security Audit — ExamNet

## 1. Audited Controls & Findings

| Area | Control Implemented | Severity / Status |
|---|---|---|
| Local API Authentication | FastAPI bound strictly to `127.0.0.1` (`18421` Teacher, `18422` Student) with per-launch cryptographic `EXAMNET_LOCAL_TOKEN` checked via `X-ExamNet-Token` header & WebSocket `token` query param. | **Verified (Pass)** |
| Answer-Key Protection | `QuizQuestionDTO` / `QuizOptionDTO` never include `is_correct`. Answer review is returned only after permanent submission/rejection/completion. | **Verified (Pass)** |
| Session & Replay Protection | High-entropy opaque session tokens stored as SHA-256 hashes; `SUBMIT` enforces `idempotency_key`; `VIOLATION` deduplicates `event_id`. | **Verified (Pass)** |
| Input & Framing Validation | Strict 10-byte `zfill(10)` header, `2 MB` payload cap, strict UTF-8 & Pydantic schema validation. | **Verified (Pass)** |
| Electron Sandbox | `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, narrow `preload.ts` `contextBridge`. | **Verified (Pass)** |
| Windows Kiosk Lockdown | Fullscreen, always-on-top, focus-loss detection (`blur`), shortcut blocking (`Alt+F4`, `Ctrl+C/V/X/R/W/A/P/U`, `F5/F11/F12`), Teacher Exit (`Ctrl+Shift+Q`). | **Best-Effort (Documented OS Limits)** |

## 2. Remaining Low/Medium Risks

1. **Default Teacher Exit PIN (`2468`):** `TeacherConfig` / `StudentConfig` default `teacher_exit_pin` to `"2468"` unless overridden via configuration. *Recommendation:* Allow configuring a per-exam PIN in Teacher Settings in a future release.
2. **Unencrypted LAN TCP:** TCP traffic over LAN is plaintext UTF-8 JSON (offline classroom LAN assumption). *Recommendation:* Add optional offline-provisioned TLS if deployed over untrusted shared networks.
3. **Windows User-Mode Kiosk Limits:** As documented, a normal user-mode Windows app cannot block `Ctrl+Alt+Del` without OS-level Assigned Access / Group Policy.
