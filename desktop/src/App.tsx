import React, { useEffect, useState } from "react";
import { GraduationCap, Server, ShieldCheck } from "lucide-react";
import { studentApi, teacherApi } from "./services/api";
import { TeacherApp } from "./pages/teacher/TeacherApp";
import { StudentApp } from "./pages/student/StudentApp";
import type { AppRole } from "./types/examnet";

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { error: Error | null }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen bg-[#131B2E] text-white flex items-center justify-center p-6">
          <div className="bg-white text-slate-900 rounded-2xl p-6 max-w-lg w-full space-y-3 shadow-2xl">
            <h2 className="font-bold text-base text-rose-700">UI Runtime Error</h2>
            <pre className="text-xs bg-slate-100 p-3 rounded-xl overflow-auto text-rose-800">
              {this.state.error.message}
            </pre>
            <button
              onClick={() => window.location.reload()}
              className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold"
            >
              Reload
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export const App: React.FC = () => {
  const [role, setRole] = useState<AppRole | null>(null);

  useEffect(() => {
    const init = async () => {
      if (window.examnet) {
        const boot = await window.examnet.getBootstrap();
        teacherApi.configure(boot.teacherApiUrl, boot.token);
        studentApi.configure(boot.studentApiUrl, boot.token);
        setRole(boot.role);
      } else {
        // Browser-only dev fallback
        const params = new URLSearchParams(window.location.search);
        const r = params.get("role");
        setRole(r === "teacher" || r === "student" ? r : "selector");
      }
    };
    init();
  }, []);

  const chooseRole = async (chosen: "teacher" | "student") => {
    if (window.examnet) {
      await window.examnet.selectRole(chosen);
      const boot = await window.examnet.getBootstrap();
      teacherApi.configure(boot.teacherApiUrl, boot.token);
      studentApi.configure(boot.studentApiUrl, boot.token);
    }
    setRole(chosen);
  };

  if (!role) {
    return (
      <div className="h-screen flex items-center justify-center bg-[#131B2E] text-white text-sm">
        Initializing ExamNet...
      </div>
    );
  }

  if (role === "teacher") return <ErrorBoundary><TeacherApp /></ErrorBoundary>;
  if (role === "student") return <ErrorBoundary><StudentApp /></ErrorBoundary>;

  return (
    <div className="min-h-screen bg-[#131B2E] flex items-center justify-center p-6">
      <div className="max-w-2xl w-full space-y-6 text-center">
        <div className="inline-flex items-center gap-3 px-4 py-2 rounded-2xl bg-white/10 text-indigo-300 text-xs font-semibold">
          <ShieldCheck className="h-4 w-4" />
          <span>ExamNet • Offline Multi-Client Secure Quiz System</span>
        </div>
        <h1 className="text-3xl font-bold text-white tracking-tight">Select Station Role</h1>
        <p className="text-sm text-slate-300 max-w-lg mx-auto">
          Run the Teacher Station on the invigilator host computer, or launch the Student Client on candidate PCs over the local LAN.
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-5 pt-2 text-left">
          <button
            onClick={() => chooseRole("teacher")}
            className="p-6 rounded-2xl bg-white hover:bg-slate-50 transition shadow-xl space-y-3 group"
          >
            <div className="h-12 w-12 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-lg shadow-indigo-500/30">
              <Server className="h-6 w-6" />
            </div>
            <div className="font-bold text-base text-slate-900 group-hover:text-indigo-700">
              Teacher / Server Station
            </div>
            <p className="text-xs text-slate-500">
              Import Excel question banks, host the multithreaded TCP exam server, monitor candidates live, and export graded results.
            </p>
          </button>

          <button
            onClick={() => chooseRole("student")}
            className="p-6 rounded-2xl bg-white hover:bg-slate-50 transition shadow-xl space-y-3 group"
          >
            <div className="h-12 w-12 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-lg shadow-blue-500/30">
              <GraduationCap className="h-6 w-6" />
            </div>
            <div className="font-bold text-base text-slate-900 group-hover:text-blue-700">
              Student / Candidate Client
            </div>
            <p className="text-xs text-slate-500">
              Discover or connect to the Teacher host, register with your roll number, and take the randomized MCQ exam.
            </p>
          </button>
        </div>
      </div>
    </div>
  );
};

export default App;
