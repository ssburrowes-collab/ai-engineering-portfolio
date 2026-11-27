import { useEffect, useState } from "react";
import { BarChart3, CheckSquare, FileText, Upload } from "lucide-react";
import { fetchHealth, fetchModels } from "./api";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { EvalDashboardView } from "./components/EvalDashboardView";
import { ReviewQueueView } from "./components/ReviewQueueView";
import { UploadView } from "./components/UploadView";
import type { ModelInfo } from "./types";

type Tab = "upload" | "review" | "evals";

export default function App() {
  const [tab, setTab] = useState<Tab>("upload");
  const [openrouterReady, setOpenrouterReady] = useState(false);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState("google/gemini-2.5-flash");
  const [reviewTargetId, setReviewTargetId] = useState<string | null>(null);

  useEffect(() => {
    fetchHealth()
      .then((h) => setOpenrouterReady(h.openrouter_configured))
      .catch(() => setOpenrouterReady(false));
    fetchModels()
      .then((res) => {
        setModels(res.models);
        if (res.default_model) {
          setSelectedModel(res.default_model);
        }
      })
      .catch(() => {});
  }, []);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <FileText size={18} style={{ color: "var(--accent)" }} />
          <span>AI Invoice Processor</span>
        </div>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={`nav-tab ${tab === "upload" ? "active" : ""}`}
            onClick={() => setTab("upload")}
          >
            <Upload size={15} /> Upload & Extract
          </button>
          <button
            type="button"
            className={`nav-tab ${tab === "review" ? "active" : ""}`}
            onClick={() => setTab("review")}
          >
            <CheckSquare size={15} /> Review Queue
          </button>
          <button
            type="button"
            className={`nav-tab ${tab === "evals" ? "active" : ""}`}
            onClick={() => setTab("evals")}
          >
            <BarChart3 size={15} /> Eval Dashboard
          </button>
        </nav>

        <div className={`health-pill ${openrouterReady ? "ready" : ""}`}>
          {openrouterReady ? "OpenRouter Ready" : "Mock Mode"}
        </div>
      </header>

      <main className="main-container">
        <ErrorBoundary>
          {tab === "upload" && (
            <UploadView
              models={models}
              selectedModel={selectedModel}
              onModelChange={setSelectedModel}
              onUploaded={(rec) => setReviewTargetId(rec.id)}
              onOpenInReview={(id) => {
                setReviewTargetId(id);
                setTab("review");
              }}
            />
          )}
          {tab === "review" && (
            <ReviewQueueView initialInvoiceId={reviewTargetId} />
          )}
          {tab === "evals" && (
            <EvalDashboardView models={models} defaultModel={selectedModel} />
          )}
        </ErrorBoundary>
      </main>
    </div>
  );
}
