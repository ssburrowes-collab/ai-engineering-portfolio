import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

function mockJson(data: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
  } as Response;
}

const OVERVIEW_PAYLOAD = {
  projects: [
    {
      project_id: "01-invoice-processor",
      label: "Build 1: Invoice Processor",
      suite_name: "invoice-golden-v1",
      db_exists: true,
      run_count: 1,
      latest_run: {
        run_id: "inv-1",
        suite_name: "invoice-golden-v1",
        model: "openai/gpt-4o-mini",
        prompt_version: "v1",
        mode: "live",
        created_at: "2026-12-01T10:00:00Z",
        case_count: 10,
        passed_count: 10,
        mean_score: 0.99,
        p50_latency_ms: 1200,
        p95_latency_ms: 2100,
        total_prompt_tokens: 1000,
        total_completion_tokens: 300,
        total_cost_usd: 0.004,
        aborted_by_budget: false,
        extra_metrics: {},
      },
    },
    {
      project_id: "05-eval-platform",
      label: "Build 5: Prompt A/B Lab",
      suite_name: "prompt-ab-golden-v1",
      db_exists: true,
      run_count: 2,
      latest_run: {
        run_id: "ab-v2",
        suite_name: "prompt-ab-golden-v1",
        model: "openai/gpt-4o-mini",
        prompt_version: "v2_structured",
        mode: "mock",
        created_at: "2026-12-04T10:05:00Z",
        case_count: 10,
        passed_count: 10,
        mean_score: 1.0,
        p50_latency_ms: 40,
        p95_latency_ms: 60,
        total_prompt_tokens: 0,
        total_completion_tokens: 0,
        total_cost_usd: 0.0,
        aborted_by_budget: false,
        extra_metrics: {},
      },
    },
  ],
};

