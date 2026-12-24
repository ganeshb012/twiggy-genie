import { ArrowUpRight } from "lucide-react";
import { ChatComposer } from "./ChatComposer";
import type { ProfileResponse } from "../../types/api";

interface EmptyChatScreenProps {
  profile: ProfileResponse | null;
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: (message: string) => void;
  isStreaming: boolean;
}

export function EmptyChatScreen({
  profile,
  draft,
  onDraftChange,
  onSend,
  isStreaming,
}: EmptyChatScreenProps) {
  const firstName = profile?.name?.trim().split(/\s+/)[0] ?? "";
  const city = profile?.city ?? "your city";
  const budgetHint =
    profile?.default_budget && Number(profile.default_budget) > 0
      ? ` under ₹${Math.round(Number(profile.default_budget))}`
      : "";

  const suggestions = [
    `Find top-rated open restaurants in ${city}${budgetHint}`,
    "Show me something comforting and mildly spiced",
    "Koi accha dinner option dikhao fast delivery ke saath",
    "View my current cart",
  ];

  return (
    <div className="w-full max-w-[680px] mx-auto px-4 sm:px-6 py-10 sm:py-16 flex flex-col justify-center min-h-[calc(100%-2rem)]">
      <div className="space-y-2.5 mb-7 text-center sm:text-left">
        <p className="text-[13px] font-medium text-forest">
          {firstName ? `Good to see you, ${firstName}` : "Welcome back"}
          {city ? ` · ${city}` : ""}
        </p>
        <h2 className="font-serif text-[32px] sm:text-[40px] leading-[1.15] tracking-[-0.02em] text-ink font-normal">
          What are you craving?
        </h2>
      </div>

      <ChatComposer
        value={draft}
        onChange={onDraftChange}
        onSubmit={onSend}
        isStreaming={isStreaming}
        prominent
      />

      <div className="mt-5 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        {suggestions.map((suggestion) => (
          <button
            key={suggestion}
            type="button"
            disabled={isStreaming}
            onClick={() => onSend(suggestion)}
            className="group text-left flex items-start justify-between gap-2 px-3.5 py-2.5 rounded-lg bg-surface border border-border text-[13px] leading-5 text-ink-secondary hover:text-ink hover:border-border-strong hover:bg-ivory/50 disabled:opacity-60 cursor-pointer"
          >
            <span className="min-w-0">{suggestion}</span>
            <ArrowUpRight
              className="h-3.5 w-3.5 text-ink-tertiary group-hover:text-forest shrink-0 mt-0.5"
              strokeWidth={1.6}
              aria-hidden="true"
            />
          </button>
        ))}
      </div>
    </div>
  );
}
