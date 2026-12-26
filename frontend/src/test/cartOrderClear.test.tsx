import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { CartProvider, shouldApplyCartUpdate, useCart } from "../context/CartContext";
import { api } from "../lib/apiClient";
import type { CartResponse } from "../types/cart";

vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    isAuthenticated: true,
    token: "jwt-test-token",
  }),
}));

const EMPTY_CART: CartResponse = {
  cart_id: null,
  cart_version: 0,
  restaurant: null,
  items: [],
  subtotal: "0.00",
  delivery_fee: "0.00",
  tax: "0.00",
  total: "0.00",
  estimated_eta_minutes: null,
  travel_minutes: null,
  distance_km: null,
  applied_diet: "veg",
  applied_excluded_allergens: [],
  guardrail_valid: true,
  validation_issues: [],
  budget: {
    explicit_max_budget: null,
    default_profile_budget: null,
    applicable_budget: null,
    budget_source: null,
    budget_compliant: true,
    requires_budget_override_approval: false,
    budget_override_approved: false,
    budget_message: null,
  },
  requires_additional_confirmation: false,
  confirmation_threshold: "2000.00",
};

const POPULATED_CART: CartResponse = {
  ...EMPTY_CART,
  cart_id: "cart-old-1",
  cart_version: 4,
  restaurant: {
    id: "R017",
    name: "Masala Kitchen 17",
    city: "Pune",
    cuisine: "North Indian",
    is_open: true,
    open_hours: "10:00–23:00",
  },
  items: [
    {
      dish_id: "D0404",
      dish_name: "Jeera Rice",
      veg_type: "veg",
      jain_friendly: false,
      allergens: [],
      quantity: 2,
      unit_price: "286.00",
      line_total: "572.00",
      prep_minutes: 20,
      guardrail_valid: true,
      guardrail_error_code: null,
      guardrail_message: null,
    },
  ],
  subtotal: "572.00",
  total: "572.00",
};

const NEW_CART_AFTER_ORDER: CartResponse = {
  ...POPULATED_CART,
  cart_id: "cart-new-2",
  cart_version: 1,
  items: [
    {
      ...POPULATED_CART.items[0],
      dish_id: "D0999",
      dish_name: "Dal Makhani",
      quantity: 1,
      unit_price: "220.00",
      line_total: "220.00",
    },
  ],
  subtotal: "220.00",
  total: "220.00",
};

function wrapper({ children }: { children: ReactNode }) {
  return <CartProvider>{children}</CartProvider>;
}

describe("Cart clearing after successful order placement", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("rejects empty v0 without force, accepts empty v0 with force", () => {
    expect(shouldApplyCartUpdate(POPULATED_CART, EMPTY_CART, false)).toBe(false);
    expect(shouldApplyCartUpdate(POPULATED_CART, EMPTY_CART, true)).toBe(true);
  });

  it("clears purchased items after forced refreshCart on order placement", async () => {
    const getSpy = vi
      .spyOn(api.cart, "get")
      .mockResolvedValueOnce(POPULATED_CART)
      .mockResolvedValueOnce(EMPTY_CART);

    const { result } = renderHook(() => useCart(), { wrapper });
    await waitFor(() => expect(result.current.itemCount).toBe(2));

    await act(async () => {
      await result.current.refreshCart("conv-1", { force: true });
    });

    expect(result.current.itemCount).toBe(0);
    expect(result.current.cart?.items).toEqual([]);
    expect(result.current.cart?.cart_id).toBeNull();
    expect(getSpy).toHaveBeenCalledTimes(2);
  });

  it("prevents a slower pre-checkout GET response from restoring purchased items", async () => {
    let resolveStale!: (value: CartResponse) => void;
    const stalePromise = new Promise<CartResponse>((res) => {
      resolveStale = res;
    });

    vi.spyOn(api.cart, "get")
      .mockResolvedValueOnce(POPULATED_CART)
      .mockReturnValueOnce(stalePromise)
      .mockResolvedValueOnce(EMPTY_CART);

    const { result } = renderHook(() => useCart(), { wrapper });
    await waitFor(() => expect(result.current.itemCount).toBe(2));

    let staleCall!: Promise<void>;
    await act(async () => {
      staleCall = result.current.refreshCart("conv-1");
    });

    await act(async () => {
      await result.current.refreshCart("conv-1", { force: true });
    });
    expect(result.current.itemCount).toBe(0);

    await act(async () => {
      resolveStale(POPULATED_CART);
      await staleCall;
    });
    expect(result.current.itemCount).toBe(0);
    expect(result.current.cart?.items).toEqual([]);
  });

  it("preserves genuinely new items added to a new cart after checkout", async () => {
    vi.spyOn(api.cart, "get")
      .mockResolvedValueOnce(POPULATED_CART)
      .mockResolvedValueOnce(EMPTY_CART)
      .mockResolvedValueOnce(NEW_CART_AFTER_ORDER);

    const { result } = renderHook(() => useCart(), { wrapper });
    await waitFor(() => expect(result.current.itemCount).toBe(2));

    await act(async () => {
      await result.current.refreshCart("conv-1", { force: true });
    });
    expect(result.current.itemCount).toBe(0);

    await act(async () => {
      await result.current.refreshCart("conv-1", { force: true });
    });
    expect(result.current.itemCount).toBe(1);
    expect(result.current.cart?.cart_id).toBe("cart-new-2");
    expect(result.current.cart?.items[0].dish_name).toBe("Dal Makhani");
  });
});
