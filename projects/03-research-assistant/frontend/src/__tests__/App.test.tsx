import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import * as api from "../api";

vi.mock("../api");

const mockHealth = {
  status: "ok",
  openrouter_configured: true,
  default_model: "openai/gpt-4o-mini",
  run_count: 1,
};

const mockModels = {
  default_model: "openai/gpt-4o-mini",
  models: [
    {
      id: "openai/gpt-4o-mini",
      label: "GPT-4o Mini",
      prompt_per_1m_usd: 0.15,
      completion_per_1m_usd: 0.6,
    },
  ],
};

const mockRunRecord = {
  run_id: "run_abc123",
  topic: "Utility-scale LFP battery grid storage",
  search_mode: "corpus" as const,
  depth: "deep" as const,
  model: "openai/gpt-4o-mini",
  subquestions: ["LFP curtailment reduction"],
  sources: [
    {
      source_id: "src_01",
      index: 1,
      title: "Utility-Scale LFP Grid Storage Performance",
      url: "https://corpus.local/lfp-grid-storage",
      snippet: "LFP batteries reduced solar curtailment by 40 percent.",
      content: "Lithium iron phosphate batteries reduced midday solar curtailment by 40 percent.",
      subquestion: "LFP curtailment reduction",
      status: "ok" as const,
    },
  ],
  report: {
    executive_summary: "LFP batteries reduced solar curtailment by 40 percent [1].",
    sections: [{ heading: "Grid impact", body: "Midday curtailment dropped 40 percent [1]." }],
    findings: ["40 percent curtailment reduction [1]."],
    evidence_gaps: [],
    insufficient_evidence: false,
    citations: [
      {
        index: 1,
        source_id: "src_01",
        title: "Utility-Scale LFP Grid Storage Performance",
        url: "https://corpus.local/lfp-grid-storage",
        excerpt: "LFP batteries reduced solar curtailment by 40 percent.",
      },
    ],
    unverified_citations: [],
  },
  trace: [
    {
      stage: "plan" as const,
      status: "ok" as const,
      detail: "Planned 1 sub-question.",
      latency_ms: undefined as unknown as number,
      prompt_tokens: 0,
      completion_tokens: 0,
      cost_usd: undefined as unknown as number,
    },
  ],
  budget_exceeded: false,
  total_latency_ms: undefined as unknown as number,
  total_prompt_tokens: 0,
  total_completion_tokens: 0,
  total_cost_usd: undefined as unknown as number,
  created_at: "2026-12-02T00:00:00Z",
};

describe("Research Assistant App", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.history.replaceState(null, "", "/");
    vi.mocked(api.fetchHealth).mockResolvedValue(mockHealth);
    vi.mocked(api.fetchModels).mockResolvedValue(mockModels);
    vi.mocked(api.fetchResearchRuns).mockResolvedValue([
      {
        run_id: "run_abc123",
        topic: "Utility-scale LFP battery grid storage",
        search_mode: "corpus",
        depth: "deep",
        model: "openai/gpt-4o-mini",
        budget_exceeded: false,
        total_latency_ms: 120,
        total_cost_usd: 0.001,
        created_at: "2026-12-02T00:00:00Z",
      },
    ]);
    vi.mocked(api.fetchEvalRuns).mockResolvedValue([]);
  });

  it("runs a research job, highlights Source Inspector on [1] click, and renders subquestions and verified excerpts", async () => {
    vi.mocked(api.startResearch).mockResolvedValue(mockRunRecord);
    const user = userEvent.setup();
    render(<App />);

    const input = await screen.findByLabelText(/Research topic/i);
    await user.type(input, "Utility-scale LFP battery grid storage");
    await user.click(screen.getByRole("button", { name: /Run Research/i }));

    await screen.findAllByText(/LFP batteries reduced solar curtailment/i);
    const chips = screen.getAllByRole("button", { name: "[1]" });
    await user.click(chips[0]);

    expect(screen.getByText(/Source Inspector/i)).toBeInTheDocument();
    expect(screen.getByText(/Agent Trace/i)).toBeInTheDocument();
    expect(screen.getByText(/Planned sub-questions/i)).toBeInTheDocument();
    expect(screen.getByText(/Verified excerpt:/i)).toBeInTheDocument();
  });

  it("reopens a saved run from History", async () => {
    vi.mocked(api.fetchResearchRun).mockResolvedValue(mockRunRecord);
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("tab", { name: /History/i }));
    await screen.findAllByText(/Utility-scale LFP battery grid storage/i);
    await user.click(screen.getByRole("button", { name: /Open run Utility-scale LFP/i }));

    await waitFor(() => expect(api.fetchResearchRun).toHaveBeenCalledWith("run_abc123"));
  });

  it("defaults Eval Dashboard to mock mode, shows Budget Cap Reached, preserves max_cost_usd=0, and renders per-case results", async () => {
    vi.mocked(api.fetchEvalRuns).mockResolvedValue([
      {
        run_id: "eval_1",
        suite_name: "research-golden-v1",
        model: "openai/gpt-4o-mini [deep]",
        prompt_version: "synth_v1",
        mode: "live",
        case_count: 12,
        passed_count: 11,
        mean_score: 0.94,
        p50_latency_ms: 1400,
        p95_latency_ms: 2200,
        total_cost_usd: 0.25,
        aborted_by_budget: true,
        extra_metrics: { mean_source_recall: 0.95, citation_validity_rate: 1.0 },
        created_at: "2026-12-02T00:00:00Z",
      },
    ]);
    vi.mocked(api.triggerEvalRun).mockResolvedValue({
      summary: {
        run_id: "eval_2",
        suite_name: "research-golden-v1",
        model: "openai/gpt-4o-mini [deep]",
        prompt_version: "synth_v1",
        mode: "mock",
        case_count: 12,
        passed_count: 12,
        mean_score: 0.98,
        p50_latency_ms: 5,
        p95_latency_ms: 10,
        total_cost_usd: 0.0,
        aborted_by_budget: false,
        extra_metrics: {},
        created_at: "2026-12-02T00:01:00Z",
      },
      results: [
        {
          case_id: "topic_01",
          passed: true,
          score: 1.0,
          field_scores: {},
          latency_ms: 5,
          cost_usd: 0.0,
        },
      ],
    });

    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("tab", { name: /Eval Dashboard/i }));
    await screen.findByText(/Budget Cap Reached/i);
    expect(screen.getByRole("combobox", { name: /^Evaluation mode$/i })).toHaveValue("mock");

    const budgetInput = screen.getByRole("spinbutton", { name: /Max Cost/i });
    await user.clear(budgetInput);
    await user.type(budgetInput, "0");
    await user.click(screen.getByRole("button", { name: /Run Evaluation/i }));

    await waitFor(() =>
      expect(api.triggerEvalRun).toHaveBeenCalledWith(
        expect.objectContaining({ mode: "mock", max_cost_usd: 0 }),
        expect.anything(),
      ),
    );
    expect(await screen.findByText("topic_01")).toBeInTheDocument();
  });
});
