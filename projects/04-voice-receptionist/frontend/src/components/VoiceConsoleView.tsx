import React, { useEffect, useMemo, useRef, useState } from "react";
import { Mic, MicOff, Send, Square, Volume2, VolumeX, X } from "lucide-react";
import { fetchTtsAudio, sendTurn } from "../api";
import {
  fmtNum,
  formatShortDate,
  type ModelInfo,
  type ToolCallRecord,
  type TurnRecord,
  type VoiceInfo,
} from "../types";

interface SpeechRecResultItem {
  0: { transcript: string };
  isFinal?: boolean;
}

interface SpeechRecEvent {
  results: ArrayLike<SpeechRecResultItem>;
}

interface SpeechRecErrorEvent {
  error?: string;
}

interface SpeechRecInstance {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechRecEvent) => void) | null;
  onerror: ((event?: SpeechRecErrorEvent) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

interface Props {
  models: ModelInfo[];
  defaultModel: string;
  voices: VoiceInfo[];
  defaultVoice: string;
  onAfterTurn: () => Promise<void>;
}

function getTomorrowIso(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
}

function summarizeToolCall(tc: ToolCallRecord): string {
  const r = tc.result || {};
  const a = tc.arguments || {};
  if (tc.tool_name === "book_appointment") {
    if (r.confirmation_code) {
      return `Booked ${String(a.service_type || "visit")} for ${String(a.patient_name || "patient")} on ${String(
        a.date || "",
      )} at ${String(a.time_slot || "")} (Code ${String(r.confirmation_code)})`;
    }
    return `Booking attempt: ${String(r.error || r.message || "checked")}`;
  }
  if (tc.tool_name === "check_availability") {
    const slots = Array.isArray(r.available_slots) ? r.available_slots.length : 0;
    return `Checked availability for ${String(a.date || "requested date")} (${slots} open slots)`;
  }
  if (tc.tool_name === "reschedule_appointment") {
    return `Rescheduled ${String(a.confirmation_code || "")} to ${String(a.new_date || "")} ${String(
      a.new_time_slot || "",
    )}`;
  }
  if (tc.tool_name === "cancel_appointment") {
    return `Cancelled appointment ${String(a.confirmation_code || "")}`;
  }
  if (tc.tool_name === "escalate_to_human") {
    return `Logged ${String(a.urgency || "urgent")} staff escalation${
      r.ticket_id ? ` (${String(r.ticket_id)})` : ""
    }`;
  }
  if (tc.tool_name === "lookup_clinic_faq") {
    return `Looked up clinic FAQ: ${String(a.topic || "general")}`;
  }
  return tc.tool_name.replace(/_/g, " ");
}

export const VoiceConsoleView: React.FC<Props> = ({
  models,
  defaultModel,
  voices,
  defaultVoice,
  onAfterTurn,
}) => {
  const [inputText, setInputText] = useState("");
  const [model, setModel] = useState(defaultModel);
  const [voice, setVoice] = useState(defaultVoice);
  const [callId, setCallId] = useState<string | undefined>(undefined);
  const [turns, setTurns] = useState<TurnRecord[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [speakEnabled, setSpeakEnabled] = useState(true);
  const [autoSendMic, setAutoSendMic] = useState(true);
  const [listening, setListening] = useState(false);
  const [audioActive, setAudioActive] = useState(false);
  const [statusText, setStatusText] = useState("");
  const [countdownMs, setCountdownMs] = useState<number | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);

  const recRef = useRef<SpeechRecInstance | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const ttsAbortRef = useRef<AbortController | null>(null);
  const playbackSeqRef = useRef(0);
  const inFlightRef = useRef(false);
  const autoSendRef = useRef(true);
  autoSendRef.current = autoSendMic;
  const silenceTimerRef = useRef<number | null>(null);
  const countdownIntervalRef = useRef<number | null>(null);
  const transcriptRef = useRef("");
  const draftPrefixRef = useRef("");
  const submitRef = useRef<(text: string) => Promise<void>>(async () => {});
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);

  const speechAvailable = useMemo(() => {
    if (typeof window === "undefined") return false;
    const win = window as unknown as {
      SpeechRecognition?: unknown;
      webkitSpeechRecognition?: unknown;
    };
    return Boolean(win.SpeechRecognition || win.webkitSpeechRecognition);
  }, []);

  const tomorrowIso = useMemo(() => getTomorrowIso(), []);
  const scenarioChips = useMemo(
    () => [
      { label: "Clinic hours", text: "What are your clinic hours and address?" },
      {
        label: "Book cleaning",
        text: `I'd like to book a cleaning for Maya Lin (876-555-0199) on ${tomorrowIso} at 09:00.`,
      },
      { label: "Check slots", text: `What appointments are available on ${tomorrowIso}?` },
      {
        label: "Urgent toothache",
        text: "I have severe tooth pain and swelling since this morning, can someone call me right away?",
      },
    ],
    [tomorrowIso],
  );

  const clearSilenceTimer = () => {
    if (silenceTimerRef.current !== null) {
      window.clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
    if (countdownIntervalRef.current !== null) {
      window.clearInterval(countdownIntervalRef.current);
      countdownIntervalRef.current = null;
    }
    setCountdownMs(null);
  };

  useEffect(() => {
    if (models.length === 0) return;
    setModel((cur) => {
      if (models.some((m) => m.id === cur)) return cur;
      return models.some((m) => m.id === defaultModel) ? defaultModel : models[0].id;
    });
  }, [defaultModel, models]);

  useEffect(() => {
    if (voices.length === 0) return;
    setVoice((cur) => {
      if (cur === "browser" || voices.some((v) => v.id === cur)) return cur;
      return voices.some((v) => v.id === defaultVoice) ? defaultVoice : voices[0].id;
    });
  }, [defaultVoice, voices]);

  useEffect(() => {
    if (turns.length > 0 && transcriptEndRef.current?.scrollIntoView) {
      transcriptEndRef.current.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [turns]);

  const stopPlayback = () => {
    playbackSeqRef.current += 1;
    if (ttsAbortRef.current) {
      ttsAbortRef.current.abort();
      ttsAbortRef.current = null;
    }
    if (audioRef.current) {
      try {
        audioRef.current.pause();
      } catch {
        // ignore
      }
      audioRef.current = null;
    }
    if (
      audioUrlRef.current &&
      typeof URL !== "undefined" &&
      typeof URL.revokeObjectURL === "function"
    ) {
      URL.revokeObjectURL(audioUrlRef.current);
      audioUrlRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore
      }
    }
    setAudioActive(false);
    setStatusText((cur) =>
      cur === "Speaking..." || cur === "Generating voice..." ? "" : cur,
    );
  };

  useEffect(() => {
    return () => {
      clearSilenceTimer();
      try {
        recRef.current?.stop();
      } catch {
        // ignore
      }
      stopPlayback();
    };
  }, []);

  const speakBrowserFallback = (text: string, seq: number) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      if (seq === playbackSeqRef.current) {
        setAudioActive(false);
        setStatusText("");
      }
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.rate = 1.0;
      utter.onend = () => {
        if (seq === playbackSeqRef.current) {
          setAudioActive(false);
          setStatusText("");
        }
      };
      utter.onerror = () => {
        if (seq === playbackSeqRef.current) {
          setAudioActive(false);
          setStatusText("");
        }
      };
      setAudioActive(true);
      setStatusText("Speaking...");
      window.speechSynthesis.speak(utter);
    } catch {
      if (seq === playbackSeqRef.current) {
        setAudioActive(false);
        setStatusText("");
      }
    }
  };

  const speakText = async (text: string) => {
    if (!speakEnabled) return;
    stopPlayback();
    const seq = playbackSeqRef.current;

    if (voice === "browser") {
      speakBrowserFallback(text, seq);
      return;
    }

    const controller = new AbortController();
    ttsAbortRef.current = controller;
    try {
      setAudioActive(true);
      setStatusText("Generating voice...");
      const blob = await fetchTtsAudio(text, voice, controller.signal);
      if (seq !== playbackSeqRef.current || controller.signal.aborted) return;

      if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
        speakBrowserFallback(text, seq);
        return;
      }
      const url = URL.createObjectURL(blob);
      audioUrlRef.current = url;
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => {
        if (seq === playbackSeqRef.current) {
          setAudioActive(false);
          setStatusText("");
        }
        if (audioUrlRef.current === url) {
          URL.revokeObjectURL(url);
          audioUrlRef.current = null;
        }
      };
      audio.onerror = () => {
        if (audioUrlRef.current === url) {
          URL.revokeObjectURL(url);
          audioUrlRef.current = null;
        }
        if (seq === playbackSeqRef.current) {
          setNotice("Neural audio playback failed; switched to browser speech fallback.");
          speakBrowserFallback(text, seq);
        }
      };
      setStatusText("Speaking...");
      await audio.play();
    } catch (err) {
      if (seq !== playbackSeqRef.current) return;
      if (err instanceof DOMException && err.name === "AbortError") return;
      setNotice("Neural TTS unavailable for this reply; used browser speech fallback.");
      speakBrowserFallback(text, seq);
    } finally {
      if (ttsAbortRef.current === controller) {
        ttsAbortRef.current = null;
      }
    }
  };

  const submitMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || inFlightRef.current) return;
    inFlightRef.current = true;
    setBusy(true);
    setStatusText("Thinking...");
    setError(null);
    setConfirmReset(false);
    try {
      const turn = await sendTurn({
        call_id: callId,
        user_text: trimmed,
        model: model || defaultModel,
      });
      setCallId(turn.call_id);
      setTurns((prev) => [...prev, turn]);
      setInputText("");
      setStatusText("");
      void speakText(turn.assistant_text);
      await onAfterTurn();
    } catch (err) {
      setStatusText("");
      setError(err instanceof Error ? err.message : "Failed to send message");
    } finally {
      inFlightRef.current = false;
      setBusy(false);
    }
  };
  submitRef.current = submitMessage;

  const handleFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitMessage(inputText);
  };

  const resetCall = () => {
    clearSilenceTimer();
    transcriptRef.current = "";
    draftPrefixRef.current = "";
    try {
      recRef.current?.stop();
    } catch {
      // ignore
    }
    setListening(false);
    stopPlayback();
    setStatusText("");
    setError(null);
    setNotice(null);
    setCallId(undefined);
    setTurns([]);
    setConfirmReset(false);
  };

  const toggleMic = () => {
    stopPlayback();
    if (listening && recRef.current) {
      clearSilenceTimer();
      recRef.current.stop();
      setListening(false);
      setStatusText("");
      const pending = transcriptRef.current.trim();
      const combined = [draftPrefixRef.current, pending].filter(Boolean).join(" ").trim();
      transcriptRef.current = "";
      draftPrefixRef.current = "";
      if (combined && autoSendRef.current) {
        void submitRef.current(combined);
      }
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecInstance;
      webkitSpeechRecognition?: new () => SpeechRecInstance;
    };
    const RecCtor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!RecCtor) {
      setError(
        "Browser Web Speech API is not available in this browser. Type your message below instead.",
      );
      return;
    }
    setError(null);
    clearSilenceTimer();
    transcriptRef.current = "";
    draftPrefixRef.current = inputText.trim();
    const rec = new RecCtor();
    rec.lang = "en-US";
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.onresult = (event) => {
      let transcript = "";
      for (let i = 0; i < event.results.length; i++) {
        const piece = event.results[i]?.[0]?.transcript || "";
        transcript += piece;
      }
      const trimmed = transcript.trim();
      if (trimmed) {
        transcriptRef.current = trimmed;
        const combined = [draftPrefixRef.current, trimmed].filter(Boolean).join(" ").trim();
        setInputText(combined);
        if (autoSendRef.current) {
          clearSilenceTimer();
          const deadline = Date.now() + 1800;
          setCountdownMs(1800);
          countdownIntervalRef.current = window.setInterval(() => {
            const left = Math.max(0, deadline - Date.now());
            setCountdownMs(left);
          }, 200);
          silenceTimerRef.current = window.setTimeout(() => {
            clearSilenceTimer();
            const toSend = [draftPrefixRef.current, transcriptRef.current.trim()]
              .filter(Boolean)
              .join(" ")
              .trim();
            transcriptRef.current = "";
            draftPrefixRef.current = "";
            try {
              recRef.current?.stop();
            } catch {
              // ignore
            }
            setListening(false);
            if (toSend) {
              void submitRef.current(toSend);
            }
          }, 1800);
        }
      }
    };
    rec.onerror = (ev) => {
      clearSilenceTimer();
      setListening(false);
      setStatusText("");
      const code = ev?.error || "";
      if (code === "no-speech") {
        setError("No speech was detected. Try speaking closer to the mic or type below.");
      } else if (code === "not-allowed" || code === "service-not-allowed") {
        setError("Microphone access is blocked. Allow mic permission in your browser or type below.");
      } else if (code === "audio-capture") {
        setError("No microphone was found on this device. Connect a mic or type below.");
      } else {
        setError(
          `Microphone recognition stopped${code ? ` (${code})` : ""}. Try again or type below.`,
        );
      }
    };
    rec.onend = () => {
      clearSilenceTimer();
      setListening(false);
      setStatusText((cur) => (cur === "Listening..." ? "" : cur));
    };
    recRef.current = rec;
    try {
      setListening(true);
      setStatusText("Listening...");
      rec.start();
    } catch {
      clearSilenceTimer();
      setListening(false);
      setStatusText("");
      setError("Could not start microphone recognition.");
    }
  };

  const indexedTools = turns.flatMap((t, turnIdx) =>
    t.tool_calls.map((tc, toolIdx) => ({
      key: `${t.turn_id}-${toolIdx}`,
      turnNumber: turnIdx + 1,
      tc,
    })),
  );
  const totalCallCost = turns.reduce((acc, t) => acc + (t.cost_usd || 0), 0);

  return (
    <div className="grid-2">
      <div>
        {error && (
          <div className="error-banner" role="alert">
            <div className="row-between">
              <span>{error}</span>
              <button
                type="button"
                className="btn btn-sm"
                aria-label="Dismiss error"
                onClick={() => setError(null)}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        )}

        {notice && (
          <div className="info-banner" role="status">
            <div className="row-between">
              <span>{notice}</span>
              <button
                type="button"
                className="btn btn-sm"
                aria-label="Dismiss notice"
                onClick={() => setNotice(null)}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        )}

        <div className="card">
          <div className="row-between config-bar">
            <div className="row">
              <select aria-label="Model" value={model} onChange={(e) => setModel(e.target.value)}>
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>

              <select aria-label="Voice" value={voice} onChange={(e) => setVoice(e.target.value)}>
                {voices.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label}
                  </option>
                ))}
                <option value="browser">Browser Speech (Offline)</option>
              </select>

              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setSpeakEnabled((prev) => {
                    if (prev) stopPlayback();
                    return !prev;
                  });
                }}
              >
                {speakEnabled ? (
                  <Volume2 size={14} aria-hidden="true" />
                ) : (
                  <VolumeX size={14} aria-hidden="true" />
                )}
                <span>{speakEnabled ? "Voice On" : "Voice Muted"}</span>
              </button>

              {audioActive && (
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  onClick={stopPlayback}
                >
                  <Square size={13} aria-hidden="true" />
                  <span>Stop Audio</span>
                </button>
              )}

              <label
                className="checkbox-label"
                title="Automatically submits 1.8 seconds after you stop speaking"
              >
                <input
                  type="checkbox"
                  checked={autoSendMic}
                  onChange={(e) => setAutoSendMic(e.target.checked)}
                />
                <span>Auto-send after 1.8s pause</span>
              </label>
            </div>

            <div className="row">
              {callId && (
                <span className="badge badge-neutral num">
                  Call {callId.slice(0, 8)} | {turns.length} {turns.length === 1 ? "turn" : "turns"}{" "}
                  | ${fmtNum(totalCallCost, 4)}
                </span>
              )}

              {callId && !confirmReset && (
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    if (turns.length > 0) {
                      setConfirmReset(true);
                    } else {
                      resetCall();
                    }
                  }}
                >
                  New Call
                </button>
              )}

              {callId && confirmReset && (
                <div className="row" role="group" aria-label="Confirm new call">
                  <button
                    type="button"
                    className="btn btn-sm btn-danger-solid"
                    onClick={resetCall}
                  >
                    Confirm reset
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setConfirmReset(false)}
                  >
                    Keep call
                  </button>
                </div>
              )}
            </div>
          </div>

          <div className="row mb-sm" role="status" aria-live="polite">
            {statusText && <span className="badge badge-ok">{statusText}</span>}
            {countdownMs !== null && countdownMs > 0 && (
              <span className="badge badge-warn num">
                Auto-sending in {(countdownMs / 1000).toFixed(1)}s...
              </span>
            )}
            {!speechAvailable && (
              <span className="muted small">
                Browser microphone API unavailable here; type your request below.
              </span>
            )}
          </div>

          <div
            className="transcript-panel"
            role="log"
            aria-live="polite"
            aria-label="Call transcript"
          >
            {turns.length === 0 ? (
              <div className="turn-card">
                <p className="muted" style={{ margin: 0 }}>
                  Click <strong>Speak</strong> or pick a sample caller request to start a call with
                  Harborview Dental Clinic:
                </p>
                <div className="chip-row">
                  {scenarioChips.map((chip) => (
                    <button
                      key={chip.label}
                      type="button"
                      className="chip-btn"
                      disabled={busy}
                      onClick={() => void submitMessage(chip.text)}
                    >
                      {chip.label}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              turns.map((t, idx) => (
                <div key={t.turn_id} className="turn-card">
                  <div className="turn-caller">
                    Caller (Turn {idx + 1}): {t.user_text}
                  </div>
                  <div className="turn-assistant">Receptionist: {t.assistant_text}</div>
                  <div className="row-between turn-meta">
                    <span className="num">
                      {t.model} | Tools: {t.tool_calls.length} | Latency:{" "}
                      {typeof t.latency_ms === "number" ? `${t.latency_ms}ms` : "n/a"} | Tokens:{" "}
                      {t.prompt_tokens ?? 0}/{t.completion_tokens ?? 0} | Cost: $
                      {fmtNum(t.cost_usd, 5)} | {formatShortDate(t.created_at)}
                    </span>
                    <div className="row">
                      {t.budget_exceeded && (
                        <span className="badge badge-warn">Budget Cap Reached</span>
                      )}
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => void speakText(t.assistant_text)}
                      >
                        Replay
                      </button>
                    </div>
                  </div>
                </div>
              ))
            )}
            <div ref={transcriptEndRef} />
          </div>

          <form className="row" onSubmit={handleFormSubmit}>
            <button
              type="button"
              className={listening ? "btn btn-danger-solid" : "btn btn-primary"}
              onClick={toggleMic}
              disabled={busy}
              aria-label={listening ? "Stop listening" : "Start microphone"}
            >
              {listening ? <MicOff size={15} aria-hidden="true" /> : <Mic size={15} aria-hidden="true" />}
              <span>{listening ? (autoSendMic ? "Stop & Send" : "Stop") : "Speak"}</span>
            </button>

            <input
              type="text"
              className="composer-input"
              aria-label="Message to Harborview Dental receptionist"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="Speak or type your request to Harborview Dental Clinic..."
              disabled={busy}
            />

            <button type="submit" className="btn" disabled={busy || !inputText.trim()}>
              <Send size={14} aria-hidden="true" />
              <span>{busy ? "Sending..." : "Send"}</span>
            </button>
          </form>
        </div>
      </div>

      <div className="card">
        <h2>Tool and booking inspector ({indexedTools.length})</h2>
        {indexedTools.length === 0 ? (
          <p className="muted">
            Availability checks, bookings, cancellations, and staff escalations executed during
            this call appear here with structured summaries and raw payloads.
          </p>
        ) : (
          indexedTools.map(({ key, turnNumber, tc }) => (
            <div key={key} className="tool-card">
              <div className="row-between">
                <code>{tc.tool_name}</code>
                <span className="badge badge-neutral">Turn {turnNumber}</span>
              </div>
              <div className="mt-sm">{summarizeToolCall(tc)}</div>
              <details className="disclosure">
                <summary>Raw arguments &amp; tool result</summary>
                <pre className="code-block">{JSON.stringify(tc.arguments, null, 2)}</pre>
                <pre className="code-block muted">{JSON.stringify(tc.result, null, 2)}</pre>
              </details>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
