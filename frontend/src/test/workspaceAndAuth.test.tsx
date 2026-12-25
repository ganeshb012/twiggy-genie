import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProtectedRoute } from "../components/auth/ProtectedRoute";
import { AuthProvider } from "../context/AuthContext";
import { CartProvider } from "../context/CartContext";
import { WorkspacePage } from "../pages/WorkspacePage";
import { setStoredToken } from "../lib/apiClient";

const profilePayload = {
  user_id: "u1",
  name: "Meera Nair",
  email: "meera@example.com",
  city: "Bengaluru",
  address: null,
  latitude: null,
  longitude: null,
  diet: "veg",
  allergens: [],
  default_budget: "500.00",
  is_eval: false,
};

describe("Authentication and conversation switching", () => {
  afterEach(() => {
    setStoredToken(null);
    vi.restoreAllMocks();
  });

  it("redirects unauthenticated users from protected workspace to /login", () => {
    setStoredToken(null);
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/login" element={<div>Login Screen</div>} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <div>Secret Workspace</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText("Login Screen")).toBeInTheDocument();
  });

  it("loads saved conversations and switches between them", async () => {
    setStoredToken("valid-test-token");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/profile")) {
          return new Response(JSON.stringify(profilePayload), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/conversations?")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: "conv-1",
                  title: "Lunch in Bengaluru",
                  created_at: "2026-12-25T00:00:00Z",
                  updated_at: "2026-12-25T00:00:00Z",
                  message_count: 2,
                },
              ],
              total: 1,
              page: 1,
              page_size: 40,
              total_pages: 1,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url.includes("/api/conversations/conv-1")) {
          return new Response(
            JSON.stringify({
              id: "conv-1",
              title: "Lunch in Bengaluru",
              created_at: "2026-12-25T00:00:00Z",
              updated_at: "2026-12-25T00:00:00Z",
              messages: [
                {
                  id: "m1",
                  sequence_num: 1,
                  role: "user",
                  content: "Show veg south indian",
                  metadata: null,
                  created_at: "2026-12-25T00:00:00Z",
                },
                {
                  id: "m2",
                  sequence_num: 2,
                  role: "assistant",
                  content: "Found two open restaurants.",
                  metadata: null,
                  created_at: "2026-12-25T00:00:05Z",
                },
              ],
              total_messages: 2,
              page: 1,
              page_size: 100,
              total_pages: 1,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response("Not found", { status: 404 });
      })
    );

    render(
      <AuthProvider>
        <CartProvider>
          <MemoryRouter initialEntries={["/"]}>
            <Routes>
              <Route path="/" element={<WorkspacePage />} />
              <Route path="/conversations/:conversationId" element={<WorkspacePage />} />
            </Routes>
          </MemoryRouter>
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Lunch in Bengaluru")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Lunch in Bengaluru"));

    await waitFor(() => {
      expect(screen.getByText("Show veg south indian")).toBeInTheDocument();
      expect(screen.getByText("Found two open restaurants.")).toBeInTheDocument();
    });
  });

  it("opens and scrolls to CheckoutFlowCard when clicking Review order in CartPanel and supports reopening", async () => {
    setStoredToken("valid-test-token");
    const scrollSpy = vi.fn();
    Element.prototype.scrollIntoView = scrollSpy;

    const cartWithItem = {
      cart_id: "cart-ro-1",
      cart_version: 1,
      restaurant: {
        id: "R001",
        name: "Banyan Kitchen",
        city: "Bengaluru",
        cuisine: "South Indian",
        is_open: true,
        open_hours: "09:00-22:00",
      },
      items: [
        {
          dish_id: "D0011",
          dish_name: "Masala Dosa",
          veg_type: "veg",
          jain_friendly: false,
          allergens: [],
          quantity: 1,
          unit_price: "180.00",
          line_total: "180.00",
          prep_minutes: 15,
          guardrail_valid: true,
          guardrail_error_code: null,
          guardrail_message: null,
        },
      ],
      subtotal: "180.00",
      delivery_fee: "0.00",
      tax: "0.00",
      total: "180.00",
      estimated_eta_minutes: 25,
      travel_minutes: 10,
      distance_km: 2.0,
      applied_diet: "veg",
      applied_excluded_allergens: [],
      budget: {
        explicit_max_budget: null,
        default_profile_budget: "500.00",
        applicable_budget: "500.00",
        budget_source: "profile_default",
        budget_compliant: true,
        requires_budget_override_approval: false,
        budget_override_approved: false,
        budget_message: null,
      },
      guardrail_valid: true,
      validation_issues: [],
      requires_additional_confirmation: false,
      confirmation_threshold: "2000.00",
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/profile")) {
          return new Response(JSON.stringify(profilePayload), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/cart")) {
          return new Response(JSON.stringify(cartWithItem), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/conversations?")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: "conv-ro",
                  title: "Dosa Order",
                  created_at: "2026-12-25T00:00:00Z",
                  updated_at: "2026-12-25T00:00:00Z",
                  message_count: 1,
                },
              ],
              total: 1,
              page: 1,
              page_size: 40,
              total_pages: 1,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url.includes("/api/conversations/conv-ro")) {
          return new Response(
            JSON.stringify({
              id: "conv-ro",
              title: "Dosa Order",
              created_at: "2026-12-25T00:00:00Z",
              updated_at: "2026-12-25T00:00:00Z",
              messages: [
                {
                  id: "m1",
                  sequence_num: 1,
                  role: "user",
                  content: "Add Masala Dosa",
                  metadata: null,
                  created_at: "2026-12-25T00:00:00Z",
                },
              ],
              total_messages: 1,
              page: 1,
              page_size: 100,
              total_pages: 1,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response("Not found", { status: 404 });
      })
    );

    render(
      <AuthProvider>
        <CartProvider>
          <MemoryRouter initialEntries={["/conversations/conv-ro"]}>
            <Routes>
              <Route path="/conversations/:conversationId" element={<WorkspacePage />} />
            </Routes>
          </MemoryRouter>
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Review order" })).toBeInTheDocument();
    });

    // Click 1: opens checkout card and scrolls to it
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));

    await waitFor(() => {
      expect(screen.getByText("Review your order")).toBeInTheDocument();
      expect(scrollSpy).toHaveBeenCalledTimes(1);
    });

    // Advance to Step 2, then click Review order again -> resets cleanly to Step 1 and scrolls again
    fireEvent.click(screen.getByRole("button", { name: "Continue to delivery address" }));
    await waitFor(() => {
      expect(screen.getByText("Confirm delivery address")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    await waitFor(() => {
      expect(screen.getByText("Review your order")).toBeInTheDocument();
      expect(scrollSpy).toHaveBeenCalledTimes(2);
    });
  });
});
