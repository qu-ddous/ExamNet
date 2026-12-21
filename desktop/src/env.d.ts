/// <reference types="vite/client" />

import type { BootstrapInfo } from "./types/examnet";

interface ExamNetBridge {
  getBootstrap: () => Promise<BootstrapInfo>;
  selectRole: (role: "teacher" | "student") => Promise<{ role: string }>;
  setKioskMode: (enabled: boolean) => Promise<{ kioskActive: boolean }>;
  confirmTeacherExit: () => Promise<void>;
  onViolationEvent: (cb: (data: { type: string; detail: string }) => void) => () => void;
  onTeacherExitRequested: (cb: () => void) => () => void;
  onSidecarExit: (cb: (data: { role: string; code: number | null }) => void) => () => void;
}

declare global {
  interface Window {
    examnet?: ExamNetBridge;
  }
}

export {};
