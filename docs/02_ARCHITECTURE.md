# 02 — Final System Architecture

## 1. Architecture decision

**Hybrid Modular Client-Server Architecture with Layered Python Backends and Event-Driven UI Updates.**

This combines:
- Client-server architecture for Teacher-to-Student LAN communication.
- Modular monolith boundaries inside each Python application.
- Layered architecture: presentation/API, application, domain and infrastructure.
- Event-driven internal notifications for live dashboard updates.
- Separate OS processes for Electron UI and Python runtime.

Do not use microservices. The target is one authoritative Teacher host and a bounded number of local Student clients. Microservices would add deployment, service discovery, failure and maintenance complexity without solving a demonstrated problem.

## 2. Deployment topology

### Teacher computer
- `ExamNet Teacher.exe` — Electron + React UI.
- `examnet-teacher-service.exe` — packaged Python sidecar.
- Python sidecar exposes a loopback-only FastAPI API/WebSocket for the Teacher UI.
- Same sidecar hosts the TCP exam server, optional UDP discovery responder and authoritative SQLite database.
- Teacher service owns exam state, question bank, answer key, sessions, grading and results.

### Each Student computer
- `ExamNet Student.exe` — Electron + React UI.
- `examnet-student-agent.exe` — packaged Python sidecar.
- Student sidecar exposes a loopback-only local API/WebSocket to its own UI and manages the TCP client connection to the Teacher host.
- Student agent does not own authoritative exam data or grading keys.

A single installer may offer Teacher or Student role selection, or separate role-specific installers may be produced. The release plan should choose the least confusing installation experience after validating packaging.

## 3. Process boundaries

### Electron main process
Responsibilities:
- Create and manage application windows.
- Launch, monitor and gracefully stop the Python sidecar.
- Expose a narrow, typed `contextBridge` API through preload.
- Enforce secure Electron defaults.
- Apply best-effort window presentation/kiosk behaviours permitted by Windows.
- Handle application lifecycle and documented Teacher exit flow.

Must not:
- Contain exam business rules.
- Access SQLite directly.
- Expose unrestricted Node APIs to React.

### React renderer
Responsibilities:
- Render screens and user interactions.
- Maintain presentation state.
- Call typed preload APIs or loopback API clients.
- Subscribe to local WebSocket events.

Must not:
- Open raw TCP exam sockets directly.
- Decide grades or deadlines.
- contain answer keys.
- Access filesystem or Node APIs directly.

### Python sidecar
Responsibilities:
- Own application/domain services.
- Expose local FastAPI endpoints and UI WebSocket.
- Host TCP server (Teacher role) or TCP client (Student role).
- Validate messages and enforce protocol/session rules.
- Persist data and logs.
- Run bounded background tasks and recovery logic.

## 4. Layered backend design

### Presentation / interface layer
- FastAPI routes, request/response DTOs, WebSocket gateway and CLI/service startup adapters.
- Translate transport requests into application use cases.
- No domain rules embedded in route handlers.

### Application layer
- Use cases: import question bank, create exam, start exam, register candidate, submit answers, record violation, extend deadline, finish exam, export results, restore session.
- Coordinates domain services and repositories.
- Defines transaction boundaries and authorization checks.

### Domain layer
- Entities/value objects: Exam, Question, Option, Candidate, ExamSession, Answer, Submission, Violation, Result, Deadline.
- Rules: attempt eligibility, randomization mapping, deadline validation, violation threshold, grading and result status.
- No dependency on FastAPI, Electron, SQLite or socket implementation.

### Infrastructure layer
- TCP transport and framing.
- UDP discovery.
- SQLAlchemy repositories and Alembic migrations.
- Excel reader/writer.
- Structured logging, configuration and OS integration.

## 5. Core modules

Teacher backend:
- `api/`: local REST and WebSocket endpoints.
- `application/`: use cases and orchestration.
- `domain/`: entities, policies and domain services.
- `network/tcp_server/`: listener, accepted connections, worker lifecycle and shutdown.
- `network/discovery/`: optional UDP broadcast discovery.
- `protocol/`: framing, serialization, schemas, message types and protocol version.
- `sessions/`: registration, session state machine, reconnect and attempt enforcement.
- `exams/`: exam lifecycle, configuration and authoritative deadline.
- `questions/`: Excel import, validation, stable IDs and randomization mapping.
- `grading/`: server-side grading and score calculation.
- `violations/`: event validation, count, policy and auto-submit.
- `results/`: result queries and CSV/XLSX exports.
- `database/`: models, repositories, migrations and transaction helpers.
- `security/`: local API token, student session token, authorization and input limits.
- `monitoring/`: health, metrics and dashboard event publication.
- `logging/`: structured logs and audit trail.

