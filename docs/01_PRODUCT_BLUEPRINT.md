# 01 — ExamNet Product Blueprint

## 1. Product definition

ExamNet is a 100% offline Windows desktop examination system. One computer runs the Teacher application and hosts the authoritative exam server and database. Candidate computers run the Student application and connect to the Teacher host through the same local Ethernet or Wi-Fi LAN. Internet access is not needed or used at runtime.

It is a distributed client-server product, not a standalone quiz form and not a cloud application.

## 2. Product goals

1. Let a teacher prepare and conduct an MCQ examination from a desktop application.
2. Let multiple students register and take the same exam concurrently from separate computers.
3. Reliably exchange messages over TCP using the exact required framing protocol.
4. Keep answer keys and grading authority exclusively on the Teacher host.
5. Monitor student connectivity, progress and reported violations in real time.
6. Grade submissions on the server and export results to Excel/CSV.
7. Work without internet and support real LAN cable, switch/router Ethernet and local Wi-Fi deployments.
8. Package and operate as Windows desktop software with clear offline setup instructions.

## 3. Users and roles

### Teacher / Invigilator
- Creates and configures exams.
- Imports and validates Excel question banks.
- Starts, pauses where permitted, extends and ends exams.
- Monitors connected students, registration, progress, violations and connection state.
- Views results and exports reports.
- Uses a documented, authenticated exit method to close a student's exam kiosk window when needed.

### Student / Candidate
- Connects to the configured Teacher host.
- Registers with name and roll number.
- Takes the assigned randomized MCQ exam.
- Sees remaining time and submission status.
- Receives warnings and can be auto-submitted under the configured violation/deadline rules.

### System operator
- Installs the application, configures the LAN, verifies firewall rules and performs backup/recovery.

## 4. In-scope features

### Teacher application
- First-run setup and server configuration.
- Teacher dashboard and server start/stop controls.
- LAN IP/port display and optional UDP discovery availability.
- Excel question-bank import, preview, row-level validation and question-bank management.
- Exam creation/configuration: title, duration, question selection/count, shuffle settings, attempt policy and violation threshold.
- Exam readiness checks before start.
- Live student matrix: name, roll number, IP, connection/session status, answered count, total questions, remaining time and violation count.
- Exam controls: start, finish, extend time; pause/resume only if explicitly implemented with server-authoritative semantics and documented.
- Results view, per-student detail and export to CSV/XLSX.
- Audit/event logs, diagnostics, backup and restore.

### Student application
- Server discovery and manual host/port entry.
- Connection diagnostics and registration.
- Waiting room with exam identity and readiness state.
- Full-screen exam view, question navigation and answer selection.
- Countdown based on server-provided deadline/remaining-time synchronization.
- Warning/violation feedback.
- Submission confirmation and completion screen.
- Safe reconnect handling if allowed by exam policy.
- Clear network-loss state; never silently claim that an answer was saved before server acknowledgement.

### Shared system
- Shared, versioned message contracts.
- Exact TCP message framing.
- Validation and bounded payload sizes.
- Structured logs and diagnostics.
- Automated tests and offline packaging.

## 5. Out of scope unless separately approved

- Cloud hosting, online accounts, external authentication providers or cloud sync.
- Mobile app, web portal or browser-based exam client.
- Microservices, Kubernetes, Redis or a distributed database.
- Remote proctoring, webcam recording, facial recognition or biometric monitoring.
- Claims of tamper-proof security on unmanaged student-owned Windows PCs.
- Permanent Windows registry, policy or security-setting changes.
- Blocking Windows secure attention sequence (Ctrl+Alt+Del) from a normal user-mode application.

## 6. Core workflows

### 6.1 Teacher prepares and starts an exam
1. Teacher opens the application and starts the local Python services.
2. Teacher selects or imports an Excel question bank.
3. Importer validates headers, required values, option completeness, answer key and duplicate/invalid rows.
4. Teacher reviews valid questions and rejected-row explanations.
5. Teacher creates exam settings and performs a readiness check.
6. Teacher starts the TCP listener and displays LAN address/port or discovery instructions.
7. Students connect and register.
8. Teacher reviews the live candidate matrix and starts the exam.
9. Server creates per-candidate randomized question/option mappings and sends questions without answer keys.
10. Students answer and submit; server validates and persists submissions.
11. Server enforces deadline and applicable violation policy.
12. Teacher ends the exam, reviews results and exports reports.

