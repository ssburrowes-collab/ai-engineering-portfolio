import type {
  AppointmentRecord,
  EscalationRecord,
  EvalRunReport,
  EvalRunSummary,
  HealthResponse,
  ModelsResponse,
  TurnRecord,
  VoicesResponse,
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

export async function fetchVoices(): Promise<VoicesResponse> {
  return jsonFetch<VoicesResponse>("/api/voices");
}

export async function fetchTtsAudio(
  text: string,
  voice: string,
  signal?: AbortSignal,
): Promise<Blob> {
  const res = await fetch("/api/tts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, voice }),
    signal,
  });
  if (!res.ok) {
    throw new Error(`TTS HTTP ${res.status}`);
  }
  return res.blob();
}

export async function sendTurn(payload: {
  call_id?: string;
  user_text: string;
  model?: string;
}): Promise<TurnRecord> {
  return jsonFetch<TurnRecord>("/api/calls/turn", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchAppointments(): Promise<AppointmentRecord[]> {
  const data = await jsonFetch<{ appointments: AppointmentRecord[] }>("/api/appointments");
  return data.appointments;
}

export async function cancelAppointment(code: string): Promise<AppointmentRecord> {
  return jsonFetch<AppointmentRecord>(`/api/appointments/${encodeURIComponent(code)}`, {
    method: "DELETE",
  });
}

export async function fetchEscalations(): Promise<EscalationRecord[]> {
  const data = await jsonFetch<{ escalations: EscalationRecord[] }>("/api/escalations");
  return data.escalations;
}

export async function fetchEvalRuns(): Promise<EvalRunSummary[]> {
  const data = await jsonFetch<{ runs: EvalRunSummary[] }>("/api/evals/runs");
  return data.runs;
}

export async function triggerEvalRun(payload: {
  mode: "mock" | "live";
  model?: string;
  max_cost_usd?: number;
}): Promise<EvalRunReport> {
  return jsonFetch<EvalRunReport>("/api/evals/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}
