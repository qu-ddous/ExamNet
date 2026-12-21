# 05 — UI/UX Product Specification

## 1. Design direction

Create a modern, professional Windows desktop product. The visual style should feel like dependable examination software, not a generic admin template. Use a clean light-first interface, strong hierarchy, restrained color, clear status indicators and consistent spacing. The AI designer may choose a cohesive palette, but must keep contrast and readability high. Avoid excessive gradients, decorative cards, giant empty spaces and distracting motion during exams.

Use React + TypeScript, Tailwind CSS, shadcn/ui and Lucide React. Use Motion only for subtle transitions. Use Zustand for UI/session state and TanStack Query for API request state where useful. Do not introduce multiple competing state libraries.

## 2. Shared application shell

- App startup/loading state.
- Role-aware navigation (Teacher or Student build/role).
- Connection/service status indicator.
- Toasts and inline error states.
- Confirmation dialogs for destructive/irreversible actions.
- Keyboard accessibility for normal teacher workflows.
- Consistent empty, loading, success, offline and failure states.
- Window resize handling and minimum usable window dimensions.

## 3. Teacher screens

### T01 — First Run / Setup
- Explain that the product works on local LAN without internet.
- Choose Teacher host configuration and data directory.
- Show local network interfaces and selected LAN IP.
- Configure TCP port and optional UDP discovery.
- Run local service health check.
- Explain Windows Firewall permission requirement.

### T02 — Teacher Dashboard
- Server state: stopped/running/error.
- Start/stop server controls.
- Active exam summary.
- Connected, registered, active, disconnected and completed candidate counts.
- Recent events and warnings.
- Quick actions: Import Questions, Create Exam, Open Live Monitor, View Results.

### T03 — Question Bank Library
- List question banks, import date, question count and validation status.
- Import Excel action.
- Search/filter questions.
- Preview question and options.
- Show correct answer only in Teacher UI.
- Edit/disable/delete with confirmation and audit event.

### T04 — Excel Import Wizard
- Select file and show supported template.
- Preview detected columns.
- Validate required headers: `Question`, `OptionA`, `OptionB`, `OptionC`, `OptionD`, `Answer`.
- Show valid/invalid row counts.
- Provide row number, error reason and suggested correction.
- Never silently skip invalid rows.
- Confirm import and show summary.

### T05 — Exam Builder
- Exam title and instructions.
- Select question bank and questions/count.
- Duration.
- Shuffle question/option settings.
- Violation threshold (default 3) and auto-submit policy.
- Attempt/duplicate policy.
- Review exam summary and readiness checks.

### T06 — Network / Server Control
- Start/stop listener.
- Display host IP, port and copyable connection instructions.
- Show network adapter and discovery status.
- Manual troubleshooting guidance for firewall, Wi-Fi client isolation and different subnets.
- Do not claim internet connectivity is needed.

### T07 — Live Candidate Monitor
- Table columns: candidate name, roll number, IP, connection status, exam status, answered/total, remaining time, violation count, last activity.
- Search and filter by state/violation.
- Candidate detail drawer with event timeline.
- Clear visual distinction between connected, disconnected, waiting, active, submitted and auto-submitted.
- Real-time event updates; refresh snapshot after WebSocket reconnect.

### T08 — Exam Control Room
- Start exam after readiness confirmation.
- Show server-authoritative deadline.
- Extend time for all connected students with confirmation and audit trail.
- Finish exam with confirmation.
- Pause/resume only if implemented as a documented server-side state transition.

### T09 — Results and Analytics
- Summary: candidates, submitted, auto-submitted, absent, average and score distribution where appropriate.
- Results table with roll number, name, score, correct, incorrect, unanswered and status.
- Per-student result detail.
- Export CSV/XLSX.
- Export success/failure feedback and file location.

### T10 — Logs, Diagnostics and Settings
- Server health and service version.
- Connection/error logs with filters.
- Audit log for exam actions.
- Data backup/restore.
- Network settings and local data path.
- Safe application exit and documented support information.

## 4. Student screens

### S01 — Welcome / Connect
- ExamNet identity and concise offline-LAN explanation.
- Discover Teacher host button.
- Manual IP/port fields.
- Connection test and clear error explanations.

### S02 — Registration
- Full name and roll number.
- Validate required fields and lengths.
- Show registration progress.
- Handle duplicate roll number, closed registration and server rejection clearly.

### S03 — Waiting Room
- Candidate identity and exam title.
- Connection status.
- Waiting for Teacher to start.
- Do not reveal questions before exam starts.

### S04 — Exam Interface
- Full-screen presentation where supported.
- Exam title and candidate identity.
- Server-synchronized countdown.
- Question number and navigation palette.
- Question text and four options.
- Selected/unanswered/flagged state if flagging is approved.
- Clear selected answer state.
- Submit button with confirmation.
- Connection indicator and server-confirmed status.
- No answer key, score or correct-answer feedback during exam.

### S05 — Violation Warning
- Explain detected event in neutral language.
- Show current count and policy consequence.
- Avoid claiming detection of OS events the app cannot reliably observe.

### S06 — Submission / Completion
- Distinguish submitting, accepted, rejected and pending confirmation.
- Show completion only after server ACK.
- If connection is lost, clearly show that submission is not confirmed.

### S07 — Connection Recovery
- Show reconnect attempt and diagnostics.
- Preserve only temporary unconfirmed selections where safe.
- Reconcile with server state after reconnection.

## 5. Exam UX rules

- No unnecessary animation, modal or navigation distractions while exam is active.
- Timer must remain readable and accessible.
- Avoid accidental answer loss when navigating questions.
- Use stable question/option IDs behind the UI.
- Show clear state: selected locally, sending, server-confirmed, failed/unconfirmed.
- Confirmation before final manual submission.
- At deadline, follow the server-authoritative timeout policy.

## 6. Responsive desktop behaviour

Although this is desktop software, support practical window sizes and DPI scaling. Teacher tables should adapt with horizontal scrolling or column visibility controls rather than clipping essential data. Student exam layout must remain usable at common laptop resolutions and Windows display scaling. Test at 1280×720, 1366×768, 1920×1080 and 125–150% scaling where available.

## 7. UI quality gate

Every screen must have real data bindings, loading/empty/error states, working actions, validation and accessibility checks. Mock data may be used only during design development and must be replaced by real backend integration before acceptance. No decorative/inert controls.
