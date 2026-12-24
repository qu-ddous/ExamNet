# Deployment and Build Report

## 1. Sidecar Packaging (PyInstaller `--onedir`)
- **Script:** `scripts/build_sidecars.ps1`
- **Status:** Executed and verified after final optimizations (`task-650`).
- **Outputs (`desktop/sidecars/`):**
  - `examnet-teacher-service/examnet-teacher-service.exe`
  - `examnet-student-agent/examnet-student-agent.exe`

## 2. Electron + React Production Build
- **Command:** `Set-Location desktop; npm run build`
- **Status:** Passed (`evidence/desktop_build.log`).
- **Outputs:** `desktop/dist/` (Vite React bundle) and `desktop/dist-electron/` (`main.js`, `preload.js`).

## 3. Windows Installers (`electron-builder`)
- **Commands:** `npm run pack:teacher` and `npm run pack:student` in `desktop/`.
- **Existing Artifacts (`desktop/release/`):**
  - `ExamNet-Teacher-Setup-1.0.0.exe` & `ExamNet-Teacher-Portable-1.0.0.exe`
  - `ExamNet-Student-Setup-1.0.0.exe` & `ExamNet-Student-Portable-1.0.0.exe`
- **Note:** Re-running `npm run pack:teacher` and `npm run pack:student` will bundle the newly optimized `desktop/sidecars/` from `task-650` into fresh `.exe` installers.

## 4. Clean-Machine & Physical LAN Verification
- **Status:** Not executed inside this single-machine environment. Must be verified on two separate Windows PCs over Ethernet/Wi-Fi with Windows Firewall inbound rules enabled for TCP `9000` and UDP `9001`.
