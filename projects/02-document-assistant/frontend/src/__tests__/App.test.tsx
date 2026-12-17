import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import * as api from "../api";

vi.mock("../api");

const mockModels = {
  default_model: "google/gemini-2.5-flash",
  embedding_model: "openai/text-embedding-3-small",
  models: [
    {
      id: "google/gemini-2.5-flash",
      label: "Gemini 2.5 Flash",
      prompt_per_1m_usd: 0.3,
      completion_per_1m_usd: 2.5,
    },
  ],
};

const mockHealth = {
  status: "ok",
  openrouter_configured: false,
  default_model: "google/gemini-2.5-flash",
  embedding_model: "openai/text-embedding-3-small",
  document_count: 1,
  chunk_count: 3,
};

const mockDocs = [
  {
    id: "doc_1",
    filename: "01_employee_handbook.md",
    mime_type: "text/markdown",
    page_count: 1,
    chunk_count: 3,
    chunk_strategy: "paragraph" as const,
    chunk_size: 800,
    chunk_overlap: 150,
    embedding_model: "mock-embed-v1",
    created_at: "2026-12-02T00:00:00Z",
  },
];

describe("Document Assistant App", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.history.replaceState(null, "", "/");
    vi.mocked(api.fetchHealth).mockResolvedValue(mockHealth);
    vi.mocked(api.fetchModels).mockResolvedValue(mockModels);
    vi.mocked(api.fetchDocuments).mockResolvedValue(mockDocs);
    vi.mocked(api.fetchConversations).mockResolvedValue([]);
    vi.mocked(api.fetchEvalRuns).mockResolvedValue([]);
  });

  it("loads demo corpus in Documents view and requires two-step confirmation before deleting", async () => {
    vi.mocked(api.loadDemoCorpus).mockResolvedValue({ loaded_count: 6, documents: mockDocs });
    vi.mocked(api.deleteDocument).mockResolvedValue({ deleted: true, id: "doc_1" });
    const user = userEvent.setup();

    render(<App />);
    await user.click(screen.getByRole("button", { name: /^Documents$/i }));
    await screen.findByText("01_employee_handbook.md");

    await user.click(screen.getByRole("button", { name: /Load Demo Corpus/i }));
    await waitFor(() => expect(api.loadDemoCorpus).toHaveBeenCalledTimes(1));

    await user.click(screen.getByRole("button", { name: /Delete 01_employee_handbook\.md/i }));
    expect(api.deleteDocument).not.toHaveBeenCalled();

    await user.click(
      screen.getByRole("button", { name: /Confirm delete 01_employee_handbook\.md/i })
    );
    await waitFor(() => expect(api.deleteDocument).toHaveBeenCalledWith("doc_1"));
  });

  it("submits a question in Ask view, preserves state across tab switches, and opens Source Inspector on [1] chip click", async () => {
    vi.mocked(api.askQuestion).mockResolvedValue({
      conversation_id: "conv_1",
      message_id: "msg_1",
      question: "How many days of PTO?",
      answer: "Full-time employees accrue 20 days of PTO [1].",
      abstained: false,
      abstain_reason: null,
      citations: [
        {
          index: 1,
          chunk_id: "doc_1_0",
          doc_id: "doc_1",
          filename: "01_employee_handbook.md",
          page_number: 1,
          section_heading: "Paid Time Off",
          excerpt: "Full-time employees accrue 20 days of PTO.",
        },
      ],
      hallucinated_citations: [],
      retrieved_chunks: [
        {
          rank: 1,
          bm25_rank: 1,
          vector_rank: 1,
          bm25_score: undefined as unknown as number,
          vector_score: undefined as unknown as number,
          rrf_score: undefined as unknown as number,
          final_score: undefined as unknown as number,
          chunk: {
            id: "doc_1_0",
            doc_id: "doc_1",
            filename: "01_employee_handbook.md",
            chunk_index: 0,
            page_number: 1,
            section_heading: "Paid Time Off",
            char_start: 0,
            char_end: 42,
            text: "Full-time employees accrue 20 days of PTO.",
          },
        },
      ],
      retrieval_mode: "hybrid",
      model: "google/gemini-2.5-flash",
      latency_ms: undefined as unknown as number,
      prompt_tokens: 100,
      completion_tokens: 20,
      cost_usd: undefined as unknown as number,
      created_at: "2026-12-02T00:00:00Z",
    });

    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("button", { name: /Ask & Inspect/i }));
    const input = screen.getByPlaceholderText(/Ask a question/i);
    await user.type(input, "How many days of PTO?");
    await user.click(screen.getByRole("button", { name: /^Ask$/i }));

    await screen.findAllByText(/Full-time employees accrue 20 days of PTO/i);
    const chip = screen.getByRole("button", { name: "[1]" });
    await user.click(chip);

    expect(screen.getByText(/Source Inspector/i)).toBeInTheDocument();
    expect(screen.getAllByText(/01_employee_handbook.md/i).length).toBeGreaterThan(0);

    // Switching tabs and returning must preserve the active Q&A thread
    await user.click(screen.getByRole("button", { name: /^Documents$/i }));
    await user.click(screen.getByRole("button", { name: /Ask & Inspect/i }));
    expect(screen.getAllByText(/Full-time employees accrue 20 days of PTO/i).length).toBeGreaterThan(
      0
    );
  });

  it("shows Budget Cap Reached badge, preserves 0 for max_cost_usd, and expands eval case details", async () => {
    vi.mocked(api.fetchEvalRuns).mockResolvedValue([
      {
        run_id: "run_cap",
        suite_name: "rag-golden-v1",
        model: "google/gemini-2.5-flash [hybrid/paragraph]",
        prompt_version: "rag_v1",
        mode: "live",
        case_count: 5,
        passed_count: 4,
        mean_score: 0.85,
        p50_latency_ms: 420,
        p95_latency_ms: 900,
        total_cost_usd: 0.25,
        aborted_by_budget: true,
        extra_metrics: {
          mean_recall_at_k: 0.9,
          mean_mrr: 0.85,
          citation_validity_rate: 1.0,
          abstention_accuracy: 1.0,
        },
        created_at: "2026-12-02T00:00:00Z",
      },
    ]);
    vi.mocked(api.fetchEvalRun).mockResolvedValue({
      summary: {
        run_id: "run_cap",
        suite_name: "rag-golden-v1",
        model: "google/gemini-2.5-flash [hybrid/paragraph]",
        prompt_version: "rag_v1",
        mode: "live",
        case_count: 5,
        passed_count: 4,
        mean_score: 0.85,
        p50_latency_ms: 420,
        p95_latency_ms: 900,
        total_cost_usd: 0.25,
        aborted_by_budget: true,
        extra_metrics: {},
        created_at: "2026-12-02T00:00:00Z",
      },
      results: [
        {
          case_id: "case_01",
          passed: false,
          score: 0.4,
          field_scores: { recall: 1.0, mrr: 0.5 },
          latency_ms: 310,
          cost_usd: 0.0002,
          error: "Missing expected citation",
        },
      ],
    });
    vi.mocked(api.triggerEvalRun).mockResolvedValue({
      summary: {
        run_id: "run_new",
        suite_name: "rag-golden-v1",
        model: "google/gemini-2.5-flash [hybrid/paragraph]",
        prompt_version: "rag_v1",
        mode: "mock",
        case_count: 20,
        passed_count: 18,
        mean_score: 0.91,
        p50_latency_ms: 5,
        p95_latency_ms: 10,
        total_cost_usd: 0.0,
        aborted_by_budget: false,
        extra_metrics: {},
        created_at: "2026-12-02T00:01:00Z",
      },
      results: [],
    });

    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("button", { name: /Eval Dashboard/i }));
    await screen.findByText(/Budget Cap Reached/i);

    await user.click(screen.getByRole("button", { name: /Inspect cases for run run_cap/i }));
    await screen.findByText("case_01");
    expect(screen.getByText(/Missing expected citation/i)).toBeInTheDocument();

    const budgetInput = screen.getByLabelText(/Max Cost/i);
    await user.clear(budgetInput);
    await user.type(budgetInput, "0");
    await user.click(screen.getByRole("button", { name: /Run Evaluation/i }));

    await waitFor(() =>
      expect(api.triggerEvalRun).toHaveBeenCalledWith(
        expect.objectContaining({ max_cost_usd: 0 }),
        expect.anything()
      )
    );
  });
});
