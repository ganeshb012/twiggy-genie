import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { Button } from "../ui/Button";
import { useCart } from "../../context/CartContext";
import { formatCurrency } from "../../lib/apiClient";

/**
 * Inline conversational budget approval card.
 * Shares the exact single source of truth from CartContext with CartPanel so
 * approvals can never duplicate or drift out of sync.
 */
export function InlineBudgetApprovalCard() {
  const {
    cart,
    pendingBudgetApproval,
    budgetApprovedNotice,
    isApprovingBudget,
    isClearing,
    approveBudgetIncrease,
    dismissBudgetApproval,
  } = useCart();

  const warning = (() => {
    if (pendingBudgetApproval) {
      return {
        budgetLimit: pendingBudgetApproval.budgetLimit,
        originalProfileBudget: pendingBudgetApproval.originalProfileBudget,
        proposedTotal: pendingBudgetApproval.projectedTotal,
        extraAmount: pendingBudgetApproval.extraAmount,
        dishName: pendingBudgetApproval.dishName,
      };
    }
    const budget = cart?.budget;
    if (
      cart &&
      cart.items.length > 0 &&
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
          proposedTotal: total,
          extraAmount: Math.round((total - cap + Number.EPSILON) * 100) / 100,
          dishName: undefined as string | undefined,
        };
      }
    }
    return null;
  })();

  if (!warning) {
    if (!budgetApprovedNotice) return null;
    if (!cart || cart.items.length === 0) return null;
    return (
      <div
        role="status"
        className="rounded-lg bg-forest-soft border border-forest/25 px-4 py-3 flex items-center gap-2.5 text-[13px] text-forest font-medium max-w-[520px]"
      >
        <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>Budget increase approved for this order.</span>
      </div>
    );
  }

  const hasSeparateSavedBudget =
    warning.originalProfileBudget !== null &&
    Math.abs(warning.originalProfileBudget - warning.budgetLimit) > 0.009;

  return (
    <section
      role="alert"
      aria-label="Budget approval required"
      className="rounded-xl bg-warning-soft border border-warning-border p-4 space-y-3.5 max-w-[540px]"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle
          className="h-4 w-4 text-warning shrink-0 mt-0.5"
          aria-hidden="true"
        />
        <div className="space-y-1 min-w-0">
          <h3 className="text-[14px] font-medium text-warning leading-5">
            You&apos;re {formatCurrency(warning.extraAmount)} over your budget.
          </h3>
          <p className="text-[13px] text-ink-secondary leading-5">
            {warning.dishName ? (
              <>
                Adding <span className="font-medium text-ink">{warning.dishName}</span>{" "}
                brings your order to{" "}
                <span className="font-medium text-ink tabular-nums">
                  {formatCurrency(warning.proposedTotal)}
                </span>
                .{" "}
              </>
            ) : (
              "Approve this order-specific increase to continue, or adjust your cart. "
            )}
            Your saved profile budget will not change.
          </p>
        </div>
      </div>

      <dl
        className={`grid gap-2 rounded-lg bg-canvas/80 border border-warning-border/70 p-2.5 text-[12px] tabular-nums ${
          hasSeparateSavedBudget ? "grid-cols-2 sm:grid-cols-4" : "grid-cols-3"
        }`}
      >
        {hasSeparateSavedBudget && warning.originalProfileBudget !== null && (
          <div>
            <dt className="text-ink-tertiary">Saved budget</dt>
            <dd className="font-medium text-ink mt-0.5">
              {formatCurrency(warning.originalProfileBudget)}
            </dd>
          </div>
        )}
        <div>
          <dt className="text-ink-tertiary">
            {hasSeparateSavedBudget ? "Approved limit" : "Budget"}
          </dt>
          <dd className="font-medium text-ink mt-0.5">
            {formatCurrency(warning.budgetLimit)}
          </dd>
        </div>
        <div>
          <dt className="text-ink-tertiary">Proposed</dt>
          <dd className="font-medium text-ink mt-0.5">
            {formatCurrency(warning.proposedTotal)}
          </dd>
        </div>
        <div>
          <dt className="text-ink-tertiary">Extra needed</dt>
          <dd className="font-medium text-warning mt-0.5">
            +{formatCurrency(warning.extraAmount)}
          </dd>
        </div>
      </dl>

      <div className="flex flex-col sm:flex-row gap-2">
        <Button
          type="button"
          size="sm"
          variant="primary"
          isLoading={isApprovingBudget}
          disabled={isClearing}
          onClick={() => void approveBudgetIncrease()}
          className="w-full sm:w-auto"
        >
          Approve {formatCurrency(warning.extraAmount)} extra
        </Button>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          disabled={isApprovingBudget}
          onClick={dismissBudgetApproval}
          className="w-full sm:w-auto"
        >
          Adjust cart
        </Button>
      </div>
    </section>
  );
}
