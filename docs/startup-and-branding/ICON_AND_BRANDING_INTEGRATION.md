# Icon and Branding Integration — ExamNet

## 1. Logo Assets
- `desktop/assets/ExamNet_Desktop_Icon.png` (512×512 PNG — Midnight Navy rounded-square badge with Royal Blue graduation cap, golden tassel, open white book, and golden orbital swoosh).
- `desktop/assets/ExamNet_Desktop_Icon.ico` (Multi-resolution Windows `.ico` containing `16×16`, `24×24`, `32×32`, `48×48`, `64×64`, `128×128`, `256×256`).
- `desktop/public/ExamNet_Desktop_Icon.png` (bundled into Vite `dist/` for offline React UI rendering).

## 2. Integration Points
- **Electron Builder (`desktop/package.json`):** `win.icon`, `nsis.installerIcon`, `nsis.uninstallerIcon`, `nsis.installerHeaderIcon`, `createDesktopShortcut: true`, `createStartMenuShortcut: true`.
- **Electron Main (`desktop/electron/main.ts`):** `BrowserWindow` `icon` via `resolveIconPath()` and role-specific window titles (`ExamNet Teacher` / `ExamNet Student`).
- **React UI:** `StartupSplash.tsx`, `StudioShell.tsx` sidebar brand header, `StudentApp.tsx` header, and `App.tsx` role selector.

## 3. Verification
- Confirmed `electron-builder` logs no longer report `default Electron icon is used`; both `ExamNet Teacher.exe` and `ExamNet Student.exe` embed `ExamNet_Desktop_Icon.ico`.
