import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { AlertTriangle, X } from "lucide-react";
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
const TAB_ORDER: Tab[] = ["console", "appointments", "evals"];

function plural(n: number, singular: string, pluralForm: string): string {
  return `${n} ${n === 1 ? singular : pluralForm}`;
}

export default function App() {
  const [tab, setTab] = useState<Tab>("console");
  const [loading, setLoading] = useState(true);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [defaultModel, setDefaultModel] = useState("openai/gpt-4o-mini");
  const [voices, setVoices] = useState<VoiceInfo[]>([]);
  const [defaultVoice, setDefaultVoice] = useState("en-US-AvaMultilingualNeural");
  const [voiceWarning, setVoiceWarning] = useState<string | null>(null);
  const [appointments, setAppointments] = useState<AppointmentRecord[]>([]);
  const [escalations, setEscalations] = useState<EscalationRecord[]>([]);
  const [evalRuns, setEvalRuns] = useState<EvalRunSummary[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [urgentDismissedCount, setUrgentDismissedCount] = useState(0);
  const loadSeqRef = useRef(0);

  const loadAll = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    setLoading(true);
    let voicesFailed = false;
    try {
      const [h, m, v, a, e, r] = await Promise.all([
        fetchHealth(),
        fetchModels(),
        fetchVoices().catch(() => {
          voicesFailed = true;
          return { default_voice: "browser", voices: [] };
        }),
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
      setVoiceWarning(
        voicesFailed
          ? "Neural TTS voice list unavailable; using browser speech fallback."
          : null,
      );
      setAppointments(a);
      setEscalations(e);
      setEvalRuns(r);
      setLoadError(null);
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load application data");
    } finally {
      if (seq === loadSeqRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const urgentCount = escalations.filter((e) => e.urgency === "urgent").length;

  function handleTabKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const idx = TAB_ORDER.indexOf(tab);
    if (e.key === "ArrowRight") {
      e.preventDefault();
      setTab(TAB_ORDER[(idx + 1) % TAB_ORDER.length]);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      setTab(TAB_ORDER[(idx - 1 + TAB_ORDER.length) % TAB_ORDER.length]);
    }
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>Harborview Dental Voice Receptionist</h1>
          <div className="header-meta">
            {health
              ? `${plural(health.active_appointment_count, "active booking", "active bookings")} | ${plural(
                  health.escalation_count,
                  "escalation",
                  "escalations",
                )} | OpenRouter: ${health.openrouter_configured ? "connected" : "mock fallback"}`
              : loadError
                ? "Receptionist API unreachable"
                : "Connecting to clinic desk..."}
          </div>
        </div>

        <div
          className="nav-tabs"
          role="tablist"
          aria-label="Primary navigation"
          onKeyDown={handleTabKeyDown}
        >
          <button
            id="tab-console"
            type="button"
            role="tab"
            aria-selected={tab === "console"}
            aria-controls="panel-console"
            className={tab === "console" ? "active" : ""}
            onClick={() => setTab("console")}
          >
            Voice Console
          </button>
          <button
            id="tab-appointments"
            type="button"
            role="tab"
            aria-selected={tab === "appointments"}
            aria-controls="panel-appointments"
            className={tab === "appointments" ? "active" : ""}
            onClick={() => setTab("appointments")}
          >
            <span>Appointments &amp; Escalations</span>
            {urgentCount > 0 && (
              <span className="badge badge-danger" aria-label={`${urgentCount} urgent escalations`}>
                {urgentCount} urgent
              </span>
            )}
          </button>
          <button
            id="tab-evals"
            type="button"
            role="tab"
            aria-selected={tab === "evals"}
            aria-controls="panel-evals"
            className={tab === "evals" ? "active" : ""}
            onClick={() => setTab("evals")}
          >
            Eval Dashboard
          </button>
        </div>
      </header>

      {urgentCount > urgentDismissedCount && (
        <div className="error-banner" role="alert">
          <div className="row-between">
            <span className="row">
              <AlertTriangle size={16} aria-hidden="true" />
              <strong>
                {plural(urgentCount, "urgent clinical escalation requires", "urgent clinical escalations require")}{" "}
                staff follow-up.
              </strong>
            </span>
            <div className="row">
              <button
                type="button"
                className="btn btn-sm btn-danger"
                onClick={() => setTab("appointments")}
              >
                View escalations
              </button>
              <button
                type="button"
                className="btn btn-sm"
                aria-label="Dismiss urgent alert"
                onClick={() => setUrgentDismissedCount(urgentCount)}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      )}

      {voiceWarning && (
        <div className="warn-banner" role="status">
          <div className="row-between">
            <span>{voiceWarning}</span>
            <button
              type="button"
              className="btn btn-sm"
              aria-label="Dismiss voice warning"
              onClick={() => setVoiceWarning(null)}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {loadError && (
        <div className="error-banner" role="alert">
          <div className="row-between">
            <span>{loadError}</span>
            <div className="row">
              <button type="button" className="btn btn-sm" onClick={() => void loadAll()}>
                Retry
              </button>
              <button
                type="button"
                className="btn btn-sm"
                aria-label="Dismiss error"
                onClick={() => setLoadError(null)}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      )}

      <main>
        <ErrorBoundary>
          <div
            id="panel-console"
            role="tabpanel"
            aria-labelledby="tab-console"
            hidden={tab !== "console"}
          >
            <VoiceConsoleView
              models={models}
              defaultModel={defaultModel}
              voices={voices}
              defaultVoice={defaultVoice}
              onAfterTurn={loadAll}
            />
          </div>
          <div
            id="panel-appointments"
            role="tabpanel"
            aria-labelledby="tab-appointments"
            hidden={tab !== "appointments"}
          >
            <AppointmentsView
              loading={loading}
              appointments={appointments}
              escalations={escalations}
              onRefresh={loadAll}
            />
          </div>
          <div
            id="panel-evals"
            role="tabpanel"
            aria-labelledby="tab-evals"
            hidden={tab !== "evals"}
          >
            <EvalDashboardView
              loading={loading}
              runs={evalRuns}
              models={models}
              defaultModel={defaultModel}
              openrouterConfigured={Boolean(health?.openrouter_configured)}
              onRefresh={loadAll}
            />
          </div>
        </ErrorBoundary>
      </main>
    </div>
  );
}
