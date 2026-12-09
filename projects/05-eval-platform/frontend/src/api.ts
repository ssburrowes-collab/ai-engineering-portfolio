import type {
  EvalComparison,
  EvalRunReport,
  ExperimentConfigResponse,
  ExperimentRunRequest,
  GatePolicy,
  GateVerdict,
  HealthResponse,
  ModelInfo,
  ProjectEvalOverview,
  ProjectRunSummary,
} from "./types";

function formatDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          const loc =
            "loc" in item && Array.isArray((item as { loc?: unknown }).loc)
              ? (item as { loc: unknown[] }).loc.join(".")
              : "";
          const msg = String((item as { msg: unknown }).msg);
          return loc ? `${loc}: ${msg}` : msg;
        }
        return JSON.stringify(item);
      })
      .join("; ");
  }
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  return String(detail ?? "Request failed");
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body && typeof body === "object" && "detail" in body) {
        message = formatDetail((body as { detail: unknown }).detail);
      }
    } catch {
      // keep default HTTP status message
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return apiFetch("/api/health");
}

export function listModels(): Promise<{ default_model: string; models: ModelInfo[] }> {
  return apiFetch("/api/models");
}

export function getProjectsOverview(): Promise<{ projects: ProjectEvalOverview[] }> {
  return apiFetch("/api/projects/overview");
}

export function listRuns(
  projectId?: string,
  limit = 100,
): Promise<{ runs: ProjectRunSummary[] }> {
  const params = new URLSearchParams();
  if (projectId) params.set("project_id", projectId);
  params.set("limit", String(limit));
  return apiFetch(`/api/runs?${params.toString()}`);
}

export function getRun(projectId: string, runId: string): Promise<EvalRunReport> {
  return apiFetch(`/api/runs/${encodeURIComponent(projectId)}/${encodeURIComponent(runId)}`);
}

export function compareRunsApi(
  projectId: string,
  baseline: string,
  candidate: string,
): Promise<EvalComparison> {
  const params = new URLSearchParams({
    project_id: projectId,
    baseline,
    candidate,
  });
  return apiFetch(`/api/compare?${params.toString()}`);
}

export function evaluateGate(payload: {
  project_id: string;
  baseline_run_id: string;
  candidate_run_id: string;
  policy: GatePolicy;
}): Promise<GateVerdict> {
  return apiFetch("/api/gates/evaluate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getExperimentConfig(): Promise<ExperimentConfigResponse> {
  return apiFetch("/api/experiments/config");
}

export function runExperiment(
  payload: ExperimentRunRequest,
  signal?: AbortSignal,
): Promise<EvalRunReport> {
  return apiFetch("/api/experiments/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
}
