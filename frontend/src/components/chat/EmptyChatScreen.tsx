import { useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  Clock,
  Coffee,
  Cookie,
  Flame,
  Moon,
  MoonStar,
  Salad,
  Sandwich,
  Soup,
  Sparkles,
  Sun,
  Sunrise,
  Sunset,
  UtensilsCrossed,
  type LucideIcon,
} from "lucide-react";
import { ChatComposer } from "./ChatComposer";
import {
  getMealContext,
  type MealPeriodIcon,
  type MealSuggestionIcon,
} from "../../lib/mealContext";
import type { ProfileResponse } from "../../types/api";

interface EmptyChatScreenProps {
  profile: ProfileResponse | null;
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: (message: string) => void;
  isStreaming: boolean;
  /** Optional deterministic clock override (used strictly in automated tests). */
  now?: Date;
}

const PERIOD_ICON_MAP: Record<MealPeriodIcon, LucideIcon> = {
  sunrise: Sunrise,
  sun: Sun,
  sunset: Sunset,
  moon: Moon,
  moon_star: MoonStar,
};

const SUGGESTION_ICON_MAP: Record<MealSuggestionIcon, LucideIcon> = {
  coffee: Coffee,
  utensils: UtensilsCrossed,
  flame: Flame,
  salad: Salad,
  sparkles: Sparkles,
  clock: Clock,
  moon: Moon,
  cookie: Cookie,
  soup: Soup,
  sandwich: Sandwich,
};

export function EmptyChatScreen({
  profile,
  draft,
  onDraftChange,
  onSend,
  isStreaming,
  now,
}: EmptyChatScreenProps) {
  const [liveClock, setLiveClock] = useState<Date>(() => now ?? new Date());

  // Automatically refresh time-based theme on focus, visibility change, and every 30s
  // without interrupting conversations or erasing draft composer text.
  useEffect(() => {
    if (now) {
      setLiveClock(now);
      return;
    }

    const syncClock = () => setLiveClock(new Date());
    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        syncClock();
      }
    };

    syncClock();
    const intervalId = window.setInterval(syncClock, 30_000);
    window.addEventListener("focus", syncClock);
    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      window.clearInterval(intervalId);
      window.removeEventListener("focus", syncClock);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [now]);

  const effectiveNow = now ?? liveClock;
  const firstName = profile?.name?.trim().split(/\s+/)[0] ?? "";
  const city = profile?.city ?? null;
  const defaultBudget = profile?.default_budget ?? null;

  const mealContext = useMemo(
    () =>
      getMealContext({
        firstName,
        city,
        defaultBudget,
        now: effectiveNow,
      }),
    [firstName, city, defaultBudget, effectiveNow]
  );

  const PeriodIcon = PERIOD_ICON_MAP[mealContext.periodIcon];

  return (
    <div className="w-full max-w-[700px] mx-auto px-4 sm:px-6 py-8 sm:py-14 flex flex-col justify-center min-h-[calc(100%-2rem)]">
      {/* 1. Centered time-specific icon in dark forest-green tile */}
      <div className="flex flex-col items-center text-center mb-8 sm:mb-9">
        <div
          className="h-12 w-12 rounded-xl bg-[#263F34] text-[#FAF9F6] shadow-subtle flex items-center justify-center mb-4"
          aria-hidden="true"
        >
          <PeriodIcon className="h-5 w-5" strokeWidth={1.65} />
        </div>

        {/* 2. Personalized greeting */}
        <p className="text-[14.5px] font-medium text-forest tracking-[0.005em] mb-1.5">
          {mealContext.greeting}
        </p>

        {/* 3. Large Newsreader serif heading */}
        <h2 className="font-serif text-[32px] sm:text-[42px] leading-[1.14] tracking-[-0.02em] text-ink font-normal">
          What are you craving today?
        </h2>
      </div>

      {/* 4. Four spacious suggestion cards in a 2x2 grid */}
      <div
        className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-6"
        aria-label={`${mealContext.label} suggestions`}
      >
        {mealContext.suggestions.map((suggestion) => {
          const Icon = SUGGESTION_ICON_MAP[suggestion.icon];
          return (
            <button
              key={suggestion.id}
              type="button"
              disabled={isStreaming}
              onClick={() => onDraftChange(suggestion.prompt)}
              className="group text-left rounded-xl bg-surface border border-border p-4 shadow-[0_1px_2px_rgba(31,36,33,0.03)] hover:border-forest/40 hover:bg-ivory/55 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-forest/35 disabled:opacity-60 cursor-pointer transition-all duration-150 flex flex-col justify-between gap-2.5 min-w-0"
            >
              <div className="flex items-start justify-between gap-3">
                <span className="h-9 w-9 rounded-lg bg-forest-soft border border-forest/15 flex items-center justify-center text-forest shrink-0 group-hover:border-forest/30 transition-colors">
                  <Icon className="h-4 w-4" strokeWidth={1.7} aria-hidden="true" />
                </span>
                <ArrowUpRight
                  className="h-4 w-4 text-ink-tertiary group-hover:text-forest group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all shrink-0 mt-1"
                  strokeWidth={1.6}
                  aria-hidden="true"
                />
              </div>
              <div className="space-y-1 min-w-0">
                <p className="text-[14px] font-medium text-ink leading-5">
                  {suggestion.title}
                </p>
                <p className="text-[12.5px] text-ink-secondary leading-[1.45]">
                  {suggestion.description}
                </p>
              </div>
            </button>
          );
        })}
      </div>

      {/* 5. Existing chat composer with microphone and Send buttons */}
      <ChatComposer
        value={draft}
        onChange={onDraftChange}
        onSubmit={onSend}
        isStreaming={isStreaming}
        prominent
      />
    </div>
  );
}
