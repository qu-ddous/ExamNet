# Performance Comparison (Before vs. After)

**Environment:** Intel Core i7-8665U @ 1.90GHz, 15.82 GB RAM, Windows 10 Pro (10.0.19045), Python 3.14.3, Node v24.13.1.  
**Evidence Files:** `evidence/baseline_benchmarks.json` vs `evidence/after_benchmarks.json`.

## 1. Sidecar Startup Comparison

| Metric | Baseline (ms) | After (ms) | Change |
|---|---:|---:|---|
| Teacher Cold Start | 11,614.00 | 5,449.65 | **-53.1% (2.13× faster)** |
| Teacher Warm Start | 4,523.60 | 2,838.96 | **-37.2% (1.59× faster)** |
| Student Cold Start | 4,879.99 | 3,671.83 | **-24.8% (1.33× faster)** |
| Student Warm Start | 2,819.89 | 1,704.43 | **-39.6% (1.65× faster)** |

## 2. 30-Client & 50-Client Concurrency Comparison

| Metric | 30 Clients Before | 30 Clients After | Change | 50 Clients Before | 50 Clients After | Change |
|---|---:|---:|---|---:|---:|---|
| Registration Total (ms) | 243.00 | 398.85 | +64.1% (thread jitter) | 973.33 | 558.81 | **-42.6%** |
| Quiz Delivery Total (ms) | 1,683.28 | 304.91 | **-81.9% (5.52× faster)** | 1,807.43 | 561.99 | **-68.9% (3.22× faster)** |
| Live Monitor Query (ms) | 22.97 | 11.90 | **-48.2%** | 23.75 | 14.22 | **-40.1%** |
| Submit Total (ms) | 3,489.85 | 2,044.63 | **-41.4%** | 3,961.76 | 3,833.26 | **-3.2%** |
| Submit p95 (ms) | 3,053.24 | 1,811.45 | **-40.7%** | 2,437.11 | 2,273.09 | **-6.7%** |
| Results Query (ms) | 48.64 | 32.58 | **-33.0%** | 48.59 | 57.73 | +18.8% |
| XLSX Export (ms) | 239.38 | 149.31 | **-37.6%** | 120.37 | 148.87 | +23.7% |

*Note on Excel Import:* Deferring `pandas` import moved its one-time load cost out of Teacher app startup into the first `excel_import` call (`3,793.02 ms` on first import, `146–197 ms` on subsequent imports).
