import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { getSafeRedirectPath, parseBudgetInput } from "../lib/formInputs";
import { LoginPage } from "../pages/LoginPage";
import { RegisterPage } from "../pages/RegisterPage";
import { GroupOrderPage } from "../pages/GroupOrderPage";
import { api } from "../lib/apiClient";
import type { GroupOrderDetail } from "../types/group";

const mockLogin = vi.fn();
const mockRegister = vi.fn();
const mockClearSessionExpired = vi.fn();

vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    login: mockLogin,
    register: mockRegister,
    sessionExpired: false,
    clearSessionExpired: mockClearSessionExpired,
    profile: {
      user_id: "u-host",
      name: "Host User",
      email: "host@example.com",
      city: "Pune",
      address: "123 FC Road, Pune",
      diet: "veg",
      allergens: [],
      default_budget: "2000.00",
      is_eval: false,
    },
  }),
}));

describe("parseBudgetInput", () => {
  it("preserves exact typed and pasted amounts", () => {
    expect(parseBudgetInput("2000")).toEqual({ value: 2000 });
    expect(parseBudgetInput("2,000")).toEqual({ value: 2000 });
    expect(parseBudgetInput("₹2,000")).toEqual({ value: 2000 });
    expect(parseBudgetInput("Rs 2000.50")).toEqual({ value: 2000.5 });
    expect(parseBudgetInput("  ")).toEqual({ value: undefined });
  });

  it("rejects negative and malformed amounts", () => {
    expect(parseBudgetInput("-100").error).toBeTruthy();
    expect(parseBudgetInput("abc").error).toBeTruthy();
    expect(parseBudgetInput("12.345").error).toBeTruthy();
  });
});

describe("getSafeRedirectPath", () => {
  it("allows safe internal invite destinations", () => {
    expect(
      getSafeRedirectPath({ from: { pathname: "/groups/join/abc_123-XYZ" } })
    ).toBe("/groups/join/abc_123-XYZ");
  });

  it("blocks open redirects and auth loops", () => {
    expect(getSafeRedirectPath({ from: { pathname: "//evil.com" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "https://evil.com" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "/\\evil.com" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "/login" } })).toBe("/");
    expect(getSafeRedirectPath({ from: { pathname: "/register" } })).toBe("/");
    expect(getSafeRedirectPath(null)).toBe("/");
  });
});

describe("Group invite authentication redirect & budget registration", () => {
  beforeEach(() => {
    mockLogin.mockReset();
    mockRegister.mockReset();
  });

  it("preserves invite destination from login -> register and submits exact 2000 budget", async () => {
    mockRegister.mockResolvedValue(undefined);

    render(
      <MemoryRouter
        initialEntries={[
          {
            pathname: "/login",
            state: { from: { pathname: "/groups/join/tok_secret_123" } },
          },
        ]}
      >
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route
            path="/groups/join/:token"
            element={<div data-testid="resumed-invite">Resumed invite page</div>}
          />
        </Routes>
      </MemoryRouter>
    );

    // Switch from login to register while preserving invite destination
    fireEvent.click(screen.getByRole("link", { name: /create an account/i }));

    fireEvent.change(screen.getByLabelText(/full name/i), {
      target: { value: "Friend User" },
    });
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "friend@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: "TestPass#12345" },
    });
    fireEvent.change(screen.getByLabelText(/default order budget/i), {
      target: { value: "2000" },
    });

    fireEvent.click(screen.getByRole("button", { name: /create account/i }));

    await waitFor(() => expect(mockRegister).toHaveBeenCalledTimes(1));
    expect(mockRegister.mock.calls[0][0].default_budget).toBe(2000);
    await waitFor(() =>
      expect(screen.getByTestId("resumed-invite")).toBeInTheDocument()
    );
  });
});

