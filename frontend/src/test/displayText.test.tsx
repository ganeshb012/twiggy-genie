import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { stripCatalogueIds } from "../lib/displayText";
import { ChatMessageItem } from "../components/chat/ChatMessageItem";
import { api } from "../lib/apiClient";
import type { ChatTurnMessage } from "../types/chat";

describe("stripCatalogueIds", () => {
  it("removes parenthetical restaurant and dish IDs from auto-generated user prompts", () => {
    expect(stripCatalogueIds("Show the menu for Spice Garden (R005).")).toBe(
      "Show the menu for Spice Garden."
    );
    expect(stripCatalogueIds("Show the menu for Coastal Point 17 (R017).")).toBe(
      "Show the menu for Coastal Point 17."
    );
    expect(stripCatalogueIds("Add Paneer Butter Masala (D0417) to my cart.")).toBe(
      "Add Paneer Butter Masala to my cart."
    );
  });

  it("removes IDs from assistant prose and multi-part parentheticals while keeping names & prices", () => {
    expect(
      stripCatalogueIds(
        "Here are great options:\n- **Spice Garden** (R005, North Indian) — ₹286\n- **Dal Makhani** (D0417, ₹220)"
      )
    ).toBe(
      "Here are great options:\n- **Spice Garden** (North Indian) — ₹286\n- **Dal Makhani** (₹220)"
    );
  });

  it("removes inline labeled and standalone catalogue IDs without touching Order IDs or UUIDs", () => {
    const text =
      "Order placed successfully! (Order ID: 8ef57f93-2398-4e72-ab9f-2bf87c4d2a9a)\n- Restaurant: Spice Garden (R005)\n- 1x Jeera Rice (dish_id=D0417) — ₹286\n- Reference: #8EF57F93";
    const cleaned = stripCatalogueIds(text);
    expect(cleaned).not.toContain("R005");
    expect(cleaned).not.toContain("D0417");
    expect(cleaned).toContain("Order ID: 8ef57f93-2398-4e72-ab9f-2bf87c4d2a9a");
    expect(cleaned).toContain("#8EF57F93");
    expect(cleaned).toContain("Spice Garden");
    expect(cleaned).toContain("Jeera Rice");
    expect(cleaned).toContain("₹286");
  });

  it("removes backticked catalogue IDs cleanly without leaving empty backticks", () => {
    expect(stripCatalogueIds("Try **Masala Dosa** (`D0011`) or **Spice Garden** (`R005`).")).toBe(
      "Try **Masala Dosa** or **Spice Garden**."
    );
  });

  it("returns text verbatim when no catalogue IDs are present (preserves streaming whitespace)", () => {
    expect(stripCatalogueIds("hello ")).toBe("hello ");
    expect(stripCatalogueIds(" world")).toBe(" world");
  });
});

describe("ChatMessageItem catalogue ID hiding", () => {
  it("hides raw IDs in persisted user and assistant messages and in TTS prepareSpeech", async () => {
    const userMsg: ChatTurnMessage = {
      id: "u1",
      role: "user",
      content: "Show the menu for Spice Garden (R005).",
      createdAt: new Date().toISOString(),
    };
    const assistantMsg: ChatTurnMessage = {
      id: "a1",
      role: "assistant",
      content: "Showing menu for **Spice Garden** (R005). Try **Jeera Rice** (D0417) for ₹286.",
      createdAt: new Date().toISOString(),
    };

    const prepareSpy = vi.spyOn(api.voice, "prepareSpeech").mockResolvedValue({
      spoken_text: "Showing menu for Spice Garden. Try Jeera Rice for 286 rupees.",
      lang: "en-IN",
      detected_language: "English",
      transliterated: false,
    });

    const mockSpeak = vi.fn();
    const mockCancel = vi.fn();
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        speak: mockSpeak,
        cancel: mockCancel,
        getVoices: () => [],
      },
    });
    class MockUtterance {
      text: string;
      lang = "";
      rate = 1;
      voice = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(t: string) {
        this.text = t;
      }
    }
    vi.stubGlobal("SpeechSynthesisUtterance", MockUtterance);

    render(
      <MemoryRouter>
        <>
          <ChatMessageItem message={userMsg} onViewMenu={vi.fn()} />
          <ChatMessageItem message={assistantMsg} onViewMenu={vi.fn()} />
        </>
      </MemoryRouter>
    );

    expect(screen.getByText("Show the menu for Spice Garden.")).toBeInTheDocument();
    expect(screen.queryByText(/R005/)).not.toBeInTheDocument();
    expect(screen.queryByText(/D0417/)).not.toBeInTheDocument();
    expect(screen.getByText(/Jeera Rice/)).toBeInTheDocument();

    const listenBtn = screen.getByRole("button", { name: /listen/i });
    fireEvent.click(listenBtn);
    await waitFor(() => expect(prepareSpy).toHaveBeenCalledTimes(1));
    expect(prepareSpy.mock.calls[0][0]).not.toMatch(/R005|D0417/);

    prepareSpy.mockRestore();
    vi.unstubAllGlobals();
  });
});
