import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

const mockModels = {
  default_model: "google/gemini-2.5-flash",
  models: [
    {
      id: "google/gemini-2.5-flash",
      label: "Gemini 2.5 Flash",
      prompt_per_1m_usd: 0.3,
      completion_per_1m_usd: 2.5,
    },
    {
      id: "openai/gpt-4o-mini",
      label: "GPT-4o Mini",
      prompt_per_1m_usd: 0.15,
      completion_per_1m_usd: 0.6,
    },
  ],
};

const sampleInvoice = {
  id: "inv-1",
  filename: "inv_15_math_mismatch.pdf",
  mime_type: "application/pdf",
  page_count: 1,
  status: "needs_review",
  extracted_data: {
    vendor_name: "Silverline Maintenance Co.",
    invoice_number: "SMC-1904",
    invoice_date: "2026-11-14",
    due_date: "2026-12-14",
    currency: "USD",
    line_items: [
      { description: "HVAC Filter", quantity: 4, unit_price: 55, amount: 220 },
    ],
    subtotal: 220,
    tax: 20,
    total: 290,
  },
  current_data: {
    vendor_name: "Silverline Maintenance Co.",
    invoice_number: "SMC-1904",
    invoice_date: "2026-11-14",
    due_date: "2026-12-14",
    currency: "USD",
    line_items: [
      { description: "HVAC Filter", quantity: 4, unit_price: 55, amount: 220 },
    ],
    subtotal: 220,
    tax: 20,
    total: 290,
  },
  confidences: {
    vendor_name: 0.98,
    invoice_number: 0.97,
    invoice_date: 0.96,
    due_date: 0.95,
    currency: 0.99,
    subtotal: 0.97,
    tax: 0.96,
    total: 0.95,
    line_items: 0.95,
  },
  issues: [
    {
      code: "TOTAL_MATH_MISMATCH",
      field: "total",
      severity: "error",
      message: "Subtotal (220.00) + tax (20.00) = 240.00, which differs from total 290.00.",
    },
  ],
  model: "google/gemini-2.5-flash",
  prompt_version: "v1",
  latency_ms: 420,
  prompt_tokens: 900,
  completion_tokens: 180,
  cost_usd: 0.00072,
  created_at: "2026-11-26T12:00:00Z",
  updated_at: "2026-11-26T12:00:00Z",
  review_events: [],
};

