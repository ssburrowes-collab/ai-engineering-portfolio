import { useCallback, useEffect, useState } from "react";
import { BarChart3, CheckSquare, FileText, RefreshCw, Upload } from "lucide-react";
import { fetchHealth, fetchModels } from "./api";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { EvalDashboardView } from "./components/EvalDashboardView";
import { ReviewQueueView } from "./components/ReviewQueueView";
import { UploadView } from "./components/UploadView";
import type { InvoiceRecord, ModelInfo } from "./types";

export type Tab = "upload" | "review" | "evals";
export type HealthStatus = "loading" | "openrouter" | "mock" | "offline";
export type ModelsStatus = "loading" | "ready" | "error";

function readInitialUrlState(): {
  tab: Tab;
  invoiceId: string | null;
  runId: string | null;
} {
  const params = new URLSearchParams(window.location.search);
  const rawTab = params.get("tab");
  const tab: Tab =
    rawTab === "review" || rawTab === "evals" || rawTab === "upload"
      ? rawTab
      : "upload";
  return {
    tab,
    invoiceId: params.get("invoice"),
    runId: params.get("run"),
  };
}

export default function App() {
  const initial = readInitialUrlState();
  const [tab, setTab] = useState<Tab>(initial.tab);
  const [healthStatus, setHealthStatus] = useState<HealthStatus>("loading");
  const [modelsStatus, setModelsStatus] = useState<ModelsStatus>("loading");
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState("google/gemini-2.5-flash");
  const [reviewTargetId, setReviewTargetId] = useState<string | null>(
    initial.invoiceId
  );
  const [evalTargetRunId, setEvalTargetRunId] = useState<string | null>(
    initial.runId
  );
  const [lastUploadResult, setLastUploadResult] = useState<InvoiceRecord | null>(
    null
  );
  const [hasUnsavedReviewEdits, setHasUnsavedReviewEdits] = useState(false);

  const loadBootstrap = useCallback(() => {
    setHealthStatus("loading");
    setModelsStatus("loading");

    fetchHealth()
      .then((h) => setHealthStatus(h.openrouter_configured ? "openrouter" : "mock"))
      .catch(() => setHealthStatus("offline"));

    fetchModels()
      .then((res) => {
        setModels(res.models);
        setModelsStatus("ready");
        if (res.default_model) {
          setSelectedModel(res.default_model);
        }
      })
      .catch(() => {
        setModels([]);
        setModelsStatus("error");
      });
  }, []);

  useEffect(() => {
    loadBootstrap();
  }, [loadBootstrap]);

  useEffect(() => {
    const params = new URLSearchParams();
    if (tab !== "upload") {
      params.set("tab", tab);
    }
    if (tab === "review" && reviewTargetId) {
      params.set("invoice", reviewTargetId);
    }
    if (tab === "evals" && evalTargetRunId) {
      params.set("run", evalTargetRunId);
    }
    const qs = params.toString();
    const nextUrl = qs ? `?${qs}` : window.location.pathname;
    window.history.replaceState(null, "", nextUrl);
  }, [tab, reviewTargetId, evalTargetRunId]);

  useEffect(() => {
    function onPopState() {
      const next = readInitialUrlState();
      setTab(next.tab);
      setReviewTargetId(next.invoiceId);
      setEvalTargetRunId(next.runId);
    }
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  function handleTabSwitch(nextTab: Tab) {
    if (nextTab === tab) return;
    if (
      tab === "review" &&
      hasUnsavedReviewEdits &&
      !window.confirm(
        "You have unsaved edits in the Review Queue. Leave this tab and discard them?"
      )
    ) {
      return;
    }
    setHasUnsavedReviewEdits(false);
    setTab(nextTab);
  }

  const healthMeta: Record<
    HealthStatus,
    { label: string; className: string; title: string }
  > = {
    loading: {
      label: "Checking API...",
      className: "health-pill",
      title: "Checking backend connection status.",
    },
    openrouter: {
      label: "OpenRouter Ready",
      className: "health-pill ready",
      title: "Connected to backend with live OpenRouter API key configured.",
    },
    mock: {
      label: "Mock Mode",
      className: "health-pill mock",
      title:
        "Connected to backend without an OpenRouter key. Extractions run through the offline deterministic mock extractor at $0.00.",
    },
    offline: {
      label: "API Offline",
      className: "health-pill offline",
      title:
        "Backend API on port 8000 is unreachable. Start the FastAPI server and click Retry.",
    },
  };

  const currentHealth = healthMeta[healthStatus];

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <FileText size={18} aria-hidden="true" style={{ color: "var(--accent)" }} />
          <span>AI Invoice Processor</span>
        </div>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={`nav-tab ${tab === "upload" ? "active" : ""}`}
            aria-current={tab === "upload" ? "page" : undefined}
            onClick={() => handleTabSwitch("upload")}
          >
            <Upload size={15} aria-hidden="true" /> Upload & Extract
          </button>
          <button
            type="button"
            className={`nav-tab ${tab === "review" ? "active" : ""}`}
            aria-current={tab === "review" ? "page" : undefined}
            onClick={() => handleTabSwitch("review")}
          >
            <CheckSquare size={15} aria-hidden="true" /> Review Queue
          </button>
          <button
            type="button"
            className={`nav-tab ${tab === "evals" ? "active" : ""}`}
            aria-current={tab === "evals" ? "page" : undefined}
            onClick={() => handleTabSwitch("evals")}
          >
            <BarChart3 size={15} aria-hidden="true" /> Eval Dashboard
          </button>
        </nav>

        <div className="health-group">
          <span className={currentHealth.className} title={currentHealth.title}>
            {currentHealth.label}
          </span>
          {healthStatus === "offline" && (
            <button
              type="button"
              className="btn btn-compact"
              onClick={loadBootstrap}
              aria-label="Retry API connection"
            >
              <RefreshCw size={13} aria-hidden="true" /> Retry
            </button>
          )}
        </div>
      </header>

      <main className="main-container">
        <ErrorBoundary>
          {tab === "upload" && (
            <UploadView
              models={models}
              modelsStatus={modelsStatus}
              selectedModel={selectedModel}
              onModelChange={setSelectedModel}
              onRetryModels={loadBootstrap}
              result={lastUploadResult}
              onUploaded={(rec) => {
                setLastUploadResult(rec);
                setReviewTargetId(rec.id);
              }}
              onResetResult={() => setLastUploadResult(null)}
              onOpenInReview={(id) => {
                setReviewTargetId(id);
                setTab("review");
              }}
            />
          )}
          {tab === "review" && (
            <ReviewQueueView
              initialInvoiceId={reviewTargetId}
              onSelectedChange={setReviewTargetId}
              onDirtyChange={setHasUnsavedReviewEdits}
            />
          )}
          {tab === "evals" && (
            <EvalDashboardView
              models={models}
              modelsStatus={modelsStatus}
              defaultModel={selectedModel}
              initialRunId={evalTargetRunId}
              onSelectedRunChange={setEvalTargetRunId}
              onRetryModels={loadBootstrap}
            />
          )}
        </ErrorBoundary>
      </main>
    </div>
  );
}
