# 03 — Network Protocol Specification

## 1. Transport and framing (mandatory)

- Transport: TCP over local LAN.
- Encoding: UTF-8 JSON.
- Every message: 10-byte ASCII header followed by payload bytes.
- Header: decimal byte length, left-padded with ASCII `0` to exactly 10 bytes (`zfill(10)`).
- Length is the number of encoded payload **bytes**, not Python characters.
- TCP is a byte stream. One `recv()` is never assumed to return a complete header or payload.
- Use `sendall()` and a `recv_exact(n)` loop.

Example:

```python
payload = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
header = str(len(payload)).zfill(10).encode("ascii")
sock.sendall(header + payload)
```

Receiver algorithm:
1. Read exactly 10 bytes; if peer closes early, treat as disconnect/protocol truncation.
2. Validate header contains only ASCII decimal digits.
3. Parse payload length; reject zero/oversized lengths according to configured maximum.
4. Read exactly that many bytes, looping until complete.
5. Decode UTF-8 strictly; parse JSON; validate schema and protocol version.
6. Dispatch message only after validation.

Set a documented maximum payload size. Do not trust a length supplied by a peer. Apply socket timeouts and per-connection rate/resource limits.

## 2. Envelope

Every message should use a consistent envelope. Example shape (field names can be finalized in shared contracts, then frozen):

```json
{
  "protocol_version": 1,
  "message_id": "uuid",
  "type": "REGISTER",
  "sent_at_utc": "2026-12-21T08:00:00Z",
  "correlation_id": "optional-uuid",
  "session_token": "present-only-after-authentication",
  "payload": {}
}
```

Rules:
- `message_id` is unique per message/request.
- `correlation_id` links a response to its request.
- `protocol_version` must be supported.
- `session_token` is omitted from initial REGISTER and included only where required.
- Never log secrets or complete answer payloads unnecessarily.
- Unknown message types receive a controlled ERROR or connection rejection according to protocol policy.

## 3. Required message types

| Type | Direction | Required purpose |
|---|---|---|
| REGISTER | Student → Teacher | Name and roll number |
| ACK | Teacher → Student | Accepted/confirmed response |
| ERROR | Teacher → Student | Rejection with safe reason/code |
| QUIZ | Teacher → Student | Questions, options and duration; no answer key |
| VIOLATION | Student → Teacher | Violation type and current count/context |
| SUBMIT | Student → Teacher | Selected answers |

Recommended additional types:
- `HEARTBEAT` / `HEARTBEAT_ACK`
- `EXAM_STATUS`
- `TIME_SYNC`
- `SUBMISSION_STATUS`
- `RECONNECT` / `SESSION_RESUME`
- `EXTEND_TIME`
- `FINISH_EXAM`
- `SERVER_SHUTDOWN`

The additional types must be documented and versioned. Keep the teacher-specified message names and directions intact.

## 4. Registration

Student sends name, roll number, requested exam/session context and protocol version. Server validates:
- Required fields and length limits.
- Roll-number normalization policy.
- Duplicate roll number in the same exam.
- Existing/second-attempt policy.
- Exam registration state and capacity.

Server replies ACK with an opaque session identifier/token and waiting-room status, or ERROR with a stable error code and human-readable safe message. Do not rely on UI-only duplicate checks.

## 5. QUIZ payload

Must contain:
- Exam/session identifiers.
- Server-generated deadline or timing metadata.
- Question stable IDs and displayed order.
- Option stable IDs and displayed order.
- Question text and option text.
- Any allowed exam instructions.

Must not contain:
- Correct answer IDs/letters.
- Internal grading metadata that reveals correct answers.
- Answer key columns from the imported workbook.

Randomize display order while preserving stable IDs so the server can grade the canonical answer.

## 6. Submission and idempotency

SUBMIT should contain:
- `submission_id` or idempotency key.
- Exam ID and session ID.
- Candidate's selected stable question/option IDs.
- Client submission timestamp for diagnostics only (not deadline authority).

Server processing order:
1. Authenticate session and confirm session belongs to the connection/candidate.
2. Validate exam/session state and server-side deadline.
3. Validate submitted question/option IDs belong to the issued quiz.
4. Check idempotency key; if already processed, return the original outcome.
5. Grade on the Teacher host.
6. Persist answers/result in a database transaction.
7. Commit successfully.
8. Send ACK confirming durable acceptance and safe result status.

If persistence fails, do not send a success ACK. Return a controlled retryable or fatal error as appropriate.

## 7. Server-authoritative timer

- Server stores authoritative start/deadline using a monotonic clock for in-process deadline comparisons and persists UTC timestamps for recovery/audit.
- Client receives server timing data and estimates display countdown.
- Client wall clock is never trusted for acceptance.
- Server rejects late submissions even if client UI still displays time.
- Time extension updates the server deadline and sends a versioned timing event to all affected sessions.
- Define restart recovery policy: either restore remaining time from persisted UTC deadline with documented clock assumptions, or mark exam as requiring teacher recovery. Do not silently extend time.

## 8. Violations

Student sends violation type and contextual metadata. Server validates the session and records the event. Client-reported violations are evidence/events, not proof of tampering. Default policy from specification: third violation auto-submits. Make threshold and permitted event categories explicit in exam policy. Deduplicate repeated event IDs.

## 9. Disconnect and reconnect

- Detect EOF, socket error and heartbeat timeout.
- Mark connection state disconnected without immediately deleting the exam session.
- Reconnect only to the same authoritative Teacher host and existing session.
- Authenticate resume request with session token and connection/session binding policy.
- Server returns authoritative state and accepted-submission status.
- Client reconciles; never overwrite a server-confirmed submission with stale local data.
- Expire sessions based on explicit policy and exam deadline.

## 10. Error codes

Define stable machine-readable codes, for example:
- `INVALID_MESSAGE`
- `UNSUPPORTED_PROTOCOL_VERSION`
- `PAYLOAD_TOO_LARGE`
- `INVALID_REGISTRATION`
- `DUPLICATE_ROLL_NUMBER`
- `ATTEMPT_ALREADY_USED`
- `EXAM_NOT_OPEN`
- `SESSION_UNAUTHORIZED`
- `LATE_SUBMISSION`
- `INVALID_QUESTION_OR_OPTION`
- `SUBMISSION_ALREADY_ACCEPTED`
- `SERVER_BUSY`
- `PERSISTENCE_FAILURE`

Human-readable messages may change; codes should remain stable within a protocol major version.

## 11. Security and robustness

- Use an explicit payload-size cap.
- Validate every envelope and message schema.
- Reject invalid UTF-8, malformed JSON, negative/invalid lengths and unknown critical fields according to compatibility policy.
- Apply timeouts, maximum connections and bounded queues.
- Prevent one client from blocking all others.
- Serialize writes per connection.
- Never send answer keys to Student clients.
- Optional TLS may protect LAN traffic; certificate provisioning must work offline and be documented.