Student backend:
- `api/`: local loopback API and WebSocket to its own UI.
- `network/tcp_client/`: connect, receive, send, heartbeat and reconnect.
- `protocol/`: same framing and shared message contracts.
- `registration/`: candidate details and server response.
- `exam_runtime/`: received exam state and local answer selections.
- `timer/`: display synchronization from server deadline.
- `violations/`: permitted focus/shortcut events and reporting.
- `recovery/`: reconnect reconciliation and temporary unconfirmed answer buffer.
- `security/`: local API protection and safe data handling.

## 6. Threading and concurrency model

Teacher side:
1. A dedicated accept loop listens on the configured TCP port.
2. Each accepted client receives a managed connection context and worker thread, or a bounded worker strategy that still satisfies the multithreaded-server requirement.
3. The maximum client count is configurable with a default test target of at least 30; reject excess clients cleanly.
4. Each connection worker owns its socket read/write lifecycle. Use a per-connection send lock if multiple application tasks can write to that socket.
5. Shared in-memory session/exam registries use explicit locks or thread-safe abstractions.
6. Workers do not share SQLAlchemy Session objects. Each unit of work obtains its own session.
7. SQLite writes are serialized through a controlled write path/transaction boundary; do not allow uncontrolled concurrent writes from every network thread.
8. Long-running exports/imports must not block socket receive loops or FastAPI UI responsiveness.
9. Shutdown signals all workers, closes sockets, joins threads with bounded timeouts and closes database resources.

FastAPI and TCP server lifecycle must be coordinated by a single sidecar service manager. Do not start duplicate listeners when the UI reconnects or refreshes.

Student side:
- One managed network worker owns the TCP connection.
- UI requests are passed through a thread-safe command queue or async bridge.
- Incoming messages are validated and converted into internal events.
- Reconnect attempts use bounded exponential backoff with jitter and stop at the server deadline/policy.

## 7. Event-driven updates

Use an internal event bus or typed publisher for events such as:
- `client.connected`, `client.disconnected`, `student.registered`
- `exam.started`, `exam.extended`, `exam.finished`
- `answer.accepted`, `submission.completed`
- `violation.recorded`, `student.auto_submitted`
- `server.health_changed`

The Teacher WebSocket publishes sanitized UI events. Do not broadcast secrets, answer keys, raw session tokens or unnecessary personal data. UI reconnection must trigger a fresh authoritative snapshot; WebSocket events alone are not durable state.

## 8. Local UI bridge vs LAN protocol

These are separate interfaces:
- Electron ↔ local Python sidecar: loopback REST/WebSocket and restricted IPC.
- Teacher Python ↔ Student Python: TCP socket with the exact 10-byte framing protocol.

Never let a student UI call the Teacher local API. Never use the local UI WebSocket as a replacement for the required TCP exam protocol.

## 9. Discovery

Optional UDP broadcast discovery may advertise service name, protocol version, host address and TCP port. It must not include exam questions, student data, answer keys or credentials. UDP is unauthenticated discovery only; the actual TCP registration must authenticate/validate the session. Always provide manual IP/port entry because broadcasts can be blocked by Wi-Fi isolation, VLANs, Windows firewall or router configuration.

## 10. Storage ownership

- Teacher host: authoritative SQLite database and answer key.
- Student machine: minimal temporary recovery state only, if required; no authoritative grade or answer key.
- Use SQLAlchemy sessions per unit of work and Alembic migrations.
- Use WAL mode only after verifying the filesystem is local and supported; do not place the SQLite database on a network share.

## 11. Architecture quality attributes

- Reliability: explicit message framing, ACK, idempotency, reconnect and graceful shutdown.
- Security: server-side authority, validation, authentication, restricted local bridge and documented kiosk limits.
- Maintainability: layered modules, dependency direction toward domain, shared contracts and tests.
- Performance: bounded clients, measured concurrency and non-blocking UI.
- Operability: health diagnostics, logs, backups and offline installation.
