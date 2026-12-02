import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchEvalRuns,
  fetchHealth,
  fetchModels,
  fetchResearchRun,
  fetchResearchRuns,
} from "./api";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { EvalDashboardView } from "./components/EvalDashboardView";
import { HistoryView } from "./components/HistoryView";
import { ResearchStudioView } from "./components/ResearchStudioView";
import type {
  EvalRunSummary,
  HealthResponse,
  ModelInfo,
  ResearchRunRecord,
  ResearchRunSummary,
} from "./types";

type Tab = "studio" | "history" | "evals";

export default function App() {
  const [tab, setTab] = useState<Tab>("studio");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [defaultModel, setDefaultModel] = useState("openai/gpt-4o-mini");
  const [runs, setRuns] = useState<ResearchRunSummary[]>([]);
  const [evalRuns, setEvalRuns] = useState<EvalRunSummary[]>([]);
  const [activeRun, setActiveRun] = useState<ResearchRunRecord | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const loadSeqRef = useRef(0);

  const loadAll = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    try {
      const [h, m, r, e] = await Promise.all([
        fetchHealth(),
        fetchModels(),
        fetchResearchRuns(),
        fetchEvalRuns(),
      ]);
      if (seq !== loadSeqRef.current) return;
      setHealth(h);
      setModels(m.models);
      setDefaultModel(m.default_model);
      setRuns(r);
      setEvalRuns(e);
      setLoadError(null);
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load application data");
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleOpenRun = async (runId: string) => {
    try {
      const rec = await fetchResearchRun(runId);
      setActiveRun(rec);
      setLoadError(null);
      setTab("studio");
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to open research run");
    }
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1 style={{ margin: 0, fontSize: 20 }}>Research Assistant</h1>
          <div style={{ fontSize: 12, color: "var(--muted)" }}>
            {health
              ? `${health.run_count} saved runs | OpenRouter: ${
                  health.openrouter_configured ? "connected" : "mock fallback"
                }`
              : "Connecting..."}
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={tab === "studio" ? "active" : ""}
            onClick={() => setTab("studio")}
          >
            Research Studio
          </button>
          <button
            type="button"
            className={tab === "history" ? "active" : ""}
            onClick={() => setTab("history")}
          >
            History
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
          {tab === "studio" && (
            <ResearchStudioView
              models={models}
              defaultModel={defaultModel}
              activeRun={activeRun}
              onRunComplete={async (rec) => {
                setActiveRun(rec);
                await loadAll();
              }}
            />
          )}
          {tab === "history" && (
            <HistoryView runs={runs} onOpenRun={handleOpenRun} onRefresh={loadAll} />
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
