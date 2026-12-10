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
  call_count: 1,
  active_appointment_count: 1,
  escalation_count: 0,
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

describe("Voice Receptionist App", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(api.fetchHealth).mockResolvedValue(mockHealth);
    vi.mocked(api.fetchModels).mockResolvedValue(mockModels);
    vi.mocked(api.fetchVoices).mockResolvedValue({
      default_voice: "en-US-AvaMultilingualNeural",
      voices: [{ id: "en-US-AvaMultilingualNeural", label: "Ava Neural (US, Warm)" }],
    });
    vi.mocked(api.fetchTtsAudio).mockResolvedValue(new Blob(["mp3"], { type: "audio/mpeg" }));
    vi.mocked(api.fetchAppointments).mockResolvedValue([
      {
        confirmation_code: "HV-1042",
        patient_name: "Maya Lin",
        phone: "876-555-0199",
        date: "2026-12-07",
        time_slot: "09:00",
        service_type: "cleaning",
        status: "booked",
        created_at: "2026-12-02T00:00:00Z",
      },
    ]);
    vi.mocked(api.fetchEscalations).mockResolvedValue([]);
    vi.mocked(api.fetchEvalRuns).mockResolvedValue([]);
  });

  it("sends a turn in Voice Console, renders Tool Inspector, and handles undefined numbers safely", async () => {
    vi.mocked(api.sendTurn).mockResolvedValue({
      turn_id: "t1",
      call_id: "call_1",
      user_text: "What are your clinic hours?",
      assistant_text: "Harborview Dental Clinic is open Monday through Friday from 9:00 AM to 5:00 PM.",
      tool_calls: [
        {
          tool_name: "lookup_clinic_faq",
          arguments: { topic: "hours" },
          result: { ok: true, topic: "hours" },
        },
      ],
      model: "openai/gpt-4o-mini",
      latency_ms: undefined as unknown as number,
      prompt_tokens: 0,
      completion_tokens: 0,
      cost_usd: undefined as unknown as number,
      budget_exceeded: false,
      created_at: "2026-12-02T00:00:00Z",
    });

    const user = userEvent.setup();
    render(<App />);

    const input = await screen.findByLabelText(/Message to Harborview Dental receptionist/i);
    await user.type(input, "What are your clinic hours?");
    await user.click(screen.getByRole("button", { name: /^Send$/i }));

    await screen.findByText(/open Monday through Friday/i);
    expect(screen.getByText(/lookup_clinic_faq/i)).toBeInTheDocument();
  });

  it("displays booked appointments and requires confirmation before cancelling", async () => {
    vi.mocked(api.cancelAppointment).mockResolvedValue({
      confirmation_code: "HV-1042",
      patient_name: "Maya Lin",
      phone: "876-555-0199",
      date: "2026-12-07",
      time_slot: "09:00",
      service_type: "cleaning",
      status: "cancelled",
      created_at: "2026-12-02T00:00:00Z",
    });

    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("tab", { name: /Appointments/i }));
    await screen.findByText("HV-1042");
    await user.click(screen.getByRole("button", { name: /Cancel appointment HV-1042/i }));
    expect(api.cancelAppointment).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: /Confirm cancel/i }));
    await waitFor(() => expect(api.cancelAppointment).toHaveBeenCalledWith("HV-1042"));
  });

  it("defaults Eval Dashboard to mock mode, shows Budget Cap Reached badge, and preserves 0 for max_cost_usd", async () => {
    vi.mocked(api.fetchEvalRuns).mockResolvedValue([
      {
        run_id: "eval_vr1",
        suite_name: "receptionist-golden-v1",
        model: "openai/gpt-4o-mini",
        prompt_version: "receptionist_v1",
        mode: "live",
        case_count: 12,
        passed_count: 10,
        mean_score: 0.91,
        p50_latency_ms: 1100,
        p95_latency_ms: 2000,
        total_cost_usd: 0.25,
        aborted_by_budget: true,
        extra_metrics: { mean_tool_accuracy: 0.95, mean_state_accuracy: 0.92 },
        created_at: "2026-12-02T00:00:00Z",
      },
    ]);
    vi.mocked(api.triggerEvalRun).mockResolvedValue({
      summary: {
        run_id: "eval_vr2",
        suite_name: "receptionist-golden-v1",
        model: "openai/gpt-4o-mini",
        prompt_version: "receptionist_v1",
        mode: "mock",
        case_count: 12,
        passed_count: 12,
        mean_score: 1.0,
        p50_latency_ms: 2,
        p95_latency_ms: 5,
        total_cost_usd: 0.0,
        aborted_by_budget: false,
        extra_metrics: {},
        created_at: "2026-12-02T00:01:00Z",
      },
      results: [
        {
          case_id: "sc_01",
          passed: true,
          score: 1.0,
          field_scores: {},
          latency_ms: 2,
          cost_usd: 0.0,
        },
      ],
    });

    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("tab", { name: /Eval Dashboard/i }));
    await screen.findByText(/Budget Cap Reached/i);
    expect(screen.getByRole("combobox", { name: /^Eval mode$/i })).toHaveValue("mock");

    const budgetInput = screen.getByLabelText(/Max Cost/i);
    await user.clear(budgetInput);
    await user.type(budgetInput, "0");
    await user.click(screen.getByRole("button", { name: /Run Evaluation/i }));

    await waitFor(() =>
      expect(api.triggerEvalRun).toHaveBeenCalledWith(
        expect.objectContaining({ mode: "mock", max_cost_usd: 0 }),
      ),
    );
    expect(await screen.findByText("sc_01")).toBeInTheDocument();
  });
});
