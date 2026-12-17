import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Undo2,
} from "lucide-react";
import {
  fetchInvoice,
  fetchInvoices,
  submitInvoiceReview,
  validateInvoiceEdits,
} from "../api";
import { formatReviewAction, formatStatus, formatTimestamp } from "../format";
import type {
  FieldConfidences,
  InvoiceData,
  InvoiceRecord,
  InvoiceSummary,
  LineItem,
  ValidationIssue,
} from "../types";

interface ReviewQueueViewProps {
  initialInvoiceId: string | null;
  onSelectedChange?: (invoiceId: string | null) => void;
  onDirtyChange?: (dirty: boolean) => void;
}

interface LineNumericDraft {
  rowKey: string;
  quantity: string;
  unit_price: string;
  amount: string;
}

interface NumericDrafts {
  subtotal: string;
  tax: string;
  tax_rate: string;
  total: string;
  line_items: LineNumericDraft[];
}

interface DeletedLineUndo {
  index: number;
  item: LineItem;
  numRow: LineNumericDraft;
}

const FILTER_OPTIONS = [
  { key: "needs_review", label: "Needs Review" },
  { key: "auto_approved", label: "Auto-Approved" },
  { key: "approved", label: "Approved" },
  { key: "rejected", label: "Rejected" },
  { key: "all", label: "All" },
] as const;

let nextRowKeyCounter = 1;
function makeRowKey(): string {
  return `line-${nextRowKeyCounter++}`;
}

function toStr(val: number | null | undefined): string {
  return val === null || val === undefined ? "" : String(val);
}

function makeNumericDrafts(data: InvoiceData): NumericDrafts {
  return {
    subtotal: toStr(data.subtotal),
    tax: toStr(data.tax),
    tax_rate: toStr(data.tax_rate),
    total: toStr(data.total),
    line_items: data.line_items.map((li) => ({
      rowKey: makeRowKey(),
      quantity: toStr(li.quantity),
      unit_price: toStr(li.unit_price),
      amount: String(li.amount),
    })),
  };
}

