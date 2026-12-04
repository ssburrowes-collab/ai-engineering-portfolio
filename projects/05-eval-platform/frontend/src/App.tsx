import { useCallback, useEffect, useRef, useState } from "react";
import { getHealth, getProjectsOverview, listModels, listRuns } from "./api";
import { CompareGateView } from "./components/CompareGateView";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ExperimentLabView } from "./components/ExperimentLabView";
import { PortfolioOverviewView } from "./components/PortfolioOverviewView";
import type {
  HealthResponse,
  ModelInfo,
  ProjectEvalOverview,
  ProjectRunSummary,
} from "./types";

type Tab = "overview" | "compare" | "lab";

export function App() {
  const [tab, setTab] = useState<Tab>("overview");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [defaultModel, setDefaultModel] = useState<string>("openai/gpt-4o-mini");
  const [projects, setProjects] = useState<ProjectEvalOverview[]>([]);
  const [runs, setRuns] = useState<ProjectRunSummary[]>([]);
  const [selectedCompareProject, setSelectedCompareProject] = useState<string | undefined>(
    undefined,
  );
  const [refreshToken, setRefreshToken] = useState<number>(0);
  const [startupError, setStartupError] = useState<string | null>(null);

  const loadSeqRef = useRef(0);

  const loadAll = useCallback(async () => {
    const seq = ++loadSeqRef.current;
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
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  function handleSelectProjectForCompare(projectId: string) {
    setSelectedCompareProject(projectId);
    setTab("compare");
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1 style={{ margin: 0, fontSize: 22 }}>Evaluation & Regression Gate Platform</h1>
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
        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={tab === "overview" ? "active" : ""}
            onClick={() => setTab("overview")}
          >
            Portfolio Overview
          </button>
          <button
            type="button"
            className={tab === "compare" ? "active" : ""}
            onClick={() => setTab("compare")}
          >
            Compare & Gate
          </button>
          <button
            type="button"
            className={tab === "lab" ? "active" : ""}
            onClick={() => setTab("lab")}
          >
            Prompt A/B Lab
          </button>
        </nav>
      </header>

      {startupError && (
        <div className="error-banner" role="alert">
          Failed to load evaluation data: {startupError}
        </div>
      )}

      <main>
        <ErrorBoundary>
          <div hidden={tab !== "overview"}>
            <PortfolioOverviewView
              projects={projects}
              runs={runs}
              onSelectProjectForCompare={handleSelectProjectForCompare}
            />
          </div>
          <div hidden={tab !== "compare"}>
            <CompareGateView
              projects={projects}
              initialProjectId={selectedCompareProject}
              refreshToken={refreshToken}
            />
          </div>
          <div hidden={tab !== "lab"}>
            <ExperimentLabView
              models={models}
              defaultModel={defaultModel}
              openrouterConfigured={Boolean(health?.openrouter_configured)}
              onRunComplete={() => {
                void loadAll();
              }}
            />
          </div>
        </ErrorBoundary>
      </main>
    </div>
  );
}