const sampleRuns = [
  {
    run_id: "run-flash",
    suite_name: "invoice-golden-v1",
    model: "google/gemini-2.5-flash",
    prompt_version: "v1",
    mode: "live",
    case_count: 16,
    passed_count: 15,
    mean_score: 0.965,
    p50_latency_ms: 820,
    p95_latency_ms: 1410,
    total_prompt_tokens: 18200,
    total_completion_tokens: 3100,
    total_cost_usd: 0.0132,
    aborted_by_budget: false,
    created_at: "2026-11-26T12:10:00Z",
    extra_metrics: { routing_accuracy: 0.9375 },
  },
  {
    run_id: "run-mini",
    suite_name: "invoice-golden-v1",
    model: "openai/gpt-4o-mini",
    prompt_version: "v1",
    mode: "live",
    case_count: 16,
    passed_count: 14,
    mean_score: 0.912,
    p50_latency_ms: 940,
    p95_latency_ms: 1680,
    total_prompt_tokens: 19000,
    total_completion_tokens: 3200,
    total_cost_usd: 0.0048,
    aborted_by_budget: false,
    created_at: "2026-11-26T12:05:00Z",
    extra_metrics: { routing_accuracy: 0.875 },
  },
];

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Invoice Processor App", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders navigation tabs and uploads an invoice", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return jsonResponse({ status: "ok", openrouter_configured: true });
      }
      if (url.endsWith("/api/models")) {
        return jsonResponse(mockModels);
      }
      if (url.includes("/api/invoices/upload") && init?.method === "POST") {
        return jsonResponse(sampleInvoice);
      }
      if (url.includes("/api/invoices")) {
        return jsonResponse({
          items: [],
          counts: { needs_review: 0, auto_approved: 0, approved: 0, rejected: 0, all: 0 },
        });
      }
      return jsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    expect(await screen.findByText(/Upload & Extract/i)).toBeInTheDocument();
    expect(screen.getByText(/Review Queue/i)).toBeInTheDocument();
    expect(screen.getByText(/Eval Dashboard/i)).toBeInTheDocument();

    const fileInput = screen.getByLabelText(/Invoice file/i) as HTMLInputElement;
    const file = new File(["%PDF-1.4"], "sample.pdf", { type: "application/pdf" });
    await userEvent.upload(fileInput, file);
    await userEvent.click(screen.getByRole("button", { name: /Extract Invoice/i }));

    expect(await screen.findByText("Silverline Maintenance Co.")).toBeInTheDocument();
    expect(screen.getByText(/TOTAL_MATH_MISMATCH/i)).toBeInTheDocument();
  });

  it("disables Approve when error validation issues remain and enables after fix", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return jsonResponse({ status: "ok", openrouter_configured: true });
      }
      if (url.endsWith("/api/models")) {
        return jsonResponse(mockModels);
      }
      if (url.endsWith("/api/invoices/inv-1/validate") && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        const hasErr = Number(body.total) !== 240;
        return jsonResponse({
          issues: hasErr ? sampleInvoice.issues : [],
          confidences: sampleInvoice.confidences,
          would_be_status: hasErr ? "needs_review" : "auto_approved",
          has_errors: hasErr,
        });
      }
      if (url.endsWith("/api/invoices/inv-1")) {
        return jsonResponse(sampleInvoice);
      }
      if (url.startsWith("/api/invoices")) {
        return jsonResponse({
          items: [
            {
              id: sampleInvoice.id,
              filename: sampleInvoice.filename,
              mime_type: sampleInvoice.mime_type,
              page_count: 1,
              status: "needs_review",
              vendor_name: "Silverline Maintenance Co.",
              invoice_number: "SMC-1904",
              total: 290,
              currency: "USD",
              issue_count: 1,
              error_count: 1,
              model: "google/gemini-2.5-flash",
              cost_usd: 0.00072,
              created_at: sampleInvoice.created_at,
              updated_at: sampleInvoice.updated_at,
            },
          ],
          counts: { needs_review: 1, auto_approved: 0, approved: 0, rejected: 0, all: 1 },
        });
      }
      return jsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Review Queue/i }));
    await userEvent.click(await screen.findByText("SMC-1904"));

    const approveBtn = await screen.findByRole("button", { name: /^Approve$/i });
    expect(approveBtn).toBeDisabled();
    expect(screen.getByText(/Resolve error-level issues before approving/i)).toBeInTheDocument();

    const totalInput = screen.getByLabelText(/^Total$/i);
    await userEvent.clear(totalInput);
    await userEvent.type(totalInput, "240");

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^Approve$/i })).toBeEnabled();
    });
  });

  it("renders eval dashboard KPIs and baseline vs candidate comparison diff", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return jsonResponse({ status: "ok", openrouter_configured: true });
      }
      if (url.endsWith("/api/models")) {
        return jsonResponse(mockModels);
      }
      if (url.endsWith("/api/evals/runs")) {
        return jsonResponse(sampleRuns);
      }
      if (url.endsWith("/api/evals/runs/run-flash")) {
        return jsonResponse({ summary: sampleRuns[0], results: [] });
      }
      if (url.includes("/api/evals/compare")) {
        return jsonResponse({
          baseline: sampleRuns[1],
          candidate: sampleRuns[0],
          score_delta: 0.053,
          latency_p50_delta_ms: -120,
          cost_delta_usd: 0.0084,
          case_diffs: [
            {
              case_id: "inv_01_services",
              baseline_score: 0.9,
              candidate_score: 1.0,
              delta: 0.1,
              baseline_passed: true,
              candidate_passed: true,
            },
          ],
          markdown_report: "## Comparison",
        });
      }
      return jsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Eval Dashboard/i }));

    expect((await screen.findAllByText(/96\.5%/)).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/93\.8%/)).toBeInTheDocument();
    expect(await screen.findByText("inv_01_services")).toBeInTheDocument();
  });

  it("ignores stale out-of-order /validate responses so Approve cannot be re-enabled", async () => {
    let resolveFirst!: (resp: Response) => void;
    let validateCall = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return jsonResponse({ status: "ok", openrouter_configured: true });
      }
      if (url.endsWith("/api/models")) {
        return jsonResponse(mockModels);
      }
      if (url.endsWith("/api/invoices/inv-1/validate") && init?.method === "POST") {
        validateCall += 1;
        if (validateCall === 1) {
          return new Promise<Response>((res) => {
            resolveFirst = res;
          });
        }
        return jsonResponse({
          issues: sampleInvoice.issues,
          confidences: sampleInvoice.confidences,
          would_be_status: "needs_review",
          has_errors: true,
        });
      }
      if (url.endsWith("/api/invoices/inv-1")) {
        return jsonResponse(sampleInvoice);
      }
      if (url.startsWith("/api/invoices")) {
        return jsonResponse({
          items: [
            {
              id: sampleInvoice.id,
              filename: sampleInvoice.filename,
              mime_type: sampleInvoice.mime_type,
              page_count: 1,
              status: "needs_review",
              vendor_name: "Silverline Maintenance Co.",
              invoice_number: "SMC-1904",
              total: 290,
              currency: "USD",
              issue_count: 1,
              error_count: 1,
              model: "google/gemini-2.5-flash",
              cost_usd: 0.00072,
              created_at: sampleInvoice.created_at,
              updated_at: sampleInvoice.updated_at,
            },
          ],
          counts: { needs_review: 1, auto_approved: 0, approved: 0, rejected: 0, all: 1 },
        });
      }
      return jsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Review Queue/i }));
    await userEvent.click(await screen.findByText("SMC-1904"));

    const totalInput = await screen.findByLabelText(/^Total$/i);
    await userEvent.clear(totalInput);
    await userEvent.type(totalInput, "240");

    // Second edit is resolved immediately with an error
    await waitFor(() => expect(validateCall).toBeGreaterThanOrEqual(2));
    // Now resolve the stale first response claiming no errors and let microtasks flush
    resolveFirst(
      jsonResponse({
        issues: [],
        confidences: sampleInvoice.confidences,
        would_be_status: "auto_approved",
        has_errors: false,
      })
    );
    await new Promise((r) => setTimeout(r, 25));

    expect(screen.getByRole("button", { name: /^Approve$/i })).toBeDisabled();
  });
});
