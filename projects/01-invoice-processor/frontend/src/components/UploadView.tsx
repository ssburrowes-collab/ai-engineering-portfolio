import { useRef, useState, type DragEvent, type FormEvent } from "react";
import { ArrowRight, FileUp, RefreshCw, RotateCcw, X } from "lucide-react";
import { uploadInvoice } from "../api";
import type { ModelsStatus } from "../App";
import { formatStatus } from "../format";
import type { InvoiceRecord, ModelInfo } from "../types";

const MAX_FILE_BYTES = 10 * 1024 * 1024;
const ALLOWED_MIME = new Set([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/webp",
]);
const ALLOWED_EXT = /\.(pdf|png|jpe?g|webp)$/i;

interface UploadViewProps {
  models: ModelInfo[];
  modelsStatus: ModelsStatus;
  selectedModel: string;
  onModelChange: (model: string) => void;
  onRetryModels: () => void;
  result: InvoiceRecord | null;
  onUploaded: (record: InvoiceRecord) => void;
  onResetResult: () => void;
  onOpenInReview: (invoiceId: string) => void;
}

function validateFileClientSide(candidate: File): string | null {
  const mimeOk = candidate.type ? ALLOWED_MIME.has(candidate.type) : false;
  const extOk = ALLOWED_EXT.test(candidate.name);
  if (!mimeOk && !extOk) {
    return `"${candidate.name}" is not a supported format. Choose a PDF, PNG, JPG, or WEBP file.`;
  }
  if (candidate.size > MAX_FILE_BYTES) {
    const mb = (candidate.size / (1024 * 1024)).toFixed(1);
    return `"${candidate.name}" is ${mb} MB, which exceeds the 10 MB limit.`;
  }
  return null;
}

function formatTaxSummary(data: InvoiceRecord["current_data"]): string {
  const hasTax = typeof data.tax === "number";
  const hasRate = typeof data.tax_rate === "number";
  if (hasTax && hasRate) {
    return `${data.currency || ""} ${data.tax!.toFixed(2)} (${data.tax_rate!.toFixed(2)}%)`.trim();
  }
  if (hasTax) {
    return `${data.currency || ""} ${data.tax!.toFixed(2)}`.trim();
  }
  if (hasRate) {
    return `${data.tax_rate!.toFixed(2)}%`;
  }
  return "None";
}

