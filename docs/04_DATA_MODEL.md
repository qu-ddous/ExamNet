# 04 — Data Model and Persistence

## 1. Database decision

Use SQLite on the Teacher host as the authoritative database, accessed through SQLAlchemy and migrated through Alembic. This is appropriate for one authoritative local server on a teacher computer and an offline LAN deployment. Do not put the SQLite database file on a shared network drive. Do not let Student clients write directly to it.

## 2. Logical entities

### `exams`
- `id` (UUID/text primary key)
- `title`, `description`
- `duration_seconds`
- `status` (draft, ready, registration_open, running, finished, cancelled)
- `violation_threshold`
- `auto_submit_on_violation_threshold`
- `shuffle_questions`, `shuffle_options`
- `created_at`, `updated_at`, `started_at`, `deadline_utc`, `finished_at`
- `question_bank_version` or source reference

### `question_banks`
- `id`, `name`, `source_filename`, `imported_at`, `import_status`

### `questions`
- `id`, `question_bank_id`, `question_text`, `question_type` (initially MCQ), `active`, `created_at`
- Keep stable IDs independent of row order.

### `options`
- `id`, `question_id`, `option_text`, `display_key` or source label, `is_correct`
- Correctness must never be serialized to Student DTOs.

### `exam_questions`
- `exam_id`, `question_id`, `canonical_position`, `marks` (if supported)
- Composite uniqueness on exam/question.

### `students`
- `id`, normalized `roll_number`, `display_name`, optional non-sensitive metadata
- Do not collect unnecessary personal data.

### `exam_sessions`
- `id`, `exam_id`, `student_id`, `session_token_hash`, `status`, `client_ip`, `connected_at`, `last_seen_at`, `disconnected_at`, `attempt_number`, `deadline_snapshot`, `violation_count`
- Unique policy constraint for one permitted attempt per student per exam.
- Store a hash of opaque session token where practical, not the raw token.

### `session_question_order`
- `session_id`, `question_id`, `display_position`

### `session_option_order`
- `session_id`, `question_id`, `option_id`, `display_position`

### `student_answers`
- `id`, `session_id`, `question_id`, `selected_option_id`, `received_at`, `submission_id`
- Unique constraint on session/question if the exam policy allows only one final answer per question.

### `submissions`
- `id`, `session_id`, `idempotency_key`, `received_at`, `accepted`, `status`, `result_snapshot`
- Unique constraint on idempotency key per session.

### `violations`
- `id`, `session_id`, `event_id`, `type`, `occurred_at_server`, `client_reported_at`, `count_after_event`, `details_json`
- Unique event ID per session to prevent duplicate counting.

### `exam_results`
- `id`, `exam_id`, `session_id`, `correct_count`, `incorrect_count`, `unanswered_count`, `score`, `status`, `graded_at`

### `audit_logs`
- `id`, `actor_type`, `actor_id`, `action`, `entity_type`, `entity_id`, `occurred_at`, `details_json`

### `connection_logs`
- `id`, `session_id`, `event_type`, `ip_address`, `occurred_at`, `reason_code`

## 3. Relationships

- One question bank has many questions.
- One question has multiple options.
- One exam references many questions through `exam_questions`.
- One student may have exam sessions across exams.
- One exam has many sessions.
- One session has one randomized question/option mapping.
- One session has many answer, submission, violation and connection records.
- One completed session has one final result (unless explicit attempt policy says otherwise).

## 4. Integrity and indexes

- Enable SQLite foreign keys on every connection.
- Use database constraints for uniqueness and referential integrity.
- Index `exam_sessions(exam_id, status)`, normalized roll number, `student_answers(session_id, question_id)`, `violations(session_id, occurred_at_server)`, and result lookup columns.
- Store timestamps in consistent UTC format.
- Use stable IDs, not displayed A/B/C/D labels, for grading.
- Use Alembic migrations; never silently mutate schema at runtime.

## 5. Transaction rules

- Registration: atomically check eligibility and create session to avoid simultaneous duplicate registration races.
- Submission: validate, check idempotency key, persist answers/result, and mark submitted in one transaction.
- Violation: insert unique event and update count/policy outcome atomically.
- Exam start/extend/finish: update exam timing/state and write audit event in one transaction.
- Result export: read a consistent snapshot; export must not modify grades.

## 6. SQLite concurrency policy

- Use a separate SQLAlchemy Session per request/thread/unit of work.
- Never share a Session instance across threads.
- Keep write transactions short.
- Use a controlled write path or carefully bounded transaction strategy to prevent write contention.
- WAL mode may improve read/write coexistence on a local disk, but it does not create multiple simultaneous writers.
- Configure and test busy timeout; handle locked-database errors with bounded retry where safe.
- Do not use a network share as the database location.

## 7. Student-side persistence

Student clients do not need a full authoritative database. If temporary recovery is required, store only the minimum local state and mark it unconfirmed until the server ACK arrives. Avoid storing answer keys (none should be received). Protect temporary data from casual exposure and clear it according to retention policy.

## 8. Retention and backup

- Define teacher-controlled backup location and retention.
- Backup only when the database is in a consistent state; use SQLite backup API or a safe checkpointed procedure.
- Verify restore through tests.
- Provide export files separately from the live database.
- Document how to recover after application crash or host restart.
