import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Clock,
  Database,
  Download,
  FileSpreadsheet,
  LayoutDashboard,
  Network,
  Play,
  Plus,
  RefreshCw,
  Search,
  Server,
  Settings,
  ShieldAlert,
  Square,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { MetricCard } from "../../components/MetricCard";
import { NavItem, StudioShell } from "../../components/StudioShell";
import { teacherApi } from "../../services/api";
import type {
  ExamResultsResponse,
  ExcelPreviewReport,
  LiveCandidate,
  TeacherQuestion,
  TeacherSnapshot,
} from "../../types/examnet";

const TEACHER_NAV: NavItem[] = [
  {
    id: "dashboard",
    label: "Dashboard",
    icon: LayoutDashboard,
    badgeColor: "bg-indigo-500/20 text-indigo-300",
    activeBadgeColor: "bg-indigo-600 text-white",
  },
  {
    id: "banks",
    label: "Question Banks",
    icon: BookOpen,
    badgeColor: "bg-blue-500/20 text-blue-300",
    activeBadgeColor: "bg-blue-600 text-white",
  },
  {
    id: "exams",
    label: "Exam Control",
    icon: Play,
    badgeColor: "bg-violet-500/20 text-violet-300",
    activeBadgeColor: "bg-violet-600 text-white",
  },
  {
    id: "monitor",
    label: "Live Monitor",
    icon: Activity,
    badgeColor: "bg-amber-500/20 text-amber-300",
    activeBadgeColor: "bg-amber-600 text-white",
  },
  {
    id: "results",
    label: "Results & Export",
    icon: FileSpreadsheet,
    badgeColor: "bg-emerald-500/20 text-emerald-300",
    activeBadgeColor: "bg-emerald-600 text-white",
  },
  {
    id: "network",
    label: "LAN & Network",
    icon: Network,
    badgeColor: "bg-sky-500/20 text-sky-300",
    activeBadgeColor: "bg-sky-600 text-white",
  },
  {
    id: "settings",
    label: "Settings & Backup",
    icon: Settings,
    badgeColor: "bg-slate-500/20 text-slate-300",
    activeBadgeColor: "bg-slate-700 text-white",
  },
];

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export const TeacherApp: React.FC = () => {
  const [tab, setTab] = useState("dashboard");
  const [snapshot, setSnapshot] = useState<TeacherSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Network config state
  const [tcpPort, setTcpPort] = useState(9000);
  const [udpEnabled, setUdpEnabled] = useState(true);

  // Excel import wizard state
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewReport, setPreviewReport] = useState<ExcelPreviewReport | null>(null);
  const [bankNameInput, setBankNameInput] = useState("");
  const [selectedBankId, setSelectedBankId] = useState<string | null>(null);
  const [bankQuestions, setBankQuestions] = useState<TeacherQuestion[]>([]);

  // Exam builder state
  const [examTitle, setExamTitle] = useState("CSC-334 Practical Quiz");
  const [examDesc, setExamDesc] = useState("Read each question carefully. Third violation auto-submits.");
  const [examBankId, setExamBankId] = useState("");
  const [examQCount, setExamQCount] = useState(10);
  const [examDurationMin, setExamDurationMin] = useState(15);
  const [shuffleQ, setShuffleQ] = useState(true);
  const [shuffleOpt, setShuffleOpt] = useState(true);
  const [violationThreshold, setViolationThreshold] = useState(3);
  const [requireExplanation, setRequireExplanation] = useState(false);
  const [minExplanationWords, setMinExplanationWords] = useState(20);

  // Live monitor state
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [drawerCandidate, setDrawerCandidate] = useState<Record<string, unknown> | null>(null);

  // Results & Logs
  const [resultsExamId, setResultsExamId] = useState<string>("");
  const [resultsData, setResultsData] = useState<ExamResultsResponse | null>(null);
  const [logsData, setLogsData] = useState<{ audit_logs: Record<string, unknown>[]; connection_logs: Record<string, unknown>[] } | null>(null);

  // Confirmation & Inline Question Editor modals
  const [confirmAction, setConfirmAction] = useState<{
    title: string;
    message: string;
    onConfirm: () => Promise<void>;
  } | null>(null);
  const [editingQuestion, setEditingQuestion] = useState<{
    id: string;
    question_text: string;
    options: Record<string, string>;
    correct_key: string;
  } | null>(null);

  const notify = (type: "ok" | "err", text: string) => {
    setToast({ type, text });
    setTimeout(() => setToast(null), 4500);
  };

  const refresh = async () => {
    try {
      const snap = await teacherApi.getSnapshot();
      setSnapshot(snap);
      if (!examBankId && snap.question_banks.length > 0) {
        setExamBankId(snap.question_banks[0].id);
      }
      if (!resultsExamId && snap.exams.length > 0) {
        setResultsExamId(snap.exams[0].id);
      }
      setLoading(false);
    } catch {
      // Keep loading spinner while sidecar finishes unpacking on first launch
    }
  };

  useEffect(() => {
    refresh();
    const fastTimer = setInterval(() => {
      if (!snapshot) refresh();
    }, 500);
    const timer = setInterval(refresh, 2000);

    let ws: WebSocket | null = null;
    let closed = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const openWs = () => {
      if (closed) return;
      ws = teacherApi.connectWs(() => {
        refresh();
      });
      ws.onclose = () => {
        if (!closed) {
          reconnectTimer = setTimeout(openWs, 600);
        }
      };
    };
    openWs();

    return () => {
      closed = true;
      clearInterval(fastTimer);
      clearInterval(timer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, []);

  useEffect(() => {
    if (tab === "results" && resultsExamId) {
      teacherApi.getExamResults(resultsExamId).then(setResultsData).catch(() => {});
    }
    if (tab === "settings") {
      teacherApi.getLogs().then(setLogsData).catch(() => {});
    }
  }, [tab, resultsExamId]);

  const activeExam = snapshot?.active_exam ?? null;
  const server = snapshot?.server;
  const candidates = snapshot?.candidates ?? [];

  const filteredCandidates = useMemo(() => {
    return candidates.filter((c) => {
      const q = searchQuery.toLowerCase();
      const matchText =
        !q ||
        c.student_name.toLowerCase().includes(q) ||
        c.roll_number.toLowerCase().includes(q) ||
        c.client_ip.includes(q);
      const matchStatus =
        statusFilter === "all" ||
        c.exam_status === statusFilter ||
        (statusFilter === "violations" && c.violation_count > 0) ||
        (statusFilter === "disconnected" && c.connection_status === "disconnected");
      return matchText && matchStatus;
    });
  }, [candidates, searchQuery, statusFilter]);

  const handleStartStopServer = async () => {
    try {
      if (server?.tcp_running) {
        await teacherApi.stopServer();
        notify("ok", "Exam TCP server stopped.");
      } else {
        await teacherApi.startServer(tcpPort, udpEnabled);
        notify("ok", `Exam TCP server listening on port ${tcpPort}.`);
      }
      await refresh();
    } catch (err: unknown) {
      notify("err", err instanceof Error ? err.message : "Failed to toggle server");
    }
  };

  const handlePreviewFile = async (file: File) => {
    setSelectedFile(file);
    setBankNameInput(file.name.replace(/\.(xlsx|xls)$/i, ""));
    try {
      const rep = await teacherApi.previewExcel(file);
      setPreviewReport(rep);
    } catch (err: unknown) {
      notify("err", err instanceof Error ? err.message : "Excel preview failed");
    }
  };

  const handleConfirmImport = async () => {
    if (!selectedFile) return;
    try {
      const res = await teacherApi.importExcel(selectedFile, bankNameInput);
      notify("ok", `Imported ${res.valid_rows} valid questions (${res.invalid_rows} skipped).`);
      setSelectedFile(null);
      setPreviewReport(null);
      await refresh();
    } catch (err: unknown) {
      notify("err", err instanceof Error ? err.message : "Import failed");
    }
  };

  const handleCreateExam = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await teacherApi.createExam({
        title: examTitle,
        description: examDesc,
        question_bank_id: examBankId,
        question_count: examQCount,
        duration_seconds: examDurationMin * 60,
        shuffle_questions: shuffleQ,
        shuffle_options: shuffleOpt,
        violation_threshold: violationThreshold,
        auto_submit_on_violation_threshold: false,
        allow_reconnect: true,
        require_explanation: requireExplanation,
        min_explanation_words: minExplanationWords,
      });
      notify("ok", `Created exam "${created.title}". Open registration when ready.`);
      await refresh();
    } catch (err: unknown) {
      notify("err", err instanceof Error ? err.message : "Failed to create exam");
    }
  };

  const openCandidateDrawer = async (c: LiveCandidate) => {
    try {
      const detail = await teacherApi.getCandidateDetail(c.session_id);
      setDrawerCandidate(detail);
    } catch (err: unknown) {
      notify("err", err instanceof Error ? err.message : "Failed to load candidate detail");
    }
  };

  return (
    <StudioShell
      appName="ExamNet"
      appSubtitle="Offline Assessment Server"
      versionLabel="v1.0.0"
      navItems={TEACHER_NAV}
      activeTab={tab}
      onTabChange={setTab}
      statusPillText={
        server?.tcp_running
          ? `TCP :${server.tcp_port} | ${server.connected_sockets} Clients`
          : "TCP Server Stopped"
      }
      statusPillHealthy={Boolean(server?.tcp_running)}
      onOpenSettings={() => setTab("settings")}
    >
      {/* Toast Notification */}
      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 px-4 py-3 rounded-xl shadow-lg text-sm font-medium flex items-center gap-2 border ${
            toast.type === "ok"
              ? "bg-emerald-50 text-emerald-900 border-emerald-200"
              : "bg-rose-50 text-rose-900 border-rose-200"
          }`}
        >
          {toast.type === "ok" ? (
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          ) : (
            <AlertTriangle className="h-4 w-4 text-rose-600" />
          )}
          <span>{toast.text}</span>
        </div>
      )}

      {!snapshot ? (
        <div className="bg-white rounded-2xl p-10 text-center border border-slate-200 space-y-3">
          <RefreshCw className="h-6 w-6 animate-spin text-indigo-600 mx-auto" />
          <p className="text-sm font-medium text-slate-700">
            {loading
              ? "Connecting to local ExamNet Teacher sidecar..."
              : "Teacher sidecar is starting or unreachable on 127.0.0.1:18421."}
          </p>
          {!loading && (
            <button
              onClick={refresh}
              className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold"
            >
              Retry Connection
            </button>
          )}
        </div>
      ) : null}

      {/* T02: DASHBOARD */}
      {tab === "dashboard" && snapshot && (
        <div className="space-y-6">
          {/* Hero Banner Card matching screenshot hierarchy with Midnight Indigo tint */}
          <div className="bg-gradient-to-r from-indigo-50 via-blue-50/70 to-white rounded-2xl border border-indigo-100 p-5 flex flex-wrap items-center justify-between gap-4 shadow-card">
            <div className="flex items-center gap-4">
              <div className="h-12 w-12 rounded-2xl bg-indigo-600 text-white flex items-center justify-center shadow-lg shadow-indigo-500/30 shrink-0">
                <Server className="h-6 w-6" />
              </div>
              <div>
                <h1 className="text-lg font-bold text-slate-900">ExamNet Assessment Control Studio</h1>
                <p className="text-xs text-slate-600 mt-0.5">
                  100% offline LAN multithreaded TCP server with authoritative SQLite grading &amp; live invigilation.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <button
                onClick={() => setTab("banks")}
                className="px-4 py-2 rounded-xl bg-white border border-slate-200 text-slate-700 text-xs font-semibold hover:bg-slate-50 shadow-sm flex items-center gap-2"
              >
                <FileSpreadsheet className="h-4 w-4 text-indigo-600" />
                Import Questions
              </button>
              <button
                onClick={handleStartStopServer}
                className={`px-4 py-2 rounded-xl text-xs font-semibold text-white shadow-md flex items-center gap-2 transition ${
                  server?.tcp_running
                    ? "bg-rose-600 hover:bg-rose-700 shadow-rose-500/25"
                    : "bg-indigo-600 hover:bg-indigo-700 shadow-indigo-500/25"
                }`}
              >
                {server?.tcp_running ? <Square className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                {server?.tcp_running ? "Stop TCP Server" : "Start TCP Server"}
              </button>
            </div>
          </div>

          {/* 6 KPI Metric Cards */}
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
            <MetricCard
              label="TCP Listener"
              value={server?.tcp_running ? `:${server.tcp_port}` : "Stopped"}
              subtitle={server?.udp_enabled ? "UDP Discovery On" : "Manual IP Mode"}
              icon={Server}
              iconBg={server?.tcp_running ? "bg-emerald-600 shadow-emerald-500/30" : "bg-slate-600"}
              accentBarColor={server?.tcp_running ? "bg-emerald-500" : "bg-slate-400"}
            />
            <MetricCard
              label="Connected Sockets"
              value={server?.connected_sockets ?? 0}
              subtitle="Active TCP workers"
              icon={Network}
              iconBg="bg-blue-600 shadow-blue-500/30"
              accentBarColor="bg-blue-500"
            />
            <MetricCard
              label="Registered"
              value={activeExam?.registered_count ?? 0}
              subtitle={activeExam ? activeExam.title : "No active exam"}
              icon={Users}
              iconBg="bg-indigo-600 shadow-indigo-500/30"
              accentBarColor="bg-indigo-500"
            />
            <MetricCard
              label="Active Examinees"
              value={activeExam?.active_count ?? 0}
              subtitle={activeExam ? `Status: ${activeExam.status}` : "Idle"}
              icon={Activity}
              iconBg="bg-amber-500 shadow-amber-500/30"
              accentBarColor="bg-amber-500"
            />
            <MetricCard
              label="Submitted"
              value={activeExam?.submitted_count ?? 0}
              subtitle="Graded on host"
              icon={CheckCircle2}
              iconBg="bg-emerald-600 shadow-emerald-500/30"
              accentBarColor="bg-emerald-500"
            />
            <MetricCard
              label="Question Banks"
              value={snapshot.question_banks.length}
              subtitle={`${snapshot.exams.length} configured exams`}
              icon={BookOpen}
              iconBg="bg-violet-600 shadow-violet-500/30"
              accentBarColor="bg-violet-500"
            />
          </div>

          {/* 2-Column Main Workspace */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Active Exam & LAN Address */}
            <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold text-slate-900 flex items-center gap-2">
                  <Clock className="h-4 w-4 text-indigo-600" />
                  Active Exam &amp; Candidate Snapshot
                </h2>
                <button
                  onClick={() => setTab("exams")}
                  className="text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                >
                  Open Exam Control →
                </button>
              </div>

              {activeExam ? (
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80 flex flex-wrap items-center justify-between gap-4">
                  <div>
                    <div className="text-sm font-bold text-slate-900">{activeExam.title}</div>
                    <div className="text-xs text-slate-500 mt-0.5">
                      {activeExam.question_count} Questions • {Math.round(activeExam.duration_seconds / 60)} min •
                      Violation limit: {activeExam.violation_threshold}
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="px-3 py-1 rounded-full text-xs font-semibold bg-indigo-100 text-indigo-700 uppercase">
                      {activeExam.status.replace("_", " ")}
                    </span>
                    <span className="font-mono text-lg font-bold text-slate-900">
                      {formatDuration(activeExam.remaining_seconds)}
                    </span>
                  </div>
                </div>
              ) : (
                <div className="p-6 rounded-xl bg-slate-50 border border-dashed border-slate-300 text-center text-xs text-slate-500">
                  No exam is currently open for registration or running. Go to <strong>Exam Control</strong> to create and open an exam.
                </div>
              )}

              {/* Mini Candidate Matrix */}
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="py-2 font-semibold">Roll No</th>
                      <th className="py-2 font-semibold">Candidate</th>
                      <th className="py-2 font-semibold">IP Address</th>
                      <th className="py-2 font-semibold">Status</th>
                      <th className="py-2 font-semibold">Violations</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {candidates.slice(0, 6).map((c) => (
                      <tr key={c.session_id} className="hover:bg-slate-50">
                        <td className="py-2.5 font-mono font-semibold text-slate-800">{c.roll_number}</td>
                        <td className="py-2.5 text-slate-700">{c.student_name}</td>
                        <td className="py-2.5 font-mono text-slate-500">{c.client_ip}</td>
                        <td className="py-2.5">
                          <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-700">
                            {c.exam_status}
                          </span>
                        </td>
                        <td className="py-2.5">
                          <span
                            className={`font-semibold ${
                              c.violation_count > 0 ? "text-rose-600" : "text-slate-500"
                            }`}
                          >
                            {c.violation_count}
                          </span>
                        </td>
                      </tr>
                    ))}
                    {candidates.length === 0 && (
                      <tr>
                        <td colSpan={5} className="py-6 text-center text-slate-400">
                          No candidates connected yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Quick Exam & System Summary (No raw host IPs exposed on Dashboard) */}
            <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-4">
              <h2 className="font-semibold text-slate-900 flex items-center gap-2">
                <Activity className="h-4 w-4 text-indigo-600" />
                Live Activity Feed
              </h2>
              <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                {snapshot.recent_events.slice(0, 12).map((ev, i) => (
                  <div key={i} className="text-xs p-2.5 rounded-xl bg-slate-50 border border-slate-100">
                    <div className="font-semibold text-slate-800">{ev.event_type.replace(".", " • ")}</div>
                    <div className="text-[11px] text-slate-500 truncate">
                      {ev.payload?.roll_number ? `Candidate: ${String(ev.payload.roll_number)}` : "System event"}
                    </div>
                  </div>
                ))}
                {snapshot.recent_events.length === 0 && (
                  <p className="text-xs text-slate-400">No activity recorded yet.</p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* T03 & T04: QUESTION BANKS & EXCEL IMPORT WIZARD */}
      {tab === "banks" && snapshot && (
        <div className="space-y-6">
          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-bold text-slate-900">Excel Question Bank Import Wizard</h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Required columns: <code className="bg-slate-100 px-1.5 py-0.5 rounded">Question</code>,{" "}
                  <code className="bg-slate-100 px-1.5 py-0.5 rounded">OptionA</code>–
                  <code className="bg-slate-100 px-1.5 py-0.5 rounded">OptionD</code>,{" "}
                  <code className="bg-slate-100 px-1.5 py-0.5 rounded">Answer</code> (A/B/C/D).
                </p>
              </div>
              <label className="cursor-pointer px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold shadow-sm flex items-center gap-2">
                <Plus className="h-4 w-4" />
                Select Excel File (.xlsx)
                <input
                  type="file"
                  accept=".xlsx,.xls"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handlePreviewFile(f);
                  }}
                />
              </label>
            </div>

            {previewReport && (
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-bold text-slate-900">{previewReport.filename}</div>
                    <div className="text-xs text-slate-600">
                      Total: {previewReport.total_rows} •{" "}
                      <span className="text-emerald-700 font-semibold">Valid: {previewReport.valid_count}</span> •{" "}
                      <span className="text-rose-700 font-semibold">Invalid: {previewReport.invalid_count}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      value={bankNameInput}
                      onChange={(e) => setBankNameInput(e.target.value)}
                      placeholder="Question Bank Name"
                      className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs bg-white"
                    />
                    <button
                      disabled={previewReport.valid_count === 0}
                      onClick={handleConfirmImport}
                      className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-semibold"
                    >
                      Confirm Import ({previewReport.valid_count})
                    </button>
                  </div>
                </div>

                {previewReport.errors.length > 0 && (
                  <div className="bg-rose-50 border border-rose-200 rounded-xl p-3 space-y-1.5 max-h-48 overflow-y-auto">
                    <div className="text-xs font-bold text-rose-800">Row-Level Validation Errors (Not Skipped Silently):</div>
                    {previewReport.errors.map((err, i) => (
                      <div key={i} className="text-xs text-rose-700">
                        <strong>Row {err.row_number}:</strong> {err.reason} — <em>{err.suggestion}</em>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-3">
              <h3 className="font-bold text-sm text-slate-900">Imported Question Banks</h3>
              {snapshot.question_banks.map((b) => (
                <div
                  key={b.id}
                  onClick={() => {
                    setSelectedBankId(b.id);
                    teacherApi.listBankQuestions(b.id).then(setBankQuestions).catch(() => {});
                  }}
                  className={`p-3 rounded-xl border cursor-pointer transition flex items-center justify-between ${
                    selectedBankId === b.id
                      ? "border-indigo-500 bg-indigo-50/50"
                      : "border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="text-xs font-bold text-slate-900 truncate">{b.name}</div>
                    <div className="text-[11px] text-slate-500">
                      {b.valid_rows} valid / {b.invalid_rows} invalid
                    </div>
                  </div>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      setConfirmAction({
                        title: "Delete Question Bank",
                        message: `Are you sure you want to delete "${b.name}"? This cannot be undone.`,
                        onConfirm: async () => {
                          await teacherApi.deleteBank(b.id);
                          if (selectedBankId === b.id) setBankQuestions([]);
                          notify("ok", `Deleted question bank "${b.name}".`);
                          await refresh();
                        },
                      });
                    }}
                    className="p-1.5 text-slate-400 hover:text-rose-600"
                    title="Delete bank"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
              {snapshot.question_banks.length === 0 && (
                <p className="text-xs text-slate-400">No question banks imported yet.</p>
              )}
            </div>

            <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-3">
              <h3 className="font-bold text-sm text-slate-900">Questions Preview (Teacher Key Visible)</h3>
              <div className="space-y-3 max-h-[520px] overflow-y-auto pr-1">
                {bankQuestions.map((q, idx) => (
                  <div key={q.id} className="p-4 rounded-xl border border-slate-200 bg-slate-50/60 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="text-xs font-semibold text-slate-900">
                        {idx + 1}. {q.question_text}
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          onClick={() => {
                            const optsMap: Record<string, string> = { A: "", B: "", C: "", D: "" };
                            let corr = "A";
                            q.options.forEach((o) => {
                              optsMap[o.display_key] = o.option_text;
                              if (o.is_correct) corr = o.display_key;
                            });
                            setEditingQuestion({
                              id: q.id,
                              question_text: q.question_text,
                              options: optsMap,
                              correct_key: corr,
                            });
                          }}
                          className="px-2 py-0.5 rounded text-[11px] font-semibold bg-indigo-100 text-indigo-800 hover:bg-indigo-200"
                        >
                          Edit
                        </button>
                        <button
                          onClick={async () => {
                            await teacherApi.toggleQuestion(q.id, !q.active);
                            if (selectedBankId) {
                              teacherApi.listBankQuestions(selectedBankId).then(setBankQuestions);
                            }
                          }}
                          className={`px-2 py-0.5 rounded text-[11px] font-semibold ${
                            q.active ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"
                          }`}
                        >
                          {q.active ? "Active" : "Disabled"}
                        </button>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                      {q.options.map((o) => (
                        <div
                          key={o.id}
                          className={`text-xs px-2.5 py-1.5 rounded-lg border ${
                            o.is_correct
                              ? "bg-emerald-50 border-emerald-300 text-emerald-900 font-semibold"
                              : "bg-white border-slate-200 text-slate-700"
                          }`}
                        >
                          <span className="font-bold mr-1">{o.display_key}.</span>
                          {o.option_text}
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
                {bankQuestions.length === 0 && (
                  <p className="text-xs text-slate-400">Select a question bank on the left to inspect questions.</p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* T05 & T08: EXAM BUILDER & CONTROL ROOM */}
      {tab === "exams" && snapshot && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <form
            onSubmit={handleCreateExam}
            className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-4"
          >
            <h2 className="font-bold text-sm text-slate-900">Create New Exam</h2>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Exam Title</label>
              <input
                required
                value={examTitle}
                onChange={(e) => setExamTitle(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Instructions</label>
              <textarea
                rows={2}
                value={examDesc}
                onChange={(e) => setExamDesc(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Question Bank</label>
              <select
                required
                value={examBankId}
                onChange={(e) => setExamBankId(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs bg-white"
              >
                <option value="">Select bank...</option>
                {snapshot.question_banks.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} ({b.valid_rows} Qs)
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] font-medium text-slate-600 mb-1">Questions</label>
                <input
                  type="number"
                  min={1}
                  max={500}
                  value={examQCount}
                  onChange={(e) => setExamQCount(Number(e.target.value))}
                  className="w-full px-2.5 py-2 rounded-xl border border-slate-300 text-xs"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-slate-600 mb-1">Minutes</label>
                <input
                  type="number"
                  min={1}
                  max={480}
                  value={examDurationMin}
                  onChange={(e) => setExamDurationMin(Number(e.target.value))}
                  className="w-full px-2.5 py-2 rounded-xl border border-slate-300 text-xs"
                />
              </div>
            </div>
            <div className="space-y-2 text-xs text-slate-700">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={shuffleQ} onChange={(e) => setShuffleQ(e.target.checked)} />
                Shuffle question order per student
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={shuffleOpt} onChange={(e) => setShuffleOpt(e.target.checked)} />
                Shuffle options per student
              </label>
              <label className="flex items-center gap-2 pt-1">
                <input
                  type="checkbox"
                  checked={requireExplanation}
                  onChange={(e) => setRequireExplanation(e.target.checked)}
                />
                Require written explanation per question
              </label>
              {requireExplanation && (
                <div className="pl-5 flex items-center gap-2">
                  <span className="text-[11px] text-slate-500">Min words:</span>
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={minExplanationWords}
                    onChange={(e) => setMinExplanationWords(Number(e.target.value))}
                    className="w-20 px-2 py-1 rounded-lg border border-slate-300 text-xs"
                  />
                </div>
              )}
            </div>
            <button
              type="submit"
              disabled={!examBankId}
              className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold shadow-sm"
            >
              Create Exam
            </button>
          </form>

          <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-4">
            <h2 className="font-bold text-sm text-slate-900">Exam Control Room</h2>
            <div className="space-y-3">
              {snapshot.exams.map((ex) => (
                <div key={ex.id} className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="font-bold text-sm text-slate-900">{ex.title}</div>
                      <div className="text-xs text-slate-500">
                        {ex.question_count} Qs • {Math.round(ex.duration_seconds / 60)} min • Registered:{" "}
                        {ex.registered_count} • Submitted: {ex.submitted_count}
                      </div>
                    </div>
                    <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-indigo-100 text-indigo-800 uppercase">
                      {ex.status.replace("_", " ")}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {ex.status === "ready" && (
                      <button
                        onClick={async () => {
                          if (!server?.tcp_running) {
                            await teacherApi.startServer(tcpPort, udpEnabled);
                          }
                          await teacherApi.openRegistration(ex.id);
                          notify("ok", "Registration opened for students.");
                          refresh();
                        }}
                        className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold"
                      >
                        Open Registration
                      </button>
                    )}
                    {(ex.status === "ready" || ex.status === "registration_open") && (
                      <button
                        onClick={async () => {
                          if (!server?.tcp_running) {
                            await teacherApi.startServer(tcpPort, udpEnabled);
                          }
                          await teacherApi.startExam(ex.id);
                          notify("ok", "Exam started! Quizzes dispatched to waiting students.");
                          refresh();
                        }}
                        className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
                      >
                        Start Exam Now
                      </button>
                    )}
                    {ex.status === "running" && (
                      <>
                        <button
                          onClick={async () => {
                            await teacherApi.extendExam(ex.id, 300);
                            notify("ok", "Extended exam deadline by +5 minutes.");
                            refresh();
                          }}
                          className="px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-600 text-white text-xs font-semibold"
                        >
                          +5 Min Time
                        </button>
                        <button
                          onClick={() => {
                            setConfirmAction({
                              title: "Finish Exam Now",
                              message: `End "${ex.title}" for all candidates and grade remaining active sessions?`,
                              onConfirm: async () => {
                                await teacherApi.finishExam(ex.id);
                                notify("ok", "Exam finished and remaining sessions graded.");
                                await refresh();
                              },
                            });
                          }}
                          className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold"
                        >
                          Finish Exam
                        </button>
                      </>
                    )}
                    {ex.status === "finished" && (
                      <button
                        onClick={() => {
                          setResultsExamId(ex.id);
                          setTab("results");
                        }}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-semibold"
                      >
                        View Results
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {snapshot.exams.length === 0 && (
                <p className="text-xs text-slate-400">Create an exam on the left to begin.</p>
              )}
            </div>
          </div>
        </div>
      )}

      {/* T07: LIVE CANDIDATE MONITOR */}
      {tab === "monitor" && (
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-bold text-sm text-slate-900">Live Candidate Matrix ({filteredCandidates.length})</h2>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="h-3.5 w-3.5 text-slate-400 absolute left-3 top-2.5" />
                <input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search name, roll, IP..."
                  className="pl-8 pr-3 py-1.5 rounded-xl border border-slate-300 text-xs"
                />
              </div>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="px-3 py-1.5 rounded-xl border border-slate-300 text-xs bg-white"
              >
                <option value="all">All Candidates</option>
                <option value="waiting">Waiting</option>
                <option value="active">Active</option>
                <option value="submitted">Submitted</option>
                <option value="auto_submitted">Auto-Submitted</option>
                <option value="violations">Has Violations</option>
                <option value="disconnected">Disconnected</option>
              </select>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2.5 px-2">Roll No</th>
                  <th className="py-2.5 px-2">Candidate Name</th>
                  <th className="py-2.5 px-2">IP Address</th>
                  <th className="py-2.5 px-2">Connection</th>
                  <th className="py-2.5 px-2">Exam Status</th>
                  <th className="py-2.5 px-2">Current Q</th>
                  <th className="py-2.5 px-2">Progress</th>
                  <th className="py-2.5 px-2">Live Score</th>
                  <th className="py-2.5 px-2">Remaining</th>
                  <th className="py-2.5 px-2">Violations</th>
                  <th className="py-2.5 px-2">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredCandidates.map((c) => (
                  <tr
                    key={c.session_id}
                    className={c.exam_status === "paused_violation" ? "bg-rose-50/70" : "hover:bg-slate-50"}
                  >
                    <td className="py-2.5 px-2 font-mono font-bold text-slate-800">{c.roll_number}</td>
                    <td className="py-2.5 px-2 font-medium text-slate-800">{c.student_name}</td>
                    <td className="py-2.5 px-2 font-mono text-slate-500">{c.client_ip}</td>
                    <td className="py-2.5 px-2">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                          c.connection_status === "connected"
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-rose-100 text-rose-800"
                        }`}
                      >
                        {c.connection_status}
                      </span>
                    </td>
                    <td className="py-2.5 px-2">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                          c.exam_status === "paused_violation"
                            ? "bg-rose-600 text-white"
                            : "bg-indigo-50 text-indigo-800"
                        }`}
                      >
                        {c.exam_status === "paused_violation" ? "PAUSED (VIOLATION)" : c.exam_status}
                      </span>
                      {c.pause_reason && (
                        <div className="text-[10px] text-rose-700 mt-0.5 max-w-[160px] truncate" title={c.pause_reason}>
                          {c.pause_reason}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 px-2 font-mono font-semibold text-indigo-700">
                      Q{c.current_question_index + 1}/{c.total_questions}
                    </td>
                    <td className="py-2.5 px-2">
                      {c.answered_count}/{c.total_questions}
                    </td>
                    <td className="py-2.5 px-2 font-semibold">
                      <span className="text-emerald-700">{c.live_correct_count}✓</span>{" "}
                      <span className="text-rose-600">{c.live_incorrect_count}✗</span>
                    </td>
                    <td className="py-2.5 px-2 font-mono">{formatDuration(c.remaining_seconds)}</td>
                    <td className="py-2.5 px-2">
                      <span
                        className={`inline-flex items-center gap-1 font-bold ${
                          c.violation_count >= 3
                            ? "text-rose-600"
                            : c.violation_count > 0
                            ? "text-amber-600"
                            : "text-slate-500"
                        }`}
                      >
                        {c.violation_count > 0 && <ShieldAlert className="h-3.5 w-3.5" />}
                        {c.violation_count}
                      </span>
                    </td>
                    <td className="py-2.5 px-2 space-x-2 whitespace-nowrap">
                      {c.exam_status === "paused_violation" && (
                        <>
                          <button
                            onClick={async () => {
                              await teacherApi.resumeSession(c.session_id);
                              notify("ok", `Resumed exam for ${c.roll_number}`);
                              refresh();
                            }}
                            className="px-2 py-0.5 rounded bg-emerald-600 text-white font-semibold hover:bg-emerald-700"
                          >
                            Resume
                          </button>
                          <button
                            onClick={() =>
                              setConfirmAction({
                                title: "Reject & End Student Exam",
                                message: `End exam for ${c.student_name} (${c.roll_number}) and grade current answers?`,
                                onConfirm: async () => {
                                  await teacherApi.rejectSession(c.session_id);
                                  notify("ok", `Rejected and ended exam for ${c.roll_number}`);
                                  await refresh();
                                },
                              })
                            }
                            className="px-2 py-0.5 rounded bg-rose-600 text-white font-semibold hover:bg-rose-700"
                          >
                            Reject
                          </button>
                        </>
                      )}
                      <button
                        onClick={() => openCandidateDrawer(c)}
                        className="text-indigo-600 hover:underline font-semibold"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
                {filteredCandidates.length === 0 && (
                  <tr>
                    <td colSpan={11} className="py-8 text-center text-slate-400">
                      No matching candidates.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* T09: RESULTS & EXPORT */}
      {tab === "results" && snapshot && (
        <div className="space-y-4">
          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <label className="text-xs font-semibold text-slate-600">Select Exam:</label>
              <select
                value={resultsExamId}
                onChange={(e) => setResultsExamId(e.target.value)}
                className="px-3 py-1.5 rounded-xl border border-slate-300 text-xs bg-white"
              >
                {snapshot.exams.map((ex) => (
                  <option key={ex.id} value={ex.id}>
                    {ex.title} ({ex.status})
                  </option>
                ))}
              </select>
            </div>
            {resultsExamId && (
              <div className="flex items-center gap-2">
                <button
                  onClick={() => teacherApi.downloadExport(resultsExamId, "csv")}
                  className="px-3 py-1.5 rounded-xl border border-slate-300 hover:bg-slate-50 text-xs font-semibold flex items-center gap-1.5"
                >
                  <Download className="h-3.5 w-3.5" />
                  Export CSV
                </button>
                <button
                  onClick={() => teacherApi.downloadExport(resultsExamId, "xlsx")}
                  className="px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold flex items-center gap-1.5"
                >
                  <Download className="h-3.5 w-3.5" />
                  Export Excel (.xlsx)
                </button>
              </div>
            )}
          </div>

          {resultsData && (
            <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-4">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">Candidates</div>
                  <div className="text-lg font-bold">{resultsData.total_candidates}</div>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">Submitted</div>
                  <div className="text-lg font-bold text-emerald-700">{resultsData.submitted_count}</div>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">Auto-Submitted</div>
                  <div className="text-lg font-bold text-amber-700">{resultsData.auto_submitted_count}</div>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <div className="text-slate-500">Average Score</div>
                  <div className="text-lg font-bold text-indigo-700">{resultsData.average_score}</div>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="py-2">Roll No</th>
                      <th className="py-2">Student Name</th>
                      <th className="py-2">Status</th>
                      <th className="py-2">Correct</th>
                      <th className="py-2">Incorrect</th>
                      <th className="py-2">Unanswered</th>
                      <th className="py-2">Violations</th>
                      <th className="py-2">Score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {resultsData.results.map((r) => (
                      <tr key={r.session_id}>
                        <td className="py-2 font-mono font-bold">{r.roll_number}</td>
                        <td className="py-2">{r.student_name}</td>
                        <td className="py-2">{r.status}</td>
                        <td className="py-2 text-emerald-700 font-semibold">{r.correct_count}</td>
                        <td className="py-2 text-rose-700">{r.incorrect_count}</td>
                        <td className="py-2 text-slate-500">{r.unanswered_count}</td>
                        <td className="py-2">{r.violation_count}</td>
                        <td className="py-2 font-bold text-indigo-700">
                          {r.score} / {r.total_marks}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* T01 & T06: LAN & NETWORK */}
      {tab === "network" && snapshot && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-6 space-y-5">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="font-bold text-base text-slate-900">Classroom Network Control</h2>
                <p className="text-xs text-slate-500">Server starts automatically on launch for offline LAN exams.</p>
              </div>
              <span
                className={`px-3 py-1 rounded-full text-xs font-bold ${
                  server?.tcp_running ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-700"
                }`}
              >
                {server?.tcp_running ? "ONLINE" : "STOPPED"}
              </span>
            </div>

            <div className="space-y-2">
              <div className="text-xs font-semibold text-slate-600">Detected Teacher LAN Endpoints</div>
              {snapshot.interfaces.map((iface) => (
                <div
                  key={iface.ip}
                  className="flex items-center justify-between px-3.5 py-2.5 rounded-xl bg-indigo-50/70 border border-indigo-200 text-xs"
                >
                  <span className="text-slate-600">{iface.interface}</span>
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-indigo-800">
                      {iface.ip}:{server?.tcp_port ?? tcpPort}
                    </span>
                    <button
                      onClick={() => {
                        navigator.clipboard?.writeText(`${iface.ip}:${server?.tcp_port ?? tcpPort}`);
                        notify("ok", `Copied ${iface.ip}:${server?.tcp_port ?? tcpPort}`);
                      }}
                      className="px-2 py-0.5 rounded bg-white border border-indigo-200 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100"
                    >
                      Copy
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-2 gap-3 pt-1">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">TCP Listening Port</label>
                <input
                  type="number"
                  min={1024}
                  max={65535}
                  value={tcpPort}
                  onChange={(e) => setTcpPort(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
                />
              </div>
              <div className="flex items-end pb-2">
                <label className="flex items-center gap-2 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={udpEnabled}
                    onChange={(e) => setUdpEnabled(e.target.checked)}
                  />
                  UDP Auto-Discovery (Port 9001)
                </label>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                onClick={handleStartStopServer}
                className={`px-4 py-2 rounded-xl text-xs font-semibold text-white shadow-sm ${
                  server?.tcp_running ? "bg-rose-600 hover:bg-rose-700" : "bg-indigo-600 hover:bg-indigo-700"
                }`}
              >
                {server?.tcp_running ? "Stop Server" : "Start Server"}
              </button>
              <button
                onClick={async () => {
                  const res = await teacherApi.allowFirewall();
                  notify(res.ok ? "ok" : "err", res.message);
                }}
                className="px-4 py-2 rounded-xl border border-indigo-300 bg-indigo-50 hover:bg-indigo-100 text-indigo-800 text-xs font-semibold"
              >
                Allow Windows Firewall
              </button>
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-6 space-y-4">
            <h2 className="font-bold text-base text-slate-900">Offline LAN &amp; Wi-Fi Setup Guide</h2>
            <div className="space-y-3 text-xs text-slate-600">
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <strong className="text-slate-800">1. Zero Internet Required:</strong> Connect Teacher and Student laptops to the same local Wi-Fi router, mobile hotspot, or Ethernet switch.
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <strong className="text-slate-800">2. Windows Firewall Rule:</strong> Allow inbound <strong>TCP {tcpPort}</strong> and <strong>UDP 9001</strong> on the Teacher PC for Private networks.
              </div>
              <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                <strong className="text-slate-800">3. Manual Fallback:</strong> If router AP Isolation blocks UDP discovery, share the copied LAN IP &amp; port above with candidates.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* T10: SETTINGS & BACKUP (Internal DB audit logs hidden from UI) */}
      {tab === "settings" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-6 space-y-4">
            <div>
              <h2 className="font-bold text-base text-slate-900">Database Backup &amp; Reset</h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Safely back up, restore, or clear local exam data. Internal audit tables remain private.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2.5 pt-2">
              <button
                onClick={async () => {
                  const res = await teacherApi.backupDb();
                  notify("ok", `SQLite backup created at ${res.backup_path}`);
                }}
                className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold flex items-center gap-2"
              >
                <Database className="h-4 w-4" />
                Create Backup
              </button>
              <button
                onClick={() => {
                  setConfirmAction({
                    title: "Restore Database Backup",
                    message: "Restore SQLite database from the latest local backup? Current unsaved changes will be replaced.",
                    onConfirm: async () => {
                      const res = await teacherApi.restoreDb();
                      notify("ok", `Database restored from ${res.restored_from}`);
                      await refresh();
                    },
                  });
                }}
                className="px-4 py-2 rounded-xl border border-slate-300 hover:bg-slate-50 text-xs font-semibold"
              >
                Restore Backup
              </button>
              <button
                onClick={() => {
                  setConfirmAction({
                    title: "Clear Entire Local Database",
                    message: "Delete ALL question banks, exams, candidate sessions, and results from the local database?",
                    onConfirm: async () => {
                      await teacherApi.clearDatabase();
                      setBankQuestions([]);
                      setResultsData(null);
                      notify("ok", "Local database cleared.");
                      await refresh();
                    },
                  });
                }}
                className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold"
              >
                Clear Database
              </button>
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card p-6 space-y-3">
            <h2 className="font-bold text-base text-slate-900">Kiosk &amp; Invigilation Controls</h2>
            <p className="text-xs text-slate-600">
              Student exam windows enter full-screen lockdown automatically when an exam starts. To unlock and exit a student kiosk window manually, press{" "}
              <code className="px-1.5 py-0.5 rounded bg-slate-100 font-bold text-slate-800">Ctrl + Shift + Q</code> and enter the Teacher Exit PIN (<code className="px-1.5 py-0.5 rounded bg-slate-100 font-bold">2468</code>).
            </p>
            <div className="pt-2">
              <div className="text-xs font-bold text-slate-700 mb-1.5">Server Live Console</div>
              <div className="bg-slate-950 text-emerald-300 font-mono text-[11px] rounded-xl p-3 max-h-44 overflow-y-auto space-y-1">
                <div>TCP Server: {server?.tcp_running ? `LISTENING :${server.tcp_port}` : "STOPPED"} | Sockets: {server?.connected_sockets ?? 0}</div>
                {snapshot?.recent_events.slice(0, 12).map((ev, idx) => (
                  <div key={idx} className="truncate">
                    [{ev.occurred_at}] {ev.event_type} {JSON.stringify(ev.payload)}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Confirmation Modal */}
      {confirmAction && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-sm w-full p-6 space-y-4 shadow-2xl">
            <h3 className="font-bold text-base text-slate-900">{confirmAction.title}</h3>
            <p className="text-xs text-slate-600">{confirmAction.message}</p>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setConfirmAction(null)}
                className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold"
              >
                Cancel
              </button>
              <button
                onClick={async () => {
                  const fn = confirmAction.onConfirm;
                  setConfirmAction(null);
                  try {
                    await fn();
                  } catch (err: unknown) {
                    notify("err", err instanceof Error ? err.message : "Action failed");
                  }
                }}
                className="px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-semibold"
              >
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Inline Question Editor Modal */}
      {editingQuestion && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await teacherApi.editQuestion(editingQuestion.id, {
                  question_text: editingQuestion.question_text,
                  options: editingQuestion.options,
                  correct_key: editingQuestion.correct_key,
                });
                notify("ok", "Question updated.");
                setEditingQuestion(null);
                if (selectedBankId) {
                  teacherApi.listBankQuestions(selectedBankId).then(setBankQuestions);
                }
              } catch (err: unknown) {
                notify("err", err instanceof Error ? err.message : "Failed to update question");
              }
            }}
            className="bg-white rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl"
          >
            <h3 className="font-bold text-base text-slate-900">Edit Question</h3>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Question Text</label>
              <textarea
                required
                rows={2}
                value={editingQuestion.question_text}
                onChange={(e) => setEditingQuestion({ ...editingQuestion, question_text: e.target.value })}
                className="w-full px-3 py-2 rounded-xl border border-slate-300 text-xs"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              {(["A", "B", "C", "D"] as const).map((k) => (
                <div key={k}>
                  <label className="block text-[11px] font-medium text-slate-600 mb-1">Option {k}</label>
                  <input
                    required
                    value={editingQuestion.options[k] || ""}
                    onChange={(e) =>
                      setEditingQuestion({
                        ...editingQuestion,
                        options: { ...editingQuestion.options, [k]: e.target.value },
                      })
                    }
                    className="w-full px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs"
                  />
                </div>
              ))}
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">Correct Answer</label>
              <select
                value={editingQuestion.correct_key}
                onChange={(e) => setEditingQuestion({ ...editingQuestion, correct_key: e.target.value })}
                className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs bg-white"
              >
                <option value="A">A</option>
                <option value="B">B</option>
                <option value="C">C</option>
                <option value="D">D</option>
              </select>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditingQuestion(null)}
                className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-semibold"
              >
                Cancel
              </button>
              <button type="submit" className="px-4 py-2 rounded-xl bg-indigo-600 text-white text-xs font-semibold">
                Save Changes
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Candidate Detail Drawer */}
      {drawerCandidate && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 flex justify-end">
          <div className="w-full max-w-md bg-white h-full shadow-2xl p-6 overflow-y-auto space-y-4">
            <div className="flex items-center justify-between border-b border-slate-200 pb-3">
              <div>
                <h3 className="font-bold text-base text-slate-900">{String(drawerCandidate.student_name)}</h3>
                <p className="text-xs text-slate-500 font-mono">
                  {String(drawerCandidate.roll_number)} • {String(drawerCandidate.client_ip)}
                </p>
              </div>
              <button onClick={() => setDrawerCandidate(null)} className="p-1.5 rounded-lg hover:bg-slate-100">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="text-xs space-y-2">
              <div>
                <strong>Exam Status:</strong> {String(drawerCandidate.exam_status)}
              </div>
              {Boolean(drawerCandidate.pause_reason) && (
                <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800">
                  <strong>Pause Reason:</strong> {String(drawerCandidate.pause_reason)}
                </div>
              )}
              <div>
                <strong>Live Score:</strong>{" "}
                <span className="text-emerald-700 font-semibold">{String(drawerCandidate.live_correct_count ?? 0)} Correct</span>{" "}
                •{" "}
                <span className="text-rose-600 font-semibold">{String(drawerCandidate.live_incorrect_count ?? 0)} Incorrect</span>
              </div>
              <div>
                <strong>Violations:</strong> {String(drawerCandidate.violation_count)}
              </div>
            </div>
            <div className="space-y-2">
              <h4 className="text-xs font-bold text-slate-700 uppercase">Per-Question Live Tracking</h4>
              <div className="space-y-1.5 max-h-56 overflow-y-auto">
                {(drawerCandidate.question_tracking as Array<Record<string, unknown>>)?.map((qt, i) => (
                  <div
                    key={i}
                    className={`p-2 rounded-xl border text-xs flex items-center justify-between gap-2 ${
                      qt.is_current ? "border-indigo-500 bg-indigo-50/70" : "border-slate-200 bg-slate-50"
                    }`}
                  >
                    <div className="min-w-0">
                      <span className="font-bold mr-1">Q{Number(qt.display_position) + 1}</span>
                      {Boolean(qt.is_current) && (
                        <span className="px-1.5 py-0.5 rounded bg-indigo-600 text-white text-[10px] font-bold mr-1">
                          CURRENT
                        </span>
                      )}
                      <span className="text-slate-700 truncate">{String(qt.question_text)}</span>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold shrink-0 ${
                        !qt.answered
                          ? "bg-slate-200 text-slate-600"
                          : qt.is_correct
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-rose-100 text-rose-800"
                      }`}
                    >
                      {!qt.answered ? "Unanswered" : qt.is_correct ? "Correct" : "Wrong"}
                    </span>
                  </div>
                ))}
              </div>
            </div>
            <div className="space-y-2">
              <h4 className="text-xs font-bold text-slate-700 uppercase">Violation Timeline</h4>
              {(drawerCandidate.violations as Array<Record<string, unknown>>)?.map((v, i) => (
                <div key={i} className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-xs">
                  <div className="font-semibold text-rose-900">
                    #{String(v.count_after_event)} — {String(v.type)}
                  </div>
                  <div className="text-[11px] text-rose-700">{String(v.occurred_at)}</div>
                </div>
              ))}
              {(!(drawerCandidate.violations as unknown[]) || (drawerCandidate.violations as unknown[]).length === 0) && (
                <p className="text-xs text-slate-400">No violations recorded.</p>
              )}
            </div>
          </div>
        </div>
      )}
    </StudioShell>
  );
};
