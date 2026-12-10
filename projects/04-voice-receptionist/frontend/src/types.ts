export interface HealthResponse {
  status: string;
  openrouter_configured: boolean;
  default_model: string;
  call_count: number;
  active_appointment_count: number;
  escalation_count: number;
}

export interface ModelInfo {
  id: string;
  label: string;
  prompt_per_1m_usd: number;
  completion_per_1m_usd: number;
}

export interface ModelsResponse {
  default_model: string;
  models: ModelInfo[];
}

export interface VoiceInfo {
  id: string;
  label: string;
}

export interface VoicesResponse {
  default_voice: string;
  voices: VoiceInfo[];
}

export interface AppointmentRecord {
  confirmation_code: string;
  patient_name: string;
  phone: string;
  date: string;
  time_slot: string;
  service_type: string;
  status: "booked" | "cancelled";
  created_at: string;
}

export interface EscalationRecord {
  ticket_id: string;
  call_id: string;
  caller_name: string;
  callback_phone: string;
  reason: string;
  urgency: "low" | "medium" | "urgent";
  created_at: string;
}

export interface ToolCallRecord {
  tool_name: string;
  arguments: Record<string, unknown>;
  result: Record<string, unknown>;
}

export interface TurnRecord {
  turn_id: string;
  call_id: string;
  user_text: string;
  assistant_text: string;
  tool_calls: ToolCallRecord[];
  model: string;
  latency_ms?: number | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  cost_usd?: number | null;
  budget_exceeded: boolean;
  created_at: string;
}

export interface EvalRunSummary {
  run_id: string;
  suite_name: string;
  model: string;
  prompt_version: string;
  mode: string;
  case_count: number;
  passed_count: number;
  mean_score: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  total_cost_usd: number;
  aborted_by_budget: boolean;
  extra_metrics: Record<string, number>;
  created_at: string;
}

export interface EvalRunReport {
  summary: EvalRunSummary;
  results: Array<{
    case_id: string;
    passed: boolean;
    score: number;
    field_scores: Record<string, number>;
    latency_ms: number;
    cost_usd: number;
    error?: string | null;
  }>;
}

export function fmtNum(value: number | null | undefined, digits = 3, fallback = "n/a"): string {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : fallback;
}

export function fmtPct(value: number | null | undefined, fallback = "n/a"): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${(value * 100).toFixed(1)}%`
    : fallback;
}

export function formatShortDate(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
