# Performance Audit — Baseline Measurements

**Hardware & Environment (`evidence/environment.txt`):**
- **CPU:** Intel(R) Core(TM) i7-8665U CPU @ 1.90GHz
- **RAM:** 15.82 GB
- **OS:** Microsoft Windows 10 Pro (10.0.19045)
- **Python:** 3.14.3 | **Node:** v24.13.1

## 1. Packaged Sidecar Startup Latency (`--onedir` EXEs -> HTTP 200 `/health`)

| Sidecar Executable | Cold Start (ms) | Warm Start (ms) | Target |
|---|---:|---:|---|
| `examnet-teacher-service.exe` | 11,614.00 ms | 4,523.60 ms | < 2,000 ms |
| `examnet-student-agent.exe` | 4,879.99 ms | 2,819.89 ms | < 2,000 ms |

## 2. Multi-Client Concurrency & Database Timings (`evidence/baseline_benchmarks.json`)

Measured using `scratch/benchmark_examnet.py` with `samples/sample_question_bank_50_mixed.xlsx` (50 MCQs, 10-question exam, 10-byte `zfill(10)` TCP framing):

| Clients | Excel Import (ms) | Reg Total (ms) | Reg p50 (ms) | Reg p95 (ms) | Quiz Delivery Total (ms) | Live Monitor Query (ms) | Submit Total (ms) | Submit p50 (ms) | Submit p95 (ms) | Results Query (ms) | XLSX Export (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1,427.29 | 58.49 | 57.38 | 57.38 | 93.98 | 11.96 | 84.30 | 80.33 | 80.33 | 54.23 | 67.46 |
| 5 | 215.62 | 60.53 | 41.63 | 56.41 | 234.61 | 7.74 | 401.47 | 348.07 | 389.23 | 10.29 | 61.99 |
| 10 | 280.86 | 200.77 | 116.71 | 173.23 | 612.55 | 14.25 | 1,113.13 | 875.69 | 1,039.89 | 32.57 | 129.51 |
| 20 | 210.55 | 219.25 | 120.39 | 166.49 | 653.11 | 8.94 | 1,179.83 | 860.29 | 1,064.80 | 21.18 | 87.39 |
| 30 | 162.75 | 243.00 | 121.33 | 185.19 | 1,683.28 | 22.97 | 3,489.85 | 2,577.74 | 3,053.24 | 48.64 | 239.38 |
| 50 | 350.34 | 973.33 | 438.30 | 550.66 | 1,807.43 | 23.75 | 3,961.76 | 1,955.25 | 2,437.11 | 48.59 | 120.37 |

## 3. Key Observations

1. **Teacher Sidecar Cold/Warm Boot (4.5s–11.6s):** Heavy eager imports (`pandas`, `numpy`, `openpyxl`) execute at module import time before Uvicorn binds `127.0.0.1:18421`.
2. **Quiz Delivery Scaling (1.68s–1.81s at 30–50 clients):** `broadcast_quiz_to_waiting_sessions` performs 50 sequential SQLite write transactions and sequential `send_frame()` calls.
3. **Concurrent Submission Tail Latency (2.44s–3.05s p95 at 30–50 clients):** Every submission acquires `_write_lock` and inserts `StudentAnswer` rows one-by-one with `session.flush()`.
