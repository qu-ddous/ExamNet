# 08 — Build, Packaging and Offline Deployment

## 1. Target environment

Target Windows desktop computers. Define the minimum supported Windows version and architecture during implementation; test the actual installers on clean machines. Do not assume developer-machine dependencies exist on candidate computers.

## 2. Build outputs

- Teacher desktop installer (Electron application + packaged Teacher Python sidecar).
- Student desktop installer (Electron application + packaged Student Python sidecar).
- Optional portable ZIP for controlled testing, not the primary production installation method.
- Offline dependency bundle or fully self-contained installers.
- Sample question bank and sample result export.
- README and technical documentation.

## 3. Python sidecar packaging

- Package role-specific Python entry points using PyInstaller.
- Prefer a predictable one-folder/bundled sidecar layout where it improves startup diagnostics and antivirus compatibility; evaluate one-file only after testing.
- Include all runtime dependencies and migration assets.
- Do not require Python to be installed on the target computer.
- Keep logs and writable data outside the installation directory, in an appropriate per-machine/per-user application data location.
- Ensure the database is stored on the Teacher host's local disk.

## 4. Electron packaging

- Use Electron Builder for Windows installers.
- Bundle the correct sidecar for the selected role.
- Configure app version, product name, icons, installer metadata and upgrade strategy.
- Keep Electron security settings enabled in production.
- Verify that packaged paths differ safely from development paths.
- Do not expose development server, debug endpoints or source maps unnecessarily in release builds.

## 5. Startup sequence

Teacher:
1. Electron main starts.
2. Main locates and launches Teacher sidecar.
3. Sidecar initializes configuration, logging, database migrations and health endpoint.
4. Sidecar starts local API/WebSocket.
5. Teacher UI loads and checks service health.
6. Teacher explicitly starts the exam TCP listener when ready.

Student:
1. Electron main starts.
2. Main launches Student agent.
3. Agent starts local API/WebSocket and network client manager.
4. Student UI loads and checks agent health.
5. Student discovers or enters Teacher host and connects.

Do not start a second sidecar if the UI reloads. Detect and report sidecar startup failures.

## 6. Network and firewall setup

- Document which TCP port is used and how it is configured.
- UDP discovery port is optional and must be separately documented.
- Explain that Windows Firewall may require a local inbound rule on the Teacher host.
- Never disable the firewall globally.
- Provide manual IP/port connection when UDP broadcast is blocked.
- Explain same-subnet, router isolation and VLAN limitations.

## 7. Offline installation

- Build installers and dependency bundles on a connected development machine.
- Copy installers to the target LAN computers using an approved local method.
- Install Teacher application on the host and Student application on candidate PCs.
- Configure firewall once through a documented, authorized process.
- Disconnect internet and run the complete exam workflow.
- Verify no runtime telemetry, CDN fonts, remote APIs or external assets are required.

## 8. Data and logs

- Store database, logs, exports and backups in documented writable directories.
- Provide a diagnostics action to open the log folder.
- Rotate logs and avoid logging secrets or answer payloads.
- Provide backup/restore instructions and verify restore in tests.

## 9. Safe shutdown and upgrades

- Teacher should finish/close active exam according to policy before shutdown.
- Electron requests graceful sidecar shutdown.
- Sidecar stops accepting new clients, notifies connected clients if appropriate, closes sockets, joins workers and closes DB sessions.
- Forced shutdown must not leave permanent OS restrictions.
- Database migrations must be backed up and tested before upgrade.
- Keep rollback/recovery instructions for a failed upgrade.

## 10. Release checklist

- [ ] Clean-machine install tested.
- [ ] Teacher and Student role packages verified.
- [ ] Python sidecar included and starts without Python installed.
- [ ] No internet runtime dependency.
- [ ] Firewall and manual connection instructions tested.
- [ ] Logs and database paths writable.
- [ ] Upgrade and uninstall tested.
- [ ] Safe exit and shutdown tested.
- [ ] Sample Excel and result export included.
