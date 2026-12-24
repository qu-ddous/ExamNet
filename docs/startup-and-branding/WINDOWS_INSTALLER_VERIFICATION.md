# Windows Installer Verification — ExamNet

## 1. Built Installer & Portable Artifacts (`desktop/release/`)
- **Teacher NSIS Installer:** `ExamNet-Teacher-Setup-1.0.0.exe`
- **Teacher Portable EXE:** `ExamNet-Teacher-Portable-1.0.0.exe`
- **Student NSIS Installer:** `ExamNet-Student-Setup-1.0.0.exe`
- **Student Portable EXE:** `ExamNet-Student-Portable-1.0.0.exe`

## 2. NSIS Configuration Verified (`desktop/package.json`)
- `oneClick: false` (allows choosing install directory)
- `createDesktopShortcut: true`
- `createStartMenuShortcut: true`
- `installerIcon`, `uninstallerIcon`, `installerHeaderIcon` set to `assets/ExamNet_Desktop_Icon.ico`
- Bundled `--onedir` sidecars copied to `resources/sidecars/` via `extraResources`.

## 3. Verification Status
- **Automated build & icon embedding:** Verified via `npm run pack:teacher` and `npm run pack:student` (`task-763`, exit code `0`).
- **Automated backend regression (`pytest`):** 12/12 passed (`task-763`).
- **Clean-machine physical GUI install test:** Pending interactive execution on a clean Windows PC (requires user to run `ExamNet-Teacher-Setup-1.0.0.exe` / `ExamNet-Student-Setup-1.0.0.exe` and verify Desktop/Start Menu shortcuts visually).
