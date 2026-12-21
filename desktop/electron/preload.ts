import { contextBridge, ipcRenderer } from "electron";

export interface ExamNetBootstrap {
  role: "teacher" | "student" | "selector";
  token: string;
  teacherApiUrl: string;
  studentApiUrl: string;
  isPackaged: boolean;
}

contextBridge.exposeInMainWorld("examnet", {
  getBootstrap: (): Promise<ExamNetBootstrap> => ipcRenderer.invoke("examnet:get-bootstrap"),
  selectRole: (role: "teacher" | "student"): Promise<{ role: string }> =>
    ipcRenderer.invoke("examnet:select-role", role),
  setKioskMode: (enabled: boolean): Promise<{ kioskActive: boolean }> =>
    ipcRenderer.invoke("examnet:set-kiosk", enabled),
  confirmTeacherExit: (): Promise<void> => ipcRenderer.invoke("examnet:teacher-exit-confirm"),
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
