import { Clock, Star, UtensilsCrossed } from "lucide-react";
import { Button } from "../ui/Button";
import { formatCurrency } from "../../lib/apiClient";
import type { MCPRestaurantItem } from "../../types/chat";

interface RestaurantCardProps {
  restaurant: MCPRestaurantItem;
  disabled?: boolean;
  onViewMenu: (restaurant: MCPRestaurantItem) => void;
}

export function RestaurantCard({
  restaurant,
  disabled = false,
  onViewMenu,
}: RestaurantCardProps) {
  const ratingNum = Number(restaurant.rating);
  const formattedRating = Number.isFinite(ratingNum) ? ratingNum.toFixed(1) : "—";
  const hasStartingPrice =
    restaurant.min_matching_price !== null &&
    restaurant.min_matching_price !== undefined &&
    Number.isFinite(Number(restaurant.min_matching_price));

  const isAvailable = restaurant.is_open && restaurant.is_deliverable;

  return (
    <article className="rounded-lg bg-surface border border-border p-4 flex flex-col justify-between gap-3.5 min-w-0 hover:border-border-strong transition-colors">
      <div className="space-y-2 min-w-0">
        <div className="flex items-start justify-between gap-2.5 min-w-0">
          <div className="min-w-0">
            <h4 className="text-[14.5px] font-medium text-ink leading-5 truncate">
              {restaurant.name}
            </h4>
            <p className="text-[12.5px] text-ink-secondary truncate">
              {restaurant.cuisine}
            </p>
          </div>
          <span
            className={`shrink-0 inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border ${
              isAvailable
                ? "bg-forest-soft border-forest/20 text-forest"
                : "bg-ivory border-border text-ink-tertiary"
            }`}
          >
            {isAvailable
              ? "Open"
              : !restaurant.is_open
                ? "Closed"
                : "Unavailable"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1 text-[12.5px] text-ink-secondary tabular-nums">
          <span className="inline-flex items-center gap-1">
            <Star className="h-3.5 w-3.5 text-forest fill-forest/15 shrink-0" strokeWidth={1.6} aria-hidden="true" />
            <span className="text-ink font-medium">{formattedRating}</span>
          </span>

          {restaurant.estimated_eta_minutes !== null && (
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3.5 w-3.5 text-ink-tertiary shrink-0" strokeWidth={1.6} aria-hidden="true" />
              {restaurant.estimated_eta_minutes} min
            </span>
          )}

          {hasStartingPrice && (
            <span className="text-ink-secondary">
              From <span className="text-ink font-medium">{formatCurrency(restaurant.min_matching_price)}</span>
            </span>
          )}
        </div>
      </div>

      <div className="pt-2.5 border-t border-border flex items-center justify-between gap-2">
        <span className="text-[11.5px] text-ink-tertiary truncate">
          {restaurant.matching_dish_count}{" "}
          {restaurant.matching_dish_count === 1 ? "dish" : "dishes"} · {restaurant.open_hours}
        </span>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          disabled={disabled}
          onClick={() => onViewMenu(restaurant)}
          className="shrink-0"
        >
          <UtensilsCrossed className="h-3.5 w-3.5" strokeWidth={1.6} aria-hidden="true" />
          View menu
        </Button>
      </div>
    </article>
  );
}
