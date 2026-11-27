import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Plus, Trash2 } from "lucide-react";
import {
  fetchInvoice,
  fetchInvoices,
  submitInvoiceReview,
  validateInvoiceEdits,
} from "../api";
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
}

interface NumericDrafts {
  subtotal: string;
  tax: string;
  tax_rate: string;
  total: string;
  line_items: Array<{ quantity: string; unit_price: string; amount: string }>;
}

const FILTER_OPTIONS = [
  { key: "needs_review", label: "Needs Review" },
  { key: "auto_approved", label: "Auto-Approved" },
  { key: "approved", label: "Approved" },
  { key: "rejected", label: "Rejected" },
  { key: "all", label: "All" },
] as const;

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

export function ReviewQueueView({ initialInvoiceId }: ReviewQueueViewProps) {
  const [filter, setFilter] = useState<string>("all");
  const [items, setItems] = useState<InvoiceSummary[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [selectedId, setSelectedId] = useState<string | null>(initialInvoiceId);
  const [record, setRecord] = useState<InvoiceRecord | null>(null);
  const [draft, setDraft] = useState<InvoiceData | null>(null);
  const [numDrafts, setNumDrafts] = useState<NumericDrafts | null>(null);
  const [issues, setIssues] = useState<ValidationIssue[]>([]);
  const [confidences, setConfidences] = useState<FieldConfidences | null>(null);
  const [note, setNote] = useState("");
  const [pageNum, setPageNum] = useState(1);
  const [zoom, setZoom] = useState<"fit" | "100%" | "150%">("fit");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showAudit, setShowAudit] = useState(false);

  const validateSeqRef = useRef(0);
  const validateAbortRef = useRef<AbortController | null>(null);
  const selectedIdRef = useRef<string | null>(selectedId);
  selectedIdRef.current = selectedId;

  async function refreshList(activeFilter: string) {
    const res = await fetchInvoices(activeFilter);
    setItems(res.items);
    setCounts(res.counts);
    return res.items;
  }

  useEffect(() => {
    refreshList(filter).catch((err) =>
      setError(err instanceof Error ? err.message : "Failed to load queue.")
    );
  }, [filter]);

  useEffect(() => {
    if (initialInvoiceId) {
      setSelectedId(initialInvoiceId);
    }
  }, [initialInvoiceId]);

  useEffect(() => {
    validateSeqRef.current += 1;
    validateAbortRef.current?.abort();
    if (!selectedId) {
      setRecord(null);
      setDraft(null);
      setNumDrafts(null);
      return;
    }
    let cancelled = false;
    fetchInvoice(selectedId)
      .then((rec) => {
        if (cancelled) return;
        setRecord(rec);
        setDraft(rec.current_data);
        setNumDrafts(makeNumericDrafts(rec.current_data));
        setIssues(rec.issues);
        setConfidences(rec.confidences);
        setPageNum(1);
        setError(null);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load invoice.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  async function runLiveValidation(nextDraft: InvoiceData) {
    setDraft(nextDraft);
    const activeId = selectedId;
    if (!activeId) return;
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
    }
  }

  function updateField<K extends keyof InvoiceData>(key: K, val: InvoiceData[K]) {
    if (!draft) return;
    const next = { ...draft, [key]: val };
    void runLiveValidation(next);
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
    void runLiveValidation({ ...draft, line_items: nextItems });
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
    void runLiveValidation({ ...draft, line_items: nextItems });
  }

  function addLineItem() {
    if (!draft || !numDrafts) return;
    setNumDrafts({
      ...numDrafts,
      line_items: [
        ...numDrafts.line_items,
        { quantity: "1", unit_price: "0", amount: "0" },
      ],
    });
    void runLiveValidation({
      ...draft,
      line_items: [
        ...draft.line_items,
        { description: "", quantity: 1, unit_price: 0, amount: 0 },
      ],
    });
  }

  function removeLineItem(idx: number) {
    if (!draft || !numDrafts) return;
    setNumDrafts({
      ...numDrafts,
      line_items: numDrafts.line_items.filter((_, i) => i !== idx),
    });
    void runLiveValidation({
      ...draft,
      line_items: draft.line_items.filter((_, i) => i !== idx),
    });
  }

  async function handleAction(action: "approved" | "rejected" | "edited") {
    if (!selectedId || !draft) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await submitInvoiceReview(selectedId, action, draft, note);
      setRecord(updated);
      setDraft(updated.current_data);
      setNumDrafts(makeNumericDrafts(updated.current_data));
      setIssues(updated.issues);
      setConfidences(updated.confidences);
      setNote("");
      await refreshList(filter);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Review submission failed.");
    } finally {
      setSaving(false);
    }
  }

  const hasErrors = issues.some((i) => i.severity === "error");

  function fieldIssueClass(fieldName: string): string {
    const matching = issues.filter((i) => i.field === fieldName);
    if (matching.some((i) => i.severity === "error")) return "flagged";
    if (matching.some((i) => i.severity === "warning")) return "warned";
    return "";
  }

  function rowIssueClass(idx: number): string {
    const matching = issues.filter((i) => i.field === `line_items[${idx}]`);
    if (matching.some((i) => i.severity === "error")) return "row-flagged";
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
      <div className="card stack">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2 className="card-title" style={{ margin: 0 }}>
            Human Review Queue
          </h2>
          <div className="row">
            {FILTER_OPTIONS.map((opt) => (
              <button
                key={opt.key}
                type="button"
                className={`btn ${filter === opt.key ? "btn-primary" : ""}`}
                onClick={() => setFilter(opt.key)}
              >
                {opt.label}{" "}
                <span className="mono">({counts[opt.key] ?? 0})</span>
              </button>
            ))}
          </div>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Invoice No</th>
                <th>Vendor</th>
                <th>File</th>
                <th>Total</th>
                <th>Issues</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ color: "var(--text-muted)" }}>
                    No invoices match this filter.
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr
                    key={item.id}
                    className={`clickable ${
                      selectedId === item.id ? "selected-row" : ""
                    }`}
                    onClick={() => setSelectedId(item.id)}
                  >
                    <td className="mono">{item.invoice_number || "Missing"}</td>
                    <td>{item.vendor_name || "Unknown"}</td>
                    <td className="mono">{item.filename}</td>
                    <td className="mono">
                      {item.currency || ""}{" "}
                      {typeof item.total === "number" ? item.total.toFixed(2) : "-"}
                    </td>
                    <td className="mono">
                      {item.error_count} err / {item.issue_count} total
                    </td>
                    <td>
                      <span className={`pill pill-${item.status}`}>
                        {item.status}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {record && draft && numDrafts && (
        <div className="split-pane">
          <div className="card stack">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div className="row">
                <button
                  type="button"
                  className="btn"
                  disabled={pageNum <= 1}
                  onClick={() => setPageNum((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft size={14} />
                </button>
                <span className="mono">
                  Page {pageNum} / {record.page_count}
                </span>
                <button
                  type="button"
                  className="btn"
                  disabled={pageNum >= record.page_count}
                  onClick={() =>
                    setPageNum((p) => Math.min(record.page_count, p + 1))
                  }
                >
                  <ChevronRight size={14} />
                </button>
              </div>
              <div className="row">
                {(["fit", "100%", "150%"] as const).map((z) => (
                  <button
                    key={z}
                    type="button"
                    className={`btn ${zoom === z ? "btn-primary" : ""}`}
                    onClick={() => setZoom(z)}
                  >
                    {z === "fit" ? "Fit" : z}
                  </button>
                ))}
              </div>
            </div>

            <div className="doc-viewer">
              <img
                src={`/api/invoices/${encodeURIComponent(record.id)}/pages/${pageNum}`}
                alt={`${record.filename} page ${pageNum}`}
                style={{
                  width:
                    zoom === "fit" ? "100%" : zoom === "100%" ? "800px" : "1200px",
                  maxWidth: zoom === "fit" ? "100%" : "none",
                }}
              />
            </div>
          </div>

          <div className="card stack">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <h3 className="card-title" style={{ marginBottom: 2 }}>
                  Extracted Fields ({record.filename})
                </h3>
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  Model: <span className="mono">{record.model}</span>
                </div>
              </div>
              <span className={`pill pill-${record.status}`}>{record.status}</span>
            </div>

            {error && <div className="banner banner-error">{error}</div>}

            {issues.length > 0 && (
              <div className="stack" style={{ gap: 8 }}>
                {issues.map((iss, idx) => (
                  <div
                    key={`${iss.code}-${idx}`}
                    className={`banner ${
                      iss.severity === "error" ? "banner-error" : "banner-warn"
                    }`}
                  >
                    <strong className="mono">{iss.code}</strong> ({iss.field}):{" "}
                    {iss.message}
                  </div>
                ))}
              </div>
            )}

            <div className="form-grid">
              <div className={`field ${fieldIssueClass("vendor_name")}`}>
                <div className="field-header">
                  <label htmlFor="field-vendor">Vendor Name</label>
                  <span className="mono">
                    {((confidences?.vendor_name ?? 0) * 100).toFixed(0)}%
                  </span>
                </div>
                <input
                  id="field-vendor"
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
                  value={draft.invoice_number ?? ""}
                  onChange={(e) =>
                    updateField("invoice_number", e.target.value || null)
                  }
                />
              </div>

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
                  value={draft.due_date ?? ""}
                  onChange={(e) => updateField("due_date", e.target.value || null)}
                />
              </div>

              <div className="field">
                <label htmlFor="field-currency">Currency</label>
                <input
                  id="field-currency"
                  className="mono"
                  value={draft.currency ?? ""}
                  onChange={(e) => updateField("currency", e.target.value || null)}
                />
              </div>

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
                  className="mono"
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
                  className="mono"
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
                  className="mono"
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
                  className="mono"
                  value={numDrafts.total}
                  onChange={(e) => updateNumericTopField("total", e.target.value)}
                />
              </div>
            </div>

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
                  <Plus size={14} /> Add Line Item
                </button>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Description</th>
                      <th>Qty</th>
                      <th>Unit Price</th>
                      <th>Amount</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {draft.line_items.map((item, idx) => {
                      const numRow = numDrafts.line_items[idx] ?? {
                        quantity: toStr(item.quantity),
                        unit_price: toStr(item.unit_price),
                        amount: String(item.amount),
                      };
                      return (
                        <tr key={idx} className={rowIssueClass(idx)}>
                          <td>
                            <input
                              aria-label={`Line ${idx + 1} description`}
                              style={{ width: "100%" }}
                              value={item.description}
                              onChange={(e) => updateLineItemText(idx, e.target.value)}
                            />
                          </td>
                          <td>
                            <input
                              aria-label={`Line ${idx + 1} quantity`}
                              type="number"
                              step="0.01"
                              className="mono"
                              style={{ width: 70 }}
                              value={numRow.quantity}
                              onChange={(e) =>
                                updateLineItemNumeric(idx, "quantity", e.target.value)
                              }
                            />
                          </td>
                          <td>
                            <input
                              aria-label={`Line ${idx + 1} unit price`}
                              type="number"
                              step="0.01"
                              className="mono"
                              style={{ width: 85 }}
                              value={numRow.unit_price}
                              onChange={(e) =>
                                updateLineItemNumeric(idx, "unit_price", e.target.value)
                              }
                            />
                          </td>
                          <td>
                            <input
                              aria-label={`Line ${idx + 1} amount`}
                              type="number"
                              step="0.01"
                              className="mono"
                              style={{ width: 90 }}
                              value={numRow.amount}
                              onChange={(e) =>
                                updateLineItemNumeric(idx, "amount", e.target.value)
                              }
                            />
                          </td>
                          <td>
                            <button
                              type="button"
                              className="btn"
                              aria-label={`Remove line ${idx + 1}`}
                              onClick={() => removeLineItem(idx)}
                            >
                              <Trash2 size={13} />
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
                placeholder="Optional note recorded in audit trail"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </div>

            {hasErrors && (
              <div className="banner banner-error">
                Resolve error-level issues before approving.
              </div>
            )}

            <div className="row">
              <button
                type="button"
                className="btn"
                disabled={saving}
                onClick={() => handleAction("edited")}
              >
                Save Draft
              </button>
              <button
                type="button"
                className="btn btn-ok"
                disabled={saving || hasErrors}
                onClick={() => handleAction("approved")}
              >
                Approve
              </button>
              <button
                type="button"
                className="btn btn-danger"
                disabled={saving}
                onClick={() => handleAction("rejected")}
              >
                Reject
              </button>
            </div>

            <div>
              <button
                type="button"
                className="btn"
                onClick={() => setShowAudit((v) => !v)}
              >
                {showAudit ? "Hide" : "Show"} Audit Log ({record.review_events.length})
              </button>
              {showAudit && (
                <div className="stack" style={{ marginTop: 10, gap: 8 }}>
                  {record.review_events.map((ev) => (
                    <div
                      key={ev.id}
                      style={{
                        border: "1px solid var(--border)",
                        borderRadius: 6,
                        padding: "8px 10px",
                        fontSize: 12,
                      }}
                    >
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <strong className="mono">{ev.action}</strong>
                        <span className="mono" style={{ color: "var(--text-muted)" }}>
                          {ev.created_at}
                        </span>
                      </div>
                      {ev.note && <div style={{ marginTop: 4 }}>{ev.note}</div>}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
