import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  Check,
  CheckCircle2,
  Clock,
  Copy,
  MapPin,
  ShieldAlert,
  ShieldCheck,
  ShoppingBag,
} from "lucide-react";
import { formatShortOrderRef } from "../chat/ConfirmationNotice";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Input } from "../ui/Input";
import { Select } from "../ui/Select";
import { useAuth } from "../../context/AuthContext";
import { useCart } from "../../context/CartContext";
import { api, ApiError, formatCurrency } from "../../lib/apiClient";
import { SUPPORTED_CITIES } from "../../types/api";
import type {
  CheckoutPreviewResponse,
  ConfirmationStage,
  DeliveryAddressInput,
  PlacedOrderSummary,
} from "../../types/checkout";

export type CheckoutStep = "review" | "address" | "preview" | "placed";

interface CheckoutFlowCardProps {
  conversationId: string;
  onClose: () => void;
  onStepChange?: (step: CheckoutStep) => void;
  onOrderPlaced?: (order: PlacedOrderSummary) => void;
}

export function CheckoutFlowCard({
  conversationId,
  onClose,
  onStepChange,
  onOrderPlaced,
}: CheckoutFlowCardProps) {
  const { profile } = useAuth();
  const { cart, pendingBudgetApproval, refreshCart } = useCart();

  const savedAddressText = profile?.address?.trim() ?? "";
  const savedCity = profile?.city?.trim() || "Pune";
  const hasSavedAddress = savedAddressText.length >= 3;

  const [step, setStep] = useState<CheckoutStep>("review");
  const [addressMode, setAddressMode] = useState<"saved" | "edit" | "new">(
    hasSavedAddress ? "saved" : "new"
  );
  const [addrLine, setAddrLine] = useState(savedAddressText);
  const [addrCity, setAddrCity] = useState(savedCity);
  const [selectedOverride, setSelectedOverride] = useState<DeliveryAddressInput | null>(null);

  const [preview, setPreview] = useState<CheckoutPreviewResponse | null>(null);
  const [stage, setStage] = useState<ConfirmationStage>("initial");
  const [placedOrder, setPlacedOrder] = useState<PlacedOrderSummary | null>(null);
  const [copiedId, setCopiedId] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cartChangedNotice, setCartChangedNotice] = useState<string | null>(null);
  const previewCartVersionRef = useRef<number | null>(null);

  useEffect(() => {
    onStepChange?.(step);
  }, [step, onStepChange]);

  // If cart becomes empty while checkout is open (and not placed), close cleanly.
  useEffect(() => {
    if (step !== "placed" && cart && cart.items.length === 0) {
      previewCartVersionRef.current = null;
      onClose();
    }
  }, [cart, step, onClose]);

  // If the cart changes while viewing Step 3 preview, invalidate the stale preview.
  useEffect(() => {
    if (
      step !== "preview" ||
      isBusy ||
      !cart ||
      previewCartVersionRef.current === null
    ) {
      return;
    }
    if (cart.cart_version !== previewCartVersionRef.current) {
      previewCartVersionRef.current = null;
      setPreview(null);
      setStage("initial");
      setCartChangedNotice(
        "Your cart changed during checkout. Please review your updated order before confirming."
      );
      setStep("review");
      void api.checkout.cancel(conversationId).catch(() => {});
    }
  }, [cart, step, isBusy, conversationId]);

  const hasUnresolvedBudget =
    Boolean(pendingBudgetApproval) ||
    Boolean(cart?.budget.requires_budget_override_approval && !cart.budget.budget_override_approved);

  const handleRequestPreview = async (override: DeliveryAddressInput | null) => {
    setError(null);
    setCartChangedNotice(null);
    setIsBusy(true);
    try {
      const resp = await api.checkout.preview({
        conversation_id: conversationId,
        delivery_address: override,
      });
      setSelectedOverride(override);
      previewCartVersionRef.current = cart?.cart_version ?? null;
      setPreview(resp);
      setStage(resp.stage);
      setStep("preview");
    } catch (err: unknown) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not prepare order preview. Please check your cart and address."
      );
    } finally {
      setIsBusy(false);
    }
  };

  const handleAddressFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = addrLine.trim();
    if (trimmed.length < 3) {
      setError("Please enter a delivery address (at least 3 characters).");
      return;
    }
    void handleRequestPreview({ address: trimmed, city: addrCity.trim() });
  };

  const handleConfirm = async () => {
    if (isBusy) return;
    setError(null);
    setIsBusy(true);
    try {
      const resp = await api.checkout.confirm({
        conversation_id: conversationId,
        stage,
      });
      if (resp.order_placed && resp.order) {
        setPlacedOrder(resp.order);
        setStep("placed");
        void refreshCart(conversationId);
        onOrderPlaced?.(resp.order);
      } else if (resp.stage) {
        setStage(resp.stage);
        setPreview((prev) =>
          prev
            ? {
                ...prev,
                stage: resp.stage!,
                requires_budget_approval: resp.requires_budget_approval,
                requires_additional_confirmation: resp.requires_additional_confirmation,
                budget_message: resp.message,
              }
            : prev
        );
      }
    } catch (err: unknown) {
      const message =
        err instanceof ApiError
          ? err.message
          : "Could not confirm your order. Please verify your cart before retrying.";
      setError(message);
      if (
        err instanceof ApiError &&
        (err.code === "CONFIRMATION_STALE" || err.code === "CONFIRMATION_EXPIRED")
      ) {
        setStep("review");
        setPreview(null);
        void refreshCart(conversationId);
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleCancel = async () => {
    setError(null);
    try {
      await api.checkout.cancel(conversationId);
    } catch {
      // Safe best-effort cancel
    }
    onClose();
  };

  if (step === "placed" && placedOrder) {
    return (
      <section
        aria-label="Order placed"
        className="rounded-xl bg-forest-soft border border-forest/25 p-5 space-y-3 max-w-[540px]"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0">
            <CheckCircle2 className="h-5 w-5 text-forest shrink-0 mt-0.5" aria-hidden="true" />
            <div className="space-y-1 min-w-0">
              <h3 className="text-[15px] font-medium text-forest">
                Order placed successfully
              </h3>
              <p className="text-[13px] text-ink-secondary">
                Order{" "}
                <span className="font-medium text-ink tabular-nums" title={placedOrder.order_id}>
                  {formatShortOrderRef(placedOrder.order_id)}
                </span>{" "}
                ·{" "}
                <span className="tabular-nums font-medium text-ink">
                  {formatCurrency(placedOrder.total)}
                </span>{" "}
                · ETA {placedOrder.estimated_eta_minutes} min
              </p>
              <p className="text-[12.5px] text-ink-tertiary">
                Delivering to: {placedOrder.delivery_address.address},{" "}
                {placedOrder.delivery_address.city}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              void navigator.clipboard?.writeText(placedOrder.order_id).catch(() => {});
              setCopiedId(true);
              window.setTimeout(() => setCopiedId(false), 1500);
            }}
            aria-label="Copy full order ID"
            className="inline-flex items-center gap-1 px-2 py-1 rounded border border-forest/25 bg-canvas text-[11.5px] font-medium text-forest hover:bg-white shrink-0 cursor-pointer"
          >
            {copiedId ? (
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
        <div className="flex justify-end">
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Done
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section
      aria-label="Checkout"
      className="rounded-xl bg-surface border border-border p-4 sm:p-5 space-y-4 max-w-[560px] shadow-subtle"
    >
      {/* Header */}
      <div className="flex items-center justify-between gap-2 pb-3 border-b border-border">
        <div className="flex items-center gap-2 min-w-0">
          {step === "address" ? (
            <MapPin className="h-4 w-4 text-forest shrink-0" strokeWidth={1.7} aria-hidden="true" />
          ) : step === "preview" ? (
            <ShieldCheck className="h-4 w-4 text-forest shrink-0" strokeWidth={1.7} aria-hidden="true" />
          ) : (
            <ShoppingBag className="h-4 w-4 text-forest shrink-0" strokeWidth={1.7} aria-hidden="true" />
          )}
          <h3 className="text-[14.5px] font-medium text-ink truncate">
            {step === "review"
              ? "Review your order"
              : step === "address"
                ? "Confirm delivery address"
                : "Final order confirmation"}
          </h3>
        </div>
        <span className="text-[11.5px] text-ink-tertiary tabular-nums shrink-0">
          Step {step === "review" ? 1 : step === "address" ? 2 : 3} of 3
        </span>
      </div>

      {error && <Alert variant="error">{error}</Alert>}
      {cartChangedNotice && step === "review" && (
        <Alert variant="warning">{cartChangedNotice}</Alert>
      )}

      {/* STEP 1: CART REVIEW */}
      {step === "review" && cart && (
        <div className="space-y-3.5">
          {cart.restaurant && (
            <p className="text-[13px] font-medium text-ink">
              {cart.restaurant.name}{" "}
              <span className="font-normal text-ink-tertiary">
                · {cart.restaurant.city}
              </span>
            </p>
          )}

          <ul className="divide-y divide-border text-[13px]">
            {cart.items.map((item) => (
              <li
                key={item.dish_id}
                className="py-2 flex items-center justify-between gap-3"
              >
                <span className="text-ink min-w-0 truncate">
                  {item.quantity} × {item.dish_name}
                </span>
                <span className="text-ink font-medium tabular-nums shrink-0">
                  {formatCurrency(item.line_total)}
                </span>
              </li>
            ))}
          </ul>

          <div className="space-y-1 pt-2 border-t border-border text-[12.5px] tabular-nums">
            <div className="flex justify-between text-ink-secondary">
              <span>Subtotal</span>
              <span>{formatCurrency(cart.subtotal)}</span>
            </div>
            <div className="flex justify-between text-ink-secondary">
              <span>Delivery fee</span>
              <span>{formatCurrency(cart.delivery_fee)}</span>
            </div>
            <div className="flex justify-between text-ink-secondary">
              <span>Tax</span>
              <span>{formatCurrency(cart.tax)}</span>
            </div>
            <div className="flex justify-between text-[14px] font-medium text-ink pt-1.5 border-t border-border/70">
              <span>Total</span>
              <span>{formatCurrency(cart.total)}</span>
            </div>
          </div>

          {cart.estimated_eta_minutes !== null && (
            <p className="text-[12.5px] text-ink-secondary inline-flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 text-forest" strokeWidth={1.6} aria-hidden="true" />
              Estimated delivery: {cart.estimated_eta_minutes} min
            </p>
          )}

          {hasUnresolvedBudget && (
            <Alert variant="warning">
              Please approve the extra budget amount or adjust your cart before
              proceeding to checkout.
            </Alert>
          )}

          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 pt-1">
            <Button type="button" variant="secondary" size="sm" onClick={onClose}>
              Adjust cart
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={cart.items.length === 0 || hasUnresolvedBudget || !cart.guardrail_valid}
              onClick={() => {
                setError(null);
                setCartChangedNotice(null);
                setAddressMode(hasSavedAddress ? "saved" : "new");
                setStep("address");
              }}
            >
              Continue to delivery address
            </Button>
          </div>
        </div>
      )}

      {/* STEP 2: DELIVERY ADDRESS CONFIRMATION */}
      {step === "address" && (
        <div className="space-y-4">
          {addressMode === "saved" && hasSavedAddress ? (
            <div className="space-y-3.5">
              <div className="rounded-lg bg-ivory/70 border border-border p-3.5 space-y-1">
                <p className="text-[11.5px] font-medium uppercase tracking-[0.04em] text-ink-tertiary">
                  Saved profile address
                </p>
                <p className="text-[13.5px] font-medium text-ink">
                  {savedAddressText}
                </p>
                <p className="text-[12.5px] text-ink-secondary">{savedCity}</p>
              </div>

              <div className="flex flex-col sm:flex-row gap-2">
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  isLoading={isBusy}
                  onClick={() => void handleRequestPreview(null)}
                >
                  Continue with this address
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={isBusy}
                  onClick={() => {
                    setAddrLine(savedAddressText);
                    setAddrCity(savedCity);
                    setError(null);
                    setAddressMode("edit");
                  }}
                >
                  Edit address
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={isBusy}
                  onClick={() => {
                    setAddrLine("");
                    setAddrCity(savedCity);
                    setError(null);
                    setAddressMode("new");
                  }}
                >
                  Add new address
                </Button>
              </div>
            </div>
          ) : (
            <form onSubmit={handleAddressFormSubmit} className="space-y-3.5">
              {!hasSavedAddress && (
                <p className="text-[13px] text-ink-secondary">
                  No delivery address is saved on your profile. Enter one for this
                  order below.
                </p>
              )}
              <Input
                label="Delivery address (for this order only)"
                name="checkout_address"
                autoComplete="street-address"
                placeholder="Flat, building, street, area"
                value={addrLine}
                onChange={(e) => setAddrLine(e.target.value)}
                required
              />
              <Select
                label="City"
                name="checkout_city"
                value={addrCity}
                onChange={(e) => setAddrCity(e.target.value)}
                options={SUPPORTED_CITIES.map((c) => ({ value: c, label: c }))}
                required
              />
              <p className="text-[11.5px] text-ink-tertiary">
                Using an order-specific address will not overwrite your saved profile
                address.
              </p>
              <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
                {hasSavedAddress && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={isBusy}
                    onClick={() => {
                      setError(null);
                      setAddressMode("saved");
                    }}
                  >
                    Use saved address
                  </Button>
                )}
                <Button type="submit" variant="primary" size="sm" isLoading={isBusy}>
                  Review final preview
                </Button>
              </div>
            </form>
          )}
        </div>
      )}

      {/* STEP 3: FINAL ORDER CONFIRMATION */}
      {step === "preview" && preview && (
        <div className="space-y-3.5">
          <div className="space-y-1">
            <p className="text-[13.5px] font-medium text-ink">
              {preview.restaurant_name}
            </p>
            <p className="text-[12.5px] text-ink-secondary inline-flex items-center gap-1.5">
              <MapPin className="h-3.5 w-3.5 text-ink-tertiary shrink-0" aria-hidden="true" />
              <span>
                {preview.delivery_address.address}, {preview.delivery_address.city}
                {selectedOverride ? " (order-specific)" : ""}
              </span>
            </p>
          </div>

          <ul className="divide-y divide-border text-[13px]">
            {preview.items.map((item) => (
              <li key={item.dish_id} className="py-1.5 flex justify-between gap-2">
                <span className="text-ink truncate">
                  {item.quantity} × {item.dish_name}
                </span>
                <span className="font-medium text-ink tabular-nums shrink-0">
                  {formatCurrency(item.line_total)}
                </span>
              </li>
            ))}
          </ul>

          <div className="space-y-1 pt-2 border-t border-border text-[12.5px] tabular-nums">
            <div className="flex justify-between text-ink-secondary">
              <span>Subtotal</span>
              <span>{formatCurrency(preview.subtotal)}</span>
            </div>
            <div className="flex justify-between text-ink-secondary">
              <span>Delivery fee</span>
              <span>{formatCurrency(preview.delivery_fee)}</span>
            </div>
            <div className="flex justify-between text-ink-secondary">
              <span>Tax</span>
              <span>{formatCurrency(preview.tax)}</span>
            </div>
            <div className="flex justify-between text-[14.5px] font-medium text-ink pt-1.5 border-t border-border/70">
              <span>Final total</span>
              <span>{formatCurrency(preview.total)}</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-ink-secondary">
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3.5 w-3.5 text-forest" strokeWidth={1.6} aria-hidden="true" />
              ETA {preview.estimated_eta_minutes} min
            </span>
            {preview.budget_override_approved && (
              <span className="text-forest font-medium">
                Budget increase approved
              </span>
            )}
          </div>

          {stage === "high_value" && (
            <Alert variant="warning" title="Additional confirmation required">
              This order exceeds ₹2,000. Please confirm once more to place it.
            </Alert>
          )}
          {stage === "budget_approval" && (
            <Alert variant="warning" title="Budget confirmation required">
              {preview.budget_message ||
                "This order exceeds your default profile budget. Confirm explicitly to continue."}
            </Alert>
          )}

          <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-between gap-2 pt-2 border-t border-border">
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={isBusy}
                onClick={() => void handleCancel()}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={isBusy}
                onClick={() => void handleCancel()}
              >
                Edit cart
              </Button>
            </div>
            <Button
              type="button"
              variant="primary"
              size="sm"
              isLoading={isBusy}
              onClick={() => void handleConfirm()}
            >
              {stage === "high_value"
                ? "Confirm high-value order"
                : stage === "budget_approval"
                  ? "Approve & continue"
                  : `Place order · ${formatCurrency(preview.total)}`}
            </Button>
          </div>

          <p className="text-[11px] text-ink-tertiary inline-flex items-center gap-1">
            <ShieldAlert className="h-3 w-3 shrink-0" aria-hidden="true" />
            Simulated payment only. No real charge is made.
          </p>
        </div>
      )}
    </section>
  );
}
