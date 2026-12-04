import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, act, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import * as api from "../api";

vi.mock("../api");

const mockHealth = {
  status: "ok",
  openrouter_configured: true,
  default_model: "openai/gpt-4o-mini",
  call_count: 0,
  active_appointment_count: 0,
  escalation_count: 0,
};

const mockModels = {
  default_model: "openai/gpt-4o-mini",
  models: [
    { id: "openai/gpt-4o-mini", label: "GPT-4o Mini", prompt_per_1m_usd: 0.15, completion_per_1m_usd: 0.6 },
    { id: "google/gemini-2.5-flash-lite", label: "Gemini 2.5 Flash Lite", prompt_per_1m_usd: 0.1, completion_per_1m_usd: 0.4 },
  ],
};

describe("Voice Receptionist Frontend Edge Cases", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(api.fetchHealth).mockResolvedValue(mockHealth);
    vi.mocked(api.fetchModels).mockResolvedValue(mockModels);
    vi.mocked(api.fetchVoices).mockResolvedValue({
      default_voice: "en-US-AvaMultilingualNeural",
      voices: [{ id: "en-US-AvaMultilingualNeural", label: "Ava Neural (US, Warm)" }],
    });
    vi.mocked(api.fetchAppointments).mockResolvedValue([]);
    vi.mocked(api.fetchEscalations).mockResolvedValue([]);
    vi.mocked(api.fetchEvalRuns).mockResolvedValue([]);
    vi.mocked(api.fetchTtsAudio).mockRejectedValue(new Error("offline"));
  });

  afterEach(() => {
    vi.useRealTimers();
    delete (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition;
  });

  it("keeps mic open across pauses while dictating a phone number and sends once after 1.8s silence", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    class FakeSpeechRec {
      lang = "";
      continuous = false;
      interimResults = false;
      maxAlternatives = 1;
      onresult: ((ev: unknown) => void) | null = null;
      onerror: (() => void) | null = null;
      onend: (() => void) | null = null;
      start = vi.fn();
      stop = vi.fn();
      constructor() {
        activeRec = this;
      }
    }
    let activeRec: FakeSpeechRec | undefined;
    (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition = FakeSpeechRec;

    vi.mocked(api.sendTurn).mockResolvedValue({
      turn_id: "t1",
      call_id: "call_phone",
      user_text: "876 555 0199",
      assistant_text: "Got it, 876-555-0199.",
      tool_calls: [],
      model: "openai/gpt-4o-mini",
      latency_ms: 100,
      prompt_tokens: 10,
      completion_tokens: 5,
      cost_usd: 0.0001,
      budget_exceeded: false,
      created_at: "2026-12-04T00:00:00Z",
    });

    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<App />);
    await screen.findByPlaceholderText(/Speak or type/i);

    await user.click(screen.getByRole("button", { name: /Start microphone/i }));
    expect(activeRec?.continuous).toBe(true);
    expect(activeRec?.interimResults).toBe(true);

    // Pause 1: "876"
    act(() => {
      activeRec?.onresult?.({ results: [{ 0: { transcript: "876" }, isFinal: true }] });
    });
    act(() => {
      vi.advanceTimersByTime(800);
    });
    expect(api.sendTurn).not.toHaveBeenCalled();

    // Pause 2: "876 555"
    act(() => {
      activeRec?.onresult?.({
        results: [
          { 0: { transcript: "876 " }, isFinal: true },
          { 0: { transcript: "555" }, isFinal: true },
        ],
      });
    });
    act(() => {
      vi.advanceTimersByTime(800);
    });
    expect(api.sendTurn).not.toHaveBeenCalled();

    // Final digits: "876 555 0199" then 1.8s silence
    act(() => {
      activeRec?.onresult?.({
        results: [
          { 0: { transcript: "876 " }, isFinal: true },
          { 0: { transcript: "555 " }, isFinal: true },
          { 0: { transcript: "0199" }, isFinal: true },
        ],
      });
    });
    await act(async () => {
      vi.advanceTimersByTime(1850);
    });

    expect(api.sendTurn).toHaveBeenCalledTimes(1);
    expect(api.sendTurn).toHaveBeenCalledWith(
      expect.objectContaining({ user_text: "876 555 0199" })
    );
  });

  it("preserves selected model across turns and preserves call transcript when switching tabs", async () => {
    vi.mocked(api.sendTurn).mockResolvedValue({
      turn_id: "t2",
      call_id: "call_keep",
      user_text: "Hello",
      assistant_text: "Welcome to Harborview Dental Clinic.",
      tool_calls: [],
      model: "google/gemini-2.5-flash-lite",
      latency_ms: 80,
      prompt_tokens: 10,
      completion_tokens: 8,
      cost_usd: 0.0001,
      budget_exceeded: false,
      created_at: "2026-12-04T00:00:00Z",
    });

    const user = userEvent.setup();
    render(<App />);
    const modelSelect = (await screen.findByLabelText("Model")) as HTMLSelectElement;

    await user.selectOptions(modelSelect, "google/gemini-2.5-flash-lite");
    expect(modelSelect.value).toBe("google/gemini-2.5-flash-lite");

    const input = screen.getByPlaceholderText(/Speak or type/i);
    await user.type(input, "Hello");
    await user.click(screen.getByRole("button", { name: /Send/i }));

    await screen.findByText(/Welcome to Harborview Dental Clinic/i);
    expect(modelSelect.value).toBe("google/gemini-2.5-flash-lite");

    // Switch to Appointments tab and back -> transcript must still be present
    await user.click(screen.getByRole("button", { name: /Appointments/i }));
    await user.click(screen.getByRole("button", { name: /Voice Console/i }));
    expect(screen.getByText(/Welcome to Harborview Dental Clinic/i)).toBeInTheDocument();
  });

  it("shows readable error banner when sendTurn fails and recovers cleanly", async () => {
    vi.mocked(api.sendTurn).mockRejectedValueOnce(new Error("user_text must not be blank"));
    const user = userEvent.setup();
    render(<App />);

    const input = await screen.findByPlaceholderText(/Speak or type/i);
    await user.type(input, "test");
    await user.click(screen.getByRole("button", { name: /Send/i }));

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("user_text must not be blank")
    );
  });
});
