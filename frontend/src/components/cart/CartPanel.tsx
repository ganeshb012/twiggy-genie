import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Trash2,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Skeleton } from "../ui/Skeleton";
import { useCart } from "../../context/CartContext";
import { formatCurrency } from "../../lib/apiClient";
import { getDishImage } from "../../lib/imageAssets";

function CartItemThumbnail({
  dishName,
  vegType,
  cuisine,
}: {
  dishName: string;
  vegType: string;
  cuisine?: string;
}) {
  const [failed, setFailed] = useState(false);
  const resolved = getDishImage(dishName, vegType, cuisine);
  if (!resolved || failed) {
    return (
      <div
        className="h-10 w-10 rounded-md bg-ivory border border-border flex items-center justify-center text-ink-tertiary shrink-0"
        aria-hidden="true"
      >
        <UtensilsCrossed className="h-3.5 w-3.5" strokeWidth={1.5} />
      </div>
    );
  }
  return (
    <img
      src={resolved.src}
      alt={resolved.alt}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className="h-10 w-10 rounded-md object-cover border border-border bg-ivory shrink-0"
    />
  );
}

export type ActiveCheckoutStep =
  | "review"
  | "address"
  | "payment"
  | "preview"
  | "placed"
  | null;

interface CartPanelProps {
  onCloseMobile?: () => void;
  onReviewOrder?: () => void;
  activeCheckoutStep?: ActiveCheckoutStep;
}

function getCheckoutStepLabel(step: Exclude<ActiveCheckoutStep, null | "placed">): string {
  if (step === "address") return "Step 2 of 4 · Confirm delivery address";
  if (step === "payment") return "Step 3 of 4 · Select payment method";
  if (step === "preview") return "Step 4 of 4 · Final order confirmation";
  return "Step 1 of 4 · Review your order";
}

function getDietShortLabel(vegType: string, jainFriendly: boolean): string {
  if (jainFriendly) return "Jain";
  if (vegType === "veg") return "Veg";
  if (vegType === "egg") return "Egg";
  return "Non-veg";
}

function formatDietName(diet: string): string {
  if (diet === "veg") return "Veg";
  if (diet === "jain") return "Jain";
  if (diet === "eggetarian") return "Eggetarian";
  return "Non-veg";
}

