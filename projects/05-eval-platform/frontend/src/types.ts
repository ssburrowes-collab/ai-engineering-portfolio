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
  case_count: number;
  passed_count: number;
  mean_score: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_cost_usd: number;
  aborted_by_budget: boolean;
  created_at: string;
  extra_metrics?: Record<string, number>;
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
  field_scores: Record<string, number>;
  predicted: Record<string, unknown>;
  expected: Record<string, unknown>;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  error?: string | null;
  tags: string[];
}

export interface EvalRunReport {
  summary: EvalRunSummary;
  results: EvalCaseResult[];
}

export interface EvalComparison {
  baseline: EvalRunSummary;
  candidate: EvalRunSummary;
  score_delta: number;
  latency_p50_delta_ms: number;
  cost_delta_usd: number;
  case_diffs: Record<string, unknown>[];
  markdown_report: string;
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

export function passRate(summary: Pick<EvalRunSummary, "case_count" | "passed_count"> | null | undefined): number {
  if (!summary || typeof summary.case_count !== "number" || summary.case_count <= 0) {
    return 0;
  }
  const passed = typeof summary.passed_count === "number" ? summary.passed_count : 0;
  return passed / summary.case_count;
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
