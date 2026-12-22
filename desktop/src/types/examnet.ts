export type AppRole = "teacher" | "student" | "selector";

export interface BootstrapInfo {
  role: AppRole;
  token: string;
  teacherApiUrl: string;
  studentApiUrl: string;
  isPackaged: boolean;
}

export interface ServerHealth {
  status: string;
  role: string;
  version: string;
  tcp_running: boolean;
  tcp_port: number;
  udp_enabled: boolean;
  connected_sockets: number;
  data_dir: string;
}

export interface NetworkInterface {
  ip: string;
  interface: string;
}

export interface QuestionBankSummary {
  id: string;
  name: string;
  source_filename: string;
  imported_at: string;
  import_status: string;
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
}

export interface TeacherOption {
  id: string;
  display_key: string;
  option_text: string;
  is_correct: boolean;
}

export interface TeacherQuestion {
  id: string;
  question_text: string;
  active: boolean;
  options: TeacherOption[];
}

export interface ExamSummary {
  id: string;
  title: string;
  description: string;
  duration_seconds: number;
  remaining_seconds: number;
  status: "draft" | "ready" | "registration_open" | "running" | "finished" | "cancelled";
  violation_threshold: number;
  auto_submit_on_violation_threshold: boolean;
  require_explanation: boolean;
  min_explanation_words: number;
  shuffle_questions: boolean;
  shuffle_options: boolean;
  allow_reconnect: boolean;
  question_bank_id: string | null;
  question_count: number;
  registered_count: number;
  connected_count: number;
  active_count: number;
  submitted_count: number;
  started_at: string | null;
  deadline_utc: string | null;
  finished_at: string | null;
}

export interface LiveCandidate {
  session_id: string;
  student_name: string;
  roll_number: string;
  client_ip: string;
  connection_status: "connected" | "disconnected";
  exam_status: "waiting" | "active" | "paused_violation" | "submitted" | "auto_submitted" | "rejected";
  answered_count: number;
  total_questions: number;
  current_question_index: number;
  live_correct_count: number;
  live_incorrect_count: number;
  pause_reason: string | null;
  remaining_seconds: number;
  violation_count: number;
  last_seen_at: string;
}

export interface DomainEventItem {
  event_type: string;
  occurred_at: string;
  payload: Record<string, unknown>;
}

export interface TeacherSnapshot {
  server: ServerHealth;
  interfaces: NetworkInterface[];
  active_exam: ExamSummary | null;
  candidates: LiveCandidate[];
  recent_events: DomainEventItem[];
  question_banks: QuestionBankSummary[];
  exams: ExamSummary[];
}

export interface ExcelPreviewReport {
  filename: string;
  detected_columns: string[];
  missing_columns: string[];
  total_rows: number;
  valid_count: number;
  invalid_count: number;
  preview_rows: {
    row_number: number;
    question_text: string;
    options: Record<string, string>;
    correct_key: string;
  }[];
  errors: {
    row_number: number;
    reason: string;
    suggestion: string;
  }[];
}

export interface ExamResultRow {
  session_id: string;
  roll_number: string;
  student_name: string;
  status: string;
  correct_count: number;
  incorrect_count: number;
  unanswered_count: number;
  score: number;
  total_marks: number;
  violation_count: number;
  graded_at: string | null;
}

export interface ExamResultsResponse {
  exam_id: string;
  exam_title: string;
  total_candidates: number;
  submitted_count: number;
  auto_submitted_count: number;
  average_score: number;
  results: ExamResultRow[];
}

// --- Student DTOs ---

export interface DiscoveredHost {
  host_ip: string;
  tcp_port: number;
  server_name: string;
  exam_title: string | null;
  exam_status: string | null;
}

export interface StudentQuizOption {
  option_id: string;
  display_position: number;
  option_text: string;
}

export interface StudentQuizQuestion {
  question_id: string;
  display_position: number;
  question_text: string;
  options: StudentQuizOption[];
}

export interface StudentQuizPayload {
  exam_id: string;
  exam_title: string;
  instructions: string;
  session_id: string;
  duration_seconds: number;
  remaining_seconds: number;
  deadline_utc: string;
  violation_threshold: number;
  require_explanation: boolean;
  min_explanation_words: number;
  questions: StudentQuizQuestion[];
}

export interface StudentRuntimeState {
  connection_state: "disconnected" | "connecting" | "connected" | "reconnecting" | "error";
  host_ip: string;
  tcp_port: number;
  session_id: string | null;
  student_name: string;
  roll_number: string;
  exam_id: string | null;
  exam_title: string;
  exam_status: string;
  session_status: "unregistered" | "waiting" | "active" | "paused_violation" | "submitted" | "auto_submitted" | "rejected";
  quiz: StudentQuizPayload | null;
  local_answers: Record<string, string | null>;
  local_explanations: Record<string, string>;
  current_question_index: number;
  pause_reason: string | null;
  answers_confirmed_by_server: boolean;
  submission_status: "none" | "submitting" | "accepted" | "rejected" | "pending_confirmation";
  submission_result: Record<string, unknown> | null;
  violation_count: number;
  violation_threshold: number;
  remaining_seconds: number;
  deadline_utc: string | null;
  last_error: string | null;
  last_error_code: string | null;
}
