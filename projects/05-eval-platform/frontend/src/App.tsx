import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { getHealth, getProjectsOverview, listModels, listRuns } from "./api";
import { CompareGateView } from "./components/CompareGateView";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ExperimentLabView } from "./components/ExperimentLabView";
import { PortfolioOverviewView } from "./components/PortfolioOverviewView";
import { RunDetailDrawer } from "./components/RunDetailDrawer";
import type {
  CompareSelectionRequest,
  HealthResponse,
  ModelInfo,
  ProjectEvalOverview,
  ProjectRunSummary,
} from "./types";

type Tab = "overview" | "compare" | "lab";
const TAB_ORDER: Tab[] = ["overview", "compare", "lab"];

export function App() {
  const [tab, setTab] = useState<Tab>("overview");
  const [loading, setLoading] = useState<boolean>(true);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [defaultModel, setDefaultModel] = useState<string>("openai/gpt-4o-mini");
  const [projects, setProjects] = useState<ProjectEvalOverview[]>([]);
  const [runs, setRuns] = useState<ProjectRunSummary[]>([]);
  const [compareSelection, setCompareSelection] = useState<CompareSelectionRequest | null>(null);
  const [inspectTarget, setInspectTarget] = useState<{
    projectId: string;
    runId: string;
    focusCaseId?: string;
  } | null>(null);
  const [refreshToken, setRefreshToken] = useState<number>(0);
  const [startupError, setStartupError] = useState<string | null>(null);

  const loadSeqRef = useRef(0);
  const selectSeqRef = useRef(0);

  const loadAll = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    setLoading(true);
    try {
      const [h, m, ov, r] = await Promise.all([
        getHealth(),
        listModels(),
        getProjectsOverview(),
        listRuns(undefined, 100),
      ]);
      if (seq !== loadSeqRef.current) return;
      setHealth(h);
      setModels(m.models);
      setDefaultModel(m.default_model);
      setProjects(ov.projects);
      setRuns(r.runs);
      setRefreshToken((n) => n + 1);
      setStartupError(null);
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setStartupError(err instanceof Error ? err.message : String(err));
    } finally {
      if (seq === loadSeqRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  function handleSelectProjectForCompare(projectId: string) {
    setCompareSelection({ projectId, seq: ++selectSeqRef.current });
    setTab("compare");
  }

  function handleCompareRuns(projectId: string, baselineId: string, candidateId: string) {
    setCompareSelection({
      projectId,
      baselineId,
      candidateId,
      seq: ++selectSeqRef.current,
    });
    setTab("compare");
  }

  function handleInspectRun(projectId: string, runId: string, focusCaseId?: string) {
    setInspectTarget({ projectId, runId, focusCaseId });
  }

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
          <h1>Evaluation &amp; Regression Gate Platform</h1>
          <div className="muted small">
            {health
              ? `${health.project_count} portfolio builds tracked | ${health.total_runs} runs | OpenRouter ${
                  health.openrouter_configured ? "configured" : "offline"
                }`
              : startupError
                ? "Evaluation API unreachable"
                : "Connecting to evaluation API..."}
          </div>
        </div>
        <div
          className="nav-tabs"
          role="tablist"
          aria-label="Primary navigation"
          onKeyDown={handleTabKeyDown}
        >
          <button
            id="tab-overview"
            type="button"
            role="tab"
            aria-selected={tab === "overview"}
            aria-controls="panel-overview"
            className={tab === "overview" ? "active" : ""}
            onClick={() => setTab("overview")}
          >
            Portfolio Overview
          </button>
          <button
            id="tab-compare"
            type="button"
            role="tab"
            aria-selected={tab === "compare"}
            aria-controls="panel-compare"
            className={tab === "compare" ? "active" : ""}
            onClick={() => setTab("compare")}
          >
            Compare &amp; Gate
          </button>
          <button
            id="tab-lab"
            type="button"
            role="tab"
            aria-selected={tab === "lab"}
            aria-controls="panel-lab"
            className={tab === "lab" ? "active" : ""}
            onClick={() => setTab("lab")}
          >
            Prompt A/B Lab
          </button>
        </div>
      </header>

      {startupError && (
        <div className="error-banner" role="alert">
          <div className="row-between">
            <span>Failed to load evaluation data: {startupError}</span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                void loadAll();
              }}
            >
              Retry
            </button>
          </div>
        </div>
      )}

      <main>
        <ErrorBoundary>
          <div
            id="panel-overview"
            role="tabpanel"
            aria-labelledby="tab-overview"
            hidden={tab !== "overview"}
          >
            <PortfolioOverviewView
              loading={loading}
              projects={projects}
              runs={runs}
              onSelectProjectForCompare={handleSelectProjectForCompare}
              onInspectRun={handleInspectRun}
            />
          </div>
          <div
            id="panel-compare"
            role="tabpanel"
            aria-labelledby="tab-compare"
            hidden={tab !== "compare"}
          >
            <CompareGateView
              projects={projects}
              selection={compareSelection}
              refreshToken={refreshToken}
              onInspectRun={handleInspectRun}
            />
          </div>
          <div
            id="panel-lab"
            role="tabpanel"
            aria-labelledby="tab-lab"
            hidden={tab !== "lab"}
          >
            <ExperimentLabView
              models={models}
              defaultModel={defaultModel}
              openrouterConfigured={Boolean(health?.openrouter_configured)}
              onRunComplete={() => {
                void loadAll();
              }}
              onCompareRuns={handleCompareRuns}
            />
          </div>
        </ErrorBoundary>
      </main>

      <RunDetailDrawer
        projectId={inspectTarget?.projectId ?? null}
        runId={inspectTarget?.runId ?? null}
        focusCaseId={inspectTarget?.focusCaseId ?? null}
        onClose={() => setInspectTarget(null)}
      />
    </div>
  );
}