function parseOptionalNum(raw: string): number | null {
  if (raw.trim() === "") return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

function parseRequiredNum(raw: string): number {
  if (raw.trim() === "") return 0;
  const n = Number(raw);
  return Number.isFinite(n) ? n : 0;
}

function isLineAmountInvalid(raw: string): boolean {
  if (raw.trim() === "") return true;
  return !Number.isFinite(Number(raw));
}

export function ReviewQueueView({
  initialInvoiceId,
  onSelectedChange,
  onDirtyChange,
}: ReviewQueueViewProps) {
  const [filter, setFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [items, setItems] = useState<InvoiceSummary[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [queueLoading, setQueueLoading] = useState(false);
  const [queueError, setQueueError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(initialInvoiceId);
  const [record, setRecord] = useState<InvoiceRecord | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [draft, setDraft] = useState<InvoiceData | null>(null);
  const [numDrafts, setNumDrafts] = useState<NumericDrafts | null>(null);
  const [issues, setIssues] = useState<ValidationIssue[]>([]);
  const [confidences, setConfidences] = useState<FieldConfidences | null>(null);
  const [note, setNote] = useState("");
  const [pageNum, setPageNum] = useState(1);
  const [imgError, setImgError] = useState(false);
  const [imgRetryTick, setImgRetryTick] = useState(0);
  const [zoom, setZoom] = useState<"fit" | "100%" | "150%">("fit");
  const [savingAction, setSavingAction] = useState<
    "edited" | "approved" | "rejected" | null
  >(null);
  const [validating, setValidating] = useState(false);
  const [confirmingReject, setConfirmingReject] = useState(false);
  const [deletedLine, setDeletedLine] = useState<DeletedLineUndo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [showAudit, setShowAudit] = useState(false);

  const validateSeqRef = useRef(0);
  const validateAbortRef = useRef<AbortController | null>(null);
  const validateTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const selectedIdRef = useRef<string | null>(selectedId);
  selectedIdRef.current = selectedId;

  const isDirty = useMemo(() => {
    if (!record || !draft) return false;
    return JSON.stringify(draft) !== JSON.stringify(record.current_data);
  }, [record, draft]);

  useEffect(() => {
    onDirtyChange?.(isDirty);
    return () => onDirtyChange?.(false);
  }, [isDirty, onDirtyChange]);

  useEffect(() => {
    onSelectedChange?.(selectedId);
  }, [selectedId, onSelectedChange]);

  const refreshList = useCallback(async (activeFilter: string) => {
    setQueueLoading(true);
    setQueueError(null);
    try {
      const res = await fetchInvoices(activeFilter);
      setItems(res.items);
      setCounts(res.counts);
      return res.items;
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to load review queue.";
      setQueueError(msg);
      return [];
    } finally {
      setQueueLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshList(filter);
  }, [filter, refreshList]);

  useEffect(() => {
    if (initialInvoiceId) {
      setSelectedId(initialInvoiceId);
    }
  }, [initialInvoiceId]);

  useEffect(() => {
    validateSeqRef.current += 1;
    validateAbortRef.current?.abort();
    if (validateTimerRef.current) {
      clearTimeout(validateTimerRef.current);
      validateTimerRef.current = null;
    }
    setValidating(false);
    setConfirmingReject(false);
    setDeletedLine(null);
    setImgError(false);

    if (!selectedId) {
      setRecord(null);
      setDraft(null);
      setNumDrafts(null);
      setDetailLoading(false);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    setError(null);
    fetchInvoice(selectedId)
      .then((rec) => {
        if (cancelled) return;
        setRecord(rec);
        setDraft(rec.current_data);
        setNumDrafts(makeNumericDrafts(rec.current_data));
        setIssues(rec.issues);
        setConfidences(rec.confidences);
        setPageNum(1);
        setImgError(false);
        setError(null);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load invoice.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setDetailLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  function scheduleLiveValidation(nextDraft: InvoiceData) {
    setDraft(nextDraft);
    setStatusMessage(null);
    const activeId = selectedId;
    if (!activeId) return;

    if (validateTimerRef.current) {
      clearTimeout(validateTimerRef.current);
    }
    setValidating(true);

    validateTimerRef.current = setTimeout(async () => {
      validateTimerRef.current = null;
      const seq = ++validateSeqRef.current;
      validateAbortRef.current?.abort();
      const controller = new AbortController();
      validateAbortRef.current = controller;
      try {
        const val = await validateInvoiceEdits(activeId, nextDraft, controller.signal);
        if (seq !== validateSeqRef.current || selectedIdRef.current !== activeId) {
          return;
        }
        setIssues(val.issues);
        setConfidences(val.confidences);
        setError(null);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        if (seq === validateSeqRef.current && selectedIdRef.current === activeId) {
          setError(err instanceof Error ? err.message : "Live validation failed.");
        }
      } finally {
        if (seq === validateSeqRef.current && selectedIdRef.current === activeId) {
          setValidating(false);
        }
      }
    }, 220);
  }

  function selectInvoiceRow(targetId: string) {
    if (targetId === selectedId) return;
    if (
      isDirty &&
      !window.confirm(
        "You have unsaved edits on this invoice. Switch invoices and discard them?"
      )
    ) {
      return;
    }
    setStatusMessage(null);
    setSelectedId(targetId);
  }

  function updateField<K extends keyof InvoiceData>(key: K, val: InvoiceData[K]) {
    if (!draft) return;
    const next = { ...draft, [key]: val };
    scheduleLiveValidation(next);
  }

  function updateNumericTopField(
    key: "subtotal" | "tax" | "tax_rate" | "total",
    raw: string
  ) {
    if (!draft || !numDrafts) return;
    setNumDrafts({ ...numDrafts, [key]: raw });
    updateField(key, parseOptionalNum(raw));
  }

  function updateLineItemText(idx: number, description: string) {
    if (!draft) return;
    const nextItems = draft.line_items.map((item, i) =>
      i === idx ? { ...item, description } : item
    );
    scheduleLiveValidation({ ...draft, line_items: nextItems });
  }

  function updateLineItemNumeric(
    idx: number,
    key: "quantity" | "unit_price" | "amount",
    raw: string
  ) {
    if (!draft || !numDrafts) return;
    const nextNumRows = numDrafts.line_items.map((row, i) =>
      i === idx ? { ...row, [key]: raw } : row
    );
    setNumDrafts({ ...numDrafts, line_items: nextNumRows });
    const nextItems: LineItem[] = draft.line_items.map((item, i) => {
      if (i !== idx) return item;
      if (key === "amount") {
        return { ...item, amount: parseRequiredNum(raw) };
      }
      return { ...item, [key]: parseOptionalNum(raw) };
    });
    scheduleLiveValidation({ ...draft, line_items: nextItems });
  }

  function addLineItem() {
    if (!draft || !numDrafts) return;
    setDeletedLine(null);
    setNumDrafts({
      ...numDrafts,
      line_items: [
        ...numDrafts.line_items,
        { rowKey: makeRowKey(), quantity: "1", unit_price: "0", amount: "0" },
      ],
    });
    scheduleLiveValidation({
      ...draft,
      line_items: [
        ...draft.line_items,
        { description: "", quantity: 1, unit_price: 0, amount: 0 },
      ],
    });
  }

  function removeLineItem(idx: number) {
    if (!draft || !numDrafts) return;
    const removedItem = draft.line_items[idx];
    const removedNumRow = numDrafts.line_items[idx];
    if (removedItem && removedNumRow) {
      setDeletedLine({ index: idx, item: removedItem, numRow: removedNumRow });
    }
    setNumDrafts({
      ...numDrafts,
      line_items: numDrafts.line_items.filter((_, i) => i !== idx),
    });
    scheduleLiveValidation({
      ...draft,
      line_items: draft.line_items.filter((_, i) => i !== idx),
    });
  }

  function undoRemoveLineItem() {
    if (!deletedLine || !draft || !numDrafts) return;
    const nextItems = [...draft.line_items];
    const nextNumRows = [...numDrafts.line_items];
    const insertAt = Math.min(deletedLine.index, nextItems.length);
    nextItems.splice(insertAt, 0, deletedLine.item);
    nextNumRows.splice(insertAt, 0, deletedLine.numRow);
    setDeletedLine(null);
    setNumDrafts({ ...numDrafts, line_items: nextNumRows });
    scheduleLiveValidation({ ...draft, line_items: nextItems });
  }

  const handleAction = useCallback(
    async (
      action: "approved" | "rejected" | "edited",
      advanceToNextId?: string | null
    ) => {
      if (!selectedId || !draft) return;
      setSavingAction(action);
      setError(null);
      setStatusMessage(null);
      try {
        const updated = await submitInvoiceReview(selectedId, action, draft, note);
        setRecord(updated);
        setDraft(updated.current_data);
        setNumDrafts(makeNumericDrafts(updated.current_data));
        setIssues(updated.issues);
        setConfidences(updated.confidences);
        setNote("");
        setConfirmingReject(false);
        setDeletedLine(null);
        await refreshList(filter);
        if (action === "edited") {
          setStatusMessage("Draft changes saved.");
        } else if (action === "approved") {
          if (advanceToNextId) {
            setStatusMessage("Invoice approved. Opening next invoice...");
            setSelectedId(advanceToNextId);
          } else {
            setStatusMessage("Invoice approved and recorded in audit log.");
          }
        } else {
          setStatusMessage("Invoice rejected and recorded in audit log.");
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Review submission failed.");
      } finally {
        setSavingAction(null);
      }
    },
    [selectedId, draft, note, filter, refreshList]
  );

  // Keyboard shortcuts: Ctrl/Cmd+S to save draft, [ / ] to step document pages
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (!record || !draft) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (!savingAction) {
          void handleAction("edited");
        }
        return;
      }
      const target = e.target as HTMLElement | null;
      const inInput =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);
      if (inInput) return;
      if (e.key === "[" && pageNum > 1) {
        setPageNum((p) => Math.max(1, p - 1));
        setImgError(false);
      } else if (e.key === "]" && pageNum < record.page_count) {
        setPageNum((p) => Math.min(record.page_count, p + 1));
        setImgError(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [record, draft, savingAction, pageNum, handleAction]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        (item.vendor_name ?? "").toLowerCase().includes(q) ||
        (item.invoice_number ?? "").toLowerCase().includes(q) ||
        item.filename.toLowerCase().includes(q)
    );
  }, [items, searchQuery]);

  const nextNeedsReviewId = useMemo(() => {
    const next = items.find(
      (item) => item.id !== selectedId && item.status === "needs_review"
    );
    return next?.id ?? null;
  }, [items, selectedId]);

  const invalidLineAmounts = useMemo(() => {
    if (!numDrafts) return [];
    return numDrafts.line_items
      .map((row, idx) => (isLineAmountInvalid(row.amount) ? idx : -1))
      .filter((idx) => idx >= 0);
  }, [numDrafts]);

  const hasErrors =
    issues.some((i) => i.severity === "error") || invalidLineAmounts.length > 0;
  const saving = savingAction !== null;

  function fieldIssueClass(fieldName: string): string {
    const matching = issues.filter((i) => i.field === fieldName);
    if (matching.some((i) => i.severity === "error")) return "flagged";
    if (matching.some((i) => i.severity === "warning")) return "warned";
    return "";
  }

  function fieldHasError(fieldName: string): boolean {
    return issues.some((i) => i.field === fieldName && i.severity === "error");
  }

  function rowIssueClass(idx: number): string {
    const matching = issues.filter((i) => i.field === `line_items[${idx}]`);
    if (
      matching.some((i) => i.severity === "error") ||
      invalidLineAmounts.includes(idx)
    ) {
      return "row-flagged";
    }
    if (matching.some((i) => i.severity === "warning")) return "row-warned";
    return "";
  }

  const lineItemsHeaderClass = (() => {
    const matching = issues.filter((i) => i.field === "line_items");
    if (matching.some((i) => i.severity === "error")) return "line-header-flagged";
    if (matching.some((i) => i.severity === "warning")) return "line-header-warned";
    return "";
  })();

  return (
    <div className="stack">
      <div className="view-header">
        <div>
          <h1 className="view-title">Human Review Queue</h1>
          <p className="view-subtitle">
            Verify extracted fields against the source scan. <kbd>Ctrl+S</kbd> saves
            draft, <kbd>[</kbd> / <kbd>]</kbd> steps pages.
          </p>
        </div>
      </div>

      <div className="card stack">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div className="row filter-bar" role="group" aria-label="Filter invoices by status">
            {FILTER_OPTIONS.map((opt) => (
              <button
                key={opt.key}
                type="button"
                className={`btn ${filter === opt.key ? "btn-primary" : ""}`}
                aria-pressed={filter === opt.key}
                onClick={() => setFilter(opt.key)}
              >
                {opt.label}{" "}
                <span className="mono">({counts[opt.key] ?? 0})</span>
              </button>
            ))}
          </div>

          <div className="search-field">
            <Search size={14} aria-hidden="true" className="search-icon" />
            <input
              type="search"
              aria-label="Search invoices by vendor, number, or filename"
              placeholder="Search vendor or invoice #"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>
        </div>

        {queueError && (
          <div className="banner banner-error banner-with-action" role="alert">
            <span>{queueError}</span>
            <button
              type="button"
              className="btn btn-compact"
              onClick={() => void refreshList(filter)}
            >
              <RefreshCw size={13} aria-hidden="true" /> Retry
            </button>
          </div>
        )}

        <div className="table-wrap queue-table-wrap">
          <table className="responsive-table">
            <thead>
              <tr>
                <th>Invoice No</th>
                <th>Vendor</th>
                <th>File</th>
                <th className="num">Total</th>
                <th className="num">Issues</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {queueLoading && items.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ color: "var(--text-muted)" }}>
                    Loading invoices...
                  </td>
                </tr>
              ) : filteredItems.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ color: "var(--text-muted)" }}>
                    {queueError
                      ? "Unable to load invoices while the API is unreachable."
                      : searchQuery.trim()
                        ? `No invoices match "${searchQuery.trim()}".`
                        : "No invoices match this filter."}
                  </td>
                </tr>
              ) : (
                filteredItems.map((item) => (
                  <tr
                    key={item.id}
                    className={`clickable ${
                      selectedId === item.id ? "selected-row" : ""
                    }`}
                    aria-selected={selectedId === item.id}
                    onClick={() => selectInvoiceRow(item.id)}
                  >
                    <td data-label="Invoice No" className="mono">
                      <button
                        type="button"
                        className="row-trigger mono"
                        onClick={(e) => {
                          e.stopPropagation();
                          selectInvoiceRow(item.id);
                        }}
                      >
                        {item.invoice_number || "Missing"}
                      </button>
                    </td>
                    <td data-label="Vendor">{item.vendor_name || "Unknown"}</td>
                    <td data-label="File" className="mono">
                      {item.filename}
                    </td>
                    <td data-label="Total" className="mono num">
                      {item.currency || ""}{" "}
                      {typeof item.total === "number" ? item.total.toFixed(2) : "-"}
                    </td>
                    <td data-label="Issues" className="mono num">
                      {item.error_count} err / {item.issue_count} total
                    </td>
                    <td data-label="Status">
                      <span className={`pill pill-${item.status}`}>
                        {formatStatus(item.status)}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {detailLoading && !record && (
        <div className="card" role="status" aria-live="polite">
          Loading invoice details...
        </div>
      )}

      {!record && error && (
        <div className="banner banner-error banner-with-action" role="alert">
          <span>{error}</span>
          {selectedId && (
            <button
              type="button"
              className="btn btn-compact"
              onClick={() => setSelectedId(selectedId)}
            >
              <RefreshCw size={13} aria-hidden="true" /> Retry
            </button>
          )}
        </div>
      )}

      {record && draft && numDrafts && (
        <div className="split-pane">
          <div className="card stack doc-viewer-card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div className="row" style={{ gap: 8 }}>
                <button
                  type="button"
                  className="btn"
                  aria-label="Previous page"
                  title="Previous page ([)"
                  disabled={pageNum <= 1}
                  onClick={() => {
                    setPageNum((p) => Math.max(1, p - 1));
                    setImgError(false);
                  }}
                >
                  <ChevronLeft size={14} aria-hidden="true" />
                </button>
                <span className="mono" style={{ fontSize: 13 }}>
                  Page {pageNum} / {record.page_count}
                </span>
                <button
                  type="button"
                  className="btn"
                  aria-label="Next page"
                  title="Next page (])"
                  disabled={pageNum >= record.page_count}
                  onClick={() => {
                    setPageNum((p) => Math.min(record.page_count, p + 1));
                    setImgError(false);
                  }}
                >
                  <ChevronRight size={14} aria-hidden="true" />
                </button>
              </div>
              <div className="row" style={{ gap: 6 }} role="group" aria-label="Document zoom">
                {(["fit", "100%", "150%"] as const).map((z) => (
                  <button
                    key={z}
                    type="button"
                    className={`btn btn-compact ${zoom === z ? "btn-primary" : ""}`}
                    aria-pressed={zoom === z}
                    onClick={() => setZoom(z)}
                  >
                    {z === "fit" ? "Fit" : z}
                  </button>
                ))}
              </div>
            </div>

            <div className="doc-viewer">
              {imgError ? (
                <div className="doc-viewer-fallback">
                  <p>Could not load page {pageNum} preview.</p>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => {
                      setImgError(false);
                      setImgRetryTick((t) => t + 1);
                    }}
                  >
                    <RefreshCw size={13} aria-hidden="true" /> Reload preview
                  </button>
                </div>
              ) : (
                <img
                  key={`${record.id}-${pageNum}-${imgRetryTick}`}
                  src={`/api/invoices/${encodeURIComponent(record.id)}/pages/${pageNum}`}
                  alt={`${record.filename} page ${pageNum}`}
                  onError={() => setImgError(true)}
                  style={{
                    width:
                      zoom === "fit" ? "100%" : zoom === "100%" ? "800px" : "1200px",
                    maxWidth: zoom === "fit" ? "100%" : "none",
                  }}
                />
              )}
            </div>
          </div>

          <div className="card stack">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <h2 className="card-title" style={{ marginBottom: 2 }}>
                  Extracted Fields ({record.filename})
                </h2>
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  Model: <span className="mono">{record.model}</span> · Confidence
                  below 85% flags review
                </div>
              </div>
              <div className="row" style={{ gap: 8 }}>
                {validating && (
                  <span className="status-badge" role="status" aria-live="polite">
                    Checking rules...
                  </span>
                )}
                {isDirty && <span className="pill pill-needs_review">Unsaved</span>}
                <span className={`pill pill-${record.status}`}>
                  {formatStatus(record.status)}
                </span>
              </div>
            </div>

            {error && (
              <div className="banner banner-error" role="alert">
                {error}
              </div>
            )}

            {statusMessage && (
              <div className="banner banner-ok" role="status" aria-live="polite">
                {statusMessage}
              </div>
            )}

            {issues.length > 0 && (
              <div className="stack" style={{ gap: 8 }}>
                {issues.map((iss, idx) => (
                  <div
                    key={`${iss.code}-${idx}`}
                    className={`banner ${
                      iss.severity === "error" ? "banner-error" : "banner-warn"
                    }`}
                  >
                    <span>{iss.message}</span>{" "}
                    <span className="code-badge mono">
                      {iss.code} ({iss.field})
                    </span>
                  </div>
                ))}
              </div>
            )}

            <fieldset className="field-group">
              <legend className="field-group-title">Identity</legend>
              <div className="form-grid form-grid-2">
                <div className={`field ${fieldIssueClass("vendor_name")}`}>
                  <div className="field-header">
                    <label htmlFor="field-vendor">Vendor Name</label>
                    <span className="mono">
                      {((confidences?.vendor_name ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-vendor"
                    aria-invalid={fieldHasError("vendor_name") || undefined}
                    value={draft.vendor_name ?? ""}
                    onChange={(e) => updateField("vendor_name", e.target.value || null)}
                  />
                </div>

                <div className={`field ${fieldIssueClass("invoice_number")}`}>
                  <div className="field-header">
                    <label htmlFor="field-inv-no">Invoice Number</label>
                    <span className="mono">
                      {((confidences?.invoice_number ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-inv-no"
                    className="mono"
                    aria-invalid={fieldHasError("invoice_number") || undefined}
                    value={draft.invoice_number ?? ""}
                    onChange={(e) =>
                      updateField("invoice_number", e.target.value || null)
                    }
                  />
                </div>
              </div>
            </fieldset>

            <fieldset className="field-group">
              <legend className="field-group-title">Dates & Currency</legend>
              <div className="form-grid form-grid-3">
                <div className={`field ${fieldIssueClass("invoice_date")}`}>
                  <div className="field-header">
                    <label htmlFor="field-inv-date">Invoice Date</label>
                    <span className="mono">
                      {((confidences?.invoice_date ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-inv-date"
                    className="mono"
                    placeholder="YYYY-MM-DD"
                    aria-invalid={fieldHasError("invoice_date") || undefined}
                    value={draft.invoice_date ?? ""}
                    onChange={(e) =>
                      updateField("invoice_date", e.target.value || null)
                    }
                  />
                </div>

                <div className={`field ${fieldIssueClass("due_date")}`}>
                  <div className="field-header">
                    <label htmlFor="field-due-date">Due Date</label>
                    <span className="mono">
                      {((confidences?.due_date ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-due-date"
                    className="mono"
                    placeholder="YYYY-MM-DD"
                    aria-invalid={fieldHasError("due_date") || undefined}
                    value={draft.due_date ?? ""}
                    onChange={(e) => updateField("due_date", e.target.value || null)}
                  />
                </div>

                <div className={`field ${fieldIssueClass("currency")}`}>
                  <div className="field-header">
                    <label htmlFor="field-currency">Currency</label>
                    <span className="mono">
                      {((confidences?.currency ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-currency"
                    className="mono"
                    placeholder="USD"
                    maxLength={3}
                    aria-invalid={fieldHasError("currency") || undefined}
                    value={draft.currency ?? ""}
                    onChange={(e) =>
                      updateField("currency", e.target.value.toUpperCase() || null)
                    }
                  />
                </div>
              </div>
            </fieldset>

            <fieldset className="field-group">
              <legend className="field-group-title">Financials</legend>
              <div className="form-grid form-grid-4">
                <div className={`field ${fieldIssueClass("subtotal")}`}>
                  <div className="field-header">
                    <label htmlFor="field-subtotal">Subtotal</label>
                    <span className="mono">
                      {((confidences?.subtotal ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-subtotal"
                    type="number"
                    step="0.01"
                    className="mono num"
                    aria-invalid={fieldHasError("subtotal") || undefined}
                    value={numDrafts.subtotal}
                    onChange={(e) => updateNumericTopField("subtotal", e.target.value)}
                  />
                </div>

                <div className={`field ${fieldIssueClass("tax")}`}>
                  <div className="field-header">
                    <label htmlFor="field-tax">Tax</label>
                    <span className="mono">
                      {((confidences?.tax ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-tax"
                    type="number"
                    step="0.01"
                    className="mono num"
                    aria-invalid={fieldHasError("tax") || undefined}
                    value={numDrafts.tax}
                    onChange={(e) => updateNumericTopField("tax", e.target.value)}
                  />
                </div>

                <div className={`field ${fieldIssueClass("tax_rate")}`}>
                  <div className="field-header">
                    <label htmlFor="field-tax-rate">Tax Rate (%)</label>
                    <span className="mono">
                      {((confidences?.tax_rate ?? 1) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-tax-rate"
                    type="number"
                    step="0.01"
                    className="mono num"
                    aria-invalid={fieldHasError("tax_rate") || undefined}
                    value={numDrafts.tax_rate}
                    onChange={(e) => updateNumericTopField("tax_rate", e.target.value)}
                  />
                </div>

                <div className={`field ${fieldIssueClass("total")}`}>
                  <div className="field-header">
                    <label htmlFor="field-total">Total</label>
                    <span className="mono">
                      {((confidences?.total ?? 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  <input
                    id="field-total"
                    type="number"
                    step="0.01"
                    className="mono num"
                    aria-invalid={fieldHasError("total") || undefined}
                    value={numDrafts.total}
                    onChange={(e) => updateNumericTopField("total", e.target.value)}
                  />
                </div>
              </div>
              <span className="field-hint">
                Enter monetary tax in Tax or percentage in Tax Rate (%); validator checks
                Subtotal + Tax = Total.
              </span>
            </fieldset>

            <div className="stack" style={{ gap: 8 }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div className="row">
                  <strong style={{ fontSize: 13 }} className={lineItemsHeaderClass}>
                    Line Items
                  </strong>
                  <span className={`mono ${lineItemsHeaderClass}`} style={{ fontSize: 12 }}>
                    Line items conf: {((confidences?.line_items ?? 0) * 100).toFixed(0)}%
                  </span>
                </div>
                <button type="button" className="btn" onClick={addLineItem}>
                  <Plus size={14} aria-hidden="true" /> Add Line Item
                </button>
              </div>

              {deletedLine && (
                <div className="banner banner-warn banner-with-action" role="status">
                  <span>
                    Removed line item{" "}
                    {deletedLine.item.description
                      ? `"${deletedLine.item.description}"`
                      : `#${deletedLine.index + 1}`}
                    .
                  </span>
                  <button
                    type="button"
                    className="btn btn-compact"
                    onClick={undoRemoveLineItem}
                  >
                    <Undo2 size={13} aria-hidden="true" /> Undo
                  </button>
                </div>
              )}

              {invalidLineAmounts.length > 0 && (
                <div className="banner banner-error" role="alert">
                  Enter a valid numeric amount for line{" "}
                  {invalidLineAmounts.map((i) => i + 1).join(", ")} before approving.
                </div>
              )}

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Description</th>
                      <th className="num">Qty</th>
                      <th className="num">Unit Price</th>
                      <th className="num">Amount</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {draft.line_items.map((item, idx) => {
                      const numRow = numDrafts.line_items[idx] ?? {
                        rowKey: `fallback-${idx}`,
                        quantity: toStr(item.quantity),
                        unit_price: toStr(item.unit_price),
                        amount: String(item.amount),
                      };
                      const amountInvalid = isLineAmountInvalid(numRow.amount);
                      return (
                        <tr key={numRow.rowKey} className={rowIssueClass(idx)}>
                          <td>
                            <input
                              aria-label={`Line ${idx + 1} description`}
                              style={{ width: "100%" }}
                              value={item.description}
                              onChange={(e) => updateLineItemText(idx, e.target.value)}
                            />
                          </td>
                          <td className="num">
                            <input
                              aria-label={`Line ${idx + 1} quantity`}
                              type="number"
                              step="0.01"
                              className="mono num"
                              style={{ width: 72 }}
                              value={numRow.quantity}
                              onChange={(e) =>
                                updateLineItemNumeric(idx, "quantity", e.target.value)
                              }
                            />
                          </td>
                          <td className="num">
                            <input
                              aria-label={`Line ${idx + 1} unit price`}
                              type="number"
                              step="0.01"
                              className="mono num"
                              style={{ width: 88 }}
                              value={numRow.unit_price}
                              onChange={(e) =>
                                updateLineItemNumeric(idx, "unit_price", e.target.value)
                              }
                            />
                          </td>
                          <td className="num">
                            <input
                              aria-label={`Line ${idx + 1} amount`}
                              type="number"
                              step="0.01"
                              className={`mono num ${amountInvalid ? "input-invalid" : ""}`}
                              aria-invalid={amountInvalid || undefined}
                              style={{ width: 94 }}
                              value={numRow.amount}
                              onChange={(e) =>
                                updateLineItemNumeric(idx, "amount", e.target.value)
                              }
                            />
                          </td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-compact"
                              aria-label={`Remove line ${idx + 1}`}
                              title="Remove line item"
                              onClick={() => removeLineItem(idx)}
                            >
                              <Trash2 size={13} aria-hidden="true" />
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="field">
              <label htmlFor="reviewer-note">Reviewer Note</label>
              <input
                id="reviewer-note"
                placeholder="Optional note recorded in audit trail (recommended when rejecting)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </div>

            {hasErrors && (
              <div className="banner banner-error">
                Resolve error-level issues before approving.
              </div>
            )}

            {confirmingReject && (
              <div className="banner banner-warn banner-with-action" role="alert">
                <span>
                  Confirm rejection of this invoice? Add a reviewer note above if you want
                  the reason logged.
                </span>
                <div className="row" style={{ gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-danger"
                    disabled={saving}
                    onClick={() => void handleAction("rejected")}
                  >
                    {savingAction === "rejected" ? "Rejecting..." : "Confirm Reject"}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={saving}
                    onClick={() => setConfirmingReject(false)}
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            <div className="row action-bar">
              <button
                type="button"
                className="btn"
                disabled={saving}
                onClick={() => void handleAction("edited")}
              >
                {savingAction === "edited" ? "Saving..." : "Save Draft"}
              </button>
              <button
                type="button"
                className="btn btn-ok"
                disabled={saving || hasErrors}
                onClick={() => void handleAction("approved")}
              >
                {savingAction === "approved" ? "Approving..." : "Approve"}
              </button>
              {nextNeedsReviewId && (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={saving || hasErrors}
                  onClick={() => void handleAction("approved", nextNeedsReviewId)}
                >
                  Approve & Next
                </button>
              )}
              <button
                type="button"
                className="btn btn-danger"
                disabled={saving}
                onClick={() => setConfirmingReject(true)}
              >
                Reject
              </button>
            </div>

            <div>
              <button
                type="button"
                className="btn"
                aria-expanded={showAudit}
                onClick={() => setShowAudit((v) => !v)}
              >
                {showAudit ? "Hide" : "Show"} Audit Log ({record.review_events.length})
              </button>
              {showAudit && (
                <div className="stack" style={{ marginTop: 10, gap: 8 }}>
                  {record.review_events.length === 0 ? (
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      No review actions recorded yet.
                    </div>
                  ) : (
                    record.review_events.map((ev) => (
                      <div key={ev.id} className="audit-entry">
                        <div className="row" style={{ justifyContent: "space-between" }}>
                          <strong>{formatReviewAction(ev.action)}</strong>
                          <span className="mono" style={{ color: "var(--text-muted)" }}>
                            {formatTimestamp(ev.created_at)}
                          </span>
                        </div>
                        {ev.note && <div style={{ marginTop: 4 }}>{ev.note}</div>}
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
