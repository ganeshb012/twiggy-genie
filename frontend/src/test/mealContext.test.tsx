import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { EmptyChatScreen } from "../components/chat/EmptyChatScreen";
import { getMealContext, getMealPeriodKey } from "../lib/mealContext";
import type { ProfileResponse } from "../types/api";

function istDate(hour: number, minute: number): Date {
  const hh = String(hour).padStart(2, "0");
  const mm = String(minute).padStart(2, "0");
  return new Date(`2026-12-25T${hh}:${mm}:00+05:30`);
}

const sampleProfile: ProfileResponse = {
  user_id: "u-ganesh",
  name: "Ganesh Badgujar",
  email: "ganesh@example.com",
  city: "Pune",
  address: "12 FC Road",
  latitude: null,
  longitude: null,
  diet: "veg",
  allergens: [],
  default_budget: "500.00",
  is_eval: false,
};

describe("Phase 5D2 Refined time-based welcome screen", () => {
  it.each([
    [5, 59, "late_night", "Up late, Ganesh?", "moon_star", "Late night"],
    [6, 0, "breakfast", "Good morning, Ganesh.", "sunrise", "Morning"],
    [10, 59, "breakfast", "Good morning, Ganesh.", "sunrise", "Morning"],
    [11, 0, "lunch", "Good afternoon, Ganesh.", "sun", "Afternoon"],
    [15, 59, "lunch", "Good afternoon, Ganesh.", "sun", "Afternoon"],
    [16, 0, "evening_snacks", "Good evening, Ganesh.", "sunset", "Evening"],
    [18, 59, "evening_snacks", "Good evening, Ganesh.", "sunset", "Evening"],
    [19, 0, "dinner", "Dinner time, Ganesh?", "moon", "Night"],
    [22, 59, "dinner", "Dinner time, Ganesh?", "moon", "Night"],
    [23, 0, "late_night", "Up late, Ganesh?", "moon_star", "Late night"],
    [0, 0, "late_night", "Up late, Ganesh?", "moon_star", "Late night"],
  ] as const)(
    "classifies %i:%i IST as %s (%s)",
    (hour, minute, expectedKey, expectedGreeting, expectedIcon, expectedLabel) => {
      const now = istDate(hour, minute);
      expect(getMealPeriodKey(now)).toBe(expectedKey);
      const ctx = getMealContext({
        firstName: "Ganesh",
        city: "Pune",
        defaultBudget: 500,
        now,
      });
      expect(ctx.greeting).toBe(expectedGreeting);
      expect(ctx.periodIcon).toBe(expectedIcon);
      expect(ctx.label).toBe(expectedLabel);
      expect(ctx.suggestions).toHaveLength(4);
      for (const s of ctx.suggestions) {
        expect(s.prompt).toContain("Pune");
        expect(s.description.length).toBeGreaterThan(10);
      }
    }
  );

  it("renders centered greeting, 4 Night suggestion cards, and populates composer without auto-sending", () => {
    const onSend = vi.fn();

    function Harness() {
      const [draft, setDraft] = useState("");
      return (
        <EmptyChatScreen
          profile={sampleProfile}
          draft={draft}
          onDraftChange={setDraft}
          onSend={onSend}
          isStreaming={false}
          now={istDate(20, 15)}
        />
      );
    }

    render(<Harness />);

    expect(screen.getByText("Dinner time, Ganesh?")).toBeInTheDocument();
    expect(screen.getByText("What are you craving today?")).toBeInTheDocument();

    const cards = screen.getByLabelText("Night suggestions").querySelectorAll("button");
    expect(cards).toHaveLength(4);

    fireEvent.click(screen.getByRole("button", { name: /North Indian/i }));
    const box = screen.getByLabelText("Message Twiggy Genie") as HTMLTextAreaElement;
    expect(box.value).toBe("Show me open North Indian restaurants for dinner in Pune under ₹500");
    // Must NOT auto-send when clicking a suggestion card
    expect(onSend).not.toHaveBeenCalled();
  });

  it("uses exact approved card titles across all five periods", () => {
    expect(getMealContext({ now: istDate(8, 0) }).suggestions.map((s) => s.title)).toEqual([
      "Breakfast favourites",
      "South Indian",
      "Quick breakfast",
      "Something warm",
    ]);
    expect(getMealContext({ now: istDate(13, 0) }).suggestions.map((s) => s.title)).toEqual([
      "Lunch specials",
      "Thali and combos",
      "Rice and biryani",
      "Quick lunch",
    ]);
    expect(getMealContext({ now: istDate(17, 0) }).suggestions.map((s) => s.title)).toEqual([
      "Evening snacks",
      "Street food",
      "Something spicy",
      "Tea-time treats",
    ]);
    expect(getMealContext({ now: istDate(20, 0) }).suggestions.map((s) => s.title)).toEqual([
      "Dinner favourites",
      "North Indian",
      "Biryani and rice",
      "Something light",
    ]);
    expect(getMealContext({ now: istDate(23, 30) }).suggestions.map((s) => s.title)).toEqual([
      "Open late",
      "Late-night cravings",
      "Sweet midnight treat",
      "Fastest delivery",
    ]);
  });
});
