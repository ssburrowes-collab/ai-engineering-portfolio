export type SearchMode = "web" | "corpus";
export type ResearchDepth = "shallow" | "deep";

export interface HealthResponse {
  status: string;
  openrouter_configured: boolean;
  default_model: string;
  run_count: number;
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

export interface FetchedSource {
  source_id: string;
  index: number;
  title: string;
  url: string;
  snippet: string;
  content: string;
  subquestion: string;
  status: "ok" | "fallback" | "error";
}

export interface TraceStep {
  stage: "plan" | "search" | "fetch" | "synthesize" | "verify";
  status: "ok" | "skipped" | "budget_cap" | "error";
  detail: string;
  latency_ms?: number | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  cost_usd?: number | null;
}

export interface ReportSection {
  heading: string;
  body: string;
}

export interface VerifiedCitation {
  index: number;
  source_id: string;
  title: string;
  url: string;
  excerpt: string;
}

export interface ResearchReport {
  executive_summary: string;
  sections: ReportSection[];
  findings: string[];
  evidence_gaps: string[];
  insufficient_evidence: boolean;
  citations: VerifiedCitation[];
  unverified_citations: string[];
}

export interface ResearchRunRecord {
  run_id: string;
  topic: string;
  search_mode: SearchMode;
  depth: ResearchDepth;
  model: string;
  subquestions: string[];
  sources: FetchedSource[];
  report: ResearchReport;
  trace: TraceStep[];
  budget_exceeded: boolean;
  total_latency_ms?: number | null;
  total_prompt_tokens?: number | null;
  total_completion_tokens?: number | null;
  total_cost_usd?: number | null;
  created_at: string;
}

export interface ResearchRunSummary {
  run_id: string;
  topic: string;
  search_mode: SearchMode;
  depth: ResearchDepth;
  model: string;
  budget_exceeded: boolean;
  total_latency_ms?: number | null;
  total_cost_usd?: number | null;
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

export function formatTraceStatus(status: TraceStep["status"]): string {
  if (status === "ok") return "Completed";
  if (status === "skipped") return "Skipped";
  if (status === "budget_cap") return "Budget cap";
  return "Error";
}

export function isSafeHttpUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}
