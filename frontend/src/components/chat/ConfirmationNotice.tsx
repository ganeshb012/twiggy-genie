import { useState } from "react";
import { Check, CheckCircle2, Copy, ShieldAlert } from "lucide-react";
import { formatCurrency } from "../../lib/apiClient";
import type { ConfirmationNoticeData, OrderPlacedData } from "../../types/chat";

interface ConfirmationNoticeProps {
  confirmation?: ConfirmationNoticeData | null;
  orderPlaced?: OrderPlacedData | null;
}

export function formatShortOrderRef(orderId: string): string {
  return `#${orderId.slice(0, 8).toUpperCase()}`;
}

export function ConfirmationNotice({
  confirmation,
  orderPlaced,
}: ConfirmationNoticeProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Ignore clipboard failures in restricted environments
    }
  };

  if (orderPlaced) {
    return (
      <div className="rounded-lg bg-forest-soft border border-forest/25 p-3.5 flex items-start justify-between gap-3 text-[13px] text-ink max-w-[540px]">
        <div className="flex items-start gap-2.5 min-w-0">
          <CheckCircle2 className="h-4 w-4 text-forest shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-0.5 min-w-0">
            <p className="font-medium text-forest">Order placed</p>
            <p className="text-ink-secondary leading-5">
              {orderPlaced.order_id ? (
                <>
                  Order{" "}
                  <span
                    className="font-medium text-ink tabular-nums"
                    title={orderPlaced.order_id}
                  >
                    {formatShortOrderRef(orderPlaced.order_id)}
                  </span>
                </>
              ) : (
                "Your order"
              )}
              {orderPlaced.total !== undefined && orderPlaced.total !== null
                ? ` · ${formatCurrency(orderPlaced.total)}`
                : ""}
              {orderPlaced.estimated_eta_minutes
                ? ` · ETA ${orderPlaced.estimated_eta_minutes} min`
                : ""}
            </p>
          </div>
        </div>
        {orderPlaced.order_id && (
          <button
            type="button"
            onClick={() => void handleCopy(orderPlaced.order_id!)}
            aria-label="Copy full order ID"
            className="inline-flex items-center gap-1 px-2 py-1 rounded border border-forest/25 bg-canvas text-[11.5px] font-medium text-forest hover:bg-white shrink-0 cursor-pointer"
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
        )}
      </div>
    );
  }

  if (!confirmation) return null;

  const stageLabel =
    confirmation.stage === "high_value"
      ? "Additional high-value confirmation required"
      : confirmation.stage === "budget_approval"
        ? "Budget override approval required"
        : "Order confirmation required";

  return (
    <div className="rounded-lg bg-warning-soft border border-warning-border p-3.5 flex items-start gap-2.5 text-[13px]">
      <ShieldAlert className="h-4 w-4 text-warning shrink-0 mt-0.5" aria-hidden="true" />
      <div className="space-y-1 min-w-0">
        <p className="font-medium text-warning">{stageLabel}</p>
        <p className="text-ink-secondary leading-5">
          Total:{" "}
          <span className="font-medium text-ink tabular-nums">
            {formatCurrency(confirmation.total)}
          </span>
          {confirmation.restaurant_name ? ` · ${confirmation.restaurant_name}` : ""}
        </p>
        <p className="text-[12px] text-ink-tertiary leading-4">
          No order is placed automatically. Reply explicitly to confirm or cancel.
        </p>
      </div>
    </div>
  );
}
