# Startup Performance Audit — ExamNet

**Hardware:** Intel Core i7-8665U @ 1.90GHz, 15.82 GB RAM, Windows 10 Pro (10.0.19045), Python 3.14.3, Node v24.13.1.

## 1. Existing Startup Sequence (Before Optimization)

1. Electron `app.whenReady()` called `createWindow()`.
2. `createWindow()` **awaited** `startSidecar(currentRole)` **before** creating `BrowserWindow`.
3. `startSidecar()` ran synchronous `execFileSync("taskkill", ...)` and `findFreePort()`, then spawned the Python sidecar.
4. Python sidecar imported `fastapi` (`425–600 ms`), `sqlalchemy` (`280–483 ms`), and previously `pandas`/`openpyxl`, then ran `db.init_schema()`, `tcp_server.start()`, `udp_responder.start()`, and `netsh advfirewall show rule` on every launch.
5. Only after `startSidecar()` returned did Electron create `BrowserWindow` and load `dist/index.html`.

## 2. Measured Baseline Timings

- `examnet-teacher-service.exe` (initial `--onefile` baseline): `11,614.00 ms` cold / `4,523.60 ms` warm (`evidence/baseline_benchmarks.json`).
- `examnet-teacher-service.exe` (`--onedir` pre-firewall-marker): `2,350.08 ms` warm (`evidence/startup_baseline.json`).
- `examnet-student-agent.exe` (`--onedir`): `1,419.89 ms` warm (`evidence/startup_baseline.json`).
