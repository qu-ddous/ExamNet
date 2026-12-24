/// <reference types="vite/client" />

import type { BootstrapInfo } from "./types/examnet";

interface ExamNetBridge {
  getBootstrap: () => Promise<BootstrapInfo & { sidecarReady?: boolean; timings?: Record<string, number> }>;
  selectRole: (role: "teacher" | "student") => Promise<{ role: string; teacherApiUrl?: string; studentApiUrl?: string }>;
  setKioskMode: (enabled: boolean) => Promise<{ kioskActive: boolean }>;
  confirmTeacherExit: () => Promise<void>;
  onStartupStage: (
    cb: (data: { stage: string; detail: string; ready: boolean; timings: Record<string, number> }) => void
  ) => () => void;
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
