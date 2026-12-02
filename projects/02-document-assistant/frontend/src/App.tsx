import { useCallback, useEffect, useState } from "react";
import {
  fetchDocuments,
  fetchEvalRuns,
  fetchHealth,
  fetchModels,
} from "./api";
import { AskView } from "./components/AskView";
import { DocumentsView } from "./components/DocumentsView";
import { EvalDashboardView } from "./components/EvalDashboardView";
import type {
  DocumentRecord,
  EvalRunSummary,
  HealthResponse,
  ModelInfo,
} from "./types";

type Tab = "documents" | "ask" | "evals";

export default function App() {
  const [tab, setTab] = useState<Tab>("documents");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [defaultModel, setDefaultModel] = useState("google/gemini-2.5-flash");
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [evalRuns, setEvalRuns] = useState<EvalRunSummary[]>([]);

  const loadAll = useCallback(async () => {
    const [h, m, docs, runs] = await Promise.all([
      fetchHealth(),
      fetchModels(),
      fetchDocuments(),
      fetchEvalRuns(),
    ]);
    setHealth(h);
    setModels(m.models);
    setDefaultModel(m.default_model);
    setDocuments(docs);
    setEvalRuns(runs);
  }, []);

  useEffect(() => {
    let active = true;
    loadAll().catch(() => {
      if (!active) return;
    });
    return () => {
      active = false;
    };
  }, [loadAll]);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1 style={{ margin: 0, fontSize: 20 }}>Document Assistant (Hybrid RAG)</h1>
          <div style={{ fontSize: 12, color: "var(--muted)" }}>
            {health
              ? `${health.document_count} docs, ${health.chunk_count} chunks | OpenRouter: ${
                  health.openrouter_configured ? "connected" : "mock fallback"
                }`
              : "Connecting..."}
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            type="button"
            className={tab === "documents" ? "active" : ""}
            onClick={() => setTab("documents")}
          >
            Documents
          </button>
          <button
            type="button"
            className={tab === "ask" ? "active" : ""}
            onClick={() => setTab("ask")}
          >
            Ask &amp; Inspect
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

      <main>
        {tab === "documents" && (
          <DocumentsView documents={documents} onRefresh={loadAll} />
        )}
        {tab === "ask" && (
          <AskView models={models} defaultModel={defaultModel} />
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
      </main>
    </div>
  );
}