export function CartPanel({
  onCloseMobile,
  onReviewOrder,
  activeCheckoutStep = null,
}: CartPanelProps) {
  const {
    cart,
    itemCount,
    isLoading,
    isClearing,
    isApprovingBudget,
    error,
    pendingBudgetApproval,
    budgetApprovedNotice,
    clearError,
    dismissBudgetApproval,
    approveBudgetIncrease,
    isDishPending,
    updateItemQuantity,
    removeItem,
    clearCart,
    refreshCart,
  } = useCart();

  const [confirmClear, setConfirmClear] = useState(false);

  const items = cart?.items ?? [];
  const hasItems = items.length > 0;
  const restaurant = cart?.restaurant ?? null;
  const budget = cart?.budget ?? null;

  // Determine active over-budget warning (either staged explicit cap OR active default profile cap)
  const activeBudgetWarning = (() => {
    if (pendingBudgetApproval) {
      return {
        budgetLimit: pendingBudgetApproval.budgetLimit,
        originalProfileBudget: pendingBudgetApproval.originalProfileBudget,
        extraAmount: pendingBudgetApproval.extraAmount,
        dishName: pendingBudgetApproval.dishName,
        isStagedExplicit: true,
      };
    }
    if (
      hasItems &&
      cart &&
      budget &&
      budget.requires_budget_override_approval &&
      !budget.budget_override_approved
    ) {
      const cap = Number(budget.default_profile_budget ?? budget.applicable_budget);
      const total = Number(cart.total);
      if (Number.isFinite(cap) && Number.isFinite(total) && total > cap) {
        return {
          budgetLimit: cap,
          originalProfileBudget:
            budget.default_profile_budget !== null
              ? Number(budget.default_profile_budget)
              : null,
          extraAmount: Math.round((total - cap + Number.EPSILON) * 100) / 100,
          dishName: undefined as string | undefined,
          isStagedExplicit: false,
        };
      }
    }
    return null;
  })();

  const showBudgetApproved =
    Boolean(budgetApprovedNotice) ||
    Boolean(
      hasItems &&
        budget?.budget_override_approved &&
        budget.default_profile_budget !== null &&
        Number(cart?.total ?? 0) > Number(budget.default_profile_budget)
    );

  const handleConfirmClear = async () => {
    const ok = await clearCart();
    if (ok) {
      setConfirmClear(false);
    }
  };

  return (
    <div className="flex flex-col h-full bg-canvas border-l border-border min-w-0">
      {/* Header */}
      <div className="h-14 px-4 flex items-center justify-between border-b border-border shrink-0 gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <ShoppingBag
            className="h-4 w-4 text-forest shrink-0"
            strokeWidth={1.7}
            aria-hidden="true"
          />
          <h2 className="text-[13.5px] font-medium text-ink truncate">
            Order summary
          </h2>
          {itemCount > 0 && (
            <span className="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded bg-forest-soft text-forest text-[11px] font-medium tabular-nums shrink-0">
              {itemCount}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {hasItems && !confirmClear && (
            <button
              type="button"
              disabled={isClearing}
              onClick={() => setConfirmClear(true)}
              className="text-[12px] text-ink-tertiary hover:text-danger px-2 py-1 rounded cursor-pointer disabled:opacity-50"
            >
              Clear
            </button>
          )}
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              className="xl:hidden p-1.5 rounded-md text-ink-secondary hover:bg-ivory hover:text-ink cursor-pointer"
              aria-label="Close order summary"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {/* Inline clear confirmation */}
      {confirmClear && hasItems && (
        <div className="px-4 py-2.5 bg-danger-soft border-b border-danger-border flex items-center justify-between gap-2 text-[12px]">
          <span className="text-danger font-medium">Clear all items?</span>
          <div className="flex items-center gap-1.5 shrink-0">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={isClearing}
              onClick={() => setConfirmClear(false)}
              className="h-7 px-2 text-[12px]"
            >
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              variant="danger"
              isLoading={isClearing}
              onClick={() => void handleConfirmClear()}
              className="h-7 px-2 text-[12px]"
            >
              Clear
            </Button>
          </div>
        </div>
      )}

      {/* Body */}
      <div className="flex-1 min-h-0 overflow-y-auto px-4 py-3.5 space-y-3.5">
        {error && (
          <Alert variant="error" className="text-[12px] leading-4">
            <div className="flex items-start justify-between gap-2">
              <span className="min-w-0 break-words">{error.message}</span>
              <button
                type="button"
                onClick={clearError}
                aria-label="Dismiss error"
                className="text-danger/70 hover:text-danger shrink-0 cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            {error.code === "LOAD_ERROR" && (
              <button
                type="button"
                onClick={() => void refreshCart()}
                className="mt-1.5 underline underline-offset-2 font-medium cursor-pointer"
              >
                Retry
              </button>
            )}
          </Alert>
        )}

        {isLoading && !cart && (
          <div className="space-y-3 py-2" aria-label="Loading cart">
            <Skeleton className="h-5 w-40" />
            <Skeleton className="h-16 w-full rounded-lg" />
            <Skeleton className="h-16 w-full rounded-lg" />
          </div>
        )}

        {/* Staged budget warning when cart has no items yet */}
        {!hasItems && activeBudgetWarning && (
          <div
            role="alert"
            className="rounded-lg bg-warning-soft border border-warning-border p-3.5 space-y-2.5 text-[12.5px]"
          >
            <div className="space-y-1">
              <p className="font-medium text-warning leading-5">
                You&apos;re {formatCurrency(activeBudgetWarning.extraAmount)} over your budget.
              </p>
              <p className="text-ink-secondary leading-5">
                Your selected items exceed your{" "}
                <span className="font-medium text-ink tabular-nums">
                  {formatCurrency(activeBudgetWarning.budgetLimit)}
                </span>{" "}
                budget. Would you like to continue with{" "}
                <span className="font-medium text-ink tabular-nums">
                  {formatCurrency(activeBudgetWarning.extraAmount)}
                </span>{" "}
                extra or adjust your cart?
              </p>
            </div>
            <div className="flex flex-col gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="primary"
                fullWidth
                isLoading={isApprovingBudget}
                disabled={isClearing}
                onClick={() => void approveBudgetIncrease()}
              >
                Approve {formatCurrency(activeBudgetWarning.extraAmount)} extra
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                fullWidth
                disabled={isApprovingBudget}
                onClick={dismissBudgetApproval}
              >
                Adjust cart
              </Button>
            </div>
          </div>
        )}

        {!isLoading && !hasItems && !activeBudgetWarning && (
          <div className="flex flex-col items-center justify-center text-center py-12 px-2">
            <div className="h-10 w-10 rounded-md bg-ivory border border-border flex items-center justify-center text-ink-tertiary mb-3">
              <ShoppingBag className="h-4 w-4" strokeWidth={1.6} aria-hidden="true" />
            </div>
            <p className="text-[13.5px] font-medium text-ink mb-1">
              Your cart is empty
            </p>
            <p className="text-[12.5px] text-ink-tertiary leading-5 max-w-[210px]">
              Add dishes from any menu card or ask Twiggy Genie to build your meal.
            </p>
          </div>
        )}

        {hasItems && (
          <>
            {/* Restaurant info */}
            {restaurant && (
              <div className="pb-2.5 border-b border-border space-y-0.5 min-w-0">
                <div className="flex items-start justify-between gap-2 min-w-0">
                  <p className="text-[13.5px] font-medium text-ink truncate">
                    {restaurant.name}
                  </p>
                  {!restaurant.is_open && (
                    <span className="shrink-0 px-1.5 py-0.5 rounded bg-danger-soft border border-danger-border text-[10.5px] font-medium text-danger">
                      Closed
                    </span>
                  )}
                </div>
                <p className="text-[12px] text-ink-tertiary truncate">
                  {restaurant.cuisine} · {restaurant.city}
                </p>
              </div>
            )}

            {/* Dietary & allergen safeguard summary */}
            {cart && (
              <div className="flex items-center gap-1.5 text-[11.5px] text-ink-secondary">
                <ShieldCheck
                  className="h-3.5 w-3.5 text-forest shrink-0"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <span className="truncate">
                  {formatDietName(cart.applied_diet)}
                  {cart.applied_excluded_allergens.length > 0
                    ? ` · No ${cart.applied_excluded_allergens.join(", ")}`
                    : ""}
                </span>
              </div>
            )}

            {/* Guardrail / validation warnings */}
            {cart && !cart.guardrail_valid && cart.validation_issues.length > 0 && (
              <Alert variant="error" className="text-[12px] leading-4">
                <ul className="space-y-1">
                  {cart.validation_issues.map((issue, idx) => (
                    <li key={`${issue.dish_id}-${issue.error_code}-${idx}`}>
                      {issue.message}
                    </li>
                  ))}
                </ul>
              </Alert>
            )}

            {/* Budget warnings & interactive order-only approval */}
            {activeBudgetWarning && (
              <div
                role="alert"
                className="rounded-lg bg-warning-soft border border-warning-border p-3.5 space-y-2.5 text-[12.5px]"
              >
                <div className="space-y-1">
                  <p className="font-medium text-warning leading-5">
                    You&apos;re {formatCurrency(activeBudgetWarning.extraAmount)} over your budget.
                  </p>
                  <p className="text-ink-secondary leading-5">
                    Your selected items exceed your{" "}
                    <span className="font-medium text-ink tabular-nums">
                      {formatCurrency(activeBudgetWarning.budgetLimit)}
                    </span>{" "}
                    budget. Would you like to continue with{" "}
                    <span className="font-medium text-ink tabular-nums">
                      {formatCurrency(activeBudgetWarning.extraAmount)}
                    </span>{" "}
                    extra or adjust your cart?
                  </p>
                </div>
                <div className="flex flex-col gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    variant="primary"
                    fullWidth
                    isLoading={isApprovingBudget}
                    disabled={isClearing}
                    onClick={() => void approveBudgetIncrease()}
                  >
                    Approve {formatCurrency(activeBudgetWarning.extraAmount)} extra
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    fullWidth
                    disabled={isApprovingBudget}
                    onClick={dismissBudgetApproval}
                  >
                    Adjust cart
                  </Button>
                </div>
              </div>
            )}

            {/* Green budget increase approved notice */}
            {!activeBudgetWarning && showBudgetApproved && (
              <div
                role="status"
                className="flex items-center gap-2 px-3 py-2 rounded-md bg-forest-soft border border-forest/25 text-[12px] text-forest font-medium"
              >
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>Budget increase approved</span>
              </div>
            )}

            {/* High-value notice */}
            {cart?.requires_additional_confirmation && (
              <div className="flex items-start gap-2 px-3 py-2 rounded-md bg-ivory border border-border text-[11.5px] text-ink-secondary leading-4">
                <AlertTriangle
                  className="h-3.5 w-3.5 text-warning shrink-0 mt-0.5"
                  aria-hidden="true"
                />
                <span>
                  Orders above {formatCurrency(cart.confirmation_threshold)} require
                  extra confirmation during checkout.
                </span>
              </div>
            )}

            {/* Cart items */}
            <ul className="divide-y divide-border" aria-label="Cart items">
              {items.map((item) => {
                const pending = isDishPending(item.dish_id);
                return (
                  <li key={item.dish_id} className="py-3 first:pt-1 last:pb-1 space-y-2 min-w-0">
                    <div className="flex items-start gap-2.5 min-w-0">
                      <CartItemThumbnail
                        dishName={item.dish_name}
                        vegType={item.veg_type}
                        cuisine={restaurant?.cuisine}
                      />
                      <div className="flex-1 flex items-start justify-between gap-2 min-w-0">
                        <div className="min-w-0">
                          <p className="text-[13px] font-medium text-ink leading-5 break-words">
                            {item.dish_name}
                          </p>
                          <p className="text-[11.5px] text-ink-tertiary tabular-nums">
                            {getDietShortLabel(item.veg_type, item.jain_friendly)} ·{" "}
                            {formatCurrency(item.unit_price)} each
                          </p>
                        </div>
                        <span className="text-[13px] font-medium text-ink tabular-nums shrink-0">
                          {formatCurrency(item.line_total)}
                        </span>
                      </div>
                    </div>

                    {!item.guardrail_valid && item.guardrail_message && (
                      <p className="text-[11.5px] text-danger leading-4">
                        {item.guardrail_message}
                      </p>
                    )}

                    <div className="flex items-center justify-between gap-2">
                      <div
                        className="inline-flex items-center border border-border rounded-md bg-surface overflow-hidden"
                        role="group"
                        aria-label={`Quantity controls for ${item.dish_name}`}
                      >
                        <button
                          type="button"
                          disabled={pending || isClearing}
                          onClick={() => {
                            if (item.quantity <= 1) {
                              void removeItem(item.dish_id);
                            } else {
                              void updateItemQuantity(item.dish_id, item.quantity - 1);
                            }
                          }}
                          aria-label={`Decrease quantity of ${item.dish_name}`}
                          className="h-7 w-7 inline-flex items-center justify-center text-ink-secondary hover:bg-ivory hover:text-ink disabled:opacity-50 cursor-pointer"
                        >
                          <Minus className="h-3 w-3" aria-hidden="true" />
                        </button>
                        <span className="min-w-[26px] text-center text-[12.5px] font-medium text-ink tabular-nums px-1">
                          {pending ? (
                            <Loader2
                              className="h-3 w-3 animate-spin mx-auto text-forest"
                              aria-label="Updating"
                            />
                          ) : (
                            item.quantity
                          )}
                        </span>
                        <button
                          type="button"
                          disabled={pending || isClearing || item.quantity >= 20}
                          onClick={() =>
                            void updateItemQuantity(item.dish_id, item.quantity + 1)
                          }
                          aria-label={`Increase quantity of ${item.dish_name}`}
                          className="h-7 w-7 inline-flex items-center justify-center text-ink-secondary hover:bg-ivory hover:text-ink disabled:opacity-50 cursor-pointer"
                        >
                          <Plus className="h-3 w-3" aria-hidden="true" />
                        </button>
                      </div>

                      <button
                        type="button"
                        disabled={pending || isClearing}
                        onClick={() => void removeItem(item.dish_id)}
                        aria-label={`Remove ${item.dish_name}`}
                        className="p-1.5 rounded text-ink-tertiary hover:text-danger hover:bg-danger-soft disabled:opacity-50 cursor-pointer"
                      >
                        <Trash2 className="h-3.5 w-3.5" strokeWidth={1.6} aria-hidden="true" />
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>

      {/* Totals footer */}
      {hasItems && cart && (
        <div className="border-t border-border px-4 py-3.5 bg-ivory/40 space-y-2 shrink-0 text-[12.5px]">
          {cart.estimated_eta_minutes !== null && (
            <div className="flex items-center justify-between text-ink-secondary pb-1.5 border-b border-border/70">
              <span className="inline-flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 text-forest" strokeWidth={1.6} aria-hidden="true" />
                Estimated delivery
              </span>
              <span className="font-medium text-ink tabular-nums">
                {cart.estimated_eta_minutes} min
              </span>
            </div>
          )}

          <div className="space-y-1 tabular-nums">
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

          {activeCheckoutStep && activeCheckoutStep !== "placed" ? (
            <div
              role="status"
              aria-live="polite"
              className="mt-1.5 rounded-md bg-forest-soft border border-forest/25 px-3 py-2.5 space-y-0.5 select-none"
            >
              <p className="text-[12.5px] font-medium text-forest flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                Checkout in progress
              </p>
              <p className="text-[11.5px] text-forest/85 tabular-nums pl-5">
                {getCheckoutStepLabel(activeCheckoutStep)}
              </p>
            </div>
          ) : onReviewOrder ? (
            <Button
              type="button"
              variant="primary"
              fullWidth
              size="md"
              disabled={
                Boolean(activeBudgetWarning) ||
                !cart.guardrail_valid ||
                isClearing ||
                isApprovingBudget
              }
              onClick={() => {
                onCloseMobile?.();
                onReviewOrder();
              }}
              className="mt-1.5"
            >
              Review order
            </Button>
          ) : (
            <p className="text-[11.5px] text-ink-tertiary leading-4 pt-1">
              To review and place this order, ask Twiggy Genie to preview your order.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
