# Startup Benchmark — Before vs. After

**Environment:** Intel Core i7-8665U @ 1.90GHz, 15.82 GB RAM, Windows 10 Pro (10.0.19045), Python 3.14.3, Node v24.13.1.  
**Evidence:** `docs/audit-and-upgrade/evidence/baseline_benchmarks.json`, `startup_baseline.json`, `startup_after.json`.

| Metric | Initial Baseline (`--onefile`) | Pre-Firewall-Cache (`--onedir`) | Final Optimized (`--onedir` + Lazy Pandas + Firewall Cache) | Total Improvement |
|---|---:|---:|---:|---|
| Teacher Sidecar Warm `/health` | 4,523.60 ms | 2,350.08 ms | **1,891.86 ms** | **-58.2% (2.39× faster)** |
| Teacher Sidecar Cold `/health` | 11,614.00 ms | 5,449.65 ms | — | **-53.1% (on `--onedir`)** |
| Student Sidecar Warm `/health` | 2,819.89 ms | 1,419.89 ms | **1,420.06 ms** | **-49.6% (1.99× faster)** |
| Electron First Window Strategy | Blocked on `startSidecar()` | Blocked on `startSidecar()` | **Immediate `ready-to-show` + `StartupSplash`** | Non-blocking |

*Note:* `measure_startup_phases.py` reported `electron_window.first_window_ms: -1.0` in non-interactive subprocess probing for `ExamNet Student.exe`; interactive `ready-to-show` timings are recorded in `main.ts` `startupTimings`.