### 6.2 Student joins and takes an exam
1. Student launches Student application.
2. Student discovers host or enters IP and port manually.
3. Client connects and sends REGISTER with name, roll number and protocol version.
4. Server validates exam/session eligibility and replies ACK or ERROR.
5. Student enters waiting room until exam begins.
6. Server sends QUIZ payload with question content, shuffled order/options, exam ID, session ID and timing metadata—but never answer keys.
7. Student selects answers; UI clearly indicates local selection versus server-confirmed persistence.
8. Student submits; client sends a unique submission/request ID and selected answers.
9. Server validates session, deadline, question IDs and duplicate handling, then commits results and sends ACK.
10. Student sees confirmed completion.

### 6.3 Network interruption
1. Client detects socket closure/timeout and shows a clear disconnected state.
2. Candidate's current local selections may be retained temporarily for recovery, but must be visibly marked **not yet server-confirmed**.
3. Client attempts reconnect only under the configured retry policy and within the exam deadline.
4. Server authenticates the existing session and returns authoritative exam state and already-accepted submission state.
5. Client reconciles state; it must not create a second attempt or overwrite accepted server data.
6. If reconnection is not possible before the deadline, server policy determines final status and the event is recorded.

## 7. Functional requirements

- FR-001: The product must run without internet access.
- FR-002: Teacher host must accept at least 30 concurrent student connections in the target test environment.
- FR-003: Every network message must use UTF-8 JSON preceded by an exact 10-byte ASCII header containing payload byte length padded with zeros on the left.
- FR-004: Both header and payload reads must support fragmented TCP delivery and multiple messages over a connection.
- FR-005: Student registration must include name and roll number.
- FR-006: Server must reject duplicate roll numbers and unauthorized second attempts according to exam policy.
- FR-007: Server must send questions/options/duration without sending answer keys.
- FR-008: Question and option order must be randomized per student while grading remains correct using stable question/option identifiers.
- FR-009: Server must be authoritative for exam start/deadline and reject late submissions.
- FR-010: Client must auto-submit or enter the configured timeout-submission flow at zero; server deadline remains decisive.
- FR-011: Server must record violations and apply the configured threshold; specification default is auto-submit on the third violation.
- FR-012: Teacher UI must show name, roll number, IP, status and violation count; recommended improvement adds answered/total count and connection diagnostics.
- FR-013: Server must grade accepted answers and export results to CSV and Excel.
- FR-014: Excel importer must validate missing/invalid rows and provide actionable row-level errors.
- FR-015: Lockdown must have a documented teacher exit path and must not permanently alter OS settings.

## 8. Non-functional requirements

- Reliability: partial reads, disconnects, malformed messages, duplicate retries and process shutdown must be handled explicitly.
- Concurrency: shared state must be synchronized; no unsafe cross-thread mutation.
- Performance: 30+ clients must be tested on representative hardware/network; avoid arbitrary performance promises before measurement.
- Security: validate all input; protect session actions; do not expose answer keys; bind local APIs to loopback.
- Usability: teacher workflows must be understandable without command-line use; student exam UI must minimize distractions.
- Maintainability: clear module boundaries, typed contracts, tests, migrations and documentation.
- Accessibility: readable typography, keyboard navigation where compatible with exam restrictions, adequate contrast and clear focus states.
- Portability: target supported Windows versions explicitly and verify on clean machines.

## 9. Business rules

- The Teacher host is the single authority for exam state, deadlines, attempt eligibility, accepted answers and final grades.
- A student's randomized display order must map to stable canonical question and option IDs.
- The answer key is stored only on the Teacher host and is never included in student-facing payloads or logs accessible to students.
- A submission is final only after server validation and durable database commit.
- A retry with the same submission/request ID must return the original result, not create a duplicate.
- Late submissions are rejected according to server time, regardless of the student's local clock.
- The default violation threshold is three, with auto-submit on the third violation, matching the provided specification. Make it configurable only through validated exam settings.
- Duplicate roll-number and second-attempt policy must be enforced server-side, not only in the UI.

## 10. Acceptance summary

The product is not complete merely because screens render. It must pass the acceptance tests in `07_TESTING_AND_ACCEPTANCE.md`, including a real offline LAN demonstration with one Teacher host and at least two Student computers, plus a 30-client concurrency test in a controlled test environment.