export function UploadView({
  models,
  modelsStatus,
  selectedModel,
  onModelChange,
  onRetryModels,
  result,
  onUploaded,
  onResetResult,
  onOpenInReview,
}: UploadViewProps) {
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  function selectFile(candidate: File | null) {
    if (!candidate) {
      setFile(null);
      setError(null);
      return;
    }
    const validationError = validateFileClientSide(candidate);
    if (validationError) {
      setFile(null);
      setError(validationError);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      return;
    }
    setFile(candidate);
    setError(null);
  }

  function clearFile() {
    setFile(null);
    setError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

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
    const dropped = e.dataTransfer.files?.[0] ?? null;
    selectFile(dropped);
  }

  return (
    <div className="stack">
      <div className="view-header">
        <div>
          <h1 className="view-title">Ingest & Extract Invoice</h1>
          <p className="view-subtitle">
            Upload a PDF (up to 5 pages) or PNG, JPG, or WEBP image up to 10 MB for
            structured extraction and deterministic math verification.
          </p>
        </div>
      </div>

      <form className="card stack" onSubmit={handleSubmit}>
        <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end" }}>
          <div className="field" style={{ minWidth: 260, flex: "0 1 340px" }}>
            <label htmlFor="upload-model-select">Extraction Model</label>
            <div className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
              <select
                id="upload-model-select"
                style={{ flex: 1 }}
                value={models.length > 0 ? selectedModel : ""}
                disabled={modelsStatus !== "ready" || models.length === 0}
                onChange={(e) => onModelChange(e.target.value)}
              >
                {modelsStatus === "loading" && (
                  <option value="">Loading models...</option>
                )}
                {modelsStatus === "error" && (
                  <option value="">Models unavailable</option>
                )}
                {modelsStatus === "ready" && models.length === 0 && (
                  <option value="">No models configured</option>
                )}
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label} ({m.id})
                  </option>
                ))}
              </select>
              {modelsStatus === "error" && (
                <button
                  type="button"
                  className="btn"
                  onClick={onRetryModels}
                  aria-label="Retry loading models"
                >
                  <RefreshCw size={13} aria-hidden="true" /> Retry
                </button>
              )}
            </div>
            <span className="field-hint">
              Fields below 85% confidence are flagged for manual review.
            </span>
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
          onClick={(e) => {
            const target = e.target as HTMLElement;
            if (target.closest("button") || target.closest("input") || target.closest("label")) {
              return;
            }
            fileInputRef.current?.click();
          }}
        >
          <FileUp size={24} aria-hidden="true" style={{ color: "var(--accent)", marginBottom: 8 }} />
          <div className="field" style={{ alignItems: "center" }}>
            <label htmlFor="invoice-file-input" style={{ fontSize: 13 }}>
              Invoice file
            </label>
            <input
              ref={fileInputRef}
              id="invoice-file-input"
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/png,image/jpeg,image/webp"
              onChange={(e) => selectFile(e.target.files?.[0] ?? null)}
            />
          </div>
          <p className="field-hint" style={{ marginTop: 8 }}>
            Drop a file anywhere in this box or use the picker above.
          </p>
          {file && (
            <div className="row" style={{ justifyContent: "center", marginTop: 10 }}>
              <span style={{ fontSize: 13 }}>
                Selected: <span className="mono">{file.name}</span> (
                {(file.size / 1024).toFixed(1)} KB)
              </span>
              <button
                type="button"
                className="btn btn-compact"
                onClick={clearFile}
                aria-label="Clear selected file"
              >
                <X size={13} aria-hidden="true" /> Clear
              </button>
            </div>
          )}
        </div>

        {error && (
          <div className="banner banner-error" role="alert">
            {error}
          </div>
        )}

        <div className="row">
          <button
            type="submit"
            className="btn btn-primary"
            disabled={!file || loading}
          >
            {loading ? "Extracting..." : "Extract Invoice"}
          </button>
          {loading && (
            <span className="status-note" role="status" aria-live="polite">
              Extracting fields and running schema and math checks...
            </span>
          )}
        </div>
      </form>

      {result && (
        <div className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div className="row">
              <h2 className="card-title" style={{ margin: 0 }}>
                {result.current_data.vendor_name || "Unknown Vendor"}
              </h2>
              <span className={`pill pill-${result.status}`}>
                {formatStatus(result.status)}
              </span>
            </div>
            <div className="row">
              <button
                type="button"
                className="btn"
                onClick={() => {
                  clearFile();
                  onResetResult();
                }}
              >
                <RotateCcw size={14} aria-hidden="true" /> Upload Another
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => onOpenInReview(result.id)}
              >
                Open in Review Queue <ArrowRight size={14} aria-hidden="true" />
              </button>
            </div>
          </div>

          <div className="ledger-strip">
            <div className="ledger-cell">
              <div className="kpi-label">Invoice Number</div>
              <div className="ledger-value mono">
                {result.current_data.invoice_number || "Missing"}
              </div>
            </div>
            <div className="ledger-cell">
              <div className="kpi-label">Tax / Tax Rate</div>
              <div className="ledger-value mono">
                {formatTaxSummary(result.current_data)}
              </div>
            </div>
            <div className="ledger-cell">
              <div className="kpi-label">Total</div>
              <div className="ledger-value mono">
                {result.current_data.currency || ""}{" "}
                {typeof result.current_data.total === "number"
                  ? result.current_data.total.toFixed(2)
                  : "Missing"}
              </div>
            </div>
            <div className="ledger-cell">
              <div className="kpi-label">Latency</div>
              <div className="ledger-value mono">
                {result.latency_ms ?? 0} ms
              </div>
            </div>
            <div className="ledger-cell">
              <div className="kpi-label">Cost</div>
              <div className="ledger-value mono">
                ${typeof result.cost_usd === "number" ? result.cost_usd.toFixed(5) : "0.00000"}
              </div>
            </div>
          </div>

          {(result.issues ?? []).length > 0 ? (
            <div className="stack" style={{ gap: 8 }}>
              {(result.issues ?? []).map((issue, idx) => (
                <div
                  key={`${issue.code}-${idx}`}
                  className={`banner ${
                    issue.severity === "error" ? "banner-error" : "banner-warn"
                  }`}
                >
                  <span>{issue.message}</span>{" "}
                  <span className="code-badge mono">
                    {issue.code} ({issue.field})
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div className="banner banner-ok" role="status">
              All deterministic schema, math, and confidence checks passed.
            </div>
          )}
        </div>
      )}
    </div>
  );
}