describe("GroupOrderPage post-order banner", () => {
  it("clears obsolete budget warning and shows short ref + Copy ID after order placement", async () => {
    const orderId = "8ef57f93-2398-4e72-ab9f-2bf87c4d2a9a";
    const openGroup: GroupOrderDetail = {
      group_id: "g-1",
      status: "open",
      is_host: true,
      host_user_id: "u-host",
      restaurant: {
        id: "R017",
        name: "Masala Kitchen 17",
        cuisine: "North Indian",
        city: "Pune",
        open_hours: "10:00–23:00",
        is_open: true,
      },
      invite_revoked: false,
      invite_expires_at: "2026-12-27T00:00:00Z",
      cart_version: 2,
      placed_order_id: null,
      members: [
        {
          user_id: "u-host",
          display_name: "Host User",
          initials: "HU",
          role: "host",
          is_you: true,
          subtotal: "514.00",
          items: [
            {
              dish_id: "D1",
              dish_name: "Jeera Rice",
              quantity: 1,
              unit_price: "514.00",
              line_total: "514.00",
              veg_type: "veg",
              jain_friendly: false,
              can_edit: true,
            },
          ],
        },
      ],
      subtotal: "514.00",
      delivery_fee: "0.00",
      tax: "0.00",
      total: "514.00",
      item_count: 1,
      group_diet_applied: "veg",
      has_combined_allergen_filter: false,
      requires_additional_confirmation: false,
      menu: [],
    };
    const orderedGroup: GroupOrderDetail = {
      ...openGroup,
      status: "ordered",
      placed_order_id: orderId,
    };

    const getSpy = vi
      .spyOn(api.groups, "get")
      .mockResolvedValueOnce(openGroup)
      .mockResolvedValue(orderedGroup);
    const previewSpy = vi.spyOn(api.groups, "previewCheckout").mockResolvedValue({
      group_id: "g-1",
      cart_version: 2,
      restaurant_name: "Masala Kitchen 17",
      subtotal: "514.00",
      delivery_fee: "0.00",
      tax: "0.00",
      total: "514.00",
      delivery_address: "123 FC Road, Pune",
      delivery_city: "Pune",
      payment_method: "cod",
      stage: "initial",
      requires_budget_approval: true,
      requires_additional_confirmation: false,
      expires_at: "2026-12-27T00:00:00Z",
    });
    const confirmSpy = vi
      .spyOn(api.groups, "confirmCheckout")
      .mockResolvedValueOnce({
        order_placed: false,
        stage: "budget_approval",
        message: "Exceeds budget. Please approve.",
        total: "514.00",
      })
      .mockResolvedValueOnce({
        order_placed: true,
        stage: null,
        order_id: orderId,
        total: "514.00",
        payment_method: "cod",
        message: "Order placed.",
      });

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });

    render(
      <MemoryRouter initialEntries={["/groups/g-1"]}>
        <Routes>
          <Route path="/groups/:groupId" element={<GroupOrderPage />} />
          <Route path="/orders" element={<div>Orders page</div>} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /review group order/i })).toBeInTheDocument()
    );
    fireEvent.click(screen.getByRole("button", { name: /review group order/i }));
    fireEvent.click(screen.getByRole("button", { name: /continue to address/i }));
    fireEvent.click(screen.getByRole("button", { name: /continue to payment/i }));
    fireEvent.click(screen.getByRole("button", { name: /continue to confirmation/i }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /place group order/i })).toBeInTheDocument()
    );
    fireEvent.click(screen.getByRole("button", { name: /place group order/i }));

    await waitFor(() =>
      expect(screen.getByText(/exceeds budget\. please approve\./i)).toBeInTheDocument()
    );
    fireEvent.click(screen.getByRole("button", { name: /approve & continue/i }));

    await waitFor(() =>
      expect(screen.getByText(/group order placed/i)).toBeInTheDocument()
    );
    // Budget warning cleared
    expect(screen.queryByText(/exceeds budget\. please approve\./i)).not.toBeInTheDocument();
    // Short order ref and Copy ID visible
    expect(screen.getByText("#8EF57F93")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /copy full order id/i }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(orderId));

    getSpy.mockRestore();
    previewSpy.mockRestore();
    confirmSpy.mockRestore();
  });
});
