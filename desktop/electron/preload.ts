import { contextBridge, ipcRenderer } from "electron";

export interface ExamNetBootstrap {
  role: "teacher" | "student" | "selector";
  token: string;
  teacherApiUrl: string;
  studentApiUrl: string;
  isPackaged: boolean;
  sidecarReady: boolean;
  timings: Record<string, number>;
}

contextBridge.exposeInMainWorld("examnet", {
  getBootstrap: (): Promise<ExamNetBootstrap> => ipcRenderer.invoke("examnet:get-bootstrap"),
  selectRole: (role: "teacher" | "student"): Promise<{ role: string }> =>
    ipcRenderer.invoke("examnet:select-role", role),
  setKioskMode: (enabled: boolean): Promise<{ kioskActive: boolean }> =>
    ipcRenderer.invoke("examnet:set-kiosk", enabled),
  confirmTeacherExit: (): Promise<void> => ipcRenderer.invoke("examnet:teacher-exit-confirm"),
  onStartupStage: (
    cb: (data: { stage: string; detail: string; ready: boolean; timings: Record<string, number> }) => void
  ) => {
    const listener = (
      _e: unknown,
      data: { stage: string; detail: string; ready: boolean; timings: Record<string, number> }
    ) => cb(data);
    ipcRenderer.on("examnet:startup-stage", listener);
    return () => ipcRenderer.removeListener("examnet:startup-stage", listener);
  },
  onViolationEvent: (cb: (data: { type: string; detail: string }) => void) => {
    const listener = (_e: unknown, data: { type: string; detail: string }) => cb(data);
    ipcRenderer.on("examnet:violation-event", listener);
    return () => ipcRenderer.removeListener("examnet:violation-event", listener);
  },
  onTeacherExitRequested: (cb: () => void) => {
    const listener = () => cb();
    ipcRenderer.on("examnet:teacher-exit-requested", listener);
    return () => ipcRenderer.removeListener("examnet:teacher-exit-requested", listener);
  },
  onSidecarExit: (cb: (data: { role: string; code: number | null }) => void) => {
    const listener = (_e: unknown, data: { role: string; code: number | null }) => cb(data);
    ipcRenderer.on("examnet:sidecar-exit", listener);
    return () => ipcRenderer.removeListener("examnet:sidecar-exit", listener);
  },
});
