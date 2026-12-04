import React, { useEffect, useRef, useState } from "react";
import { Mic, MicOff, Send, Volume2, VolumeX } from "lucide-react";
import { fetchTtsAudio, sendTurn } from "../api";
import { fmtNum, type ModelInfo, type TurnRecord, type VoiceInfo } from "../types";

interface SpeechRecResultItem {
  0: { transcript: string };
  isFinal?: boolean;
}

interface SpeechRecEvent {
  results: ArrayLike<SpeechRecResultItem>;
}

interface SpeechRecInstance {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechRecEvent) => void) | null;
  onerror: (() => void) | null;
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
  const [speakEnabled, setSpeakEnabled] = useState(true);
  const [autoSendMic, setAutoSendMic] = useState(true);
  const [listening, setListening] = useState(false);
  const [statusText, setStatusText] = useState("");

  const recRef = useRef<SpeechRecInstance | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const inFlightRef = useRef(false);
  const autoSendRef = useRef(true);
  autoSendRef.current = autoSendMic;
  const silenceTimerRef = useRef<number | null>(null);
  const transcriptRef = useRef("");
  const submitRef = useRef<(text: string) => Promise<void>>(async () => {});

  const clearSilenceTimer = () => {
    if (silenceTimerRef.current !== null) {
      window.clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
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

  const stopPlayback = () => {
    if (audioRef.current) {
      try {
        audioRef.current.pause();
      } catch {
        // ignore
      }
      audioRef.current = null;
    }
    if (audioUrlRef.current && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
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

  const speakBrowserFallback = (text: string) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.rate = 1.0;
      window.speechSynthesis.speak(utter);
    } catch {
      // ignore unsupported browser speech errors
    }
  };

  const speakText = async (text: string) => {
    if (!speakEnabled) return;
    stopPlayback();

    if (voice === "browser") {
      setStatusText("Speaking...");
      speakBrowserFallback(text);
      setStatusText("");
      return;
    }

    try {
      setStatusText("Generating voice...");
      const blob = await fetchTtsAudio(text, voice);
      if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
        setStatusText("");
        speakBrowserFallback(text);
        return;
      }
      const url = URL.createObjectURL(blob);
      audioUrlRef.current = url;
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => {
        setStatusText("");
        if (audioUrlRef.current === url) {
          URL.revokeObjectURL(url);
          audioUrlRef.current = null;
        }
      };
      audio.onerror = () => {
        setStatusText("");
        if (audioUrlRef.current === url) {
          URL.revokeObjectURL(url);
          audioUrlRef.current = null;
        }
        speakBrowserFallback(text);
      };
      setStatusText("Speaking...");
      await audio.play();
    } catch {
      setStatusText("");
      speakBrowserFallback(text);
    }
  };

  const submitMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || inFlightRef.current) return;
    inFlightRef.current = true;
    setBusy(true);
    setStatusText("Thinking...");
    setError(null);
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

  const toggleMic = () => {
    // Always stop receptionist audio first so the mic never records speaker echo
    stopPlayback();
    if (listening && recRef.current) {
      clearSilenceTimer();
      recRef.current.stop();
      setListening(false);
      setStatusText("");
      const pending = transcriptRef.current.trim();
      transcriptRef.current = "";
      if (pending && autoSendRef.current) {
        void submitRef.current(pending);
      }
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecInstance;
      webkitSpeechRecognition?: new () => SpeechRecInstance;
    };
    const RecCtor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!RecCtor) {
      setError("Browser Web Speech API is not available here. Type your message below instead.");
      return;
    }
    setError(null);
    clearSilenceTimer();
    transcriptRef.current = "";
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
        setInputText(trimmed);
        if (autoSendRef.current) {
          clearSilenceTimer();
          silenceTimerRef.current = window.setTimeout(() => {
            silenceTimerRef.current = null;
            const toSend = transcriptRef.current.trim();
            transcriptRef.current = "";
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
    rec.onerror = () => {
      clearSilenceTimer();
      setListening(false);
      setStatusText("");
      setError("Microphone recognition failed. Check mic permissions or type below.");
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

  const allTools = turns.flatMap((t) => t.tool_calls);

  return (
    <div className="grid-2">
      <div>
        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form className="card" onSubmit={handleFormSubmit}>
          <div className="row" style={{ marginBottom: 10, justifyContent: "space-between" }}>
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
                className="btn"
                onClick={() => {
                  setSpeakEnabled((prev) => {
                    if (prev) {
                      stopPlayback();
                      setStatusText("");
                    }
                    return !prev;
                  });
                }}
                style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
              >
                {speakEnabled ? <Volume2 size={14} /> : <VolumeX size={14} />}
                {speakEnabled ? "Voice On" : "Voice Muted"}
              </button>

              <label style={{ fontSize: 12, display: "inline-flex", alignItems: "center", gap: 4 }}>
                <input
                  type="checkbox"
                  checked={autoSendMic}
                  onChange={(e) => setAutoSendMic(e.target.checked)}
                />
                Auto-send mic
              </label>

              {statusText && <span className="badge badge-ok">{statusText}</span>}
            </div>

            {callId && (
              <button
                type="button"
                className="btn"
                onClick={() => {
                  clearSilenceTimer();
                  transcriptRef.current = "";
                  try {
                    recRef.current?.stop();
                  } catch {
                    // ignore
                  }
                  setListening(false);
                  stopPlayback();
                  setStatusText("");
                  setError(null);
                  setCallId(undefined);
                  setTurns([]);
                }}
              >
                New Call
              </button>
            )}
          </div>

          <div className="row">
            <button
              type="button"
              className={listening ? "btn btn-danger" : "btn"}
              onClick={toggleMic}
              disabled={busy}
              aria-label={listening ? "Stop listening" : "Start microphone"}
              style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
            >
              {listening ? <MicOff size={14} /> : <Mic size={14} />}
              {listening ? (autoSendMic ? "Stop & Send" : "Stop") : "Speak"}
            </button>

            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="Speak or type your request to Harborview Dental Clinic..."
              style={{ flex: 1 }}
              disabled={busy}
            />

            <button type="submit" className="btn btn-primary" disabled={busy}>
              <Send size={14} /> Send
            </button>
          </div>
        </form>

        {turns.length === 0 ? (
          <div className="card">
            <p style={{ color: "var(--muted)", margin: 0 }}>
              Try saying or typing: &quot;What are your clinic hours?&quot; or &quot;Book a cleaning for
              Maya Lin 876-555-0199 on 2026-12-07 at 09:00.&quot;
            </p>
          </div>
        ) : (
          turns.map((t) => (
            <div key={t.turn_id} className="card">
              <div style={{ fontWeight: 600, marginBottom: 6 }}>Caller: {t.user_text}</div>
              <div style={{ lineHeight: 1.5 }}>Receptionist: {t.assistant_text}</div>
              <div className="row" style={{ marginTop: 8, fontSize: 12, color: "var(--muted)", justifyContent: "space-between" }}>
                <span>
                  Tools: {t.tool_calls.length} | Latency:{" "}
                  {typeof t.latency_ms === "number" ? `${t.latency_ms}ms` : "n/a"} | Cost: $
                  {fmtNum(t.cost_usd, 5)}
                </span>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "2px 8px", fontSize: 12 }}
                  onClick={() => void speakText(t.assistant_text)}
                >
                  Replay
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      <div className="card">
        <h3>Tool &amp; Booking Inspector ({allTools.length})</h3>
        {allTools.length === 0 ? (
          <p style={{ color: "var(--muted)" }}>
            Tool calls executed during this call appear here with their arguments and results.
          </p>
        ) : (
          allTools.map((tc, idx) => (
            <div
              key={idx}
              style={{
                border: "1px solid var(--border)",
                borderRadius: 6,
                padding: 10,
                marginBottom: 10,
                fontSize: 13,
              }}
            >
              <div style={{ fontWeight: 600 }}>{tc.tool_name}</div>
              <pre style={{ margin: "4px 0", fontSize: 12, overflowX: "auto" }}>
                {JSON.stringify(tc.arguments, null, 2)}
              </pre>
              <pre style={{ margin: "4px 0 0", fontSize: 12, overflowX: "auto", color: "var(--muted)" }}>
                {JSON.stringify(tc.result, null, 2)}
              </pre>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
