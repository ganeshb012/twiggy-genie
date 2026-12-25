import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChatComposer } from "../components/chat/ChatComposer";
import { ChatMessageItem } from "../components/chat/ChatMessageItem";
import { setStoredToken } from "../lib/apiClient";

class MockMediaRecorder {
  static isTypeSupported = vi.fn(() => true);
  state: "inactive" | "recording" = "inactive";
  mimeType = "audio/webm";
  ondataavailable: ((ev: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;

  constructor(_stream: MediaStream, _opts?: MediaRecorderOptions) {}
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob(["fake-audio"], { type: "audio/webm" }) });
    this.onstop?.();
  }
}

function ComposerHarness({ onSubmit }: { onSubmit: (msg: string) => void }) {
  const [val, setVal] = useState("");
  return (
    <ChatComposer
      value={val}
      onChange={setVal}
      onSubmit={onSubmit}
      isStreaming={false}
    />
  );
}

describe("Phase 5D1 Voice UI", () => {
  afterEach(() => {
    setStoredToken(null);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("records, cancels cleanly, and transcribes into editable composer without auto-sending", async () => {
    setStoredToken("voice-token");
    const stopTrack = vi.fn();
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: stopTrack }] })),
      },
    });
    vi.stubGlobal("MediaRecorder", MockMediaRecorder);

    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          transcript: "Mala paneer butter masala order karun de.",
          detected_language: "Roman Marathi",
          script: "latin",
          empty: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    const onSubmit = vi.fn();
    render(<ComposerHarness onSubmit={onSubmit} />);

    // No language dropdown present
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();

    // Cancel discards audio without transcribing or sending
    fireEvent.click(screen.getByRole("button", { name: /Start voice recording/i }));
    await waitFor(() => {
      expect(screen.getByLabelText("Listening")).toBeInTheDocument();
      // Permanent privacy banner and language instruction text must NOT be rendered
      expect(
        screen.queryByText(/Audio is sent securely to Gemini/i)
      ).not.toBeInTheDocument();
      expect(
        screen.queryByText(/Speak in English, Hindi, Marathi/i)
      ).not.toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Cancel recording" }));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();

    // Stop transcribes and populates editable input — NEVER auto-sends
    fireEvent.click(screen.getByRole("button", { name: /Start voice recording/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Stop and transcribe" })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Stop and transcribe" }));

    await waitFor(() => {
      const box = screen.getByLabelText("Message Twiggy Genie") as HTMLTextAreaElement;
      expect(box.value).toBe("Mala paneer butter masala order karun de.");
      expect(screen.getByText(/Transcribed \(Roman Marathi\)/i)).toBeInTheDocument();
    });
    expect(onSubmit).not.toHaveBeenCalled();
    expect(stopTrack).toHaveBeenCalled();
  });

  it("shows clear error message when microphone permission is denied", async () => {
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn(async () => {
          throw new DOMException("Permission denied", "NotAllowedError");
        }),
      },
    });
    vi.stubGlobal("MediaRecorder", MockMediaRecorder);

    render(<ComposerHarness onSubmit={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /Start voice recording/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Microphone access was denied/i);
    });
  });

  it("renders Listen button on completed assistant messages and triggers speech synthesis", async () => {
    setStoredToken("voice-token");
    const speak = vi.fn();
    const cancel = vi.fn();
    vi.stubGlobal("SpeechSynthesisUtterance", class {
      text: string;
      lang = "";
      voice: SpeechSynthesisVoice | null = null;
      rate = 1;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(text: string) {
        this.text = text;
      }
    });
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        speak,
        cancel,
        getVoices: () => [{ lang: "mr-IN", name: "Google मराठी" } as SpeechSynthesisVoice],
      },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            spoken_text: "मला पनीर बटर मसाला मिळाला.",
            lang: "mr-IN",
            detected_language: "Roman Marathi",
            transliterated: true,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    render(
      <ChatMessageItem
        message={{
          id: "a1",
          role: "assistant",
          content: "Mala paneer butter masala milala.",
          createdAt: "2026-12-25T10:00:00Z",
          isStreaming: false,
        }}
        onViewMenu={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Listen to response" }));

    await waitFor(() => {
      expect(speak).toHaveBeenCalledTimes(1);
      expect(screen.getByRole("button", { name: "Stop playback" })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Stop playback" }));
    expect(cancel).toHaveBeenCalled();
  });
});
