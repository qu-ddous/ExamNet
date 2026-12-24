import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Lock,
  Network,
  Radio,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Wifi,
  WifiOff,
} from "lucide-react";
import { studentApi } from "../../services/api";
import type { DiscoveredHost, StudentRuntimeState } from "../../types/examnet";

function formatClock(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

export const StudentApp: React.FC = () => {
  const [state, setState] = useState<StudentRuntimeState | null>(null);
  const [hostIp, setHostIp] = useState("127.0.0.1");
  const [tcpPort, setTcpPort] = useState(9000);
  const [name, setName] = useState("");
  const [rollNumber, setRollNumber] = useState("");
  const [discovered, setDiscovered] = useState<DiscoveredHost[]>([]);
  const [scanning, setScanning] = useState(false);
  const [diagResult, setDiagResult] = useState<string | null>(null);
  const [popupModal, setPopupModal] = useState<{
    type: "success" | "error";
    title: string;
    message: string;
  } | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Exam UI state
  const [currentIdx, setCurrentIdx] = useState(0);
  const [flaggedIds, setFlaggedIds] = useState<Record<string, boolean>>({});
  const [confirmSubmitOpen, setConfirmSubmitOpen] = useState(false);
  const [violationBanner, setViolationBanner] = useState<string | null>(null);
  const [localRemaining, setLocalRemaining] = useState(0);

  // Teacher Exit Modal & Live Console
  const [exitModalOpen, setExitModalOpen] = useState(false);
  const [exitPin, setExitPin] = useState("");
  const [exitError, setExitError] = useState<string | null>(null);
  const [consoleOpen, setConsoleOpen] = useState(false);
  const [consoleLogs, setConsoleLogs] = useState<string[]>([]);

  const pushLog = (msg: string) => {
    const line = `[${new Date().toLocaleTimeString()}] ${msg}`;
    setConsoleLogs((prev) => [line, ...prev].slice(0, 60));
  };

  const fetchState = async () => {
    try {
      const s = await studentApi.getState();
      setState(s);
    } catch {
      // sidecar booting
    }
  };

  useEffect(() => {
    fetchState();
    let ws: WebSocket | null = null;
    let closed = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const openWs = () => {
      if (closed) return;
      ws = studentApi.connectWs((newState) => {
        setState(newState);
        pushLog(`WS state: conn=${newState.connection_state} session=${newState.session_status}`);
      });
      ws.onclose = () => {
        if (!closed) {
          reconnectTimer = setTimeout(openWs, 500);
        }
      };
    };
    openWs();

    const poll = setInterval(fetchState, 1000);

    const unsubViolation = window.examnet?.onViolationEvent(async (ev) => {
      pushLog(`VIOLATION detected: ${ev.type} (${ev.detail})`);
      setViolationBanner(`Proctoring notice: ${ev.type} (${ev.detail})`);
      const updated = await studentApi.reportViolation(ev.type, { detail: ev.detail }).catch(() => null);
      if (updated) {
        setState(updated);
        pushLog(`VIOLATION reported -> session=${updated.session_status}`);
      }
    });

    const unsubExit = window.examnet?.onTeacherExitRequested(() => {
      setExitModalOpen(true);
    });

    return () => {
      closed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
      clearInterval(poll);
      unsubViolation?.();
      unsubExit?.();
    };
  }, []);

  // Sync kiosk mode with active or paused exam state
  useEffect(() => {
    const active = state?.session_status === "active" || state?.session_status === "paused_violation";
    window.examnet?.setKioskMode(Boolean(active));
  }, [state?.session_status]);

  const syncRef = useRef<{ remaining: number; atMs: number }>({ remaining: 0, atMs: Date.now() });

  useEffect(() => {
    if (state?.session_status === "active" && typeof state.remaining_seconds === "number") {
      syncRef.current = { remaining: state.remaining_seconds, atMs: Date.now() };
      setLocalRemaining(state.remaining_seconds);
    }
  }, [state?.remaining_seconds, state?.session_status]);

  // Smooth 1-second countdown using ref (immune to PC clock differences & re-render resets)
  useEffect(() => {
    if (state?.session_status !== "active") return;
    const t = setInterval(() => {
      const elapsedSec = Math.floor((Date.now() - syncRef.current.atMs) / 1000);
      const sec = Math.max(0, syncRef.current.remaining - elapsedSec);
      setLocalRemaining(sec);
      if (sec === 0 && syncRef.current.remaining > 0 && state.submission_status === "none") {
        studentApi.submit(true, "timer_expired").then(setState).catch(() => {});
      }
    }, 500);
    return () => clearInterval(t);
  }, [state?.session_status, state?.submission_status]);

  const handleDiscover = async () => {
    setScanning(true);
    setDiagResult(null);
    try {
      const res = await studentApi.discover();
      setDiscovered(res.hosts);
      if (res.hosts.length > 0) {
        setHostIp(res.hosts[0].host_ip);
        setTcpPort(res.hosts[0].tcp_port);
        setDiagResult(`Found ${res.hosts.length} ExamNet Teacher host(s) on LAN.`);
      } else {
        setDiagResult("No UDP discovery responses received. Enter Teacher IP and Port manually.");
      }
    } catch {
      setDiagResult("Discovery failed. Enter Teacher IP and Port manually.");
    } finally {
      setScanning(false);
    }
  };

  const handleTestConnection = async () => {
    setDiagResult("Testing connection...");
    try {
      const res = await studentApi.testConnection(hostIp, tcpPort);
      if (res.reachable) {
        setDiagResult(`Connected to ${hostIp}:${tcpPort}`);
        setPopupModal({
          type: "success",
          title: "Connected Successfully!",
          message: `Teacher server at ${hostIp}:${tcpPort} is online and ready for registration.`,
        });
      } else {
        const errMsg = res.error || "Check Teacher IP, port, or Windows Firewall.";
        setDiagResult(`Unreachable: ${errMsg}`);
        setPopupModal({
          type: "error",
          title: "Connection Failed",
          message: `Could not reach Teacher server at ${hostIp}:${tcpPort}. Make sure Teacher App is open on the same Wi-Fi/LAN.`,
        });
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Connection test failed";
      setDiagResult(msg);
      setPopupModal({ type: "error", title: "Connection Error", message: msg });
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setBusy(true);
    try {
      const st = await studentApi.register(hostIp, tcpPort, name, rollNumber);
      setState(st);
    } catch (err: unknown) {
      const raw = err instanceof Error ? err.message : "Registration failed";
      let friendly = raw;
      if (raw.includes("EXAM_NOT_OPEN")) {
        friendly = "Exam has not been created or opened for registration by the Teacher yet. Please wait for your Teacher to open registration.";
      } else if (raw.includes("DUPLICATE_ROLL_NUMBER")) {
        friendly = "This Roll Number is already registered for the current exam.";
      } else if (raw.includes("10061") || raw.toLowerCase().includes("refused")) {
        friendly = "Teacher server is not reachable. Check IP/Port or ask Teacher to start the server.";
      }
      setFormError(friendly);
      setPopupModal({
        type: "error",
        title: "Cannot Enter Waiting Room",
        message: friendly,
      });
    } finally {
      setBusy(false);
    }
  };

  const handleSelectOption = async (questionId: string, optionId: string | null) => {
    const expl = state?.local_explanations?.[questionId] ?? "";
    const updated = await studentApi.selectAnswer(questionId, optionId, expl, currentIdx);
    setState(updated);
  };

  const handleExplanationChange = async (questionId: string, text: string) => {
    if (state) {
      setState({
        ...state,
        local_explanations: { ...state.local_explanations, [questionId]: text },
      });
    }
    const sel = state?.local_answers?.[questionId] ?? null;
    const updated = await studentApi.selectAnswer(questionId, sel, text, currentIdx);
    setState(updated);
  };

  const navigateToQuestion = async (newIdx: number) => {
    setCurrentIdx(newIdx);
    if (state?.quiz?.questions[newIdx]) {
      const q = state.quiz.questions[newIdx];
      const sel = state.local_answers?.[q.question_id] ?? null;
      const expl = state.local_explanations?.[q.question_id] ?? "";
      const updated = await studentApi.selectAnswer(q.question_id, sel, expl, newIdx);
      setState(updated);
    }
  };

  const handleConfirmSubmit = async () => {
    setConfirmSubmitOpen(false);
    setBusy(true);
    try {
      const updated = await studentApi.submit(false);
      setState(updated);
    } catch (err: unknown) {
      setFormError(err instanceof Error ? err.message : "Submission error");
    } finally {
      setBusy(false);
    }
  };

  const handleTeacherExitSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setExitError(null);
    try {
      await studentApi.verifyTeacherExit(exitPin);
      await window.examnet?.confirmTeacherExit();
    } catch {
      setExitError("Invalid Teacher Exit PIN.");
    }
  };

  // S06: Submission / Completion Receipt + Result & Answer Review
  if (
    state &&
    (state.session_status === "submitted" ||
      state.session_status === "auto_submitted" ||
      state.session_status === "rejected" ||
      state.submission_status === "accepted")
  ) {
    const res = state.submission_result as Record<string, unknown> | null;
    const review = (res?.review as Array<Record<string, unknown>> | undefined) ?? [];

    return (
      <div className="min-h-screen bg-[#F4F6FB] flex flex-col">
        <header className="h-14 bg-[#131B2E] text-white px-6 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2 font-bold text-sm">
            <ShieldCheck className="h-5 w-5 text-indigo-400" />
            <span>ExamNet Candidate Result</span>
          </div>
          <button
            onClick={() => setExitModalOpen(true)}
            className="text-xs px-3 py-1.5 rounded-lg bg-white/10 hover:bg-white/20"
          >
            Exit Application
          </button>
        </header>
        <div className="flex-1 overflow-y-auto p-6">
          <div className="max-w-3xl mx-auto space-y-6">
            <div className="bg-white rounded-2xl border border-slate-200 shadow-card p-6 text-center space-y-4">
              <div
                className={`h-14 w-14 rounded-2xl flex items-center justify-center mx-auto ${
                  state.session_status === "rejected"
                    ? "bg-rose-100 text-rose-600"
                    : "bg-emerald-100 text-emerald-600"
                }`}
              >
                {state.session_status === "rejected" ? (
                  <AlertTriangle className="h-8 w-8" />
                ) : (
                  <CheckCircle2 className="h-8 w-8" />
                )}
              </div>
              <h1 className="text-xl font-bold text-slate-900">
                {state.session_status === "rejected"
                  ? "Exam Ended by Invigilator"
                  : state.session_status === "auto_submitted"
                  ? "Exam Auto-Submitted (Time Expired)"
                  : "Submission Confirmed"}
              </h1>
              <p className="text-xs text-slate-600">
                <strong>{state.exam_title}</strong> • {state.student_name} ({state.roll_number})
              </p>

              {res && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 text-xs">
                  <div className="p-3 rounded-xl bg-indigo-50 border border-indigo-200">
                    <div className="text-indigo-700">Total Score</div>
                    <div className="text-xl font-bold text-indigo-900">
                      {String(res.score ?? 0)} / {String(res.total_marks ?? 0)}
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200">
                    <div className="text-emerald-700">Correct</div>
                    <div className="text-xl font-bold text-emerald-900">{String(res.correct_count ?? 0)}</div>
                  </div>
                  <div className="p-3 rounded-xl bg-rose-50 border border-rose-200">
                    <div className="text-rose-700">Incorrect</div>
                    <div className="text-xl font-bold text-rose-900">{String(res.incorrect_count ?? 0)}</div>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                    <div className="text-slate-600">Unanswered</div>
                    <div className="text-xl font-bold text-slate-900">{String(res.unanswered_count ?? 0)}</div>
                  </div>
                </div>
              )}
            </div>

            {review.length > 0 && (
              <div className="bg-white rounded-2xl border border-slate-200 shadow-card p-6 space-y-4">
                <h2 className="font-bold text-sm text-slate-900">Answer Review</h2>
                <div className="space-y-3">
                  {review.map((item, idx) => (
                    <div key={idx} className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2 text-xs">
                      <div className="flex items-start justify-between gap-2">
                        <div className="font-semibold text-slate-900">
                          {idx + 1}. {String(item.question_text)}
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[11px] font-bold shrink-0 ${
                            item.is_correct ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-800"
                          }`}
                        >
                          {item.is_correct ? "Correct" : "Incorrect"}
                        </span>
                      </div>
                      <div className="text-slate-700">
                        <strong>Your Answer:</strong>{" "}
                        <span className={item.is_correct ? "text-emerald-700 font-semibold" : "text-rose-700 font-semibold"}>
                          {item.selected_option_text ? String(item.selected_option_text) : "Not Answered"}
                        </span>
                      </div>
                      <div className="text-emerald-800">
                        <strong>Correct Answer:</strong> {String(item.correct_option_text)}
                      </div>
                      {Boolean(res?.require_explanation) && (
                        <div className="text-[11px] text-slate-600">
                          <strong>Explanation ({String(item.explanation_words ?? 0)} words):</strong>{" "}
                          {item.explanation_valid ? (
                            <span className="text-emerald-700 font-semibold">Valid</span>
                          ) : (
                            <span className="text-rose-600 font-semibold">
                              Insufficient (min {String(res?.min_explanation_words ?? 20)} words required)
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
        {/* Violation Pause Freeze Overlay */}
        {state.session_status === "paused_violation" && (
          <div className="fixed inset-0 z-40 bg-slate-950/85 backdrop-blur-sm flex items-center justify-center p-6">
            <div className="bg-white rounded-2xl max-w-md w-full p-7 text-center space-y-4 shadow-2xl border border-rose-200">
              <div className="h-14 w-14 rounded-2xl bg-rose-100 text-rose-600 flex items-center justify-center mx-auto">
                <ShieldAlert className="h-8 w-8" />
              </div>
              <h3 className="font-bold text-lg text-slate-900">Exam Paused — Violation Detected</h3>
              <p className="text-xs text-slate-600">
                Your exam has been paused and reported to the invigilator. You cannot continue until the Teacher approves resumption.
              </p>
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-900 font-semibold">
                Reason: {state.pause_reason || "Proctoring violation"}
              </div>
              <div className="text-[11px] text-slate-500 flex items-center justify-center gap-2">
                <RefreshCw className="h-3.5 w-3.5 animate-spin text-indigo-600" />
                Waiting for Teacher decision...
              </div>
            </div>
          </div>
        )}

        {exitModalOpen && (
          <TeacherExitModal
            pin={exitPin}
            setPin={setExitPin}
            error={exitError}
            onClose={() => setExitModalOpen(false)}
            onSubmit={handleTeacherExitSubmit}
          />
        )}
        {consoleOpen && (
          <div className="fixed bottom-3 right-3 z-50 w-96 max-h-60 bg-slate-950 text-emerald-300 font-mono text-[11px] rounded-xl shadow-2xl border border-slate-700 p-3 overflow-y-auto">
            <div className="flex justify-between items-center text-white font-bold mb-2">
              <span>Student Live Console</span>
              <button onClick={() => setConsoleOpen(false)}>✕</button>
            </div>
            {consoleLogs.map((l, i) => (
              <div key={i} className="truncate">{l}</div>
            ))}
          </div>
        )}
      </div>
    );
  }

  // S04: Active Exam Interface (or Paused due to Violation)
  if (state && (state.session_status === "active" || state.session_status === "paused_violation") && state.quiz) {
    const questions = state.quiz.questions;
    const currentQ = questions[currentIdx] ?? questions[0];
    const selectedOpt = state.local_answers[currentQ.question_id] ?? null;
    const currentExpl = state.local_explanations?.[currentQ.question_id] ?? "";
    const currentExplWords = currentExpl.trim() ? currentExpl.trim().split(/\s+/).length : 0;
    const answeredCount = Object.values(state.local_answers).filter(Boolean).length;

    return (
      <div className="h-screen flex flex-col bg-[#F4F6FB] overflow-hidden">
        {/* Top Midnight Navy Exam Bar */}
        <header className="h-14 bg-[#131B2E] text-white px-6 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-3">
            <div className="h-8 w-8 rounded-lg bg-indigo-600 flex items-center justify-center">
              <Lock className="h-4 w-4" />
            </div>
            <div>
              <div className="font-bold text-sm">{state.quiz.exam_title}</div>
              <div className="text-[11px] text-slate-300">
                {state.student_name} ({state.roll_number})
              </div>
            </div>
          </div>

          <div className="flex items-center gap-4">
            {/* Connection State */}
            <div
              className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold ${
                state.connection_state === "connected"
                  ? "bg-emerald-500/20 text-emerald-300"
                  : "bg-amber-500/20 text-amber-300"
              }`}
            >
              {state.connection_state === "connected" ? (
                <Wifi className="h-3.5 w-3.5" />
              ) : (
                <WifiOff className="h-3.5 w-3.5" />
              )}
              <span>{state.connection_state === "connected" ? "Connected" : "Reconnecting..."}</span>
            </div>

            {/* Violation Status */}
            <div
              className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold ${
                state.violation_count > 0 ? "bg-rose-500/20 text-rose-300" : "bg-white/10 text-slate-200"
              }`}
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              <span>
                {state.violation_count > 0 ? `Violations: ${state.violation_count}` : "Proctoring: Active"}
              </span>
            </div>

            {/* Server-Synchronized Countdown */}
            <div
              className={`flex items-center gap-2 px-3.5 py-1 rounded-xl font-mono text-base font-bold ${
                localRemaining <= 60 ? "bg-rose-600 text-white" : "bg-indigo-600 text-white"
              }`}
            >
              <Clock className="h-4 w-4" />
              <span>{formatClock(localRemaining)}</span>
            </div>

            <button
              onClick={() => setExitModalOpen(true)}
              className="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 text-[11px] text-slate-300"
              title="Documented Teacher Exit (Ctrl+Shift+Q)"
            >
              Teacher Exit
            </button>
            <button
              onClick={() => setConsoleOpen((v) => !v)}
              className="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 text-[11px] text-slate-300"
            >
              Console
            </button>
          </div>
        </header>

        {/* S05 / S07 Banners */}
        {state.connection_state === "reconnecting" && (
          <div className="bg-amber-50 border-b border-amber-200 px-6 py-2 text-xs text-amber-900 font-medium flex items-center gap-2">
            <WifiOff className="h-4 w-4 text-amber-600" />
            Connection lost. Your current selections are held locally (not yet server-confirmed) while reconnecting...
          </div>
        )}
        {(state.submission_status === "pending_confirmation" || state.submission_status === "rejected") && (
          <div className="bg-rose-50 border-b border-rose-200 px-6 py-2 text-xs text-rose-900 font-medium flex items-center justify-between">
            <span>
              Submission not yet confirmed by Teacher server ({state.last_error || state.submission_status}).
            </span>
            <button
              onClick={handleConfirmSubmit}
              className="px-3 py-1 rounded-lg bg-rose-600 text-white font-semibold"
            >
              Retry Submit
            </button>
          </div>
        )}
        {violationBanner && (
          <div className="bg-rose-50 border-b border-rose-200 px-6 py-2 text-xs text-rose-900 font-medium flex items-center justify-between">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-rose-600" />
              <span>
                {violationBanner}
                {state.violation_threshold > 0
                  ? ` — Reaching ${state.violation_threshold} violations triggers automatic submission.`
                  : " — Recorded for invigilator review."}
              </span>
            </div>
            <button onClick={() => setViolationBanner(null)} className="text-rose-700 font-bold">
              Dismiss
            </button>
          </div>
        )}

        {/* Main Exam Split */}
        <div className="flex-1 flex overflow-hidden p-6 gap-6">
          {/* Question Card */}
          <div className="flex-1 bg-white rounded-2xl border border-slate-200 shadow-card p-6 flex flex-col justify-between overflow-y-auto">
            <div className="space-y-6">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <span className="text-xs font-bold uppercase tracking-wider text-indigo-600">
                  Question {currentIdx + 1} of {questions.length}
                </span>
                <span className="text-[11px] text-slate-500">
                  {selectedOpt ? "Selected locally (pending final submit)" : "Unanswered"}
                </span>
              </div>

              <h2 className="text-lg font-semibold text-slate-900 leading-relaxed">
                {currentQ.question_text}
              </h2>

              <div className="space-y-3">
                {currentQ.options.map((opt, idx) => {
                  const chosen = selectedOpt === opt.option_id;
                  const letter = String.fromCharCode(65 + idx);
                  return (
                    <button
                      key={opt.option_id}
                      onClick={() => handleSelectOption(currentQ.question_id, opt.option_id)}
                      className={`w-full text-left p-4 rounded-xl border transition flex items-center gap-3 ${
                        chosen
                          ? "border-indigo-600 bg-indigo-50/70 ring-2 ring-indigo-500/20"
                          : "border-slate-200 hover:border-slate-300 hover:bg-slate-50"
                      }`}
                    >
                      <span
                        className={`h-7 w-7 rounded-lg flex items-center justify-center text-xs font-bold shrink-0 ${
                          chosen ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {letter}
                      </span>
                      <span className="text-sm text-slate-800">{opt.option_text}</span>
                    </button>
                  );
                })}
              </div>

              {state.quiz.require_explanation && (
                <div className="pt-2 space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label className="font-semibold text-slate-700">
                      Written Explanation (Required for full marks)
                    </label>
                    <span
                      className={`font-semibold ${
                        currentExplWords >= state.quiz.min_explanation_words
                          ? "text-emerald-700"
                          : "text-amber-700"
                      }`}
                    >
                      {currentExplWords} / {state.quiz.min_explanation_words} words
                    </span>
                  </div>
                  <textarea
                    rows={3}
                    value={currentExpl}
                    onChange={(e) => handleExplanationChange(currentQ.question_id, e.target.value)}
                    placeholder={`Write at least ${state.quiz.min_explanation_words} words explaining your answer...`}
                    className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
              )}
            </div>

            <div className="pt-6 border-t border-slate-100 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <button
                  disabled={currentIdx === 0}
                  onClick={() => navigateToQuestion(Math.max(0, currentIdx - 1))}
                  className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  disabled={!selectedOpt}
                  onClick={() => handleSelectOption(currentQ.question_id, null)}
                  className="px-3 py-2 rounded-xl text-xs text-slate-500 hover:bg-slate-100 disabled:opacity-40"
                >
                  Clear Selection
                </button>
                <button
                  onClick={() =>
                    setFlaggedIds((prev) => ({ ...prev, [currentQ.question_id]: !prev[currentQ.question_id] }))
                  }
                  className={`px-3 py-2 rounded-xl text-xs font-semibold border ${
                    flaggedIds[currentQ.question_id]
                      ? "bg-amber-50 border-amber-300 text-amber-800"
                      : "border-slate-200 text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {flaggedIds[currentQ.question_id] ? "Flagged" : "Flag for Review"}
                </button>
              </div>

              <div className="flex items-center gap-2">
                {currentIdx < questions.length - 1 ? (
                  <button
                    onClick={() => navigateToQuestion(Math.min(questions.length - 1, currentIdx + 1))}
                    className="px-5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold"
                  >
                    Next Question
                  </button>
                ) : (
                  <button
                    onClick={() => setConfirmSubmitOpen(true)}
                    className="px-5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold flex items-center gap-1.5"
                  >
                    <Send className="h-3.5 w-3.5" />
                    Submit Exam
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Right Question Palette */}
          <aside className="w-72 bg-white rounded-2xl border border-slate-200 shadow-card p-5 flex flex-col justify-between shrink-0">
            <div className="space-y-4">
              <div className="text-xs font-bold text-slate-900">Question Palette</div>
              <div className="grid grid-cols-5 gap-2">
                {questions.map((q, idx) => {
                  const answered = Boolean(state.local_answers[q.question_id]);
                  const flagged = Boolean(flaggedIds[q.question_id]);
                  const current = idx === currentIdx;
                  return (
                    <button
                      key={q.question_id}
                      onClick={() => navigateToQuestion(idx)}
                      className={`h-9 rounded-lg text-xs font-bold transition relative ${
                        current
                          ? "bg-indigo-600 text-white ring-2 ring-indigo-300"
                          : flagged
                          ? "bg-amber-100 text-amber-900 border border-amber-300"
                          : answered
                          ? "bg-emerald-100 text-emerald-800 border border-emerald-300"
                          : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                      }`}
                    >
                      {idx + 1}
                    </button>
                  );
                })}
              </div>
              <div className="text-xs text-slate-500 pt-2">
                Answered: <strong>{answeredCount}</strong> / {questions.length}
              </div>
            </div>

            <button
              disabled={busy}
              onClick={() => setConfirmSubmitOpen(true)}
              className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm"
            >
              Finish &amp; Submit
            </button>
          </aside>
        </div>

        {/* Submit Confirmation Modal */}
        {confirmSubmitOpen && (
          <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-sm w-full p-6 space-y-4 shadow-2xl">
              <h3 className="font-bold text-base text-slate-900">Confirm Final Submission</h3>
              <p className="text-xs text-slate-600">
                You have answered <strong>{answeredCount}</strong> of <strong>{questions.length}</strong> questions.
                Once submitted, answers cannot be changed.
              </p>
              <div className="flex justify-end gap-2">
                <button
                  onClick={() => setConfirmSubmitOpen(false)}
                  className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold"
                >
                  Cancel
                </button>
                <button
                  onClick={handleConfirmSubmit}
                  className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold"
                >
                  Yes, Submit Now
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Violation Pause Freeze Overlay */}
        {state.session_status === "paused_violation" && (
          <div className="fixed inset-0 z-40 bg-slate-950/85 backdrop-blur-sm flex items-center justify-center p-6">
            <div className="bg-white rounded-2xl max-w-md w-full p-7 text-center space-y-4 shadow-2xl border border-rose-200">
              <div className="h-14 w-14 rounded-2xl bg-rose-100 text-rose-600 flex items-center justify-center mx-auto">
                <ShieldAlert className="h-8 w-8" />
              </div>
              <h3 className="font-bold text-lg text-slate-900">Exam Paused — Violation Detected</h3>
              <p className="text-xs text-slate-600">
                Your exam has been paused and reported to the invigilator. You cannot continue until the Teacher approves resumption.
              </p>
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-900 font-semibold">
                Reason: {state.pause_reason || "Proctoring violation"}
              </div>
              <div className="text-[11px] text-slate-500 flex items-center justify-center gap-2">
                <RefreshCw className="h-3.5 w-3.5 animate-spin text-indigo-600" />
                Waiting for Teacher decision...
              </div>
            </div>
          </div>
        )}

        {exitModalOpen && (
          <TeacherExitModal
            pin={exitPin}
            setPin={setExitPin}
            error={exitError}
            onClose={() => setExitModalOpen(false)}
            onSubmit={handleTeacherExitSubmit}
          />
        )}
        {consoleOpen && (
          <div className="fixed bottom-3 right-3 z-50 w-96 max-h-60 bg-slate-950 text-emerald-300 font-mono text-[11px] rounded-xl shadow-2xl border border-slate-700 p-3 overflow-y-auto">
            <div className="flex justify-between items-center text-white font-bold mb-2">
              <span>Student Live Console</span>
              <button onClick={() => setConsoleOpen(false)}>✕</button>
            </div>
            {consoleLogs.map((l, i) => (
              <div key={i} className="truncate">{l}</div>
            ))}
          </div>
        )}
      </div>
    );
  }

  // S03: Waiting Room (also handles active-before-quiz transition so user never drops back to connect screen)
  if (state && (state.session_status === "waiting" || (state.session_status === "active" && !state.quiz))) {
    return (
      <div className="min-h-screen bg-[#F4F6FB] flex flex-col">
        <header className="h-14 bg-[#131B2E] text-white px-6 flex items-center justify-between">
          <div className="flex items-center gap-2 font-bold text-sm">
            <ShieldCheck className="h-5 w-5 text-indigo-400" />
            <span>ExamNet Waiting Room</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-emerald-300 font-semibold flex items-center gap-1.5">
              <Radio className="h-3.5 w-3.5 animate-pulse" />
              Connected to {state.host_ip}:{state.tcp_port}
            </span>
            <button
              onClick={() => setConsoleOpen((v) => !v)}
              className="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 text-[11px]"
            >
              Console
            </button>
          </div>
        </header>

        <div className="flex-1 flex items-center justify-center p-6">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-card max-w-md w-full p-8 text-center space-y-4">
            <div className="h-12 w-12 rounded-2xl bg-indigo-100 text-indigo-600 flex items-center justify-center mx-auto">
              <RefreshCw className="h-6 w-6 animate-spin" />
            </div>
            <h1 className="text-lg font-bold text-slate-900">
              {state.session_status === "active" ? "Starting Exam — Loading Questions..." : "Waiting for Teacher to Start"}
            </h1>
            <p className="text-xs text-slate-600">
              You are registered for <strong>{state.exam_title}</strong>. The exam will begin automatically as soon as the invigilator starts the session.
            </p>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs text-left space-y-1">
              <div><strong>Name:</strong> {state.student_name}</div>
              <div><strong>Roll Number:</strong> {state.roll_number}</div>
            </div>
          </div>
        </div>
        {consoleOpen && (
          <div className="fixed bottom-3 right-3 z-50 w-96 max-h-60 bg-slate-950 text-emerald-300 font-mono text-[11px] rounded-xl shadow-2xl border border-slate-700 p-3 overflow-y-auto">
            <div className="flex justify-between items-center text-white font-bold mb-2">
              <span>Student Live Console</span>
              <button onClick={() => setConsoleOpen(false)}>✕</button>
            </div>
            {consoleLogs.map((l, i) => (
              <div key={i} className="truncate">{l}</div>
            ))}
          </div>
        )}
      </div>
    );
  }

  // S01 & S02: Welcome, Discovery & Registration
  return (
    <div className="min-h-screen bg-[#F4F6FB] flex flex-col">
      <header className="h-14 bg-[#131B2E] text-white px-6 flex items-center justify-between">
        <div className="flex items-center gap-2.5 font-bold text-sm">
          <div className="h-8 w-8 rounded-lg bg-indigo-600 flex items-center justify-center">
            <ShieldCheck className="h-4 w-4 text-white" />
          </div>
          <span>ExamNet Student Client</span>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-300">Offline LAN Examination Mode</span>
          <button
            onClick={() => setConsoleOpen((v) => !v)}
            className="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 text-[11px]"
          >
            Console
          </button>
        </div>
      </header>

      <div className="flex-1 flex items-center justify-center p-6">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 max-w-4xl w-full">
          {/* Discovery & Connection Diagnostics */}
          <div className="bg-white rounded-2xl border border-slate-200 shadow-card p-6 space-y-4">
            <div className="flex items-center gap-3">
              <div className="h-10 w-10 rounded-xl bg-blue-600 text-white flex items-center justify-center">
                <Network className="h-5 w-5" />
              </div>
              <div>
                <h2 className="font-bold text-sm text-slate-900">1. Locate Teacher Server</h2>
                <p className="text-xs text-slate-500">Auto-discover on local LAN or enter IP manually.</p>
              </div>
            </div>

            <button
              onClick={handleDiscover}
              disabled={scanning}
              className="w-full py-2 rounded-xl bg-indigo-50 hover:bg-indigo-100 text-indigo-700 text-xs font-semibold border border-indigo-200 flex items-center justify-center gap-2"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
              {scanning ? "Scanning LAN..." : "Discover Teacher Host (UDP)"}
            </button>

            {discovered.length > 0 && (
              <div className="space-y-1.5">
                {discovered.map((h) => (
                  <button
                    key={`${h.host_ip}:${h.tcp_port}`}
                    onClick={() => {
                      setHostIp(h.host_ip);
                      setTcpPort(h.tcp_port);
                    }}
                    className="w-full text-left p-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 hover:bg-indigo-50 text-xs"
                  >
                    <div className="font-bold text-slate-900">
                      {h.server_name} ({h.host_ip}:{h.tcp_port})
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {h.exam_title ? `Exam: ${h.exam_title}` : "Server online"}
                    </div>
                  </button>
                ))}
              </div>
            )}

            <div className="grid grid-cols-3 gap-2">
              <div className="col-span-2">
                <label className="block text-[11px] font-medium text-slate-600 mb-1">Teacher Host IP</label>
                <input
                  value={hostIp}
                  onChange={(e) => setHostIp(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs font-mono"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-slate-600 mb-1">TCP Port</label>
                <input
                  type="number"
                  value={tcpPort}
                  onChange={(e) => setTcpPort(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs font-mono"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleTestConnection}
                className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm transition"
              >
                Test Connection
              </button>
              <button
                type="button"
                onClick={async () => {
                  const res = await studentApi.allowFirewall();
                  setPopupModal({
                    type: res.ok ? "success" : "error",
                    title: res.ok ? "Firewall Rule Added" : "Firewall Permission",
                    message: res.message,
                  });
                }}
                className="px-3 py-2 rounded-xl border border-indigo-300 bg-indigo-50 hover:bg-indigo-100 text-indigo-800 text-xs font-semibold transition"
              >
                Allow Firewall
              </button>
            </div>

            {diagResult && (
              <div className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-700">
                {diagResult}
              </div>
            )}
          </div>

          {/* Candidate Registration */}
          <form
            onSubmit={handleRegister}
            className="bg-white rounded-2xl border border-slate-200 shadow-card p-6 space-y-4 flex flex-col justify-between"
          >
            <div className="space-y-4">
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-xl bg-indigo-600 text-white flex items-center justify-center">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="font-bold text-sm text-slate-900">2. Candidate Registration</h2>
                  <p className="text-xs text-slate-500">One attempt per roll number. Server-verified.</p>
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Full Name</label>
                <input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Ayesha Khan"
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Roll Number</label>
                <input
                  required
                  value={rollNumber}
                  onChange={(e) => setRollNumber(e.target.value)}
                  placeholder="e.g. BSCS-2023-042"
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs font-mono uppercase"
                />
              </div>

              {formError && (
                <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">
                  {formError}
                </div>
              )}
            </div>

            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold shadow-md shadow-indigo-500/20"
            >
              {busy ? "Connecting & Registering..." : "Connect & Enter Waiting Room"}
            </button>
          </form>
        </div>
      </div>

      {/* Colorful Animated Status / Error Popup Modal */}
      {popupModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-sm flex items-center justify-center p-4 transition-opacity duration-200">
          <div
            className={`bg-white rounded-2xl max-w-sm w-full p-6 text-center space-y-4 shadow-2xl border-2 transform transition-all duration-200 scale-100 ${
              popupModal.type === "success" ? "border-emerald-400" : "border-rose-400"
            }`}
          >
            <div
              className={`h-14 w-14 rounded-2xl flex items-center justify-center mx-auto shadow-lg ${
                popupModal.type === "success"
                  ? "bg-gradient-to-br from-emerald-500 to-teal-600 text-white"
                  : "bg-gradient-to-br from-rose-500 to-orange-600 text-white"
              }`}
            >
              {popupModal.type === "success" ? (
                <CheckCircle2 className="h-8 w-8" />
              ) : (
                <AlertTriangle className="h-8 w-8" />
              )}
            </div>
            <h3 className="font-bold text-lg text-slate-900">{popupModal.title}</h3>
            <p className="text-xs text-slate-600 leading-relaxed">{popupModal.message}</p>
            <button
              onClick={() => setPopupModal(null)}
              className={`w-full py-2.5 rounded-xl text-white text-xs font-bold shadow-md transition ${
                popupModal.type === "success"
                  ? "bg-emerald-600 hover:bg-emerald-700"
                  : "bg-rose-600 hover:bg-rose-700"
              }`}
            >
              OK, Got It
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

const TeacherExitModal: React.FC<{
  pin: string;
  setPin: (v: string) => void;
  error: string | null;
  onClose: () => void;
  onSubmit: (e: React.FormEvent) => void;
}> = ({ pin, setPin, error, onClose, onSubmit }) => (
  <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4">
    <form onSubmit={onSubmit} className="bg-white rounded-2xl max-w-xs w-full p-6 space-y-4 shadow-2xl">
      <h3 className="font-bold text-sm text-slate-900">Teacher Exit Authorization</h3>
      <p className="text-xs text-slate-500">Enter the Teacher Exit PIN (default: 2468) to unlock and close the kiosk window.</p>
      <input
        type="password"
        autoFocus
        value={pin}
        onChange={(e) => setPin(e.target.value)}
        placeholder="Teacher PIN"
        className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
      />
      {error && <div className="text-xs text-rose-600 font-medium">{error}</div>}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onClose} className="px-3 py-1.5 rounded-lg border text-xs">
          Cancel
        </button>
        <button type="submit" className="px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold">
          Unlock &amp; Exit
        </button>
      </div>
    </form>
  </div>
);
