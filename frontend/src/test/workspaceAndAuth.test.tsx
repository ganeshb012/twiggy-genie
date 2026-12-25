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

  it("replaces Review order with dynamic Checkout in progress status and restores it cleanly on Adjust cart, Edit cart, Cancel, and cart edits", async () => {
    setStoredToken("valid-test-token");
    const scrollSpy = vi.fn();
    Element.prototype.scrollIntoView = scrollSpy;

    const makeCart = (version: number, qty: number) => ({
      cart_id: "cart-ro-1",
      cart_version: version,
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
          quantity: qty,
          unit_price: "180.00",
          line_total: (180 * qty).toFixed(2),
          prep_minutes: 15,
          guardrail_valid: true,
          guardrail_error_code: null,
          guardrail_message: null,
        },
      ],
      subtotal: (180 * qty).toFixed(2),
      delivery_fee: "0.00",
      tax: "0.00",
      total: (180 * qty).toFixed(2),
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
    });

    let currentCart = makeCart(1, 1);

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/api/profile")) {
          return new Response(
            JSON.stringify({ ...profilePayload, address: "12 MG Road" }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url.includes("/api/cart/items/D0011") && method === "PATCH") {
          currentCart = makeCart(2, 2);
          return new Response(JSON.stringify(currentCart), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/api/cart")) {
          return new Response(JSON.stringify(currentCart), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/checkout/preview")) {
          return new Response(
            JSON.stringify({
              stage: "initial",
              restaurant_name: "Banyan Kitchen",
              delivery_address: { address: "12 MG Road", city: "Bengaluru" },
              items: currentCart.items.map((i) => ({
                dish_id: i.dish_id,
                dish_name: i.dish_name,
                quantity: i.quantity,
                unit_price: i.unit_price,
                line_total: i.line_total,
              })),
              subtotal: currentCart.subtotal,
              delivery_fee: currentCart.delivery_fee,
              tax: currentCart.tax,
              total: currentCart.total,
              estimated_eta_minutes: 25,
              requires_budget_approval: false,
              requires_additional_confirmation: false,
              budget_override_approved: false,
              budget_message: null,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url.endsWith("/api/checkout/cancel")) {
          return new Response(JSON.stringify({ cancelled: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/checkout/confirm")) {
          currentCart = {
            ...currentCart,
            cart_version: currentCart.cart_version + 1,
            items: [],
            subtotal: "0.00",
            total: "0.00",
          };
          return new Response(
            JSON.stringify({
              order_placed: true,
              order: {
                order_id: "ord-12345678-abcd",
                status: "PLACED",
                total: "360.00",
                estimated_eta_minutes: 25,
                created_at: "2026-12-25T10:00:00Z",
                delivery_address: { address: "12 MG Road", city: "Bengaluru" },
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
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

    // Before checkout: enabled Review order button is shown
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Review order" })).toBeEnabled();
    });

    // Step 1: Review order replaced by non-clickable status panel (Step 1 of 4)
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    await waitFor(() => {
      expect(screen.getByText("Checkout in progress")).toBeInTheDocument();
      expect(screen.getByText("Step 1 of 4 · Review your order")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Review order" })).not.toBeInTheDocument();
      expect(scrollSpy).toHaveBeenCalledTimes(1);
    });

    // Adjust cart exits checkout and restores Review order
    fireEvent.click(screen.getByRole("button", { name: "Adjust cart" }));
    await waitFor(() => {
      expect(screen.queryByText("Checkout in progress")).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Review order" })).toBeEnabled();
    });

    // Reopen -> advance to Step 2 -> Step 3 (Payment selection) -> Step 4 (Final confirmation)
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to delivery address" }));
    await waitFor(() => {
      expect(screen.getByText("Step 2 of 4 · Confirm delivery address")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Continue with this address" }));
    await waitFor(() => {
      expect(screen.getByText("Step 3 of 4 · Select payment method")).toBeInTheDocument();
      const codRadio = screen.getByRole("radio", { name: /Cash on delivery/i });
      expect(codRadio).toBeChecked();
      expect(codRadio).toBeEnabled();
      expect(screen.getByRole("radio", { name: /^UPI/i })).toBeDisabled();
      expect(screen.getByRole("radio", { name: /Credit \/ Debit card/i })).toBeDisabled();
      expect(screen.getByRole("radio", { name: /Net banking/i })).toBeDisabled();
      expect(screen.getAllByText("Coming soon")).toHaveLength(3);
    });

    fireEvent.click(screen.getByRole("button", { name: "Continue to final confirmation" }));
    await waitFor(() => {
      expect(screen.getByText("Step 4 of 4 · Final order confirmation")).toBeInTheDocument();
      expect(screen.getByText("Amount to pay on delivery")).toBeInTheDocument();
      expect(screen.getByText("Cash on delivery")).toBeInTheDocument();
    });

    // Change option on Step 4 returns to Step 3 payment selection
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    await waitFor(() => {
      expect(screen.getByText("Step 3 of 4 · Select payment method")).toBeInTheDocument();
    });

    // Edit cart from Step 4 exits checkout cleanly and restores Review order
    fireEvent.click(screen.getByRole("button", { name: "Continue to final confirmation" }));
    await waitFor(() => {
      expect(screen.getByText("Step 4 of 4 · Final order confirmation")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Edit cart" }));
    await waitFor(() => {
      expect(screen.queryByText("Checkout in progress")).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Review order" })).toBeEnabled();
    });

    // Reopen -> reach Step 4 -> mutate cart -> stale preview invalidated back to Step 1
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to delivery address" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue with this address" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to final confirmation" }));
    await waitFor(() => {
      expect(screen.getByText("Step 4 of 4 · Final order confirmation")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Increase quantity of Masala Dosa" }));
    await waitFor(() => {
      expect(screen.getByText("Step 1 of 4 · Review your order")).toBeInTheDocument();
      expect(
        screen.getByText(/Your cart changed during checkout/i)
      ).toBeInTheDocument();
    });

    // Re-preview & place order -> checkout status cleared, empty cart shown
    fireEvent.click(screen.getByRole("button", { name: "Continue to delivery address" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue with this address" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to final confirmation" }));
    fireEvent.click(await screen.findByRole("button", { name: /Place order/i }));

    await waitFor(() => {
      expect(screen.queryByText("Checkout in progress")).not.toBeInTheDocument();
      expect(screen.getByText("Your cart is empty")).toBeInTheDocument();
    });
  });
});
