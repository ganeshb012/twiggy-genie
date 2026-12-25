import { useCallback, useEffect, useRef, useState } from "react";
import {
  Banknote,
  Bike,
  Check,
  CheckCircle2,
  ChefHat,
  Circle,
  Clock,
  Copy,
  MapPin,
  PackageCheck,
  Store,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Skeleton } from "../ui/Skeleton";
import { formatShortOrderRef } from "../chat/ConfirmationNotice";
import { PostDeliveryCard } from "./PostDeliveryCard";
import { useAuth } from "../../context/AuthContext";
import { api, ApiError, formatCurrency } from "../../lib/apiClient";
import { streamOrderTracking } from "../../lib/orderStreamClient";
import {
  TERMINAL_ORDER_STATUSES,
  type OrderDetailResponse,
  type OrderStatusHistoryEntry,
} from "../../types/order";

interface OrderTrackingCardProps {
  orderId: string;
  initialOrder?: OrderDetailResponse | null;
}

interface StageMeta {
  status: string;
  label: string;
  Icon: LucideIcon;
}

const TIMELINE_STAGES: ReadonlyArray<StageMeta> = [
  { status: "PLACED", label: "Order placed", Icon: CheckCircle2 },
  { status: "ACCEPTED", label: "Restaurant accepted", Icon: Store },
  { status: "PREPARING", label: "Preparing your food", Icon: ChefHat },
  { status: "OUT_FOR_DELIVERY", label: "Out for delivery", Icon: Bike },
  { status: "DELIVERED", label: "Delivered", Icon: PackageCheck },
];

const STATUS_HEADLINES: Record<string, { headline: string; Icon: LucideIcon }> = {
  PLACED: { headline: "Your order is confirmed.", Icon: CheckCircle2 },
  ACCEPTED: { headline: "The restaurant is ready.", Icon: Store },
  PREPARING: { headline: "Good food takes time.", Icon: ChefHat },
  OUT_FOR_DELIVERY: { headline: "Your meal is on its way.", Icon: Bike },
  DELIVERED: { headline: "Enjoy your meal.", Icon: PackageCheck },
  CANCELLED: { headline: "Your order has been cancelled.", Icon: XCircle },
};

const STATUS_BADGE_STYLE: Record<string, string> = {
  PLACED: "bg-ivory border-border text-ink-secondary",
  ACCEPTED: "bg-forest-soft border-forest/20 text-forest",
  PREPARING: "bg-warning-soft border-warning-border text-warning",
  OUT_FOR_DELIVERY: "bg-forest-soft border-forest/30 text-forest",
  DELIVERED: "bg-forest-soft border-forest/30 text-forest",
  CANCELLED: "bg-danger-soft border-danger-border text-danger",
};

function formatStatusLabel(status: string): string {
  return status
    .toLowerCase()
    .split("_")
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1))
    .join(" ");
}

function formatTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function mergeHistoryEntry(
  list: OrderStatusHistoryEntry[],
  entry: OrderStatusHistoryEntry
): OrderStatusHistoryEntry[] {
  if (list.some((h) => h.to_status === entry.to_status)) {
    return list;
  }
  return [...list, entry];
}

