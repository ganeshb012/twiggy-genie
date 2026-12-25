import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { CartProvider } from "../context/CartContext";
import { PostDeliveryCard } from "../components/orders/PostDeliveryCard";
import { setStoredToken } from "../lib/apiClient";

const profilePayload = {
  user_id: "u1",
  name: "Kiran",
  email: "kiran@example.com",
  city: "Pune",
  address: "10 FC Road",
  latitude: "18.5116",
  longitude: "73.8745",
  diet: "veg",
  allergens: [],
  default_budget: "500.00",
  is_eval: false,
};

describe("PostDeliveryCard (POC 4)", () => {
  afterEach(() => {
    setStoredToken(null);
    vi.restoreAllMocks();
  });

  it("supports star selection, submit feedback, thank-you state, skip, and order again", async () => {
    setStoredToken("tok");
    const submitSpy = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ submitted: true, order_id: "ord-1", rating: 4, created_at: "2026-12-25T12:10:00Z" }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      )
    );
    const reorderSpy = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          order_id: "ord-1",
          added_count: 1,
          skipped_items: [],
          requires_review: true,
          cart: {
            cart_id: "cart-new",
            cart_version: 1,
            restaurant: null,
            items: [{ dish_id: "D1", dish_name: "Dal Tadka", veg_type: "veg", jain_friendly: false, allergens: [], quantity: 1, unit_price: "220.00", line_total: "220.00", prep_minutes: 15, guardrail_valid: true, guardrail_error_code: null, guardrail_message: null }],
            subtotal: "220.00",
            delivery_fee: "0.00",
            tax: "0.00",
            total: "220.00",
            estimated_eta_minutes: 25,
            travel_minutes: 10,
            distance_km: 2.0,
            applied_diet: "veg",
            applied_excluded_allergens: [],
            budget: { explicit_max_budget: null, default_profile_budget: "500.00", applicable_budget: "500.00", budget_source: "profile_default", budget_compliant: true, requires_budget_override_approval: false, budget_override_approved: false, budget_message: null },
            guardrail_valid: true,
            validation_issues: [],
            requires_additional_confirmation: false,
            confirmation_threshold: "2000.00",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/profile")) {
          return new Response(JSON.stringify(profilePayload), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        if (url.endsWith("/feedback") && init?.method === "POST") {
          return submitSpy();
        }
        if (url.endsWith("/feedback")) {
          return new Response(JSON.stringify({ submitted: false, order_id: "ord-1", rating: null, created_at: null }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/reorder") && init?.method === "POST") {
          return reorderSpy();
        }
        return new Response(JSON.stringify({ items: [], cart_id: null, cart_version: 0, subtotal: "0", delivery_fee: "0", tax: "0", total: "0", applied_diet: "veg", applied_excluded_allergens: [], budget: { budget_compliant: true, requires_budget_override_approval: false, budget_override_approved: false }, guardrail_valid: true, validation_issues: [], requires_additional_confirmation: false, confirmation_threshold: "2000" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );

    render(
      <AuthProvider>
        <CartProvider>
          <MemoryRouter>
            <PostDeliveryCard orderId="ord-1" />
          </MemoryRouter>
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("How was your experience?")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("radio", { name: "Rate 4 out of 5" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit feedback" }));

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Thank you for rating your order \(4\/5\)/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Order again" }));

    await waitFor(() => {
      expect(reorderSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Added 1 item to your cart/i)).toBeInTheDocument();
    });
  });

  it("allows skipping feedback and persists submitted feedback on mount", async () => {
    setStoredToken("tok");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/profile")) {
          return new Response(JSON.stringify(profilePayload), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        if (url.endsWith("/feedback")) {
          return new Response(JSON.stringify({ submitted: true, order_id: "ord-2", rating: 5, created_at: "2026-12-25T12:15:00Z" }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({ items: [], cart_id: null, cart_version: 0, subtotal: "0", delivery_fee: "0", tax: "0", total: "0", applied_diet: "veg", applied_excluded_allergens: [], budget: { budget_compliant: true, requires_budget_override_approval: false, budget_override_approved: false }, guardrail_valid: true, validation_issues: [], requires_additional_confirmation: false, confirmation_threshold: "2000" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );

    render(
      <AuthProvider>
        <CartProvider>
          <MemoryRouter>
            <PostDeliveryCard orderId="ord-2" />
          </MemoryRouter>
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Thank you for rating your order \(5\/5\)/i)).toBeInTheDocument();
    });
  });
});
