# Startup Optimization Report — ExamNet

## 1. Implemented Optimizations

1. **Window-First Non-Blocking Electron Startup (`desktop/electron/main.ts`):**
   - `createWindow()` now creates `BrowserWindow` immediately (`show: false` + `ready-to-show` reveal) and displays `StartupSplash.tsx` right away.
   - `startSidecar()` runs asynchronously *after* `ready-to-show` via non-blocking `execFile("taskkill", ...)` + `Promise.all([findFreePort, killStaleSidecarAsync])`, followed by fast 60 ms `/health` polling and real `examnet:startup-stage` IPC updates.
2. **Timestamped Startup Instrumentation (`desktop/electron/main.ts`):**
   - Records `app_start_ms`, `app_ready_ms`, `window_created_ms`, `ready_to_show_ms`, `sidecar_spawn_ms`, and `sidecar_health_ms` in `startupTimings`.
3. **Firewall Marker Cache (`backend/examnet_shared/firewall.py`):**
   - Caches `.firewall_checked` in `%LOCALAPPDATA%\ExamNet\<role>\` after verifying or adding rules, skipping `netsh` subprocess spawns on subsequent launches.
4. **Honest Branded Splash Screen (`desktop/src/components/StartupSplash.tsx`):**
   - Displays `ExamNet_Desktop_Icon.png`, brand title, and real startup stage messages driven by IPC (no fake progress bar).