const RUNS_PAYLOAD = {
  runs: [
    {
      project_id: "05-eval-platform",
      project_label: "Build 5: Prompt A/B Lab",
      run_id: "ab-v2",
      suite_name: "prompt-ab-golden-v1",
      model: "openai/gpt-4o-mini",
      prompt_version: "v2_structured",
      mode: "mock",
      created_at: "2026-12-04T10:05:00Z",
      case_count: 10,
      passed_count: 10,
      mean_score: 1.0,
      p50_latency_ms: 40,
      p95_latency_ms: 60,
      total_prompt_tokens: 0,
      total_completion_tokens: 0,
      total_cost_usd: 0.0,
      aborted_by_budget: false,
      extra_metrics: {},
    },
    {
      project_id: "05-eval-platform",
      project_label: "Build 5: Prompt A/B Lab",
      run_id: "ab-v1",
      suite_name: "prompt-ab-golden-v1",
      model: "openai/gpt-4o-mini",
      prompt_version: "v1_naive",
      mode: "mock",
      created_at: "2026-12-04T10:00:00Z",
      case_count: 10,
      passed_count: 0,
      mean_score: 0.25,
      p50_latency_ms: 35,
      p95_latency_ms: 55,
      total_prompt_tokens: 0,
      total_completion_tokens: 0,
      total_cost_usd: 0.0,
      aborted_by_budget: false,
      extra_metrics: {},
    },
  ],
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Evaluation Platform App", () => {
  it("renders scorecard, opens run drawer, evaluates gate with comparison deltas, and preserves max_cost_usd=0", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/health")) {
        return mockJson({
          status: "ok",
          openrouter_configured: true,
          default_model: "openai/gpt-4o-mini",
          project_count: 2,
          total_runs: 3,
        });
      }
      if (url.endsWith("/api/models")) {
        return mockJson({
          default_model: "openai/gpt-4o-mini",
          models: [
            {
              id: "openai/gpt-4o-mini",
              label: "GPT-4o Mini",
              prompt_per_1m_usd: 0.15,
              completion_per_1m_usd: 0.6,
            },
          ],
        });
      }
      if (url.endsWith("/api/experiments/config")) {
        return mockJson({
          suite_name: "prompt-ab-golden-v1",
          prompts: {
            v1_naive: "Classify this support ticket.",
            v2_structured: "Return strict JSON with priority and owner_team.",
          },
          scoring_weights: {
            schema_validity: 0.35,
            routing_accuracy: 0.35,
            term_coverage: 0.2,
            rubric_score: 0.1,
            pass_threshold: 0.8,
          },
          cases: [
            {
              case_id: "ab_01",
              ticket: "Leaked API key in public repo",
              expected_priority: "urgent",
              expected_owner: "security",
              required_terms: ["urgent", "security"],
              rubric: "Escalate immediately",
            },
          ],
        });
      }
      if (url.endsWith("/api/projects/overview")) {
        return mockJson(OVERVIEW_PAYLOAD);
      }
      if (url.includes("/api/runs/05-eval-platform/ab-v2")) {
        return mockJson({
          summary: RUNS_PAYLOAD.runs[0],
          results: [
            {
              case_id: "ab_01",
              passed: true,
              score: 1.0,
              field_scores: { schema_validity: 1.0, routing_accuracy: 1.0 },
              predicted: { raw_output: '{"priority":"urgent"}' },
              expected: { expected_priority: "urgent" },
              latency_ms: 40,
              prompt_tokens: 0,
              completion_tokens: 0,
              cost_usd: 0.0,
              tags: ["security"],
            },
          ],
        });
      }
      if (url.includes("/api/runs")) {
        return mockJson(RUNS_PAYLOAD);
      }
      if (url.includes("/api/compare")) {
        return mockJson({
          baseline: RUNS_PAYLOAD.runs[1],
          candidate: RUNS_PAYLOAD.runs[0],
          score_delta: 0.75,
          latency_p50_delta_ms: 5,
          cost_delta_usd: 0.0,
          case_diffs: [
            { case_id: "ab_01", baseline_score: 0.25, candidate_score: 1.0, score_delta: 0.75 },
          ],
          markdown_report: "diff",
        });
      }
      if (url.endsWith("/api/gates/evaluate")) {
        return mockJson({
          passed: true,
          baseline_run_id: "ab-v1",
          candidate_run_id: "ab-v2",
          checks: [
            {
              name: "min_pass_rate",
              passed: true,
              actual: "100.0%",
              threshold: ">= 80.0%",
            },
          ],
          regressed_cases: [],
          improved_cases: ["ab_01", "ab_02"],
          markdown_report: "## Regression Gate: PASS",
        });
      }
      if (url.endsWith("/api/experiments/run")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        expect(body.max_cost_usd).toBe(0);
        return mockJson({
          summary: {
            run_id: "ab-new",
            suite_name: "prompt-ab-golden-v1",
            model: "openai/gpt-4o-mini",
            prompt_version: "v2_structured",
            mode: "mock",
            created_at: "2026-12-04T10:10:00Z",
            case_count: 10,
            passed_count: 0,
            mean_score: undefined,
            p50_latency_ms: 0,
            p95_latency_ms: 0,
            total_prompt_tokens: 0,
            total_completion_tokens: 0,
            total_cost_usd: 0.0,
            aborted_by_budget: true,
            extra_metrics: {},
          },
          results: [],
        });
      }
      return mockJson({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(<App />);

    expect((await screen.findAllByText("Build 1: Invoice Processor")).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/100%/).length).toBeGreaterThan(0);

    // Open Run Detail Drawer by clicking Run ID
    await user.click(screen.getByRole("button", { name: "ab-v2" }));
    expect(await screen.findByRole("dialog", { name: /Evaluation run ab-v2 details/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close run details" }));

    // Compare & Gate tab with WAI-ARIA tab role
    await user.click(screen.getByRole("tab", { name: "Compare & Gate" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Project" }), "05-eval-platform");
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Evaluate regression gate" })).not.toBeDisabled();
    });
    await user.click(screen.getByRole("button", { name: "Evaluate regression gate" }));

    expect(await screen.findByTestId("gate-verdict-badge")).toHaveTextContent("PASS");
    expect(screen.getByText("Minimum pass rate")).toBeInTheDocument();
    expect(screen.getAllByText("+0.750").length).toBeGreaterThan(0);

    // Prompt A/B Lab tab + max_cost_usd=0 preservation + budget cap banner
    await user.click(screen.getByRole("tab", { name: "Prompt A/B Lab" }));
    const costInput = screen.getByLabelText("Max cost cap (USD)");
    await user.clear(costInput);
    await user.type(costInput, "0");
    await user.click(screen.getByRole("button", { name: "Run prompt A/B eval" }));

    await waitFor(() => {
      expect(screen.getByText("Budget Cap Reached")).toBeInTheDocument();
      expect(screen.getByText("ab-new")).toBeInTheDocument();
      expect(screen.getByText(/No cases completed in this run/i)).toBeInTheDocument();
    });
  });
});
