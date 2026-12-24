# Evidence Index

| File | Description | Reproduction Command |
|---|---|---|
| `evidence/environment.txt` | CPU, RAM, OS, Python, and Node versions | `Get-CimInstance Win32_Processor / Win32_OperatingSystem` |
| `evidence/baseline_pytest.log` | Baseline 12/12 pytest run output | `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` |
| `evidence/after_pytest.log` | Post-optimization 12/12 pytest run output | `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` |
| `evidence/baseline_benchmarks.json` | Baseline cold/warm sidecar startup + 1–50 client load metrics | `backend\.venv\Scripts\python.exe scratch\benchmark_examnet.py` |
| `evidence/after_benchmarks.json` | Post-optimization cold/warm sidecar startup + 1–50 client load metrics | `backend\.venv\Scripts\python.exe scratch\benchmark_examnet.py` |
| `evidence/desktop_build.log` | Post-optimization TypeScript, Vite, and Electron build log | `Set-Location desktop; npm run build` |
