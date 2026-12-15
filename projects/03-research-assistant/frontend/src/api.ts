import type {
  EvalRunReport,
  EvalRunSummary,
  HealthResponse,
  ModelsResponse,
  ResearchDepth,
  ResearchRunRecord,
  ResearchRunSummary,
  SearchMode,
} from "./types";

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (Array.isArray(body?.detail)) {
        detail = body.detail.map((d: { msg?: string }) => d?.msg || JSON.stringify(d)).join("; ");
      } else if (body?.detail) {
        detail = String(body.detail);
      }
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  return jsonFetch<HealthResponse>("/api/health");
}

export async function fetchModels(): Promise<ModelsResponse> {
  return jsonFetch<ModelsResponse>("/api/models");
}

export async function startResearch(
  payload: {
    topic: string;
    search_mode: SearchMode;
    depth: ResearchDepth;
    model?: string;
    max_cost_usd?: number;
  },
  signal?: AbortSignal,
): Promise<ResearchRunRecord> {
  return jsonFetch<ResearchRunRecord>("/api/research", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}

export async function fetchResearchRuns(): Promise<ResearchRunSummary[]> {
  const data = await jsonFetch<{ runs: ResearchRunSummary[] }>("/api/research/runs");
  return data.runs;
}

export async function fetchResearchRun(runId: string): Promise<ResearchRunRecord> {
  return jsonFetch<ResearchRunRecord>(`/api/research/runs/${encodeURIComponent(runId)}`);
}

export async function deleteResearchRun(
  runId: string,
): Promise<{ deleted: boolean; run_id: string }> {
  return jsonFetch<{ deleted: boolean; run_id: string }>(
    `/api/research/runs/${encodeURIComponent(runId)}`,
    { method: "DELETE" },
  );
}

export async function fetchEvalRuns(): Promise<EvalRunSummary[]> {
  const data = await jsonFetch<{ runs: EvalRunSummary[] }>("/api/evals/runs");
  return data.runs;
}

export async function triggerEvalRun(
  payload: {
    mode: "mock" | "live";
    depth: ResearchDepth;
    model?: string;
    max_cost_usd?: number;
  },
  signal?: AbortSignal,
): Promise<EvalRunReport> {
  return jsonFetch<EvalRunReport>("/api/evals/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}
