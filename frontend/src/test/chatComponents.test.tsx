import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { CartProvider } from "../context/CartContext";
import { ChatMessageItem } from "../components/chat/ChatMessageItem";
import { EmptyChatScreen } from "../components/chat/EmptyChatScreen";
import type { ChatTurnMessage } from "../types/chat";

function renderWithProviders(ui: React.ReactElement) {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <CartProvider>{ui}</CartProvider>
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("ChatMessageItem", () => {
  it("renders assistant Markdown (headings, lists, emphasis, code) safely without executing HTML", () => {
    const msg: ChatTurnMessage = {
      id: "m1",
      role: "assistant",
      content: [
        "## Top Picks",
        "",
        "Try **Masala Dosa** or *Idli* (`sambar`).",
        "",
        "- Fast delivery",
        "- Mild spice",
        "",
        "1. Add to cart",
        "2. Preview order",
        "",
        "Raw: <script>window.__xss=1</script><b>safe</b>",
      ].join("\n"),
      createdAt: "2026-12-25T00:00:00Z",
    };

    const { container } = renderWithProviders(
      <ChatMessageItem message={msg} onViewMenu={vi.fn()} />
    );

    expect(screen.getByRole("heading", { name: "Top Picks" })).toBeInTheDocument();
    expect(screen.getByText("Masala Dosa").tagName).toBe("STRONG");
    expect(screen.getByText("Idli").tagName).toBe("EM");
    expect(screen.getByText("sambar").tagName).toBe("CODE");
    expect(container.querySelectorAll("ul li")).toHaveLength(2);
    expect(container.querySelectorAll("ol li")).toHaveLength(2);
    expect(screen.getByText(/<script>window\.__xss=1<\/script>/)).toBeInTheDocument();
    expect((window as unknown as { __xss?: number }).__xss).toBeUndefined();
  });

  it("keeps sequential numbering for ordered lists with nested bullet points", () => {
    const msg: ChatTurnMessage = {
      id: "m-ol",
      role: "assistant",
      content: [
        "1. **Saffron Courtyard**",
        "   - Rating: 4.6",
        "   - ETA: 25 min",
        "2. **Green Leaf Kitchen**",
        "   - Rating: 4.5",
        "   - ETA: 20 min",
      ].join("\n"),
      createdAt: "2026-12-25T00:00:00Z",
    };

    const { container } = renderWithProviders(
      <ChatMessageItem message={msg} onViewMenu={vi.fn()} />
    );

    const olLists = container.querySelectorAll("ol");
    expect(olLists).toHaveLength(1);
    const olItems = olLists[0].querySelectorAll(":scope > li");
    expect(olItems).toHaveLength(2);
    expect(olItems[0].getAttribute("value")).toBe("1");
    expect(olItems[1].getAttribute("value")).toBe("2");
    expect(olItems[0].querySelectorAll("ul > li")).toHaveLength(2);
    expect(olItems[1].querySelectorAll("ul > li")).toHaveLength(2);
  });

  it("caps initial restaurant cards at 6 and expands via Show more", () => {
    const restaurants = Array.from({ length: 8 }, (_, idx) => ({
      id: `R00${idx + 1}`,
      name: `Kitchen ${idx + 1}`,
      city: "Pune",
      cuisine: "South Indian",
      rating: "4.5",
      open_hours: "09:00-22:00",
      is_open: true,
      is_deliverable: true,
      price_band: 2,
      distance_km: 1.5,
      travel_minutes: 6,
      estimated_eta_minutes: 24,
      min_matching_price: "150.00",
      matching_dish_count: 5,
    }));

    const msg: ChatTurnMessage = {
      id: "m-many",
      role: "assistant",
      content: "Found 8 restaurants.",
      createdAt: "2026-12-25T00:00:00Z",
      restaurants,
    };

    renderWithProviders(<ChatMessageItem message={msg} onViewMenu={vi.fn()} />);

    expect(screen.getByText("Kitchen 1")).toBeInTheDocument();
    expect(screen.queryByText("Kitchen 7")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Show more \(2 more\)/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Show more \(2 more\)/i }));
    expect(screen.getByText("Kitchen 7")).toBeInTheDocument();
    expect(screen.getByText("Kitchen 8")).toBeInTheDocument();
  });

  it("renders restaurant cards, invokes onViewMenu, and displays dish & confirmation data", () => {
    const onViewMenu = vi.fn();
    const restaurant = {
      id: "R001",
      name: "Green Leaf Kitchen",
      city: "Pune",
      cuisine: "South Indian",
      rating: "4.6",
      open_hours: "09:00-22:00",
      is_open: true,
      is_deliverable: true,
      price_band: 2,
      distance_km: 1.8,
      travel_minutes: 7,
      estimated_eta_minutes: 25,
      min_matching_price: "140.00",
      matching_dish_count: 6,
    };

    const msg: ChatTurnMessage = {
      id: "m2",
      role: "assistant",
      content: "Here is what I found.",
      createdAt: "2026-12-25T00:00:00Z",
      toolActivities: [{ id: "t1", tool: "search_restaurants", status: "completed" }],
      restaurants: [restaurant],
      menu: {
        restaurant,
        total: 1,
        page: 1,
        page_size: 20,
        total_pages: 1,
        items: [
          {
            id: "D0011",
            restaurant_id: "R001",
            name: "Masala Dosa",
            veg_type: "veg",
            jain_friendly: false,
            spice_level: 2,
            allergens: ["dairy"],
            price: "180.00",
            prep_minutes: 18,
            travel_minutes: 7,
            eta_minutes: 25,
            rating: "4.7",
          },
        ],
      },
      confirmation: {
        stage: "initial",
        total: "180.00",
        restaurant_name: "Green Leaf Kitchen",
      },
    };

    renderWithProviders(<ChatMessageItem message={msg} onViewMenu={onViewMenu} />);

    expect(screen.getByText("Searched restaurants")).toBeInTheDocument();
    expect(screen.getByText("Green Leaf Kitchen")).toBeInTheDocument();
    expect(screen.getByText("Masala Dosa")).toBeInTheDocument();
    expect(screen.getByText(/Allergens: Dairy/i)).toBeInTheDocument();
    expect(screen.getByText(/Order confirmation required/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /view menu/i }));
    expect(onViewMenu).toHaveBeenCalledWith(restaurant);
  });
});

describe("EmptyChatScreen", () => {
  it("shows heading, personalized greeting, clickable suggestions, and no dev-phase announcements", () => {
    const onSend = vi.fn();
    const onDraftChange = vi.fn();
    render(
      <EmptyChatScreen
        profile={{
          user_id: "u1",
          name: "Aarav Sharma",
          email: "aarav@example.com",
          city: "Pune",
          address: null,
          latitude: null,
          longitude: null,
          diet: "veg",
          allergens: [],
          default_budget: "500.00",
          is_eval: false,
        }}
        draft=""
        onDraftChange={onDraftChange}
        onSend={onSend}
        isStreaming={false}
        now={new Date("2026-12-25T20:00:00+05:30")}
      />
    );

    expect(screen.getByText("What are you craving today?")).toBeInTheDocument();
    expect(screen.getByText("Dinner time, Aarav?")).toBeInTheDocument();
    expect(screen.queryByText(/Phase 5A|Phase 5B|Phase 5C/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /North Indian/i }));
    expect(onDraftChange).toHaveBeenCalledWith(
      "Show me open North Indian restaurants for dinner in Pune under ₹500"
    );
    expect(onSend).not.toHaveBeenCalled();
  });
});
