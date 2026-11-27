import { useState, type DragEvent, type FormEvent } from "react";
import { ArrowRight, FileUp } from "lucide-react";
import { uploadInvoice } from "../api";
import type { InvoiceRecord, ModelInfo } from "../types";

interface UploadViewProps {
  models: ModelInfo[];
  selectedModel: string;
  onModelChange: (model: string) => void;
  onUploaded: (record: InvoiceRecord) => void;
  onOpenInReview: (invoiceId: string) => void;
}

export function UploadView({
  models,
  selectedModel,
  onModelChange,
  onUploaded,
  onOpenInReview,
}: UploadViewProps) {
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<InvoiceRecord | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) {
      setError("Choose a PDF or image invoice first.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const record = await uploadInvoice(file, selectedModel);
      setResult(record);
      onUploaded(record);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setLoading(false);
    }
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) {
      setFile(dropped);
      setError(null);
    }
  }

  return (
    <div className="stack">
      <form className="card stack" onSubmit={handleSubmit}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h2 className="card-title" style={{ marginBottom: 4 }}>
              Ingest & Extract Invoice
            </h2>
            <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
              Upload PDF (max 5 pages) or PNG, JPG, WEBP up to 10 MB.
            </div>
          </div>
          <div className="field" style={{ minWidth: 230 }}>
            <label htmlFor="upload-model-select">Extraction Model</label>
            <select
              id="upload-model-select"
              value={selectedModel}
              onChange={(e) => onModelChange(e.target.value)}
            >
              {models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label} ({m.id})
                </option>
              ))}
            </select>
          </div>
        </div>

        <div
          className={`dropzone ${dragging ? "dragging" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
        >
          <FileUp size={24} style={{ color: "var(--accent)", marginBottom: 8 }} />
          <div className="field" style={{ alignItems: "center" }}>
            <label htmlFor="invoice-file-input" style={{ fontSize: 13 }}>
              Invoice file
            </label>
            <input
              id="invoice-file-input"
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/png,image/jpeg,image/webp"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setError(null);
              }}
            />
          </div>
          {file && (
            <div style={{ marginTop: 8, fontSize: 13 }}>
              Selected: <span className="mono">{file.name}</span> (
              {(file.size / 1024).toFixed(1)} KB)
            </div>
          )}
        </div>

        {error && <div className="banner banner-error">{error}</div>}

        <div className="row">
          <button
            type="submit"
            className="btn btn-primary"
            disabled={!file || loading}
          >
            {loading ? "Extracting..." : "Extract Invoice"}
          </button>
        </div>
      </form>

      {result && (
        <div className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div className="row">
              <h3 className="card-title" style={{ margin: 0 }}>
                {result.current_data.vendor_name || "Unknown Vendor"}
              </h3>
              <span className={`pill pill-${result.status}`}>{result.status}</span>
            </div>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => onOpenInReview(result.id)}
            >
              Open in Review Queue <ArrowRight size={14} />
            </button>
          </div>

          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-label">Invoice Number</div>
              <div className="kpi-value mono" style={{ fontSize: 16 }}>
                {result.current_data.invoice_number || "Missing"}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Tax / Tax Rate</div>
              <div className="kpi-value mono" style={{ fontSize: 16 }}>
                {typeof result.current_data.tax === "number"
                  ? `${result.current_data.currency || ""} ${result.current_data.tax.toFixed(2)}`
                  : typeof result.current_data.tax_rate === "number"
                    ? `${result.current_data.tax_rate.toFixed(2)}%`
                    : "None"}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Total</div>
              <div className="kpi-value mono" style={{ fontSize: 16 }}>
                {result.current_data.currency || ""}{" "}
                {typeof result.current_data.total === "number"
                  ? result.current_data.total.toFixed(2)
                  : "Missing"}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Latency</div>
              <div className="kpi-value mono" style={{ fontSize: 16 }}>
                {result.latency_ms ?? 0} ms
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Cost</div>
              <div className="kpi-value mono" style={{ fontSize: 16 }}>
                ${typeof result.cost_usd === "number" ? result.cost_usd.toFixed(5) : "0.00000"}
              </div>
            </div>
          </div>

          {(result.issues ?? []).length > 0 ? (
            <div className="stack">
              {(result.issues ?? []).map((issue, idx) => (
                <div
                  key={`${issue.code}-${idx}`}
                  className={`banner ${
                    issue.severity === "error" ? "banner-error" : "banner-warn"
                  }`}
                >
                  <strong className="mono">{issue.code}</strong> ({issue.field}):{" "}
                  {issue.message}
                </div>
              ))}
            </div>
          ) : (
            <div className="banner banner-ok">
              All deterministic schema, math, and confidence checks passed.
            </div>
          )}
        </div>
      )}
    </div>
  );
}
