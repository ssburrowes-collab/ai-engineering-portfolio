export type RetrievalMode = "hybrid" | "bm25" | "vector";
export type ChunkStrategy = "paragraph" | "fixed";

export interface HealthResponse {
  status: string;
  openrouter_configured: boolean;
  default_model: string;
  embedding_model: string;
  document_count: number;
  chunk_count: number;
}

export interface ModelInfo {
  id: string;
  label: string;
  prompt_per_1m_usd: number;
  completion_per_1m_usd: number;
}

export interface ModelsResponse {
  default_model: string;
  embedding_model: string;
  models: ModelInfo[];
}

export interface DocumentRecord {
  id: string;
  filename: string;
  mime_type: string;
  page_count: number;
  chunk_count: number;
  chunk_strategy: ChunkStrategy;
  chunk_size: number;
  chunk_overlap: number;
  embedding_model: string;
  created_at: string;
}

export interface ChunkRecord {
  id: string;
  doc_id: string;
  filename: string;
  chunk_index: number;
  page_number: number;
  section_heading?: string | null;
  char_start: number;
  char_end: number;
  text: string;
}

export interface RetrievedChunk {
  rank: number;
  bm25_rank?: number | null;
  vector_rank?: number | null;
  bm25_score?: number | null;
  vector_score?: number | null;
  rrf_score?: number | null;
  final_score?: number | null;
  chunk: ChunkRecord;
}

export interface Citation {
  index: number;
  chunk_id: string;
  doc_id: string;
  filename: string;
  page_number: number;
  section_heading?: string | null;
  excerpt: string;
}

export interface AskResponse {
  conversation_id: string;
  message_id: string;
  question: string;
  answer: string;
  abstained: boolean;
  abstain_reason?: string | null;
  citations: Citation[];
  hallucinated_citations: number[];
  retrieved_chunks: RetrievedChunk[];
  retrieval_mode: RetrievalMode;
  model: string;
  latency_ms?: number | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
  cost_usd?: number | null;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface EvalRunSummary {
  run_id: string;
  suite_name: string;
  model: string;
  prompt_version: string;
  mode: string;
  case_count: number;
  pass_count: number;
  pass_rate: number;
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
  return typeof value === "number" && Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : fallback;
}
