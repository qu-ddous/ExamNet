import type {
  DiscoveredHost,
  ExamResultsResponse,
  ExamSummary,
  ExcelPreviewReport,
  QuestionBankSummary,
  StudentRuntimeState,
  TeacherQuestion,
  TeacherSnapshot,
} from "../types/examnet";

class LoopbackClient {
  private baseUrl = "http://127.0.0.1:18421";
  private token = "";

  configure(baseUrl: string, token: string) {
    this.baseUrl = baseUrl;
    this.token = token;
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const headers = new Headers(init?.headers);
    headers.set("X-ExamNet-Token", this.token);
    if (!(init?.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const res = await fetch(`${this.baseUrl}${path}`, { ...init, headers });
    if (!res.ok) {
      let msg = `Request failed (${res.status})`;
      try {
        const err = await res.json();
        msg = err?.detail?.message || err?.detail || msg;
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    return res.json() as Promise<T>;
  }

  getSnapshot() {
    return this.request<TeacherSnapshot>("/dashboard/snapshot");
  }

  startServer(tcp_port: number, udp_discovery_enabled: boolean, max_clients = 50) {
    return this.request("/server/start", {
      method: "POST",
      body: JSON.stringify({ tcp_port, udp_discovery_enabled, max_clients }),
    });
  }

  stopServer() {
    return this.request("/server/stop", { method: "POST" });
  }

  allowFirewall() {
    return this.request<{ ok: boolean; message: string }>("/network/firewall-allow", { method: "POST" });
  }

  previewExcel(file: File) {
    const form = new FormData();
    form.append("file", file);
    return this.request<ExcelPreviewReport>("/question-banks/preview", { method: "POST", body: form });
  }

  importExcel(file: File, bankName?: string) {
    const form = new FormData();
    form.append("file", file);
    const qs = bankName ? `?bank_name=${encodeURIComponent(bankName)}` : "";
    return this.request<{ bank_id: string; valid_rows: number; invalid_rows: number }>(
      `/question-banks/import${qs}`,
      { method: "POST", body: form }
    );
  }

  listBanks() {
    return this.request<QuestionBankSummary[]>("/question-banks");
  }

  listBankQuestions(bankId: string) {
    return this.request<TeacherQuestion[]>(`/question-banks/${bankId}/questions`);
  }

  toggleQuestion(questionId: string, active: boolean) {
    return this.request(`/questions/${questionId}`, {
      method: "PATCH",
      body: JSON.stringify({ active }),
    });
  }

  editQuestion(questionId: string, payload: { question_text: string; options: Record<string, string>; correct_key: string }) {
    return this.request(`/questions/${questionId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  }

  deleteBank(bankId: string) {
    return this.request(`/question-banks/${bankId}`, { method: "DELETE" });
  }

  createExam(payload: {
    title: string;
    description: string;
    question_bank_id: string;
    question_count: number;
    duration_seconds: number;
    shuffle_questions: boolean;
    shuffle_options: boolean;
    violation_threshold: number;
    auto_submit_on_violation_threshold: boolean;
    allow_reconnect: boolean;
    require_explanation: boolean;
    min_explanation_words: number;
  }) {
    return this.request<ExamSummary>("/exams", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  openRegistration(examId: string) {
    return this.request<ExamSummary>(`/exams/${examId}/open-registration`, { method: "POST" });
  }

  startExam(examId: string) {
    return this.request<ExamSummary>(`/exams/${examId}/start`, { method: "POST" });
  }

  extendExam(examId: string, add_seconds: number) {
    return this.request<ExamSummary>(`/exams/${examId}/extend`, {
      method: "POST",
      body: JSON.stringify({ add_seconds }),
    });
  }

  finishExam(examId: string) {
    return this.request<ExamSummary>(`/exams/${examId}/finish`, { method: "POST" });
  }

  getCandidateDetail(sessionId: string) {
    return this.request<Record<string, unknown>>(`/sessions/${sessionId}`);
  }

  resumeSession(sessionId: string) {
    return this.request<{ session_id: string; status: string }>(`/sessions/${sessionId}/resume`, {
      method: "POST",
    });
  }

  rejectSession(sessionId: string) {
    return this.request<Record<string, unknown>>(`/sessions/${sessionId}/reject`, {
      method: "POST",
    });
  }

  clearDatabase() {
    return this.request<{ status: string }>("/database/clear", { method: "POST" });
  }

  getExamResults(examId: string) {
    return this.request<ExamResultsResponse>(`/exams/${examId}/results`);
  }

  async downloadExport(examId: string, fmt: "xlsx" | "csv") {
    const res = await fetch(`${this.baseUrl}/exams/${examId}/export?fmt=${fmt}`, {
      headers: { "X-ExamNet-Token": this.token },
    });
    if (!res.ok) throw new Error("Failed to export results");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `exam_results_${examId.slice(0, 8)}.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  }

  getLogs() {
    return this.request<{ audit_logs: Record<string, unknown>[]; connection_logs: Record<string, unknown>[] }>("/logs");
  }

  backupDb() {
    return this.request<{ backup_path: string }>("/backup", { method: "POST" });
  }

  restoreDb() {
    return this.request<{ restored_from: string }>("/restore", { method: "POST" });
  }

  connectWs(onEvent: (ev: { event_type: string; payload: Record<string, unknown> }) => void): WebSocket {
    const wsUrl = this.baseUrl.replace("http://", "ws://") + `/ws/events?token=${encodeURIComponent(this.token)}`;
    const ws = new WebSocket(wsUrl);
    ws.onmessage = (msg) => {
      try {
        onEvent(JSON.parse(msg.data));
      } catch {
        // ignore
      }
    };
    return ws;
  }
}

class StudentLoopbackClient {
  private baseUrl = "http://127.0.0.1:18422";
  private token = "";

  configure(baseUrl: string, token: string) {
    this.baseUrl = baseUrl;
    this.token = token;
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const headers = new Headers(init?.headers);
    headers.set("X-ExamNet-Token", this.token);
    headers.set("Content-Type", "application/json");
    const res = await fetch(`${this.baseUrl}${path}`, { ...init, headers });
    if (!res.ok) {
      let msg = `Request failed (${res.status})`;
      try {
        const err = await res.json();
        msg = err?.detail || msg;
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    return res.json() as Promise<T>;
  }

  discover() {
    return this.request<{ hosts: DiscoveredHost[] }>("/discover", { method: "POST" });
  }

  testConnection(host_ip: string, tcp_port: number) {
    return this.request<{ reachable: boolean; error?: string }>("/test-connection", {
      method: "POST",
      body: JSON.stringify({ host_ip, tcp_port }),
    });
  }

  allowFirewall() {
    return this.request<{ ok: boolean; message: string }>("/firewall-allow", { method: "POST" });
  }

  register(host_ip: string, tcp_port: number, name: string, roll_number: string) {
    return this.request<StudentRuntimeState>("/register", {
      method: "POST",
      body: JSON.stringify({ host_ip, tcp_port, name, roll_number }),
    });
  }

  getState() {
    return this.request<StudentRuntimeState>("/state");
  }

  selectAnswer(
    question_id: string,
    option_id: string | null,
    explanation_text?: string,
    current_question_index?: number
  ) {
    return this.request<StudentRuntimeState>("/answers/select", {
      method: "POST",
      body: JSON.stringify({ question_id, option_id, explanation_text, current_question_index }),
    });
  }

  reportViolation(violation_type: string, details: Record<string, unknown> = {}) {
    return this.request<StudentRuntimeState>("/violations/report", {
      method: "POST",
      body: JSON.stringify({ violation_type, details }),
    });
  }

  submit(is_auto_submit = false, reason?: string) {
    return this.request<StudentRuntimeState>("/submit", {
      method: "POST",
      body: JSON.stringify({ is_auto_submit, reason }),
    });
  }

  verifyTeacherExit(pin: string) {
    return this.request<{ authorized: boolean }>("/teacher-exit/verify", {
      method: "POST",
      body: JSON.stringify({ pin }),
    });
  }

  connectWs(onState: (state: StudentRuntimeState) => void): WebSocket {
    const wsUrl = this.baseUrl.replace("http://", "ws://") + `/ws/events?token=${encodeURIComponent(this.token)}`;
    const ws = new WebSocket(wsUrl);
    ws.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data);
        if (parsed.event_type === "student.state_changed" && parsed.payload) {
          onState(parsed.payload as StudentRuntimeState);
        }
      } catch {
        // ignore
      }
    };
    return ws;
  }
}

export const teacherApi = new LoopbackClient();
export const studentApi = new StudentLoopbackClient();
