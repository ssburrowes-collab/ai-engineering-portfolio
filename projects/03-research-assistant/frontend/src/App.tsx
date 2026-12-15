import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { X } from "lucide-react";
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
const TAB_ORDER: Tab[] = ["studio", "history", "evals"];

function readInitialTab(): Tab {
  if (typeof window === "undefined") return "studio";
  const raw = new URLSearchParams(window.location.search).get("tab");
  if (raw === "history" || raw === "evals" || raw === "studio") return raw;
  return "studio";
}

export default function App() {
  const [tab, setTab] = useState<Tab>(readInitialTab);
  const [loading, setLoading] = useState(true);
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
    setLoading(true);
    const results = await Promise.allSettled([
      fetchHealth(),
      fetchModels(),
      fetchResearchRuns(),
      fetchEvalRuns(),
    ]);
    if (seq !== loadSeqRef.current) return;

    const errors: string[] = [];
    const [hRes, mRes, rRes, eRes] = results;

    if (hRes.status === "fulfilled") setHealth(hRes.value);
    else errors.push(`Health: ${hRes.reason instanceof Error ? hRes.reason.message : "failed"}`);

    if (mRes.status === "fulfilled") {
      setModels(mRes.value.models);
      setDefaultModel(mRes.value.default_model);
    } else {
      errors.push(`Models: ${mRes.reason instanceof Error ? mRes.reason.message : "failed"}`);
    }

    if (rRes.status === "fulfilled") setRuns(rRes.value);
    else errors.push(`History: ${rRes.reason instanceof Error ? rRes.reason.message : "failed"}`);

    if (eRes.status === "fulfilled") setEvalRuns(eRes.value);
    else errors.push(`Evals: ${eRes.reason instanceof Error ? eRes.reason.message : "failed"}`);

    setLoadError(
      errors.length > 0
        ? `Some data failed to load (${errors.join("; ")}). Check that the backend API is running.`
        : null,
    );
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleOpenRun = useCallback(async (runId: string) => {
    try {
      const rec = await fetchResearchRun(runId);
      setActiveRun(rec);
      setLoadError(null);
      setTab("studio");
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to open research run");
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const initialRunId = new URLSearchParams(window.location.search).get("run");
    if (initialRunId) {
      void handleOpenRun(initialRunId);
    }
  }, [handleOpenRun]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    params.set("tab", tab);
    if (activeRun?.run_id) params.set("run", activeRun.run_id);
    else params.delete("run");
    const nextUrl = `${window.location.pathname}?${params.toString()}`;
    window.history.replaceState(null, "", nextUrl);

    const tabLabel =
      tab === "studio"
        ? activeRun
          ? `${activeRun.topic.slice(0, 40)} - Research Studio`
          : "Research Studio"
        : tab === "history"
          ? "Saved Runs"
          : "Eval Dashboard";
    document.title = `${tabLabel} | Research Assistant`;
  }, [tab, activeRun]);

  function switchTab(next: Tab) {
    setTab(next);
    setLoadError(null);
  }

  function handleTabKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const idx = TAB_ORDER.indexOf(tab);
    if (e.key === "ArrowRight") {
      e.preventDefault();
      switchTab(TAB_ORDER[(idx + 1) % TAB_ORDER.length]);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      switchTab(TAB_ORDER[(idx - 1 + TAB_ORDER.length) % TAB_ORDER.length]);
    }
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>Research Assistant</h1>
          <div className="header-meta">
            {health
              ? `${health.run_count} saved ${health.run_count === 1 ? "run" : "runs"} | OpenRouter: ${
                  health.openrouter_configured ? "live API connected" : "offline mock mode"
                }`
              : loadError
                ? "API offline"
                : "Connecting to research API..."}
          </div>
        </div>

        <div
          className="nav-tabs"
          role="tablist"
          aria-label="Primary navigation"
          onKeyDown={handleTabKeyDown}
        >
          <button
            id="tab-studio"
            type="button"
            role="tab"
            aria-selected={tab === "studio"}
            aria-controls="panel-studio"
            className={tab === "studio" ? "active" : ""}
            onClick={() => switchTab("studio")}
          >
            Research Studio
          </button>
          <button
            id="tab-history"
            type="button"
            role="tab"
            aria-selected={tab === "history"}
            aria-controls="panel-history"
            className={tab === "history" ? "active" : ""}
            onClick={() => switchTab("history")}
          >
            History ({runs.length})
          </button>
          <button
            id="tab-evals"
            type="button"
            role="tab"
            aria-selected={tab === "evals"}
            aria-controls="panel-evals"
            className={tab === "evals" ? "active" : ""}
            onClick={() => switchTab("evals")}
          >
            Eval Dashboard
          </button>
        </div>
      </header>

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
            id="panel-studio"
            role="tabpanel"
            aria-labelledby="tab-studio"
            hidden={tab !== "studio"}
          >
            <ResearchStudioView
              models={models}
              defaultModel={defaultModel}
              activeRun={activeRun}
              recentRuns={runs}
              onOpenRun={handleOpenRun}
              onClearRun={() => setActiveRun(null)}
              onRunComplete={async (rec) => {
                setActiveRun(rec);
                await loadAll();
              }}
            />
          </div>
          <div
            id="panel-history"
            role="tabpanel"
            aria-labelledby="tab-history"
            hidden={tab !== "history"}
          >
            <HistoryView
              loading={loading}
              runs={runs}
              activeRunId={activeRun?.run_id ?? null}
              onOpenRun={handleOpenRun}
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