export function OrderTrackingCard({ orderId, initialOrder = null }: OrderTrackingCardProps) {
  const { token, logout } = useAuth();
  const [order, setOrder] = useState<OrderDetailResponse | null>(initialOrder);
  const [isLoading, setIsLoading] = useState(!initialOrder);
  const [error, setError] = useState<string | null>(null);
  const [streamState, setStreamState] = useState<"idle" | "live" | "reconnecting" | "closed">("idle");

  const [confirmCancel, setConfirmCancel] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [copied, setCopied] = useState(false);

  const lastEventIdRef = useRef<string | null>(null);
  const statusRef = useRef<string | null>(initialOrder?.status ?? null);

  useEffect(() => {
    statusRef.current = order?.status ?? null;
  }, [order?.status]);

  const loadOrderDetail = useCallback(async () => {
    setError(null);
    try {
      const detail = await api.orders.get(orderId);
      setOrder(detail);
      statusRef.current = detail.status;
    } catch (err: unknown) {
      setError(
        err instanceof ApiError ? err.message : "Could not load order details."
      );
    } finally {
      setIsLoading(false);
    }
  }, [orderId]);

  useEffect(() => {
    if (!initialOrder) {
      void loadOrderDetail();
    } else {
      setOrder(initialOrder);
      setIsLoading(false);
    }
  }, [initialOrder, loadOrderDetail]);

  // Authenticated SSE subscription with Last-Event-ID reconnect & terminal auto-stop
  useEffect(() => {
    if (!token || !orderId) return;
    if (statusRef.current && TERMINAL_ORDER_STATUSES.has(statusRef.current)) {
      setStreamState("closed");
      return;
    }

    const controller = new AbortController();
    let reconnectTimer: number | null = null;
    let attempts = 0;
    let cancelled = false;

    const connect = async () => {
      if (cancelled) return;
      setStreamState(attempts === 0 ? "live" : "reconnecting");
      try {
        const nextLastId = await streamOrderTracking({
          orderId,
          token,
          lastEventId: lastEventIdRef.current,
          signal: controller.signal,
          onUnauthorized: () => {
            cancelled = true;
            logout();
          },
          onEvent: (frame) => {
            if (frame.id) lastEventIdRef.current = frame.id;
            const d = frame.data;

            if (frame.event === "order_snapshot") {
              const st = typeof d.status === "string" ? d.status : undefined;
              setOrder((prev) =>
                prev
                  ? {
                      ...prev,
                      status: st ?? prev.status,
                      can_cancel: Boolean(d.can_cancel),
                      estimated_eta_minutes:
                        typeof d.estimated_eta_minutes === "number"
                          ? d.estimated_eta_minutes
                          : prev.estimated_eta_minutes,
                      status_updated_at:
                        typeof d.status_updated_at === "string"
                          ? d.status_updated_at
                          : prev.status_updated_at,
                    }
                  : prev
              );
              if (st) statusRef.current = st;
              return;
            }

            if (frame.event === "order_status_changed") {
              const newStatus = typeof d.status === "string" ? d.status : "";
              if (!newStatus) return;
              statusRef.current = newStatus;
              setOrder((prev) =>
                prev
                  ? {
                      ...prev,
                      status: newStatus,
                      can_cancel: Boolean(d.can_cancel),
                      status_updated_at:
                        typeof d.timestamp === "string"
                          ? d.timestamp
                          : prev.status_updated_at,
                      status_history: mergeHistoryEntry(prev.status_history, {
                        from_status:
                          typeof d.from_status === "string" ? d.from_status : null,
                        to_status: newStatus,
                        note: typeof d.note === "string" ? d.note : null,
                        created_at:
                          typeof d.timestamp === "string"
                            ? d.timestamp
                            : new Date().toISOString(),
                      }),
                    }
                  : prev
              );
              if (TERMINAL_ORDER_STATUSES.has(newStatus)) {
                setConfirmCancel(false);
              }
              return;
            }

            if (frame.event === "order_delivered" || frame.event === "order_cancelled") {
              const termStatus =
                frame.event === "order_delivered" ? "DELIVERED" : "CANCELLED";
              statusRef.current = termStatus;
              setConfirmCancel(false);
              setStreamState("closed");
              setOrder((prev) =>
                prev
                  ? {
                      ...prev,
                      status: termStatus,
                      can_cancel: false,
                      cancelled_at:
                        typeof d.cancelled_at === "string"
                          ? d.cancelled_at
                          : prev.cancelled_at,
                      cancellation_reason:
                        typeof d.cancellation_reason === "string"
                          ? d.cancellation_reason
                          : prev.cancellation_reason,
                    }
                  : prev
              );
              return;
            }

            if (frame.event === "stream_completed") {
              setStreamState("closed");
            }
          },
        });
        lastEventIdRef.current = nextLastId;

        if (!cancelled && statusRef.current && !TERMINAL_ORDER_STATUSES.has(statusRef.current)) {
          attempts += 1;
          if (attempts <= 5) {
            reconnectTimer = window.setTimeout(() => void connect(), 2000 * attempts);
          } else {
            setStreamState("closed");
          }
        } else {
          setStreamState("closed");
        }
      } catch (err: unknown) {
        if (cancelled || (err instanceof DOMException && err.name === "AbortError")) {
          return;
        }
        attempts += 1;
        if (attempts <= 5 && !(statusRef.current && TERMINAL_ORDER_STATUSES.has(statusRef.current))) {
          setStreamState("reconnecting");
          reconnectTimer = window.setTimeout(() => void connect(), 2000 * attempts);
        } else {
          setStreamState("closed");
        }
      }
    };

    void connect();

    return () => {
      cancelled = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      controller.abort();
    };
  }, [logout, orderId, token]);

  const handleCancelOrder = async () => {
    if (isCancelling) return;
    setError(null);
    setIsCancelling(true);
    try {
      const updated = await api.orders.cancel(orderId, "Cancelled by customer");
      setOrder(updated);
      statusRef.current = updated.status;
      setConfirmCancel(false);
      setStreamState("closed");
    } catch (err: unknown) {
      setError(
        err instanceof ApiError ? err.message : "Could not cancel this order."
      );
      setConfirmCancel(false);
      void loadOrderDetail();
    } finally {
      setIsCancelling(false);
    }
  };

  if (isLoading && !order) {
    return (
      <div className="rounded-xl bg-surface border border-border overflow-hidden max-w-[560px]">
        <div className="bg-[#263F34] p-5 space-y-2.5">
          <Skeleton className="h-4 w-28 bg-white/15" />
          <Skeleton className="h-7 w-56 bg-white/15" />
        </div>
        <div className="bg-[#FAF9F6] p-5 space-y-3">
          <Skeleton className="h-5 w-44" />
          <Skeleton className="h-24 w-full" />
        </div>
      </div>
    );
  }

  if (error && !order) {
    return (
      <Alert variant="error" title="Order unavailable" className="max-w-[560px]">
        {error}
      </Alert>
    );
  }

  if (!order) return null;

  const isCancelled = order.status === "CANCELLED";
  const isDelivered = order.status === "DELIVERED";
  const shortRef = formatShortOrderRef(order.order_id);
  const headerMeta = STATUS_HEADLINES[order.status] ?? STATUS_HEADLINES.PLACED;
  const HeaderIcon = headerMeta.Icon;

  // Map actual persisted backend timestamps by status
  const historyByStatus = new Map<string, OrderStatusHistoryEntry>();
  for (const entry of order.status_history ?? []) {
    if (!historyByStatus.has(entry.to_status)) {
      historyByStatus.set(entry.to_status, entry);
    }
  }

  const deliveredEntry = historyByStatus.get("DELIVERED");
  const deliveredTime = formatTime(deliveredEntry?.created_at ?? (isDelivered ? order.status_updated_at : null));
  const cancelledEntry = historyByStatus.get("CANCELLED");
  const cancelledTime = formatTime(cancelledEntry?.created_at ?? order.cancelled_at ?? (isCancelled ? order.status_updated_at : null));

  const currentStageIdx = TIMELINE_STAGES.findIndex((s) => s.status === order.status);
  const totalItemCount = order.items.reduce((sum, item) => sum + item.quantity, 0);

  return (
    <section
      aria-label={`Order tracking ${shortRef}`}
      className="rounded-xl border border-border overflow-hidden max-w-[560px] w-full min-w-0 bg-[#FAF9F6] shadow-subtle"
    >
      {/* 1. SIGNATURE DARK FOREST-GREEN HEADER */}
      <header className="bg-[#263F34] text-[#FAF9F6] px-4 py-4 sm:px-6 sm:py-5 space-y-3.5">
        <div className="flex items-center justify-between gap-2 min-w-0">
          <span className="text-[11.5px] tracking-[0.06em] uppercase text-[#C9D8D0] font-medium truncate">
            Twiggy Genie
          </span>
          <div className="flex items-center gap-2 shrink-0">
            <span
              className="text-[11.5px] text-[#DCE6E0] tabular-nums"
              title={order.order_id}
            >
              {shortRef}
            </span>
            <button
              type="button"
              onClick={() => {
                void navigator.clipboard?.writeText(order.order_id).catch(() => {});
                setCopied(true);
                window.setTimeout(() => setCopied(false), 1500);
              }}
              aria-label="Copy full order ID"
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-white/20 text-[11px] text-[#FAF9F6] hover:bg-white/10 cursor-pointer"
            >
              {copied ? (
                <>
                  <Check className="h-3 w-3" aria-hidden="true" />
                  Copied
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" aria-hidden="true" />
                  Copy ID
                </>
              )}
            </button>
          </div>
        </div>

        <div className="flex items-start gap-3 min-w-0">
          <div className="h-9 w-9 rounded-lg bg-white/10 border border-white/15 flex items-center justify-center shrink-0 mt-0.5">
            <HeaderIcon className="h-5 w-5 text-[#FAF9F6]" strokeWidth={1.6} aria-hidden="true" />
          </div>
          <div className="space-y-1 min-w-0">
            <h3 className="font-serif text-[22px] sm:text-[26px] leading-[1.2] tracking-[-0.015em] font-normal text-[#FAF9F6]">
              {headerMeta.headline}
            </h3>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-[#D2DFD8] tabular-nums">
              {isDelivered ? (
                <span>
                  {deliveredTime ? `Delivered at ${deliveredTime}` : "Order delivered"}
                </span>
              ) : isCancelled ? (
                <span>
                  {cancelledTime ? `Cancelled at ${cancelledTime}` : "Order cancelled"}
                </span>
              ) : (
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  Estimated delivery in {order.estimated_eta_minutes} min
                </span>
              )}
              {streamState === "reconnecting" && !TERMINAL_ORDER_STATUSES.has(order.status) && (
                <span className="text-[#F1DFC0]">Reconnecting…</span>
              )}
            </div>
          </div>
        </div>
      </header>

      {/* 2. WARM-WHITE SURFACE & VERTICAL TIMELINE */}
      <div className="bg-[#FAF9F6] px-4 py-4 sm:px-6 sm:py-5 space-y-5">
        {error && <Alert variant="error">{error}</Alert>}

        {/* Restaurant header & status badge */}
        <div className="flex flex-wrap items-start justify-between gap-2 pb-4 border-b border-border">
          <div className="min-w-0 space-y-0.5">
            <p className="text-[15px] font-medium text-ink truncate">
              {order.restaurant.name}
            </p>
            <p className="text-[12.5px] text-ink-secondary truncate">
              {order.restaurant.cuisine} · {order.restaurant.city}
            </p>
          </div>
          <span
            className={`inline-flex items-center px-2.5 py-0.5 rounded border text-[11.5px] font-medium shrink-0 ${
              STATUS_BADGE_STYLE[order.status] ?? STATUS_BADGE_STYLE.PLACED
            }`}
          >
            {formatStatusLabel(order.status)}
          </span>
        </div>

        {/* Connected vertical timeline */}
        <ol aria-label="Order progress" className="space-y-0">
          {TIMELINE_STAGES.map((stage, idx) => {
            const entry = historyByStatus.get(stage.status);
            const hasTimestamp = Boolean(entry?.created_at);
            const isLastStage = idx === TIMELINE_STAGES.length - 1;

            let state: "completed" | "current" | "upcoming" | "unreached";
            if (isCancelled) {
              state = hasTimestamp ? "completed" : "unreached";
            } else if (isDelivered) {
              state = "completed";
            } else if (currentStageIdx > idx) {
              state = "completed";
            } else if (currentStageIdx === idx) {
              state = "current";
            } else {
              state = "upcoming";
            }

            const StageIcon = stage.Icon;
            const timeLabel = formatTime(entry?.created_at);
            const lineCompleted =
              !isCancelled && (isDelivered || currentStageIdx > idx);

            return (
              <li key={stage.status} className="relative flex items-start gap-3.5 min-w-0">
                {/* Node + connecting line */}
                <div className="flex flex-col items-center shrink-0">
                  <div
                    className={`h-7 w-7 rounded-full flex items-center justify-center border ${
                      state === "completed"
                        ? "bg-forest-soft border-forest/30 text-forest"
                        : state === "current"
                          ? "bg-[#263F34] border-[#263F34] text-[#FAF9F6]"
                          : "bg-ivory border-border text-ink-tertiary"
                    }`}
                  >
                    {state === "completed" ? (
                      <Check className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />
                    ) : state === "current" ? (
                      <StageIcon className="h-3.5 w-3.5" strokeWidth={1.7} aria-hidden="true" />
                    ) : (
                      <Circle className="h-2.5 w-2.5" strokeWidth={1.6} aria-hidden="true" />
                    )}
                  </div>
                  {(!isLastStage || isCancelled) && (
                    <div
                      aria-hidden="true"
                      className={`w-px h-7 my-0.5 ${
                        lineCompleted ? "bg-forest/40" : "bg-border"
                      }`}
                    />
                  )}
                </div>

                {/* Label & actual timestamp */}
                <div className={`flex-1 min-w-0 flex items-baseline justify-between gap-2 pt-1 ${isLastStage && !isCancelled ? "pb-0" : "pb-3"}`}>
                  <span
                    className={`text-[13.5px] leading-5 truncate ${
                      state === "current"
                        ? "font-medium text-ink"
                        : state === "completed"
                          ? "text-ink"
                          : "text-ink-tertiary"
                    }`}
                  >
                    {stage.label}
                  </span>
                  {timeLabel && (
                    <span className="text-[12px] text-ink-tertiary tabular-nums shrink-0">
                      {timeLabel}
                    </span>
                  )}
                </div>
              </li>
            );
          })}

          {isCancelled && (
            <li className="relative flex items-start gap-3.5 min-w-0">
              <div className="flex flex-col items-center shrink-0">
                <div className="h-7 w-7 rounded-full flex items-center justify-center border bg-danger-soft border-danger-border text-danger">
                  <XCircle className="h-3.5 w-3.5" strokeWidth={1.8} aria-hidden="true" />
                </div>
              </div>
              <div className="flex-1 min-w-0 flex items-baseline justify-between gap-2 pt-1">
                <div className="min-w-0">
                  <span className="text-[13.5px] font-medium text-danger leading-5">
                    Order cancelled
                  </span>
                  {order.cancellation_reason && (
                    <p className="text-[12px] text-ink-secondary mt-0.5">
                      {order.cancellation_reason}
                    </p>
                  )}
                </div>
                {cancelledTime && (
                  <span className="text-[12px] text-ink-tertiary tabular-nums shrink-0">
                    {cancelledTime}
                  </span>
                )}
              </div>
            </li>
          )}
        </ol>

        {/* 3. ORDER SUMMARY FOOTER */}
        <div className="border-t border-border pt-4 space-y-2.5 text-[13px]">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 space-y-1">
              <p className="text-ink-secondary truncate">
                {order.items.map((i) => `${i.quantity} × ${i.dish_name}`).join(", ")}
              </p>
              <p className="text-[12px] text-ink-tertiary inline-flex items-center gap-1.5">
                <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span className="break-words">
                  {order.delivery_address.address}, {order.delivery_address.city}
                </span>
              </p>
            </div>
            <div className="text-right shrink-0 tabular-nums">
              <p className="text-[14.5px] font-medium text-ink">
                {formatCurrency(order.total)}
              </p>
              <p className="text-[11.5px] text-ink-tertiary">
                {totalItemCount} {totalItemCount === 1 ? "item" : "items"}
              </p>
            </div>
          </div>

          <div className="flex items-center justify-between gap-2 pt-2 border-t border-border/60 text-[12px] text-ink-secondary">
            <span className="inline-flex items-center gap-1.5">
              <Banknote className="h-3.5 w-3.5 text-forest shrink-0" strokeWidth={1.6} aria-hidden="true" />
              Payment:{" "}
              <span className="font-medium text-ink">
                {(order.payment_method ?? "cod").toLowerCase() === "cod"
                  ? "Cash on delivery"
                  : order.payment_method}
              </span>
            </span>
            {!isCancelled && !isDelivered && (
              <span className="text-ink-tertiary tabular-nums">
                Payable on delivery: {formatCurrency(order.total)}
              </span>
            )}
          </div>

          {/* Eligible cancellation controls */}
          {order.can_cancel && !TERMINAL_ORDER_STATUSES.has(order.status) && (
            <div className="pt-2">
              {!confirmCancel ? (
                <div className="flex justify-end">
                  <Button
                    type="button"
                    variant="danger"
                    size="sm"
                    onClick={() => setConfirmCancel(true)}
                  >
                    Cancel order
                  </Button>
                </div>
              ) : (
                <div className="rounded-lg bg-danger-soft border border-danger-border p-3 flex flex-wrap items-center justify-between gap-2 text-[12.5px]">
                  <span className="text-danger font-medium">
                    Cancel order {shortRef}?
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={isCancelling}
                      onClick={() => setConfirmCancel(false)}
                    >
                      Keep order
                    </Button>
                    <Button
                      type="button"
                      variant="danger"
                      size="sm"
                      isLoading={isCancelling}
                      onClick={() => void handleCancelOrder()}
                    >
                      Confirm cancel
                    </Button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* 4. POST-DELIVERY FEEDBACK & REORDER (ONLY WHEN DELIVERED) */}
        {isDelivered && <PostDeliveryCard orderId={order.order_id} />}
      </div>
    </section>
  );
}
