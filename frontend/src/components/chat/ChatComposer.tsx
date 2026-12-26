import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, Loader2, Mic, ShoppingBag, Square, X } from "lucide-react";
import { api, ApiError } from "../../lib/apiClient";

interface ChatComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (message: string) => void;
  onStop?: () => void;
  isStreaming: boolean;
  disabled?: boolean;
  placeholder?: string;
  prominent?: boolean;
  conversationId?: string | null;
  onOpenCart?: () => void;
  cartItemCount?: number;
}

const MAX_RECORDING_SECONDS = 90;
const WAVEFORM_BAR_COUNT = 32;
const MIN_BAR_LEVEL = 0.08;
const EMPTY_LEVELS: number[] = Array(WAVEFORM_BAR_COUNT).fill(MIN_BAR_LEVEL);

function pickSupportedMimeType(): string {
  if (typeof MediaRecorder === "undefined") return "";
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/mp4",
  ];
  for (const mime of candidates) {
    if (typeof MediaRecorder.isTypeSupported === "function" && MediaRecorder.isTypeSupported(mime)) {
      return mime;
    }
  }
  return "";
}

function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${secs < 10 ? "0" : ""}${secs}`;
}

export function ChatComposer({
  value,
  onChange,
  onSubmit,
  onStop,
  isStreaming,
  disabled = false,
  placeholder = "Ask in English, Hindi, Hinglish, or Marathi…",
  prominent = false,
  conversationId = null,
  onOpenCart,
  cartItemCount = 0,
}: ChatComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const sourceNodeRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const rafRef = useRef<number | null>(null);
  const sampleTickRef = useRef(0);
  const levelsRef = useRef<number[]>([...EMPTY_LEVELS]);
  const chunksRef = useRef<BlobPart[]>([]);
  const discardRef = useRef(false);
  const timerRef = useRef<number | null>(null);

  const [voiceState, setVoiceState] = useState<"idle" | "recording" | "transcribing">("idle");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [levels, setLevels] = useState<number[]>(EMPTY_LEVELS);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [detectedLang, setDetectedLang] = useState<string | null>(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [value]);

  const stopTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  const stopAudioMeter = () => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    try {
      sourceNodeRef.current?.disconnect();
    } catch {
      // Ignore disconnect errors during teardown
    }
    sourceNodeRef.current = null;
    analyserRef.current = null;
    if (audioContextRef.current) {
      const ctx = audioContextRef.current;
      audioContextRef.current = null;
      void ctx.close().catch(() => {});
    }
    levelsRef.current = [...EMPTY_LEVELS];
    setLevels(EMPTY_LEVELS);
  };

  const startAudioMeter = (stream: MediaStream) => {
    if (typeof window === "undefined") return;
    const AudioCtx =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;

    try {
      const ctx = new AudioCtx();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.72;

      const source = ctx.createMediaStreamSource(stream);
      source.connect(analyser);

      audioContextRef.current = ctx;
      analyserRef.current = analyser;
      sourceNodeRef.current = source;

      const dataArray = new Uint8Array(analyser.fftSize);
      sampleTickRef.current = 0;

      const tick = (now: number) => {
        if (!analyserRef.current) return;
        // Sample & push a new waveform bar ~16 times per second for smooth horizontal motion
        if (now - sampleTickRef.current >= 60) {
          sampleTickRef.current = now;
          analyserRef.current.getByteTimeDomainData(dataArray);
          let sumSquares = 0;
          for (let i = 0; i < dataArray.length; i++) {
            const normalized = (dataArray[i] - 128) / 128;
            sumSquares += normalized * normalized;
          }
          const rms = Math.sqrt(sumSquares / dataArray.length);
          // Scale gently so soft speech is visible and silence settles cleanly near baseline
          const amplitude = Math.max(MIN_BAR_LEVEL, Math.min(1, rms * 3.8));
          const next = levelsRef.current.slice(1);
          next.push(amplitude);
          levelsRef.current = next;
          setLevels(next);
        }
        rafRef.current = requestAnimationFrame(tick);
      };

      rafRef.current = requestAnimationFrame(tick);
    } catch {
      // Gracefully keep flat baseline waveform if Web Audio API is unavailable
    }
  };

  const releaseStream = () => {
    stopAudioMeter();
    mediaStreamRef.current?.getTracks().forEach((track) => track.stop());
    mediaStreamRef.current = null;
  };

  // Cleanup microphone, Web Audio analyser, and timer on unmount
  useEffect(() => {
    return () => {
      discardRef.current = true;
      stopTimer();
      try {
        if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
          mediaRecorderRef.current.stop();
        }
      } catch {
        // Ignore teardown errors
      }
      releaseStream();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const stopRecordingAndTranscribe = () => {
    discardRef.current = false;
    stopTimer();
    const rec = mediaRecorderRef.current;
    if (rec && rec.state !== "inactive") {
      rec.stop();
    } else {
      releaseStream();
      setVoiceState("idle");
    }
  };

  const cancelRecording = () => {
    discardRef.current = true;
    stopTimer();
    chunksRef.current = [];
    const rec = mediaRecorderRef.current;
    if (rec && rec.state !== "inactive") {
      rec.stop();
    } else {
      releaseStream();
    }
    setVoiceState("idle");
    setElapsedSeconds(0);
    setVoiceError(null);
  };

  const startRecording = async () => {
    if (voiceState !== "idle" || isStreaming || disabled) return;
    setVoiceError(null);
    setDetectedLang(null);

    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.getUserMedia !== "function" ||
      typeof MediaRecorder === "undefined"
    ) {
      setVoiceError("Voice recording is not supported in this browser. You can type your message instead.");
      return;
    }

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err: unknown) {
      const name = err instanceof DOMException ? err.name : "";
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        setVoiceError("Microphone access was denied. Please allow microphone permission and try again.");
      } else if (name === "NotFoundError") {
        setVoiceError("No microphone was found on this device.");
      } else {
        setVoiceError("Could not access the microphone. Please try again.");
      }
      return;
    }

    mediaStreamRef.current = stream;
    chunksRef.current = [];
    discardRef.current = false;

    const mimeType = pickSupportedMimeType();
    let recorder: MediaRecorder;
    try {
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    } catch {
      releaseStream();
      setVoiceError("Could not start audio recording on this device.");
      return;
    }
    mediaRecorderRef.current = recorder;

    recorder.ondataavailable = (ev: BlobEvent) => {
      if (ev.data && ev.data.size > 0) {
        chunksRef.current.push(ev.data);
      }
    };

    recorder.onstop = () => {
      stopTimer();
      releaseStream();
      mediaRecorderRef.current = null;

      if (discardRef.current) {
        chunksRef.current = [];
        setVoiceState("idle");
        setElapsedSeconds(0);
        return;
      }

      const blobType = recorder.mimeType || mimeType || "audio/webm";
      const audioBlob = new Blob(chunksRef.current, { type: blobType });
      chunksRef.current = [];
      setElapsedSeconds(0);

      if (audioBlob.size === 0) {
        setVoiceState("idle");
        setVoiceError("No audio was captured. Please try speaking again.");
        return;
      }

      setVoiceState("transcribing");
      void api.voice
        .transcribe(audioBlob, conversationId)
        .then((result) => {
          if (result.empty || !result.transcript.trim()) {
            setVoiceError("Couldn't catch any speech. Please try again closer to the mic.");
            return;
          }
          // Populate editable composer text — NEVER auto-send!
          const existing = value.trim();
          const nextValue = existing ? `${existing} ${result.transcript.trim()}` : result.transcript.trim();
          onChange(nextValue);
          if (result.detected_language && result.detected_language !== "unknown") {
            setDetectedLang(result.detected_language);
          }
          window.setTimeout(() => textareaRef.current?.focus(), 0);
        })
        .catch((err: unknown) => {
          setVoiceError(
            err instanceof ApiError
              ? err.message
              : "Could not transcribe audio. Please try again or type your message."
          );
        })
        .finally(() => {
          setVoiceState("idle");
        });
    };

    setElapsedSeconds(0);
    setLevels(EMPTY_LEVELS);
    levelsRef.current = [...EMPTY_LEVELS];
    setVoiceState("recording");
    startAudioMeter(stream);
    recorder.start();

    timerRef.current = window.setInterval(() => {
      setElapsedSeconds((prev) => {
        const next = prev + 1;
        if (next >= MAX_RECORDING_SECONDS) {
          stopRecordingAndTranscribe();
        }
        return next;
      });
    }, 1000);
  };

  const submitValue = () => {
    const trimmed = value.trim();
    if (!trimmed || isStreaming || disabled || voiceState !== "idle") return;
    setDetectedLang(null);
    setVoiceError(null);
    onSubmit(trimmed);
  };

  const handleFormSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    submitValue();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitValue();
    }
  };

  return (
    <div className="w-full space-y-1.5">
      <form
        onSubmit={handleFormSubmit}
        className={`w-full rounded-xl bg-surface border transition-colors ${
          voiceState === "recording"
            ? "border-forest/60 shadow-subtle"
            : prominent
              ? "border-border-strong shadow-subtle focus-within:border-forest"
              : "border-border focus-within:border-forest shadow-subtle"
        }`}
      >
        <label htmlFor="chat-composer-input" className="sr-only">
          Message Twiggy Genie
        </label>

        {voiceState === "recording" ? (
          <div className="flex items-center gap-2.5 px-2.5 sm:px-3 py-2 min-h-[52px]">
            {/* Compact circular discard button */}
            <button
              type="button"
              onClick={cancelRecording}
              aria-label="Cancel recording"
              title="Discard recording"
              className="h-8 w-8 shrink-0 inline-flex items-center justify-center rounded-full border border-border bg-ivory text-ink-secondary hover:text-danger hover:border-danger-border hover:bg-danger-soft cursor-pointer transition-colors"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.8} aria-hidden="true" />
            </button>

            {/* Real-time horizontal live audio waveform */}
            <div
              className="flex-1 min-w-0 h-7 flex items-center justify-between gap-[2px] sm:gap-[3px] overflow-hidden"
              role="status"
              aria-label="Listening"
            >
              {levels.map((level, idx) => (
                <span
                  key={idx}
                  style={{ height: `${Math.max(3, Math.round(level * 24))}px` }}
                  className="flex-1 max-w-[3px] min-w-[2px] rounded-full bg-forest/75 transition-[height] duration-75 ease-out"
                  aria-hidden="true"
                />
              ))}
            </div>

            {/* Compact recording timer */}
            <span
              className="text-[12px] font-medium text-ink-secondary tabular-nums shrink-0 min-w-[30px] text-right"
              aria-label={`Recording duration ${formatDuration(elapsedSeconds)}`}
            >
              {formatDuration(elapsedSeconds)}
            </span>

            {/* Compact circular stop & transcribe button */}
            <button
              type="button"
              onClick={stopRecordingAndTranscribe}
              aria-label="Stop and transcribe"
              title="Finish and transcribe"
              className="h-8 w-8 shrink-0 inline-flex items-center justify-center rounded-full bg-forest text-white hover:bg-forest-hover cursor-pointer transition-colors"
            >
              <Square className="h-3 w-3 fill-current" aria-hidden="true" />
            </button>
          </div>
        ) : (
          <div className="flex items-end gap-1.5 sm:gap-2 p-2 sm:p-2.5">
            {onOpenCart && (
              <button
                type="button"
                onClick={onOpenCart}
                aria-label={`Open cart${cartItemCount > 0 ? `, ${cartItemCount} items` : ""}`}
                title="Open cart"
                className="xl:hidden relative h-9 w-9 shrink-0 inline-flex items-center justify-center rounded-lg border border-border bg-ivory text-ink-secondary hover:text-forest hover:border-forest/35 hover:bg-forest-soft cursor-pointer"
              >
                <ShoppingBag className="h-4 w-4" strokeWidth={1.7} aria-hidden="true" />
                {cartItemCount > 0 && (
                  <span
                    data-testid="composer-cart-badge"
                    className="absolute -top-1.5 -right-1.5 inline-flex items-center justify-center min-w-[17px] h-[17px] px-1 rounded bg-forest text-white text-[10px] font-medium leading-none tabular-nums"
                  >
                    {cartItemCount}
                  </span>
                )}
              </button>
            )}

            <textarea
              ref={textareaRef}
              id="chat-composer-input"
              rows={prominent ? 2 : 1}
              value={value}
              onChange={(e) => {
                onChange(e.target.value);
                if (voiceError) setVoiceError(null);
              }}
              onKeyDown={handleKeyDown}
              disabled={disabled || voiceState === "transcribing"}
              placeholder={voiceState === "transcribing" ? "Transcribing…" : placeholder}
              className="flex-1 min-w-0 resize-none bg-transparent px-2 py-1.5 text-[14.5px] leading-6 text-ink placeholder:text-ink-tertiary focus:outline-none disabled:opacity-60"
            />

            {voiceState === "transcribing" ? (
              <span
                role="status"
                aria-label="Transcribing audio"
                className="h-9 w-9 shrink-0 inline-flex items-center justify-center rounded-full bg-forest-soft border border-forest/20 text-forest"
              >
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              </span>
            ) : (
              <button
                type="button"
                disabled={isStreaming || disabled}
                onClick={() => void startRecording()}
                aria-label="Start voice recording (audio is processed securely and not stored)"
                title="Voice input — audio is processed securely and not stored"
                className="h-9 w-9 shrink-0 inline-flex items-center justify-center rounded-lg border border-border bg-ivory text-ink-secondary hover:text-forest hover:border-forest/35 hover:bg-forest-soft disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
              >
                <Mic className="h-4 w-4" strokeWidth={1.7} aria-hidden="true" />
              </button>
            )}

            {isStreaming && onStop ? (
              <button
                type="button"
                onClick={onStop}
                aria-label="Stop response"
                className="h-9 w-9 shrink-0 inline-flex items-center justify-center rounded-lg bg-ivory border border-border text-ink hover:bg-ivory-hover cursor-pointer"
              >
                <Square className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
              </button>
            ) : (
              <button
                type="submit"
                disabled={!value.trim() || isStreaming || disabled || voiceState !== "idle"}
                aria-label="Send message"
                className="h-9 w-9 shrink-0 inline-flex items-center justify-center rounded-lg bg-forest text-white hover:bg-forest-hover disabled:bg-ivory disabled:text-ink-tertiary disabled:cursor-not-allowed cursor-pointer"
              >
                <ArrowUp className="h-4 w-4" strokeWidth={2} aria-hidden="true" />
              </button>
            )}
          </div>
        )}
      </form>

      {voiceError && (
        <p role="alert" className="px-1 text-[12px] text-danger leading-4">
          {voiceError}
        </p>
      )}

      {!voiceError && voiceState === "idle" && detectedLang && value.trim() && (
        <p className="px-1 text-[11px] text-ink-tertiary">
          Transcribed ({detectedLang}) — review or edit before sending.
        </p>
      )}
    </div>
  );
}
