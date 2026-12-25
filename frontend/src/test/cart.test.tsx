import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { CartProvider, shouldApplyCartUpdate, useCart } from "../context/CartContext";
import { CartPanel } from "../components/cart/CartPanel";
import { DishCard } from "../components/chat/DishCard";
import { setStoredToken } from "../lib/apiClient";
import type { CartResponse } from "../types/cart";
import type { MCPDishItem } from "../types/chat";

const profilePayload = {
  user_id: "u1",
  name: "Aarav",
  email: "aarav@example.com",
  city: "Pune",
  address: null,
  latitude: null,
  longitude: null,
  diet: "veg",
  allergens: ["peanut"],
  default_budget: "500.00",
  is_eval: false,
};

const sampleCart: CartResponse = {
  cart_id: "cart-1",
  cart_version: 2,
  restaurant: {
    id: "R001",
    name: "Green Leaf Kitchen",
    city: "Pune",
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
      allergens: ["dairy"],
      quantity: 2,
      unit_price: "180.00",
      line_total: "360.00",
      prep_minutes: 18,
      guardrail_valid: true,
      guardrail_error_code: null,
      guardrail_message: null,
    },
  ],
  subtotal: "360.00",
  delivery_fee: "0.00",
  tax: "0.00",
  total: "360.00",
  estimated_eta_minutes: 26,
  travel_minutes: 8,
  distance_km: 2.1,
  applied_diet: "veg",
  applied_excluded_allergens: ["peanut"],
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

const emptyCart: CartResponse = {
  ...sampleCart,
  cart_id: null,
  cart_version: 0,
  restaurant: null,
  items: [],
  subtotal: "0.00",
  total: "0.00",
  estimated_eta_minutes: null,
};

const sampleDish: MCPDishItem = {
  id: "D0011",
  restaurant_id: "R001",
  name: "Masala Dosa",
  veg_type: "veg",
  jain_friendly: false,
  spice_level: 2,
  allergens: ["dairy"],
  price: "180.00",
  prep_minutes: 18,
  travel_minutes: 8,
  eta_minutes: 26,
  rating: "4.6",
};

describe("shouldApplyCartUpdate stale-version guard", () => {
  it("ignores older cart_version for the same cart_id and accepts newer or forced updates", () => {
    const v3: CartResponse = { ...sampleCart, cart_version: 3 };
    const v2: CartResponse = { ...sampleCart, cart_version: 2 };
    const v4: CartResponse = { ...sampleCart, cart_version: 4 };
    const newCart: CartResponse = { ...sampleCart, cart_id: "cart-2", cart_version: 1 };

    expect(shouldApplyCartUpdate(v3, v2)).toBe(false);
    expect(shouldApplyCartUpdate(v3, v4)).toBe(true);
    expect(shouldApplyCartUpdate(v3, v3)).toBe(true);
    expect(shouldApplyCartUpdate(v3, newCart)).toBe(true);
    expect(shouldApplyCartUpdate(v3, emptyCart, true)).toBe(true);
  });
});

