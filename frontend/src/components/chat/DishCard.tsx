import { Clock, Flame } from "lucide-react";
import { formatCurrency } from "../../lib/apiClient";
import type { MCPDishItem } from "../../types/chat";

interface DishCardProps {
  dish: MCPDishItem;
}

function getDietBadge(vegType: string, jainFriendly: boolean): {
  label: string;
  className: string;
} {
  if (jainFriendly) {
    return {
      label: "Jain",
      className: "bg-forest-soft border-forest/25 text-forest",
    };
  }
  if (vegType === "veg") {
    return {
      label: "Veg",
      className: "bg-forest-soft border-forest/20 text-forest",
    };
  }
  if (vegType === "egg") {
    return {
      label: "Egg",
      className: "bg-warning-soft border-warning-border text-warning",
    };
  }
  return {
    label: "Non-veg",
    className: "bg-danger-soft border-danger-border text-danger",
  };
}

function formatAllergen(raw: string): string {
  return raw.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

export function DishCard({ dish }: DishCardProps) {
  const diet = getDietBadge(dish.veg_type, dish.jain_friendly);
  const spice = Math.max(0, Math.min(5, Math.round(dish.spice_level)));
  const allergens = Array.isArray(dish.allergens) ? dish.allergens : [];

  return (
    <article className="rounded-lg bg-surface border border-border p-3.5 flex flex-col gap-2.5 min-w-0 hover:border-border-strong transition-colors">
      <div className="flex items-start justify-between gap-2.5 min-w-0">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <h4 className="text-[14px] font-medium text-ink leading-5 break-words">
              {dish.name}
            </h4>
            <span
              className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10.5px] font-medium leading-none shrink-0 ${diet.className}`}
            >
              {diet.label}
            </span>
          </div>
        </div>
        <span className="text-[14px] font-medium text-ink tabular-nums shrink-0">
          {formatCurrency(dish.price)}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-ink-secondary">
        <span
          className="inline-flex items-center gap-1 tabular-nums"
          title={`Spice level ${spice} of 5`}
        >
          <Flame
            className={`h-3.5 w-3.5 shrink-0 ${
              spice >= 4
                ? "text-danger"
                : spice >= 2
                  ? "text-warning"
                  : "text-ink-tertiary"
            }`}
            strokeWidth={1.6}
            aria-hidden="true"
          />
          {spice === 0 ? "Mild (0/5)" : `Spice ${spice}/5`}
        </span>

        <span className="inline-flex items-center gap-1 tabular-nums">
          <Clock className="h-3.5 w-3.5 text-ink-tertiary shrink-0" strokeWidth={1.6} aria-hidden="true" />
          {dish.eta_minutes} min
        </span>
      </div>

      {allergens.length > 0 && (
        <p className="text-[11.5px] text-ink-tertiary leading-4">
          Allergens: {allergens.map(formatAllergen).join(", ")}
        </p>
      )}
    </article>
  );
}
