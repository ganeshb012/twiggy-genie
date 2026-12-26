import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AppShell } from "../layouts/AppShell";
import { ChatComposer } from "../components/chat/ChatComposer";
import type { CartResponse } from "../types/cart";

let mockItemCount = 3;

const mockCart: CartResponse = {
  cart_id: "c1",
  cart_version: 2,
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
      dish_id: "D1",
      dish_name: "Jeera Rice",
      veg_type: "veg",
      jain_friendly: false,
      allergens: [],
      quantity: 3,
      unit_price: "286.00",
      line_total: "858.00",
      prep_minutes: 20,
      guardrail_valid: true,
      guardrail_error_code: null,
      guardrail_message: null,
    },
  ],
  subtotal: "858.00",
  delivery_fee: "0.00",
  tax: "0.00",
  total: "858.00",
  estimated_eta_minutes: 25,
  travel_minutes: 5,
  distance_km: 1.2,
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

vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    profile: {
      user_id: "u1",
      name: "Test User",
      email: "test@example.com",
      city: "Pune",
      address: "123 FC Road, Pune",
      diet: "veg",
      allergens: [],
      default_budget: "1000.00",
      is_eval: false,
    },
    logout: vi.fn(),
  }),
}));

vi.mock("../context/CartContext", () => ({
  useCart: () => ({
    cart: mockItemCount > 0 ? mockCart : null,
    itemCount: mockItemCount,
    isLoading: false,
    isClearing: false,
    isApprovingBudget: false,
    error: null,
    pendingBudgetApproval: null,
    budgetApprovedNotice: null,
    clearError: vi.fn(),
    clearBudgetApprovedNotice: vi.fn(),
    dismissBudgetApproval: vi.fn(),
    approveBudgetIncrease: vi.fn(),
    isDishPending: () => false,
    updateItemQuantity: vi.fn(),
    removeItem: vi.fn(),
    clearCart: vi.fn(),
  }),
}));

function TestHarness({ onReviewOrder }: { onReviewOrder: () => void }) {
  const [cartOpen, setCartOpen] = useState(false);
  const [draft, setDraft] = useState("");
  return (
    <MemoryRouter>
      <AppShell
        conversations={[]}
        isLoadingConversations={false}
        conversationsError={null}
        onRetryConversations={vi.fn()}
        onCreateConversation={vi.fn()}
        isCreatingConversation={false}
        onReviewOrder={onReviewOrder}
        isCartOpen={cartOpen}
        onCartOpenChange={setCartOpen}
        pageTitle="Mobile test"
      >
        <ChatComposer
          value={draft}
          onChange={setDraft}
          onSubmit={vi.fn()}
          isStreaming={false}
          onOpenCart={() => setCartOpen(true)}
          cartItemCount={mockItemCount}
        />
      </AppShell>
    </MemoryRouter>
  );
}

describe("Mobile cart button and persistent top header", () => {
  it("synchronizes both cart buttons, opens the shared drawer, and closes on Review order", () => {
    mockItemCount = 3;
    const onReviewOrder = vi.fn();
    const { container } = render(<TestHarness onReviewOrder={onReviewOrder} />);

    // Persistent mobile header & dynamic viewport height container
    const header = container.querySelector("header");
    expect(header?.className).toContain("sticky");
    expect(header?.className).toContain("top-0");
    expect(container.firstElementChild?.className).toContain("h-dvh");

    // Both cart buttons display the same live count (3)
    const headerCartBtn = screen.getByRole("button", { name: /open order summary, 3 items/i });
    const composerCartBtn = screen.getByRole("button", { name: /open cart, 3 items/i });
    expect(headerCartBtn).toHaveTextContent("3");
    expect(composerCartBtn).toHaveTextContent("3");

    // Composer Cart button opens the exact same drawer
    fireEvent.click(composerCartBtn);
    const reviewButtons = screen.getAllByRole("button", { name: /review order/i });
    expect(reviewButtons.length).toBeGreaterThanOrEqual(1);

    // Clicking Review order closes mobile drawer & triggers checkout callback
    fireEvent.click(reviewButtons[reviewButtons.length - 1]);
    expect(onReviewOrder).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: /close order summary/i })).not.toBeInTheDocument();
  });

  it("hides both badges when cart item count is 0", () => {
    mockItemCount = 0;
    render(<TestHarness onReviewOrder={vi.fn()} />);
    expect(screen.queryByTestId("composer-cart-badge")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open order summary" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open cart" })).toBeInTheDocument();
  });
});
