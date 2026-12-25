import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { CartProvider } from "../context/CartContext";
import { OrderTrackingCard } from "../components/orders/OrderTrackingCard";
import { OrdersPage } from "../pages/OrdersPage";
import { createOrderSSEParser } from "../lib/orderStreamClient";
import { setStoredToken } from "../lib/apiClient";
import type { OrderDetailResponse } from "../types/order";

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

const sampleOrder: OrderDetailResponse = {
  order_id: "3e08e2c7-b908-4dbc-a9cf-46db0cbbbd20",
  user_id: "u1",
  restaurant: {
    id: "R017",
    name: "Masala Kitchen 17",
    city: "Pune",
    cuisine: "North Indian",
  },
  items: [
    {
      dish_id: "D0411",
      dish_name: "Chole Bhature (Special)",
      quantity: 2,
      unit_price: "286.00",
      line_total: "572.00",
    },
  ],
  subtotal: "572.00",
  delivery_fee: "0.00",
  tax: "0.00",
  total: "572.00",
  delivery_address: {
    city: "Pune",
    address: "42 Baner Office Park",
    latitude: "18.5116",
    longitude: "73.8745",
  },
  estimated_eta_minutes: 28,
  status: "PLACED",
  can_cancel: true,
  status_updated_at: "2026-12-25T12:00:00Z",
  cancelled_at: null,
  cancellation_reason: null,
  created_at: "2026-12-25T12:00:00Z",
  status_history: [
    {
      from_status: null,
      to_status: "PLACED",
      note: "Order placed",
      created_at: "2026-12-25T12:00:00Z",
    },
  ],
};

function makeSSEStream(frames: string[]): ReadableStream<Uint8Array> {
  const enc = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const f of frames) {
        controller.enqueue(enc.encode(f));
      }
      controller.close();
    },
  });
}

describe("Phase 5C3 OrderTrackingCard & OrdersPage", () => {
  afterEach(() => {
    setStoredToken(null);
    vi.restoreAllMocks();
  });

  it("parses id:, event:, and data: SSE lines for Last-Event-ID reconnects", () => {
    const out: Array<{ id?: string; event: string; data: Record<string, unknown> }> = [];
    const parser = createOrderSSEParser((f) => out.push(f));
    parser.push('id: ord1:h2\nevent: order_status_changed\ndata: {"status":"ACCEPTED"}\n\n');
    parser.flush();
    expect(out).toEqual([
      { id: "ord1:h2", event: "order_status_changed", data: { status: "ACCEPTED" } },
    ]);
  });

  it("streams live transitions up to DELIVERED without duplicates and hides cancel button", async () => {
    setStoredToken("tok");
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
        if (url.includes("/stream")) {
          return new Response(
            makeSSEStream([
              'id: ord:h1\nevent: order_snapshot\ndata: {"order_id":"3e08e2c7-b908-4dbc-a9cf-46db0cbbbd20","status":"PLACED","can_cancel":true}\n\n',
              'id: ord:h2\nevent: order_status_changed\ndata: {"status":"ACCEPTED","can_cancel":true,"timestamp":"2026-12-25T12:00:10Z"}\n\n',
              'id: ord:h2\nevent: order_status_changed\ndata: {"status":"ACCEPTED","can_cancel":true,"timestamp":"2026-12-25T12:00:10Z"}\n\n',
              'id: ord:h3\nevent: order_status_changed\ndata: {"status":"DELIVERED","can_cancel":false,"timestamp":"2026-12-25T12:01:00Z"}\n\n',
              'event: order_delivered\ndata: {"status":"DELIVERED","can_cancel":false}\n\n',
              'event: stream_completed\ndata: {"final_status":"DELIVERED"}\n\n',
            ]),
            { status: 200, headers: { "Content-Type": "text/event-stream" } }
          );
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
            <OrderTrackingCard orderId={sampleOrder.order_id} initialOrder={sampleOrder} />
          </MemoryRouter>
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Enjoy your meal.")).toBeInTheDocument();
      expect(screen.getByText(/Delivered at/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Cancel order" })).not.toBeInTheDocument();
    // Deduplicated timeline stage label
    expect(screen.getAllByText("Restaurant accepted")).toHaveLength(1);
    expect(screen.getByText("Preparing your food")).toBeInTheDocument();
    expect(screen.getByText("Out for delivery")).toBeInTheDocument();
    expect(screen.getByText("2 items")).toBeInTheDocument();
  });

  it("supports inline Cancel order confirmation and renders OrdersPage history", async () => {
    setStoredToken("tok");
    const cancelSpy = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          ...sampleOrder,
          status: "CANCELLED",
          can_cancel: false,
          cancellation_reason: "Cancelled by customer",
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
        if (url.includes("/api/conversations")) {
          return new Response(
            JSON.stringify({ items: [], total: 0, page: 1, page_size: 40, total_pages: 0 }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (url.includes("/cancel") && init?.method === "POST") {
          return cancelSpy();
        }
        if (url.includes("/stream")) {
          return new Response(
            makeSSEStream([
              'id: ord:h1\nevent: order_snapshot\ndata: {"status":"PLACED","can_cancel":true}\n\n',
              'event: stream_completed\ndata: {"final_status":"CANCELLED"}\n\n',
            ]),
            { status: 200, headers: { "Content-Type": "text/event-stream" } }
          );
        }
        if (url.includes("/api/orders?")) {
          return new Response(
            JSON.stringify({ items: [sampleOrder], total: 1, page: 1, page_size: 30, total_pages: 1 }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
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
          <MemoryRouter initialEntries={["/orders"]}>
            <Routes>
              <Route path="/orders" element={<OrdersPage />} />
            </Routes>
          </MemoryRouter>
        </CartProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getAllByText("Masala Kitchen 17").length).toBeGreaterThanOrEqual(1);
      expect(screen.getByRole("button", { name: "Cancel order" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Cancel order" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm cancel" }));

    await waitFor(() => {
      expect(cancelSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Your order has been cancelled.")).toBeInTheDocument();
    });
  });

  it("displays exact dynamic headlines for PLACED, ACCEPTED, PREPARING, and OUT_FOR_DELIVERY", async () => {
    setStoredToken("tok");
    const cases: Array<{ status: string; headline: string }> = [
      { status: "PLACED", headline: "Your order is confirmed." },
      { status: "ACCEPTED", headline: "The restaurant is ready." },
      { status: "PREPARING", headline: "Good food takes time." },
      { status: "OUT_FOR_DELIVERY", headline: "Your meal is on its way." },
    ];

    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify(profilePayload), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
    );

    for (const c of cases) {
      const { unmount } = render(
        <AuthProvider>
          <CartProvider>
            <MemoryRouter>
              <OrderTrackingCard
                orderId={sampleOrder.order_id}
                initialOrder={{ ...sampleOrder, status: c.status, can_cancel: c.status === "PLACED" || c.status === "ACCEPTED" }}
              />
            </MemoryRouter>
          </CartProvider>
        </AuthProvider>
      );
      expect(screen.getByText(c.headline)).toBeInTheDocument();
      unmount();
    }
  });
});
