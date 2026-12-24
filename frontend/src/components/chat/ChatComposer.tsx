import { useEffect, useRef, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, Square } from "lucide-react";

interface ChatComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (message: string) => void;
  onStop?: () => void;
  isStreaming: boolean;
  disabled?: boolean;
  placeholder?: string;
  prominent?: boolean;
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
}: ChatComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [value]);

  const submitValue = () => {
    const trimmed = value.trim();
    if (!trimmed || isStreaming || disabled) return;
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
    <form
      onSubmit={handleFormSubmit}
      className={`w-full rounded-xl bg-surface border transition-colors ${
        prominent
          ? "border-border-strong shadow-subtle focus-within:border-forest"
          : "border-border focus-within:border-forest shadow-subtle"
      }`}
    >
      <label htmlFor="chat-composer-input" className="sr-only">
        Message Twiggy Genie
      </label>
      <div className="flex items-end gap-2 p-2 sm:p-2.5">
        <textarea
          ref={textareaRef}
          id="chat-composer-input"
          rows={prominent ? 2 : 1}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          placeholder={placeholder}
          className="flex-1 min-w-0 resize-none bg-transparent px-2 py-1.5 text-[14.5px] leading-6 text-ink placeholder:text-ink-tertiary focus:outline-none disabled:opacity-60"
        />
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
            disabled={!value.trim() || isStreaming || disabled}
            aria-label="Send message"
            className="h-9 w-9 shrink-0 inline-flex items-center justify-center rounded-lg bg-forest text-white hover:bg-forest-hover disabled:bg-ivory disabled:text-ink-tertiary disabled:cursor-not-allowed cursor-pointer"
          >
            <ArrowUp className="h-4 w-4" strokeWidth={2} aria-hidden="true" />
          </button>
        )}
      </div>
    </form>
  );
}
