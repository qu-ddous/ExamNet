# Test and Regression Report

## 1. Automated Test Suite (`pytest`)

- **Baseline Log:** `docs/audit-and-upgrade/evidence/baseline_pytest.log` (12 passed in 13.40s)
- **After-Upgrade Log:** `docs/audit-and-upgrade/evidence/after_pytest.log` (12 passed in 11.78s)

| Test Case | File | Status |
|---|---|---|
| `test_udp_discovery_loopback` | `test_additional_coverage.py` | PASSED |
| `test_tcp_reconnect_time_sync_and_server_busy` | `test_additional_coverage.py` | PASSED |
| `test_edit_question_backup_restore_and_exports` | `test_additional_coverage.py` | PASSED |
| `test_excel_validation_catches_invalid_rows_and_imports_valid` | `test_domain_and_excel.py` | PASSED |
| `test_randomization_never_leaks_answer_key_and_grades_accurately` | `test_domain_and_excel.py` | PASSED |
| `test_violation_pauses_for_teacher_resume_reject_and_explanation_grading` | `test_domain_and_excel.py` | PASSED |
| `test_teacher_and_student_fastapi_bridges` | `test_local_bridges.py` | PASSED |
| `test_encode_frame_uses_exact_10_byte_utf8_byte_length` | `test_protocol_framing.py` | PASSED |
| `test_fragmented_header_and_payload_reads` | `test_protocol_framing.py` | PASSED |
| `test_rejects_invalid_header_zero_length_and_oversized` | `test_protocol_framing.py` | PASSED |
| `test_rejects_invalid_utf8_and_malformed_json` | `test_protocol_framing.py` | PASSED |
| `test_35_concurrent_students_tcp_lifecycle` | `test_tcp_integration_and_concurrency.py` | PASSED |

## 2. Load & Stress Tests (1, 5, 10, 20, 30, 50 Concurrent Clients)

- **Evidence:** `docs/audit-and-upgrade/evidence/after_benchmarks.json`
- All 6 load levels (up to 50 concurrent TCP clients) completed with **0 errors**, **100% registration**, **100% quiz delivery**, and **100% graded submission verification**.
- At 50 concurrent clients: Registration `558.81 ms` total (`p95: 353.22 ms`), Quiz Delivery `561.99 ms` total, Concurrent Submissions `3,833.26 ms` total (`p50: 1,796.79 ms`, `p95: 2,273.09 ms`).

## 3. Desktop Build Verification

- **Command:** `Set-Location desktop; npm run build`
- **Log:** `docs/audit-and-upgrade/evidence/desktop_build.log`
- TypeScript check (`tsc -p tsconfig.json`), Vite production bundle, and Electron compilation (`tsc -p tsconfig.electron.json`) all passed with exit code `0`.
