import type {
  EvalComparison,
  EvalRunReport,
  EvalRunSummary,
  InvoiceData,
  InvoiceRecord,
  InvoiceSummary,
  ModelInfo,
  ValidateResponse,
} from "./types";

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(url, init);
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new Error(
      "Could not reach the invoice API. Check that the backend server is running on port 8000."
    );
  }
  if (!resp.ok) {
    let detailMessage: string | null = null;
    try {
      const errBody = await resp.json();
      if (typeof errBody?.detail === "string") {
        detailMessage = errBody.detail;
      } else if (typeof errBody?.detail?.message === "string") {
        detailMessage = errBody.detail.message;
      }
    } catch {
      // keep fallback message
    }
    if (detailMessage) {
      throw new Error(detailMessage);
    }
    if (resp.status >= 500) {
      throw new Error(
        `The invoice API returned a server error (${resp.status}). Check that the backend is running on port 8000 and retry.`
      );
    }
    throw new Error(`Request could not be completed (${resp.status}).`);
  }
  return resp.json() as Promise<T>;
}

export function fetchHealth(): Promise<{
  status: string;
  openrouter_configured: boolean;
}> {
  return apiFetch("/api/health");
}

export function fetchModels(): Promise<{
  default_model: string;
  models: ModelInfo[];
}> {
  return apiFetch("/api/models");
}

export function uploadInvoice(
  file: File,
  model: string
): Promise<InvoiceRecord> {
  const form = new FormData();
  form.append("file", file);
  form.append("model", model);
  return apiFetch("/api/invoices/upload", {
    method: "POST",
    body: form,
  });
}

export function fetchInvoices(status?: string): Promise<{
  items: InvoiceSummary[];
  counts: Record<string, number>;
}> {
  const query = status && status !== "all" ? `?status=${encodeURIComponent(status)}` : "";
  return apiFetch(`/api/invoices${query}`);
}

export function fetchInvoice(id: string): Promise<InvoiceRecord> {
  return apiFetch(`/api/invoices/${encodeURIComponent(id)}`);
}

export function validateInvoiceEdits(
  id: string,
  data: InvoiceData,
  signal?: AbortSignal
): Promise<ValidateResponse> {
  return apiFetch(`/api/invoices/${encodeURIComponent(id)}/validate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
    signal,
  });
}

export function submitInvoiceReview(
  id: string,
  action: "approved" | "rejected" | "edited",
  data: InvoiceData,
  note?: string
): Promise<InvoiceRecord> {
  return apiFetch(`/api/invoices/${encodeURIComponent(id)}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, data, note: note?.trim() || null }),
  });
}

export function fetchEvalRuns(): Promise<EvalRunSummary[]> {
  return apiFetch("/api/evals/runs");
}

export function fetchEvalRun(runId: string): Promise<EvalRunReport> {
  return apiFetch(`/api/evals/runs/${encodeURIComponent(runId)}`);
}

export function triggerEvalRun(params: {
  model: string;
  mode: "mock" | "live";
  max_cost_usd?: number;
}): Promise<EvalRunReport> {
  return apiFetch("/api/evals/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
}

export function compareEvalRuns(
  baselineRunId: string,
  candidateRunId: string
): Promise<EvalComparison> {
  const qs = new URLSearchParams({
    baseline_run_id: baselineRunId,
    candidate_run_id: candidateRunId,
  });
  return apiFetch(`/api/evals/compare?${qs.toString()}`);
}
