# 07 — Testing Strategy and Acceptance Criteria

## 1. Test pyramid

- Unit tests: domain rules, framing, validation, randomization, grading, deadline and state transitions.
- Component tests: repositories, Excel importer/exporter, local API and event publisher.
- Integration tests: TCP client/server, registration, quiz delivery, submission, reconnect and database transactions.
- End-to-end tests: Electron Teacher and Student flows.
- Real LAN tests: separate Windows computers, no internet.
- Load/concurrency tests: 30+ simultaneous clients in a controlled test environment.

## 2. Protocol tests

- Header arrives in one read and in fragmented reads.
- Payload arrives in many fragments.
- Multiple messages arrive in one TCP stream/read buffer.
- UTF-8 multi-byte characters do not break byte length.
- Invalid header, zero length, oversized length and truncated payload are rejected.
- Invalid UTF-8 and malformed JSON are rejected safely.
- Unknown protocol version/type receives controlled response.
- Slow or silent client cannot block all other clients.

## 3. Business-rule tests

- Valid/invalid Excel rows and missing columns.
- Empty question and missing option validation.
- Invalid answer key validation.
- Per-student question/option shuffle still grades correctly.
- Answer key absent from all Student payloads.
- Duplicate roll number rejected atomically under simultaneous registration.
- Second attempt rejected according to policy.
- Third violation triggers configured auto-submit.
- Server rejects submission after deadline.
- Teacher time extension updates all active sessions.
- Duplicate submission ID returns original outcome without double grading.

## 4. Concurrency tests

- 30+ clients connect and register concurrently.
- Concurrent heartbeats and submissions do not corrupt shared state.
- One client disconnecting does not affect other sessions.
- Multiple simultaneous submissions produce consistent results.
- Dashboard events remain responsive under load.
- SQLite contention is bounded and surfaced without false success ACKs.
- Server shutdown closes all client sockets and worker threads.

## 5. Failure/recovery tests

- Student cable/Wi-Fi disconnect and reconnect.
- Teacher server stops unexpectedly.
- Student app closes during active exam.
- Teacher app closes while sidecar is running.
- Python sidecar crashes and Electron detects it.
- Database is busy or disk is full.
- Export fails due to file permission/locked output.
- Host restarts during an active exam; recovery policy behaves as documented.
- Invalid/partial temporary student recovery data is safely discarded or reconciled.

## 6. UI tests

- Every visible button has a real action.
- Forms validate and show actionable errors.
- Loading, empty, offline, disconnected, error and success states exist.
- Teacher dashboard refreshes from authoritative snapshot after WebSocket reconnect.
- Student sees server-confirmed submission only after ACK.
- Exam screen remains responsive while network operations occur.
- Display scaling and target resolutions are usable.
- Focus, keyboard and screen-reader labels are tested where applicable.

## 7. Real LAN matrix

| Scenario | Required verification |
|---|---|
| Direct Ethernet | Teacher and Students communicate without internet |
| Ethernet switch/router | Multiple wired clients connect |
| Same local Wi-Fi | Clients connect on same LAN |
| Wi-Fi client isolation | Product explains why discovery/connection fails and manual fallback where possible |
| Mixed Ethernet/Wi-Fi | Connectivity verified when router bridges both networks |
| Firewall enabled | Documented firewall rule allows configured TCP port |
| Internet disconnected | Full exam workflow still works |

## 8. Performance measurements

Measure, do not invent:
- Registration throughput.
- Time to deliver quiz to 30+ clients.
- Submission latency (median and high percentile).
- CPU and memory on Teacher host.
- UI responsiveness during concurrent traffic.
- Disconnect/reconnect recovery time.
- Database write latency and lock errors.

Record test hardware, Windows version, network topology, client count, question count and test procedure with each benchmark.

## 9. Release acceptance checklist

- [ ] Teacher and Student installers launch on clean supported Windows machines.
- [ ] No internet is required for install/runtime after offline package is prepared.
- [ ] Teacher host starts TCP server and displays connection information.
- [ ] At least two separate Student computers register and take an exam.
- [ ] 30+ concurrent client test passes in documented environment.
- [ ] Exact 10-byte framing and fragmented reads are covered by tests.
- [ ] Excel import validation works with valid and invalid sample files.
- [ ] Randomization preserves correct grading.
- [ ] Answer keys never reach Student clients.
- [ ] Server timer and late-submission rejection work.
- [ ] All six anti-cheating subsystems are implemented to documented OS limits.
- [ ] Third violation auto-submit behaviour works by default.
- [ ] Duplicate roll number and second attempt are rejected.
- [ ] Results export accurately to CSV/XLSX.
- [ ] Network loss/reconnect and shutdown/recovery behaviours are tested.
- [ ] Teacher exit method works and no permanent OS settings are changed.
- [ ] README, protocol docs, architecture report and sample files are included.
