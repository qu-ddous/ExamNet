# Startup Root Cause Analysis — ExamNet

## 1. Blocking `BrowserWindow` Creation Behind `startSidecar()`
- **Evidence:** `desktop/electron/main.ts` previously awaited `startSidecar()` inside `createWindow()` before `new BrowserWindow(...)`.
- **Root Cause:** Synchronous `execFileSync("taskkill", ...)` and port allocation blocked the Electron main thread before any window or splash screen could render.

## 2. PyInstaller `--onefile` Decompression Overhead (Earlier Baseline)
- **Evidence:** `teacher_cold_ms: 11,614.00 ms` vs `--onedir` `1,891.86 ms`.
- **Root Cause:** `--onefile` extracted ~40 MB of Python/SQLAlchemy/Pandas binaries to `%TEMP%` on every launch.

## 3. Eager `pandas` Import & Uncached `netsh` Firewall Check
- **Evidence:** `teacher_warm` improved from `4,523.60 ms` to `2,350.08 ms` after lazy-loading `pandas`, and down to `1,891.86 ms` after caching the `.firewall_checked` marker.
- **Root Cause:** Spawning `netsh advfirewall` on every launch added ~450 ms of subprocess overhead.
