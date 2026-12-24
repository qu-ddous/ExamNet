import React, { useEffect, useState } from "react";
import { GraduationCap, Server } from "lucide-react";
import { StartupSplash } from "./components/StartupSplash";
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
  const [ready, setReady] = useState(false);
  const [stage, setStage] = useState("Starting ExamNet...");
  const [detail, setDetail] = useState("Initializing application window...");

  useEffect(() => {
    let unsub: (() => void) | undefined;
    const init = async () => {
      if (window.examnet) {
        unsub = window.examnet.onStartupStage((ev) => {
          setStage(ev.stage);
          setDetail(ev.detail);
          if (ev.ready) {
            window.examnet?.getBootstrap().then((b) => {
              teacherApi.configure(b.teacherApiUrl, b.token);
              studentApi.configure(b.studentApiUrl, b.token);
              setReady(true);
            });
          }
        });
        const boot = await window.examnet.getBootstrap();
        teacherApi.configure(boot.teacherApiUrl, boot.token);
        studentApi.configure(boot.studentApiUrl, boot.token);
        setRole(boot.role);
        if (boot.role === "selector" || boot.sidecarReady) {
          setReady(true);
        } else {
          setStage("Starting Local Services...");
          setDetail("Preparing local database and LAN bridge...");
        }
      } else {
        const params = new URLSearchParams(window.location.search);
        const r = params.get("role");
        setRole(r === "teacher" || r === "student" ? r : "selector");
        setReady(true);
      }
    };
    init();
    return () => unsub?.();
  }, []);

  const chooseRole = async (chosen: "teacher" | "student") => {
    setRole(chosen);
    if (window.examnet) {
      setReady(false);
      setStage("Starting Local Services...");
      setDetail(`Launching ExamNet ${chosen} service...`);
      await window.examnet.selectRole(chosen);
      const boot = await window.examnet.getBootstrap();
      teacherApi.configure(boot.teacherApiUrl, boot.token);
      studentApi.configure(boot.studentApiUrl, boot.token);
      setReady(true);
    }
  };

  if (!role || (!ready && role !== "selector")) {
    return <StartupSplash stage={stage} detail={detail} />;
  }

  if (role === "teacher") return <ErrorBoundary><TeacherApp /></ErrorBoundary>;
  if (role === "student") return <ErrorBoundary><StudentApp /></ErrorBoundary>;

  return (
    <div className="min-h-screen bg-[#131B2E] flex items-center justify-center p-6">
      <div className="max-w-2xl w-full space-y-6 text-center">
        <div className="flex justify-center">
          <img
            src="./ExamNet_Desktop_Icon.png"
            alt="ExamNet Logo"
            className="h-20 w-20 rounded-2xl shadow-2xl object-contain"
          />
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
