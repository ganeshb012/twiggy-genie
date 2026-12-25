import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { CartProvider } from "../context/CartContext";
import { CheckoutFlowCard } from "../components/checkout/CheckoutFlowCard";
import { InlineBudgetApprovalCard } from "../components/checkout/InlineBudgetApprovalCard";
import { setStoredToken } from "../lib/apiClient";
import type { CartResponse } from "../types/cart";

const profileWithAddress = {
  user_id: "u1",
  name: "Riya Verma",
  email: "riya@example.com",
  city: "Pune",
  address: "22 FC Road, Shivajinagar",
  latitude: "18.5116",
  longitude: "73.8745",
  diet: "veg",
  allergens: [],
  default_budget: "500.00",
  is_eval: false,
};

const sampleCart: CartResponse = {
  cart_id: "cart-c2",
  cart_version: 2,
  restaurant: {
    id: "R001",
    name: "Banyan Kitchen",
    city: "Pune",
    cuisine: "North Indian",
    is_open: true,
    open_hours: "09:00-23:00",
  },
  items: [
    {
      dish_id: "D0011",
      dish_name: "Jeera Rice",
      veg_type: "veg",
      jain_friendly: false,
      allergens: [],
      quantity: 2,
      unit_price: "286.00",
      line_total: "572.00",
      prep_minutes: 15,
      guardrail_valid: true,
      guardrail_error_code: null,
      guardrail_message: null,
    },
  ],
  subtotal: "572.00",
  delivery_fee: "0.00",
  tax: "0.00",
  total: "572.00",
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
    budget_compliant: false,
    requires_budget_override_approval: true,
    budget_override_approved: false,
    budget_message: "Exceeds Rs 500",
  },
  guardrail_valid: true,
  validation_issues: [],
  requires_additional_confirmation: false,
  confirmation_threshold: "2000.00",
};

describe("Phase 5C2 InlineBudgetApprovalCard & CheckoutFlowCard", () => {
  afterEach(() => {
    setStoredToken(null);
    vi.restoreAllMocks();
  });

  it("renders inline budget approval card and completes approval without placing order", async () => {
    setStoredToken("tok");
    const approveSpy = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          ...sampleCart,
          cart_version: 3,
          budget: {
            ...sampleCart.budget,
            budget_compliant: true,
            requires_budget_override_approval: false,
            budget_override_approved: true,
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
          return new Response(JSON.stringify(profileWithAddress), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/cart/budget-approval") && init?.method === "POST") {
          return approveSpy();
        }
        if (url.endsWith("/api/cart")) {
          return new Response(JSON.stringify(sampleCart), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("Not found", { status: 404 });
      })
    );

    render(
      <AuthProvider>
        <CartProvider>
          <InlineBudgetApprovalCard />
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("You're ₹72 over your budget.")).toBeInTheDocument();
      expect(screen.getByText("₹500")).toBeInTheDocument();
      expect(screen.getByText("₹572")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Approve ₹72 extra" }));

    await waitFor(() => {
      expect(approveSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Budget increase approved for this order/i)).toBeInTheDocument();
    });
  });

  it("walks Review -> Saved Address -> Preview -> Place Order cleanly", async () => {
    setStoredToken("tok");
    const approvedCart: CartResponse = {
      ...sampleCart,
      budget: {
        ...sampleCart.budget,
        budget_compliant: true,
        requires_budget_override_approval: false,
        budget_override_approved: true,
      },
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/profile")) {
          return new Response(JSON.stringify(profileWithAddress), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/cart")) {
          return new Response(JSON.stringify(approvedCart), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/checkout/preview") && init?.method === "POST") {
          return new Response(
            JSON.stringify({
              stage: "initial",
              cart_id: "cart-c2",
              cart_version: 2,
              restaurant_id: "R001",
              restaurant_name: "Banyan Kitchen",
              items: [
                {
                  dish_id: "D0011",
                  dish_name: "Jeera Rice",
                  quantity: 2,
                  unit_price: "286.00",
                  line_total: "572.00",
                },
              ],
              subtotal: "572.00",
              delivery_fee: "0.00",
              tax: "0.00",
              total: "572.00",
              estimated_eta_minutes: 25,
              delivery_address: {
                city: "Pune",
                address: "22 FC Road, Shivajinagar",
                latitude: "18.5116",
                longitude: "73.8745",
              },
              expires_at: "2026-12-25T16:30:00Z",
              requires_budget_approval: false,
              requires_additional_confirmation: false,
              budget_override_approved: true,
              budget_message: null,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url.endsWith("/api/checkout/confirm") && init?.method === "POST") {
          return new Response(
            JSON.stringify({
              order_placed: true,
              stage: null,
              message: "Order ORD-5C2-1 placed.",
              order: {
                order_id: "ORD-5C2-1",
                status: "PLACED",
                restaurant_id: "R001",
                subtotal: "572.00",
                delivery_fee: "0.00",
                tax: "0.00",
                total: "572.00",
                delivery_address: {
                  city: "Pune",
                  address: "22 FC Road, Shivajinagar",
                  latitude: "18.5116",
                  longitude: "73.8745",
                },
                estimated_eta_minutes: 25,
                created_at: "2026-12-25T16:25:00Z",
              },
              expires_at: null,
              total: "572.00",
              requires_budget_approval: false,
              requires_additional_confirmation: false,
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
          <CheckoutFlowCard conversationId="conv-1" onClose={vi.fn()} />
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Continue to delivery address" })
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Continue to delivery address" }));

    await waitFor(() => {
      expect(screen.getByText("22 FC Road, Shivajinagar")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Edit address" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Add new address" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Continue with this address" }));

    await waitFor(() => {
      expect(screen.getByText("Select payment method")).toBeInTheDocument();
      expect(screen.getByRole("radio", { name: /Cash on delivery/i })).toBeChecked();
      expect(screen.getByRole("radio", { name: /^UPI/i })).toBeDisabled();
      expect(screen.getByRole("radio", { name: /Credit \/ Debit card/i })).toBeDisabled();
      expect(screen.getByRole("radio", { name: /Net banking/i })).toBeDisabled();
    });

    fireEvent.click(screen.getByRole("button", { name: "Continue to final confirmation" }));

    await waitFor(() => {
      expect(screen.getByText("Final order confirmation")).toBeInTheDocument();
      expect(screen.getByText("Amount to pay on delivery")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Place order/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Place order/i }));

    await waitFor(() => {
      expect(screen.getByText("Order placed successfully")).toBeInTheDocument();
      expect(screen.getByText("#ORD-5C2-")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /copy full order id/i })).toBeInTheDocument();
    });
  });
});
