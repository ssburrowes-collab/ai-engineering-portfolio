export interface ModelInfo {
  id: string;
  label: string;
  prompt_per_1m_usd: number;
  completion_per_1m_usd: number;
}

export interface HealthResponse {
  status: string;
  openrouter_configured: boolean;
  default_model: string;
  project_count: number;
  total_runs: number;
}

export interface EvalRunSummary {
  run_id: string;
  suite_name: string;
  model: string;
  prompt_version: string;
  mode: string;
  created_at: string;
  total_cases: number;
  passed_cases: number;
  pass_rate: number;
  mean_score: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  total_cost_usd: number;
  stopped_early_budget: boolean;
}

export interface ProjectRunSummary extends EvalRunSummary {
  project_id: string;
  project_label: string;
}

export interface ProjectEvalOverview {
  project_id: string;
  label: string;
  suite_name: string;
  db_exists: boolean;
  run_count: number;
  latest_run: EvalRunSummary | null;
}

export interface EvalCaseResult {
  case_id: string;
  passed: boolean;
  score: number;
  latency_ms: number;
  cost_usd: number;
  details: Record<string, unknown>;
  error?: string | null;
}

export interface EvalRunReport extends EvalRunSummary {
  results: EvalCaseResult[];
}

export interface GatePolicy {
  min_pass_rate: number;
  max_score_drop: number;
  max_p50_latency_increase_ms: number;
  max_cost_usd: number;
}

export interface GateCheckResult {
  name: string;
  passed: boolean;
  actual: string;
  threshold: string;
}

export interface GateVerdict {
  passed: boolean;
  baseline_run_id: string;
  candidate_run_id: string;
  checks: GateCheckResult[];
  regressed_cases: string[];
  improved_cases: string[];
  markdown_report: string;
}

export interface ExperimentRunRequest {
  mode: "mock" | "live";
  prompt_version: "v1_naive" | "v2_structured";
  model?: string;
  use_llm_judge: boolean;
  max_cost_usd?: number;
}

export function fmtNum(value: unknown, digits = 2, fallback = "-"): string {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toFixed(digits)
    : fallback;
}

export function fmtPct(value: unknown, digits = 0, fallback = "-"): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${(value * 100).toFixed(digits)}%`
    : fallback;
}
