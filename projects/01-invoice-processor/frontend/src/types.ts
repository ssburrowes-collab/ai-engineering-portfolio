export type InvoiceStatus =
  | "auto_approved"
  | "needs_review"
  | "approved"
  | "rejected";

export interface LineItem {
  description: string;
  quantity: number | null;
  unit_price: number | null;
  amount: number;
}

export interface InvoiceData {
  vendor_name: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  currency: string | null;
  line_items: LineItem[];
  subtotal: number | null;
  tax: number | null;
  tax_rate: number | null;
  total: number | null;
}

export interface FieldConfidences {
  vendor_name: number;
  invoice_number: number;
  invoice_date: number;
  due_date: number;
  currency: number;
  subtotal: number;
  tax: number;
  tax_rate?: number;
  total: number;
  line_items: number;
}

export interface ValidationIssue {
  code: string;
  field: string;
  severity: "error" | "warning";
  message: string;
}

export interface ReviewEvent {
  id: string;
  invoice_id: string;
  action: "approved" | "rejected" | "edited";
  note: string | null;
  before_data: InvoiceData;
  after_data: InvoiceData;
  created_at: string;
}

export interface InvoiceSummary {
  id: string;
  filename: string;
  mime_type: string;
  page_count: number;
  status: InvoiceStatus;
  vendor_name: string | null;
  invoice_number: string | null;
  total: number | null;
  currency: string | null;
  issue_count: number;
  error_count: number;
  model: string;
  cost_usd: number;
  created_at: string;
  updated_at: string;
}

export interface InvoiceRecord {
  id: string;
  filename: string;
  mime_type: string;
  page_count: number;
  status: InvoiceStatus;
  extracted_data: InvoiceData;
  current_data: InvoiceData;
  confidences: FieldConfidences;
  issues: ValidationIssue[];
  model: string;
  prompt_version: string;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  created_at: string;
  updated_at: string;
  review_events: ReviewEvent[];
}

export interface ModelInfo {
  id: string;
  label: string;
  prompt_per_1m_usd: number;
  completion_per_1m_usd: number;
}

export interface ValidateResponse {
  issues: ValidationIssue[];
  confidences: FieldConfidences;
  would_be_status: "auto_approved" | "needs_review";
  has_errors: boolean;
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
  error: string | null;
  tags: string[];
}

export interface EvalRunSummary {
  run_id: string;
  suite_name: string;
  model: string;
  prompt_version: string;
  mode: "mock" | "live";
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
  extra_metrics: Record<string, number>;
}

export interface EvalRunReport {
  summary: EvalRunSummary;
  results: EvalCaseResult[];
}

export interface CaseDiff {
  case_id: string;
  baseline_score: number | null;
  candidate_score: number | null;
  delta: number | null;
  baseline_passed: boolean | null;
  candidate_passed: boolean | null;
}

export interface EvalComparison {
  baseline: EvalRunSummary;
  candidate: EvalRunSummary;
  score_delta: number;
  latency_p50_delta_ms: number;
  cost_delta_usd: number;
  case_diffs: CaseDiff[];
  markdown_report: string;
}
