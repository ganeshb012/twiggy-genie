import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Banknote,
  Check,
  Copy,
  Link2Off,
  Loader2,
  Minus,
  Plus,
  Receipt,
  ShieldCheck,
  Trash2,
  Users,
  UtensilsCrossed,
} from "lucide-react";
import { Alert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { Select } from "../components/ui/Select";
import { Skeleton } from "../components/ui/Skeleton";
import { useAuth } from "../context/AuthContext";
import { api, ApiError, formatCurrency } from "../lib/apiClient";
import { getDishImage } from "../lib/imageAssets";
import { SUPPORTED_CITIES } from "../types/api";
import type { GroupCheckoutPreview, GroupOrderDetail } from "../types/group";

const POLL_INTERVAL_MS = 4000;

export function GroupOrderPage() {
  const { groupId } = useParams<{ groupId: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const { profile } = useAuth();

  const stateToken =
    (location.state as { inviteToken?: string } | null)?.inviteToken ?? null;

  const [group, setGroup] = useState<GroupOrderDetail | null>(null);
  const [inviteToken, setInviteToken] = useState<string | null>(stateToken);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingDishId, setPendingDishId] = useState<string | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);
  const [copiedOrderId, setCopiedOrderId] = useState(false);

  // Host-only 4-step checkout state
  const [checkoutStep, setCheckoutStep] = useState<
    "idle" | "review" | "address" | "payment" | "preview"
  >("idle");
  const [addrLine, setAddrLine] = useState(profile?.address?.trim() ?? "");
  const [addrCity, setAddrCity] = useState(profile?.city?.trim() || "Pune");
  const [preview, setPreview] = useState<GroupCheckoutPreview | null>(null);
  const [confirmStage, setConfirmStage] = useState<
    "initial" | "budget_approval" | "high_value"
  >("initial");
  const [stageNotice, setStageNotice] = useState<string | null>(null);
  const [isCheckoutBusy, setIsCheckoutBusy] = useState(false);

  const loadGroup = useCallback(
    async (silent = false) => {
      if (!groupId) return;
      if (!silent) setIsLoading(true);
      try {
        const data = await api.groups.get(groupId);
        setGroup(data);
        if (data.invite_token) setInviteToken(data.invite_token);
        setError(null);
      } catch (err: unknown) {
        if (!silent) {
          setError(
            err instanceof ApiError
              ? err.message
              : "Could not load this group order."
          );
        }
      } finally {
        if (!silent) setIsLoading(false);
      }
    },
    [groupId]
  );

  useEffect(() => {
    void loadGroup(false);
  }, [loadGroup]);

  // Lightweight polling to keep members & shared totals synchronized
  useEffect(() => {
    if (!group || group.status !== "open") return;
    const id = window.setInterval(() => {
      void loadGroup(true);
    }, POLL_INTERVAL_MS);
    return () => window.clearInterval(id);
  }, [group, loadGroup]);

  // Invalidate local preview if cart_version changes while previewing
  useEffect(() => {
    if (
      checkoutStep === "preview" &&
      preview &&
      group &&
      group.cart_version !== preview.cart_version
    ) {
      setPreview(null);
      setStageNotice(
        "A member updated the shared cart. Please review the updated total before confirming."
      );
      setCheckoutStep("review");
    }
  }, [checkoutStep, group, preview]);

  const inviteUrl = inviteToken
    ? `${window.location.origin}/groups/join/${inviteToken}`
    : null;

  const handleCopyInvite = () => {
    if (!inviteUrl) return;
    void navigator.clipboard?.writeText(inviteUrl).catch(() => {});
    setCopiedLink(true);
    window.setTimeout(() => setCopiedLink(false), 1800);
  };

  const handleAdd = async (dishId: string) => {
    if (!groupId || pendingDishId) return;
    setActionError(null);
    setPendingDishId(dishId);
    try {
      const updated = await api.groups.addItem(groupId, dishId, 1);
      setGroup(updated);
    } catch (err: unknown) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not add dish."
      );
    } finally {
      setPendingDishId(null);
    }
  };

  const handleUpdateQty = async (dishId: string, qty: number) => {
    if (!groupId || pendingDishId) return;
    setActionError(null);
    setPendingDishId(dishId);
    try {
      const updated =
        qty <= 0
          ? await api.groups.removeItem(groupId, dishId)
          : await api.groups.updateItem(groupId, dishId, qty);
      setGroup(updated);
    } catch (err: unknown) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not update dish."
      );
    } finally {
      setPendingDishId(null);
    }
  };

  const handleCloseGroup = async () => {
    if (!groupId) return;
    setActionError(null);
    try {
      const updated = await api.groups.close(groupId);
      setGroup(updated);
      setCheckoutStep("idle");
    } catch (err: unknown) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not close group."
      );
    }
  };

  const handleRevokeInvite = async () => {
    if (!groupId) return;
    setActionError(null);
    try {
      const updated = await api.groups.revokeInvite(groupId);
      setGroup(updated);
      setInviteToken(null);
    } catch (err: unknown) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not revoke invite link."
      );
    }
  };

  const handleRequestPreview = async () => {
    if (!groupId || isCheckoutBusy) return;
    setActionError(null);
    setStageNotice(null);
    setIsCheckoutBusy(true);
    try {
      const resp = await api.groups.previewCheckout(groupId, {
        delivery_address: addrLine.trim(),
        delivery_city: addrCity.trim(),
        payment_method: "cod",
      });
      setPreview(resp);
      setConfirmStage("initial");
      setCheckoutStep("preview");
    } catch (err: unknown) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : "Could not prepare group order preview."
      );
    } finally {
      setIsCheckoutBusy(false);
    }
  };

  const handleConfirmOrder = async () => {
    if (!groupId || isCheckoutBusy) return;
    setActionError(null);
    setIsCheckoutBusy(true);
    try {
      const resp = await api.groups.confirmCheckout(groupId, {
        stage: confirmStage,
        payment_method: "cod",
      });
      if (resp.order_placed && resp.order_id) {
        setCheckoutStep("idle");
        setPreview(null);
        setStageNotice(null);
        setConfirmStage("initial");
        await loadGroup(true);
      } else if (resp.stage) {
        setConfirmStage(resp.stage);
        setStageNotice(resp.message);
      }
    } catch (err: unknown) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : "Could not confirm group order."
      );
      if (err instanceof ApiError && err.code === "CONFIRMATION_STALE") {
        setPreview(null);
        setCheckoutStep("review");
        void loadGroup(true);
      }
    } finally {
      setIsCheckoutBusy(false);
    }
  };

  const myMember = group?.members.find((m) => m.is_you) ?? null;
  const myQtyMap = new Map<string, number>();
  for (const item of myMember?.items ?? []) {
    myQtyMap.set(item.dish_id, item.quantity);
  }

  return (
    <div className="min-h-screen bg-canvas">
      <div className="max-w-[1160px] mx-auto px-4 sm:px-6 py-5 sm:py-8 space-y-6">
        <div className="flex items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => navigate("/")}
            className="inline-flex items-center gap-1.5 text-[13px] font-medium text-ink-secondary hover:text-ink cursor-pointer"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Back to workspace
          </button>
          {group?.placed_order_id && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => navigate("/orders")}
            >
              <Receipt className="h-3.5 w-3.5" aria-hidden="true" />
              Track order
            </Button>
          )}
        </div>

        {isLoading && (
          <div className="space-y-4">
            <Skeleton className="h-32 w-full rounded-xl" />
            <Skeleton className="h-64 w-full rounded-xl" />
          </div>
        )}

        {!isLoading && error && (
          <Alert variant="error" title="Group order unavailable">
            {error}
          </Alert>
        )}

        {!isLoading && group && (
          <>
            {/* Signature dark forest-green group header */}
            <header className="rounded-xl bg-[#263F34] text-[#FAF9F6] p-5 sm:p-6 space-y-4 shadow-subtle">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 text-[11.5px] uppercase tracking-[0.06em] text-[#C9D8D0] font-medium">
                      <Users className="h-3.5 w-3.5" aria-hidden="true" />
                      Group order
                    </span>
                    <span className="px-2 py-0.5 rounded bg-white/15 border border-white/20 text-[11px] font-medium capitalize">
                      {group.status}
                    </span>
                  </div>
                  <h1 className="font-serif text-[26px] sm:text-[32px] leading-[1.18] font-normal">
                    {group.restaurant.name}
                  </h1>
                  <p className="text-[13px] text-[#D2DFD8]">
                    {group.restaurant.cuisine} · {group.restaurant.city} ·{" "}
                    {group.members.length}{" "}
                    {group.members.length === 1 ? "member" : "members"}
                  </p>
                </div>

                {/* Member avatar initials */}
                <div className="flex items-center -space-x-2" aria-label="Joined members">
                  {group.members.map((m) => (
                    <span
                      key={m.user_id}
                      title={`${m.display_name}${m.role === "host" ? " (Host)" : ""}`}
                      className="h-9 w-9 rounded-full bg-[#3A5A4B] border-2 border-[#263F34] text-[#FAF9F6] text-[12px] font-medium flex items-center justify-center"
                    >
                      {m.initials}
                    </span>
                  ))}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-white/15">
                <div className="inline-flex items-center gap-1.5 text-[12px] text-[#DCE6E0]">
                  <ShieldCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  Combined group restrictions active ({group.group_diet_applied}
                  {group.has_combined_allergen_filter ? " + allergen filter" : ""})
                </div>

                {group.is_host && group.status === "open" && (
                  <div className="flex flex-wrap items-center gap-2">
                    {inviteUrl && !group.invite_revoked && (
                      <button
                        type="button"
                        onClick={handleCopyInvite}
                        className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md bg-white/15 hover:bg-white/25 border border-white/25 text-[12.5px] font-medium text-[#FAF9F6] cursor-pointer"
                      >
                        {copiedLink ? (
                          <>
                            <Check className="h-3.5 w-3.5" aria-hidden="true" />
                            Link copied
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                            Copy invite link
                          </>
                        )}
                      </button>
                    )}
                    {!group.invite_revoked && (
                      <button
                        type="button"
                        onClick={() => void handleRevokeInvite()}
                        className="inline-flex items-center gap-1 h-8 px-2.5 rounded-md bg-white/10 hover:bg-white/20 text-[12px] text-[#DCE6E0] cursor-pointer"
                      >
                        <Link2Off className="h-3.5 w-3.5" aria-hidden="true" />
                        Revoke link
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleCloseGroup()}
                      className="inline-flex items-center gap-1 h-8 px-2.5 rounded-md bg-white/10 hover:bg-danger/80 text-[12px] text-[#FAF9F6] cursor-pointer"
                    >
                      Close group
                    </button>
                  </div>
                )}
              </div>
            </header>

            {actionError && <Alert variant="error">{actionError}</Alert>}
            {stageNotice && group.status !== "ordered" && (
              <Alert variant="warning">{stageNotice}</Alert>
            )}

            {group.status === "ordered" && group.placed_order_id && (
              <Alert variant="success" title="Group order placed">
                <div className="flex flex-wrap items-center justify-between gap-2.5">
                  <span>
                    Order{" "}
                    <span className="font-medium tabular-nums">
                      #{group.placed_order_id.slice(0, 8).toUpperCase()}
                    </span>{" "}
                    has been placed (Cash on delivery). Visit{" "}
                    <button
                      type="button"
                      onClick={() => navigate("/orders")}
                      className="underline font-medium cursor-pointer"
                    >
                      Orders
                    </button>{" "}
                    to track live delivery status.
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      const fullId = group.placed_order_id;
                      if (!fullId) return;
                      void navigator.clipboard?.writeText(fullId).then(() => {
                        setCopiedOrderId(true);
                        window.setTimeout(() => setCopiedOrderId(false), 2000);
                      });
                    }}
                    className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-md border border-forest/25 bg-surface text-[12px] font-medium text-forest hover:bg-forest-soft shrink-0 cursor-pointer"
                    aria-label="Copy full order ID"
                  >
                    {copiedOrderId ? (
                      <>
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        Copied
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                        Copy ID
                      </>
                    )}
                  </button>
                </div>
              </Alert>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
              {/* Left: Restaurant Menu */}
              <section className="lg:col-span-7 space-y-3" aria-label="Restaurant menu">
                <div className="flex items-baseline justify-between gap-2">
                  <h2 className="text-[16px] font-medium text-ink">
                    Menu ({group.menu.length})
                  </h2>
                  <span className="text-[12px] text-ink-tertiary">
                    Showing dishes safe for all group members
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {group.menu.map((dish) => {
                    const img = getDishImage(
                      dish.name,
                      dish.veg_type,
                      group.restaurant.cuisine
                    );
                    const qty = myQtyMap.get(dish.id) ?? 0;
                    const busy = pendingDishId === dish.id;
                    return (
                      <article
                        key={dish.id}
                        className="rounded-lg bg-surface border border-border overflow-hidden flex flex-col justify-between min-w-0"
                      >
                        <div className="aspect-[4/3] bg-ivory overflow-hidden">
                          {img ? (
                            <img
                              src={img.src}
                              alt={img.alt}
                              loading="lazy"
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <div className="h-full w-full flex items-center justify-center text-ink-tertiary">
                              <UtensilsCrossed className="h-5 w-5" />
                            </div>
                          )}
                        </div>
                        <div className="p-3.5 flex flex-col justify-between gap-2.5 flex-1">
                          <div className="flex items-start justify-between gap-2">
                            <h3 className="text-[13.5px] font-medium text-ink leading-5">
                              {dish.name}
                            </h3>
                            <span className="text-[13.5px] font-medium text-ink tabular-nums shrink-0">
                              {formatCurrency(dish.price)}
                            </span>
                          </div>
                          {group.status === "open" && (
                            <div className="flex justify-end pt-1">
                              {qty === 0 ? (
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void handleAdd(dish.id)}
                                  className="inline-flex items-center gap-1 h-8 px-3 rounded-md border border-forest/30 bg-forest-soft text-forest text-[12px] font-medium hover:bg-forest hover:text-white disabled:opacity-50 cursor-pointer"
                                >
                                  {busy ? (
                                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                  ) : (
                                    <Plus className="h-3.5 w-3.5" />
                                  )}
                                  Add
                                </button>
                              ) : (
                                <div className="inline-flex items-center border border-forest/35 rounded-md bg-forest-soft overflow-hidden">
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => void handleUpdateQty(dish.id, qty - 1)}
                                    aria-label={`Decrease quantity of ${dish.name}`}
                                    className="h-8 w-8 inline-flex items-center justify-center text-forest hover:bg-forest hover:text-white cursor-pointer"
                                  >
                                    <Minus className="h-3.5 w-3.5" />
                                  </button>
                                  <span className="min-w-[24px] text-center text-[12.5px] font-medium text-forest tabular-nums">
                                    {qty}
                                  </span>
                                  <button
                                    type="button"
                                    disabled={busy || qty >= 20}
                                    onClick={() => void handleUpdateQty(dish.id, qty + 1)}
                                    aria-label={`Increase quantity of ${dish.name}`}
                                    className="h-8 w-8 inline-flex items-center justify-center text-forest hover:bg-forest hover:text-white cursor-pointer"
                                  >
                                    <Plus className="h-3.5 w-3.5" />
                                  </button>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>
              </section>

              {/* Right: Shared Cart grouped by Member + Host Checkout */}
              <aside className="lg:col-span-5 rounded-xl bg-surface border border-border overflow-hidden shadow-subtle">
                <div className="px-4 py-3.5 border-b border-border bg-ivory/50 flex items-center justify-between gap-2">
                  <h2 className="text-[14px] font-medium text-ink">
                    Shared cart ({group.item_count})
                  </h2>
                  <span className="text-[11.5px] text-ink-tertiary tabular-nums">
                    v{group.cart_version}
                  </span>
                </div>

                <div className="p-4 space-y-4">
                  {group.members.map((member) => (
                    <div
                      key={member.user_id}
                      className="space-y-2 pb-3 border-b border-border last:border-b-0 last:pb-0"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="h-7 w-7 rounded-full bg-forest-soft border border-forest/20 text-forest text-[11px] font-medium flex items-center justify-center shrink-0">
                            {member.initials}
                          </span>
                          <p className="text-[13px] font-medium text-ink truncate">
                            {member.display_name}
                            {member.is_you ? " (You)" : ""}
                            {member.role === "host" ? " · Host" : ""}
                          </p>
                        </div>
                        <span className="text-[12.5px] font-medium text-ink tabular-nums shrink-0">
                          {formatCurrency(member.subtotal)}
                        </span>
                      </div>

                      {member.items.length === 0 ? (
                        <p className="text-[12px] text-ink-tertiary pl-9">
                          No dishes added yet.
                        </p>
                      ) : (
                        <ul className="space-y-1.5 pl-9">
                          {member.items.map((item) => (
                            <li
                              key={`${member.user_id}-${item.dish_id}`}
                              className="flex items-center justify-between gap-2 text-[12.5px]"
                            >
                              <span className="text-ink-secondary truncate">
                                {item.quantity} × {item.dish_name}
                              </span>
                              <div className="flex items-center gap-1.5 shrink-0">
                                <span className="text-ink font-medium tabular-nums">
                                  {formatCurrency(item.line_total)}
                                </span>
                                {item.can_edit && (
                                  <button
                                    type="button"
                                    onClick={() => void handleUpdateQty(item.dish_id, 0)}
                                    aria-label={`Remove ${item.dish_name}`}
                                    className="p-1 rounded text-ink-tertiary hover:text-danger cursor-pointer"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                  </button>
                                )}
                              </div>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}

                  {/* Combined Totals */}
                  <div className="pt-3 border-t border-border space-y-1 text-[12.5px] tabular-nums">
                    <div className="flex justify-between text-ink-secondary">
                      <span>Subtotal</span>
                      <span>{formatCurrency(group.subtotal)}</span>
                    </div>
                    <div className="flex justify-between text-ink-secondary">
                      <span>Delivery fee</span>
                      <span>{formatCurrency(group.delivery_fee)}</span>
                    </div>
                    <div className="flex justify-between text-ink-secondary">
                      <span>Tax</span>
                      <span>{formatCurrency(group.tax)}</span>
                    </div>
                    <div className="flex justify-between text-[15px] font-medium text-ink pt-1.5 border-t border-border/70">
                      <span>Combined total</span>
                      <span>{formatCurrency(group.total)}</span>
                    </div>
                  </div>

                  {/* Host-only 4-step checkout */}
                  {group.status === "open" && (
                    group.is_host ? (
                      checkoutStep === "idle" ? (
                        <Button
                          fullWidth
                          variant="primary"
                          disabled={group.item_count === 0}
                          onClick={() => {
                            setAddrLine(profile?.address?.trim() ?? "");
                            setAddrCity(profile?.city?.trim() || group.restaurant.city);
                            setCheckoutStep("review");
                          }}
                        >
                          Review group order
                        </Button>
                      ) : (
                        <div className="rounded-lg bg-ivory/70 border border-border p-3.5 space-y-3 text-[12.5px]">
                          <div className="flex items-center justify-between">
                            <span className="font-medium text-ink">
                              {checkoutStep === "review"
                                ? "Review group order"
                                : checkoutStep === "address"
                                  ? "Confirm delivery address"
                                  : checkoutStep === "payment"
                                    ? "Select payment method"
                                    : "Final confirmation"}
                            </span>
                            <span className="text-[11px] text-ink-tertiary tabular-nums">
                              Step{" "}
                              {checkoutStep === "review"
                                ? 1
                                : checkoutStep === "address"
                                  ? 2
                                  : checkoutStep === "payment"
                                    ? 3
                                    : 4}{" "}
                              of 4
                            </span>
                          </div>

                          {checkoutStep === "review" && (
                            <div className="flex gap-2">
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => setCheckoutStep("idle")}
                              >
                                Cancel
                              </Button>
                              <Button
                                size="sm"
                                variant="primary"
                                onClick={() => setCheckoutStep("address")}
                              >
                                Continue to address
                              </Button>
                            </div>
                          )}

                          {checkoutStep === "address" && (
                            <form
                              className="space-y-2.5"
                              onSubmit={(e: FormEvent) => {
                                e.preventDefault();
                                setCheckoutStep("payment");
                              }}
                            >
                              <Input
                                label="Host delivery address"
                                value={addrLine}
                                onChange={(e) => setAddrLine(e.target.value)}
                                required
                              />
                              <Select
                                label="City"
                                value={addrCity}
                                onChange={(e) => setAddrCity(e.target.value)}
                                options={SUPPORTED_CITIES.map((c) => ({
                                  value: c,
                                  label: c,
                                }))}
                                required
                              />
                              <div className="flex gap-2">
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="secondary"
                                  onClick={() => setCheckoutStep("review")}
                                >
                                  Back
                                </Button>
                                <Button type="submit" size="sm" variant="primary">
                                  Continue to payment
                                </Button>
                              </div>
                            </form>
                          )}

                          {checkoutStep === "payment" && (
                            <div className="space-y-2.5">
                              <div className="rounded-md border border-forest/35 bg-forest-soft/70 p-2.5 flex items-center gap-2">
                                <Banknote className="h-4 w-4 text-forest shrink-0" />
                                <div>
                                  <p className="font-medium text-ink">Cash on delivery</p>
                                  <p className="text-[11px] text-ink-secondary">
                                    Pay cash / UPI at the time of delivery.
                                  </p>
                                </div>
                              </div>
                              <p className="text-[11px] text-ink-tertiary">
                                Online payments (UPI, Card, Net banking) coming soon.
                              </p>
                              <div className="flex gap-2">
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  onClick={() => setCheckoutStep("address")}
                                >
                                  Back
                                </Button>
                                <Button
                                  size="sm"
                                  variant="primary"
                                  isLoading={isCheckoutBusy}
                                  onClick={() => void handleRequestPreview()}
                                >
                                  Continue to confirmation
                                </Button>
                              </div>
                            </div>
                          )}

                          {checkoutStep === "preview" && preview && (
                            <div className="space-y-2.5">
                              <p className="text-ink-secondary">
                                Amount to pay on delivery:{" "}
                                <span className="font-medium text-ink tabular-nums">
                                  {formatCurrency(preview.total)}
                                </span>
                              </p>
                              <p className="text-[11.5px] text-ink-tertiary">
                                Delivering to {preview.delivery_address},{" "}
                                {preview.delivery_city} · Cash on delivery
                              </p>
                              <div className="flex gap-2">
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  disabled={isCheckoutBusy}
                                  onClick={() => setCheckoutStep("idle")}
                                >
                                  Cancel
                                </Button>
                                <Button
                                  size="sm"
                                  variant="primary"
                                  isLoading={isCheckoutBusy}
                                  onClick={() => void handleConfirmOrder()}
                                >
                                  {confirmStage === "high_value"
                                    ? "Confirm high-value order"
                                    : confirmStage === "budget_approval"
                                      ? "Approve & continue"
                                      : `Place group order · ${formatCurrency(preview.total)}`}
                                </Button>
                              </div>
                            </div>
                          )}
                        </div>
                      )
                    ) : (
                      <p className="text-[12px] text-ink-tertiary text-center py-1">
                        Only the host can check out this group order.
                      </p>
                    )
                  )}
                </div>
              </aside>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
