import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchAppointments,
  fetchEscalations,
  fetchEvalRuns,
  fetchHealth,
  fetchModels,
  fetchVoices,
} from "./api";
import { AppointmentsView } from "./components/AppointmentsView";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { EvalDashboardView } from "./components/EvalDashboardView";
import { VoiceConsoleView } from "./components/VoiceConsoleView";
import type {
  AppointmentRecord,
  EscalationRecord,
  EvalRunSummary,
  HealthResponse,
  ModelInfo,
  VoiceInfo,
} from "./types";

type Tab = "console" | "appointments" | "evals";

export default function App() {
  const [tab, setTab] = useState<Tab>("console");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [defaultModel, setDefaultModel] = useState("openai/gpt-4o-mini");
  const [voices, setVoices] = useState<VoiceInfo[]>([]);
  const [defaultVoice, setDefaultVoice] = useState("en-US-AvaMultilingualNeural");
  const [appointments, setAppointments] = useState<AppointmentRecord[]>([]);
  const [escalations, setEscalations] = useState<EscalationRecord[]>([]);
  const [evalRuns, setEvalRuns] = useState<EvalRunSummary[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const loadSeqRef = useRef(0);

  const loadAll = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    try {
      const [h, m, v, a, e, r] = await Promise.all([
        fetchHealth(),
        fetchModels(),
        fetchVoices().catch(() => ({ default_voice: "en-US-AvaMultilingualNeural", voices: [] })),
        fetchAppointments(),
        fetchEscalations(),
        fetchEvalRuns(),
      ]);
      if (seq !== loadSeqRef.current) return;
      setHealth(h);
      setModels(m.models);
      setDefaultModel(m.default_model);
      if (v) {
        setVoices(v.voices);
        setDefaultVoice(v.default_voice);
      }
      setAppointments(a);
      setEscalations(e);
      setEvalRuns(r);
      setLoadError(null);
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load application data");
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1 style={{ margin: 0, fontSize: 20 }}>Voice Receptionist (Harborview Dental)</h1>
          <div style={{ fontSize: 12, color: "var(--muted)" }}>
            {health
              ? `${health.active_appointment_count} active bookings, ${health.escalation_count} escalations | OpenRouter: ${
                  health.openrouter_configured ? "connected" : "mock fallback"
                }`
              : "Connecting..."}
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={tab === "console" ? "active" : ""}
            onClick={() => setTab("console")}
          >
            Voice Console
          </button>
          <button
            type="button"
            className={tab === "appointments" ? "active" : ""}
            onClick={() => setTab("appointments")}
          >
            Appointments &amp; Escalations
          </button>
          <button
            type="button"
            className={tab === "evals" ? "active" : ""}
            onClick={() => setTab("evals")}
          >
            Eval Dashboard
          </button>
        </nav>
      </header>

      {loadError && (
        <div className="error-banner" role="alert">
          {loadError}
        </div>
      )}

      <main>
        <ErrorBoundary>
          <div hidden={tab !== "console"}>
            <VoiceConsoleView
              models={models}
              defaultModel={defaultModel}
              voices={voices}
              defaultVoice={defaultVoice}
              onAfterTurn={loadAll}
            />
          </div>
          {tab === "appointments" && (
            <AppointmentsView
              appointments={appointments}
              escalations={escalations}
              onRefresh={loadAll}
            />
          )}
          {tab === "evals" && (
            <EvalDashboardView
              runs={evalRuns}
              models={models}
              defaultModel={defaultModel}
              openrouterConfigured={Boolean(health?.openrouter_configured)}
              onRefresh={loadAll}
            />
          )}
        </ErrorBoundary>
      </main>
    </div>
  );
}
