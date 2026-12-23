import { app, BrowserWindow, globalShortcut, ipcMain } from "electron";
import { ChildProcess, execFileSync, spawn } from "node:child_process";
import crypto from "node:crypto";
import net from "node:net";
import path from "node:path";

type Role = "teacher" | "student" | "selector";

let mainWindow: BrowserWindow | null = null;
let sidecarProc: ChildProcess | null = null;
let kioskActive = false;

const localApiToken = crypto.randomBytes(24).toString("hex");
let teacherApiPort = 18421;
let studentApiPort = 18422;

function findFreePort(preferred: number): Promise<number> {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", () => {
      const srv2 = net.createServer();
      srv2.unref();
      srv2.listen(0, "127.0.0.1", () => {
        const addr = srv2.address();
        const port = typeof addr === "object" && addr ? addr.port : preferred;
        srv2.close(() => resolve(port));
      });
    });
    srv.listen(preferred, "127.0.0.1", () => {
      srv.close(() => resolve(preferred));
    });
  });
}

function resolveInitialRole(): Role {
  const arg = process.argv.find((a) => a.startsWith("--role="));
  if (arg === "--role=teacher") return "teacher";
  if (arg === "--role=student") return "student";
  if (process.env.EXAMNET_ROLE === "teacher") return "teacher";
  if (process.env.EXAMNET_ROLE === "student") return "student";
  const pkgPath = path.join(app.getAppPath(), "package.json");
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const pkg = require(pkgPath);
    if (pkg.examnetRole === "teacher" || pkg.examnetRole === "student") {
      return pkg.examnetRole;
    }
  } catch {
    // ignore
  }
  return "selector";
}

let currentRole: Role = resolveInitialRole();

function stopSidecar(): void {
  if (sidecarProc && !sidecarProc.killed) {
    sidecarProc.kill();
    sidecarProc = null;
  }
}

async function startSidecar(role: "teacher" | "student"): Promise<void> {
  stopSidecar();
  if (role === "teacher") {
    teacherApiPort = await findFreePort(18421);
  } else {
    studentApiPort = await findFreePort(18422);
  }
  const isPackaged = app.isPackaged;
  const env = {
    ...process.env,
    EXAMNET_LOCAL_TOKEN: localApiToken,
    EXAMNET_TEACHER_API_PORT: String(teacherApiPort),
    EXAMNET_STUDENT_API_PORT: String(studentApiPort),
  };

  if (isPackaged) {
    const dirName = role === "teacher" ? "examnet-teacher-service" : "examnet-student-agent";
    const exeName = `${dirName}.exe`;
    // Clean up any orphaned sidecar from a previous session so port 9000 is always free
    try {
      execFileSync("taskkill", ["/F", "/IM", exeName], { stdio: "ignore", windowsHide: true });
    } catch {
      // ignore if not running
    }
    const exePath = path.join(process.resourcesPath, "sidecars", dirName, exeName);
    sidecarProc = spawn(exePath, [], { env, stdio: "ignore", windowsHide: true });
  } else {
    const repoRoot = path.resolve(app.getAppPath(), "..");
    const pythonExe = path.join(repoRoot, "backend", ".venv", "Scripts", "python.exe");
    const moduleName = role === "teacher" ? "examnet_teacher.api.app" : "examnet_student.api.app";
    sidecarProc = spawn(pythonExe, ["-m", moduleName], {
      cwd: path.join(repoRoot, "backend"),
      env: { ...env, PYTHONPATH: path.join(repoRoot, "backend") },
      stdio: "inherit",
      windowsHide: true,
    });
  }

  sidecarProc.on("exit", (code) => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("examnet:sidecar-exit", { role, code });
    }
  });
}

function setKioskMode(enabled: boolean): void {
  kioskActive = enabled;
  if (!mainWindow || mainWindow.isDestroyed()) return;

  if (enabled) {
    mainWindow.setMenuBarVisibility(false);
    mainWindow.setFullScreen(true);
    mainWindow.setAlwaysOnTop(true, "screen-saver");
  } else {
    mainWindow.setAlwaysOnTop(false);
    mainWindow.setFullScreen(false);
    mainWindow.setMenuBarVisibility(true);
  }
}

async function createWindow(): Promise<void> {
  if (currentRole === "teacher" || currentRole === "student") {
    await startSidecar(currentRole);
  }

  mainWindow = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 1080,
    minHeight: 700,
    title: "ExamNet — Offline Secure Quiz System",
    backgroundColor: "#F4F6FB",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  // Best-effort keyboard & focus lockdown while Student exam is active
  mainWindow.webContents.on("before-input-event", (event, input) => {
    if (!kioskActive) return;

    const key = input.key.toLowerCase();
    // Documented Teacher Exit shortcut: Ctrl+Shift+Q
    if (input.control && input.shift && key === "q") {
      event.preventDefault();
      mainWindow?.webContents.send("examnet:teacher-exit-requested");
      return;
    }

    const blocked =
      (input.alt && key === "f4") ||
      (input.control && ["w", "r", "c", "v", "x", "a", "p", "u"].includes(key)) ||
      (input.control && input.shift && ["i", "j", "c"].includes(key)) ||
      ["f5", "f11", "f12"].includes(key);

    if (blocked) {
      event.preventDefault();
      mainWindow?.webContents.send("examnet:violation-event", {
        type: "blocked_shortcut",
        detail: `${input.control ? "Ctrl+" : ""}${input.alt ? "Alt+" : ""}${input.shift ? "Shift+" : ""}${input.key}`,
      });
    }
  });

  mainWindow.on("blur", () => {
    if (kioskActive && mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("examnet:violation-event", {
        type: "window_blur",
        detail: "Application window lost focus during active exam",
      });
    }
  });

  mainWindow.on("close", (e) => {
    if (kioskActive) {
      e.preventDefault();
      mainWindow?.webContents.send("examnet:teacher-exit-requested");
    }
  });

  const devUrl = process.env.VITE_DEV_SERVER_URL;
  const distIndex = path.join(app.getAppPath(), "dist", "index.html");
  if (!app.isPackaged && devUrl) {
    mainWindow.loadURL(devUrl);
  } else {
    mainWindow.loadFile(distIndex);
  }
}

app.whenReady().then(() => {
  ipcMain.handle("examnet:get-bootstrap", () => ({
    role: currentRole,
    token: localApiToken,
    teacherApiUrl: `http://127.0.0.1:${teacherApiPort}`,
    studentApiUrl: `http://127.0.0.1:${studentApiPort}`,
    isPackaged: app.isPackaged,
  }));

  ipcMain.handle("examnet:select-role", async (_ev, role: "teacher" | "student") => {
    currentRole = role;
    await startSidecar(role);
    return {
      role,
      teacherApiUrl: `http://127.0.0.1:${teacherApiPort}`,
      studentApiUrl: `http://127.0.0.1:${studentApiPort}`,
    };
  });

  ipcMain.handle("examnet:set-kiosk", (_ev, enabled: boolean) => {
    setKioskMode(Boolean(enabled));
    return { kioskActive };
  });

  ipcMain.handle("examnet:teacher-exit-confirm", () => {
    setKioskMode(false);
    stopSidecar();
    app.exit(0);
  });

  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
  stopSidecar();
});

app.on("window-all-closed", () => {
  stopSidecar();
  if (process.platform !== "darwin") app.quit();
});
