import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronDown, ChevronUp, Receipt } from "lucide-react";
import { AppShell } from "../layouts/AppShell";
import { OrderTrackingCard } from "../components/orders/OrderTrackingCard";
import { formatShortOrderRef } from "../components/chat/ConfirmationNotice";
import { Alert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { api, ApiError, formatCurrency } from "../lib/apiClient";
import type { ConversationSummary } from "../types/api";
import type { OrderDetailResponse } from "../types/order";

const BADGE_CLASS: Record<string, string> = {
  PLACED: "bg-ivory border-border text-ink-secondary",
  ACCEPTED: "bg-forest-soft border-forest/20 text-forest",
  PREPARING: "bg-warning-soft border-warning-border text-warning",
  OUT_FOR_DELIVERY: "bg-forest-soft border-forest/30 text-forest",
  DELIVERED: "bg-forest-soft border-forest/30 text-forest",
  CANCELLED: "bg-danger-soft border-danger-border text-danger",
};

function formatStatus(status: string): string {
  return status
    .toLowerCase()
    .split("_")
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1))
    .join(" ");
}

export function OrdersPage() {
  const navigate = useNavigate();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [isLoadingConv, setIsLoadingConv] = useState(true);
  const [convError, setConvError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);

  const [orders, setOrders] = useState<OrderDetailResponse[]>([]);
  const [isLoadingOrders, setIsLoadingOrders] = useState(true);
  const [ordersError, setOrdersError] = useState<string | null>(null);
  const [expandedOrderId, setExpandedOrderId] = useState<string | null>(null);

  const loadConversations = useCallback(async () => {
    setIsLoadingConv(true);
    setConvError(null);
    try {
      const resp = await api.conversations.list(1, 40);
      setConversations(resp.items);
    } catch (err: unknown) {
      setConvError(
        err instanceof ApiError ? err.message : "Could not load conversations."
      );
    } finally {
      setIsLoadingConv(false);
    }
  }, []);

  const loadOrders = useCallback(async () => {
    setIsLoadingOrders(true);
    setOrdersError(null);
    try {
      const resp = await api.orders.list(1, 30);
      setOrders(resp.items);
      if (resp.items.length > 0 && !expandedOrderId) {
        const firstActive = resp.items.find(
          (o) => o.status !== "DELIVERED" && o.status !== "CANCELLED"
        );
        if (firstActive) setExpandedOrderId(firstActive.order_id);
      }
    } catch (err: unknown) {
      setOrdersError(
        err instanceof ApiError ? err.message : "Could not load your orders."
      );
    } finally {
      setIsLoadingOrders(false);
    }
  }, [expandedOrderId]);

  useEffect(() => {
    void loadConversations();
    void loadOrders();
  }, [loadConversations, loadOrders]);

  const handleCreateConversation = async () => {
    setIsCreating(true);
    try {
      const created = await api.conversations.create({});
      navigate(`/conversations/${created.id}`);
    } finally {
      setIsCreating(false);
    }
  };

  return (
    <AppShell
      conversations={conversations}
      isLoadingConversations={isLoadingConv}
      conversationsError={convError}
      onRetryConversations={() => void loadConversations()}
      onCreateConversation={() => void handleCreateConversation()}
      isCreatingConversation={isCreating}
      pageTitle="Orders"
    >
      <div className="w-full max-w-[740px] mx-auto px-3.5 sm:px-8 py-6 sm:py-10 space-y-6 min-w-0">
        <div className="space-y-1">
          <h2 className="font-serif text-[26px] sm:text-[30px] leading-[1.2] tracking-[-0.015em] text-ink font-normal">
            Your orders
          </h2>
          <p className="text-[14px] text-ink-secondary">
            Track active orders in real time and review your past orders.
          </p>
        </div>

        {ordersError && (
          <Alert variant="error" title="Could not load orders">
            <div className="space-y-2">
              <p>{ordersError}</p>
              <Button variant="secondary" size="sm" onClick={() => void loadOrders()}>
                Retry
              </Button>
            </div>
          </Alert>
        )}

        {isLoadingOrders && (
          <div className="space-y-3">
            <Skeleton className="h-24 w-full rounded-xl" />
            <Skeleton className="h-24 w-full rounded-xl" />
          </div>
        )}

        {!isLoadingOrders && !ordersError && orders.length === 0 && (
          <div className="rounded-xl bg-surface border border-border">
            <EmptyState
              icon={Receipt}
              title="No orders yet"
              description="Once you place an order, you can track its live progress and view details here."
              action={
                <Button variant="primary" size="sm" onClick={() => navigate("/")}>
                  Start ordering
                </Button>
              }
            />
          </div>
        )}

        {!isLoadingOrders && !ordersError && orders.length > 0 && (
          <div className="space-y-3.5">
            {orders.map((order) => {
              const isExpanded = expandedOrderId === order.order_id;
              return (
                <article
                  key={order.order_id}
                  className="rounded-xl bg-surface border border-border overflow-hidden"
                >
                  <div className="p-4 flex flex-wrap items-center justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-[14.5px] font-medium text-ink">
                          {order.restaurant.name}
                        </h3>
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-medium ${
                            BADGE_CLASS[order.status] ?? BADGE_CLASS.PLACED
                          }`}
                        >
                          {formatStatus(order.status)}
                        </span>
                      </div>
                      <p className="text-[12.5px] text-ink-secondary truncate">
                        {order.items
                          .map((i) => `${i.quantity} × ${i.dish_name}`)
                          .join(", ")}
                      </p>
                      <p className="text-[11.5px] text-ink-tertiary tabular-nums">
                        {formatShortOrderRef(order.order_id)} ·{" "}
                        {new Date(order.created_at).toLocaleString([], {
                          month: "short",
                          day: "numeric",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}{" "}
                        · {formatCurrency(order.total)} ·{" "}
                        {(order.payment_method ?? "cod").toLowerCase() === "cod"
                          ? "Cash on delivery"
                          : order.payment_method}
                      </p>
                    </div>

                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        setExpandedOrderId(isExpanded ? null : order.order_id)
                      }
                    >
                      {isExpanded ? (
                        <>
                          <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                          Hide
                        </>
                      ) : (
                        <>
                          <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                          {order.status === "DELIVERED" || order.status === "CANCELLED"
                            ? "View order"
                            : "Track order"}
                        </>
                      )}
                    </Button>
                  </div>

                  {isExpanded && (
                    <div className="border-t border-border bg-canvas p-4">
                      <OrderTrackingCard
                        orderId={order.order_id}
                        initialOrder={order}
                      />
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </div>
    </AppShell>
  );
}