describe("Interactive CartPanel & DishCard", () => {
  afterEach(() => {
    setStoredToken(null);
    vi.restoreAllMocks();
  });

  it("adds a dish via verified IDs and switches DishCard to quantity controls", async () => {
    setStoredToken("valid-token");
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/profile")) {
        return new Response(JSON.stringify(profilePayload), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/cart") && (!init?.method || init.method === "GET")) {
        return new Response(JSON.stringify(emptyCart), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/api/cart/items") && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        expect(body).toEqual({
          dish_id: "D0011",
          restaurant_id: "R001",
          quantity: 1,
        });
        return new Response(
          JSON.stringify({
            ...sampleCart,
            items: [{ ...sampleCart.items[0], quantity: 1, line_total: "180.00" }],
            subtotal: "180.00",
            total: "180.00",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response("Not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <AuthProvider>
        <CartProvider>
          <DishCard dish={sampleDish} />
          <CartPanel />
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Your cart is empty")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /add to cart/i }));

    await waitFor(() => {
      expect(screen.getByText("Green Leaf Kitchen")).toBeInTheDocument();
      // Both DishCard and CartPanel sync live to show quantity controls
      expect(screen.getAllByRole("button", { name: /increase quantity/i })).toHaveLength(2);
    });

    // No checkout confirmation button allowed in Phase 5C1
    expect(screen.queryByRole("button", { name: /place order|confirm order|checkout/i })).not.toBeInTheDocument();
  });

  it("displays guardrail rejection error on dish add without bypassing restrictions", async () => {
    setStoredToken("valid-token");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/profile")) {
          return new Response(JSON.stringify(profilePayload), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/cart")) {
          return new Response(JSON.stringify(emptyCart), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/cart/items") && init?.method === "POST") {
          return new Response(
            JSON.stringify({
              detail: {
                error_code: "ALLERGEN_VIOLATION",
                message: "Contains excluded allergen: peanut.",
              },
            }),
            { status: 422, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response("Not found", { status: 404 });
      })
    );

    render(
      <AuthProvider>
        <CartProvider>
          <DishCard dish={sampleDish} />
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /add to cart/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /add to cart/i }));

    await waitFor(() => {
      expect(screen.getByText(/Contains excluded allergen: peanut/i)).toBeInTheDocument();
    });
  });

  it("supports budget warning, remove, and inline clear cart confirmation", async () => {
    setStoredToken("valid-token");
    const overBudgetCart: CartResponse = {
      ...sampleCart,
      total: "620.00",
      subtotal: "620.00",
      budget: {
        ...sampleCart.budget,
        budget_compliant: false,
        requires_budget_override_approval: true,
        budget_message: "Cart total exceeds your default budget of Rs 500.",
      },
    };
    const clearSpy = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(emptyCart), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/profile")) {
          return new Response(JSON.stringify(profilePayload), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/cart") && init?.method === "DELETE") {
          return clearSpy();
        }
        if (url.endsWith("/api/cart")) {
          return new Response(JSON.stringify(overBudgetCart), {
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
          <CartPanel />
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Green Leaf Kitchen")).toBeInTheDocument();
      expect(screen.getByText(/You're ₹120 over your budget\./i)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Approve ₹120 extra/i })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Adjust cart/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^clear$/i }));
    expect(screen.getByText(/Clear all items\?/i)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /^clear$/i })[0]);

    await waitFor(() => {
      expect(clearSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Your cart is empty")).toBeInTheDocument();
    });
  });

  it("approves Rs 72 extra for a Rs 500 budget and displays green confirmation notice", async () => {
    setStoredToken("valid-token");
    const jeeraOverCart: CartResponse = {
      ...sampleCart,
      items: [
        {
          ...sampleCart.items[0],
          dish_id: "D_JEERA",
          dish_name: "Jeera Rice",
          quantity: 2,
          unit_price: "286.00",
          line_total: "572.00",
        },
      ],
      subtotal: "572.00",
      total: "572.00",
      budget: {
        ...sampleCart.budget,
        default_profile_budget: "500.00",
        applicable_budget: "500.00",
        budget_compliant: false,
        requires_budget_override_approval: true,
        budget_override_approved: false,
      },
    };
    const approveSpy = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          ...jeeraOverCart,
          cart_version: 3,
          budget: {
            ...jeeraOverCart.budget,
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
          return new Response(JSON.stringify(profilePayload), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.endsWith("/api/cart/budget-approval") && init?.method === "POST") {
          const body = JSON.parse(String(init.body));
          expect(body).toEqual({
            cart_id: "cart-1",
            cart_version: 2,
            approved_total: 572,
          });
          return approveSpy();
        }
        if (url.endsWith("/api/cart")) {
          return new Response(JSON.stringify(jeeraOverCart), {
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
          <CartPanel />
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("You're ₹72 over your budget.")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Approve ₹72 extra" }));

    await waitFor(() => {
      expect(approveSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Budget increase approved")).toBeInTheDocument();
    });
  });

  it("preserves staged budget approval on background empty-cart refresh, clears on stale cart version, and isolates across conversation switches", async () => {
    setStoredToken("valid-token");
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
          return new Response(JSON.stringify(emptyCart), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("Not found", { status: 404 });
      })
    );

    function Harness() {
      const {
        pendingBudgetApproval,
        stageExternalBudgetApproval,
        refreshCart,
        applyAuthoritativeCart,
        setActiveConversationId,
      } = useCart();
      return (
        <div>
          <span data-testid="status">
            {pendingBudgetApproval ? `PENDING:${pendingBudgetApproval.projectedTotal}` : "NONE"}
          </span>
          <button
            type="button"
            onClick={() => {
              setActiveConversationId("conv-A");
              stageExternalBudgetApproval({
                cartId: "cart-1",
                cartVersion: 2,
                budgetLimit: 500,
                originalProfileBudget: 500,
                projectedTotal: 1360,
                extraAmount: 860,
                dishName: "Masala Dosa",
                pendingAction: {
                  action: "add_item",
                  dish_id: "D0011",
                  restaurant_id: "R001",
                  quantity: 5,
                },
              });
            }}
          >
            Stage
          </button>
          <button type="button" onClick={() => void refreshCart("conv-A")}>
            RefreshEmpty
          </button>
          <button
            type="button"
            onClick={() =>
              applyAuthoritativeCart({ ...sampleCart, cart_version: 3 })
            }
          >
            BumpVersion
          </button>
          <button type="button" onClick={() => setActiveConversationId("conv-B")}>
            SwitchConv
          </button>
        </div>
      );
    }

    render(
      <AuthProvider>
        <CartProvider>
          <Harness />
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("status")).toHaveTextContent("NONE");
    });

    // 1. Background empty-cart refresh does NOT clear staged pending approval
    fireEvent.click(screen.getByRole("button", { name: "Stage" }));
    expect(screen.getByTestId("status")).toHaveTextContent("PENDING:1360");
    fireEvent.click(screen.getByRole("button", { name: "RefreshEmpty" }));
    await waitFor(() => {
      expect(screen.getByTestId("status")).toHaveTextContent("PENDING:1360");
    });

    // 2. Stale cart version bump clears staged pending approval
    fireEvent.click(screen.getByRole("button", { name: "BumpVersion" }));
    await waitFor(() => {
      expect(screen.getByTestId("status")).toHaveTextContent("NONE");
    });

    // 3. Conversation switch clears staged pending approval so it cannot leak
    fireEvent.click(screen.getByRole("button", { name: "Stage" }));
    expect(screen.getByTestId("status")).toHaveTextContent("PENDING:1360");
    fireEvent.click(screen.getByRole("button", { name: "SwitchConv" }));
    await waitFor(() => {
      expect(screen.getByTestId("status")).toHaveTextContent("NONE");
    });
  });
});
