import { useState } from "react";
import { Clock, Flame, Loader2, Minus, Plus, UtensilsCrossed } from "lucide-react";
import { useCart } from "../../context/CartContext";
import { formatCurrency } from "../../lib/apiClient";
import { getDishImage } from "../../lib/imageAssets";
import type { MCPDishItem } from "../../types/chat";

interface DishCardProps {
  dish: MCPDishItem;
  cuisine?: string;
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

export function DishCard({ dish, cuisine }: DishCardProps) {
  const {
    getItemQuantity,
    isDishPending,
    pendingBudgetApproval,
    addItem,
    updateItemQuantity,
    removeItem,
    error,
  } = useCart();

  const [justAdded, setJustAdded] = useState(false);
  const [imageError, setImageError] = useState(false);

  const quantity = getItemQuantity(dish.id);
  const pending = isDishPending(dish.id);
  const isAwaitingApproval = pendingBudgetApproval?.pendingAction.dish_id === dish.id;
  const dishError = error?.dishId === dish.id ? error.message : null;

  const diet = getDietBadge(dish.veg_type, dish.jain_friendly);
  const spice = Math.max(0, Math.min(5, Math.round(dish.spice_level)));
  const allergens = Array.isArray(dish.allergens) ? dish.allergens : [];
  const dishImage = getDishImage(dish.name, dish.veg_type, cuisine);
  const showImage = Boolean(dishImage) && !imageError;

  const handleAdd = async () => {
    const ok = await addItem(
      {
        dish_id: dish.id,
        restaurant_id: dish.restaurant_id,
        quantity: 1,
      },
      dish.name
    );
    if (ok) {
      setJustAdded(true);
      window.setTimeout(() => setJustAdded(false), 1200);
    }
  };

  return (
    <article className="rounded-lg bg-surface border border-border overflow-hidden flex flex-col justify-between min-w-0 hover:border-border-strong transition-colors">
      <div className="relative aspect-[4/3] w-full bg-ivory overflow-hidden shrink-0">
        {showImage && dishImage ? (
          <img
            src={dishImage.src}
            alt={dishImage.alt}
            loading="lazy"
            decoding="async"
            onError={() => setImageError(true)}
            className="h-full w-full object-cover"
          />
        ) : (
          <div
            className="h-full w-full flex flex-col items-center justify-center gap-1 text-ink-tertiary bg-ivory"
            aria-hidden="true"
          >
            <UtensilsCrossed className="h-5 w-5" strokeWidth={1.5} />
            <span className="text-[11px]">{diet.label}</span>
          </div>
        )}
      </div>

      <div className="p-3.5 flex flex-col justify-between gap-2.5 flex-1 min-w-0">
        <div className="space-y-2 min-w-0">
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
            <Clock
              className="h-3.5 w-3.5 text-ink-tertiary shrink-0"
              strokeWidth={1.6}
              aria-hidden="true"
            />
            {dish.eta_minutes} min
          </span>
        </div>

        {allergens.length > 0 && (
          <p className="text-[11.5px] text-ink-tertiary leading-4">
            Allergens: {allergens.map(formatAllergen).join(", ")}
          </p>
        )}
      </div>

      <div className="pt-2 border-t border-border/70 space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11.5px] text-ink-tertiary">
            {!isAwaitingApproval && justAdded ? "Added to cart" : ""}
          </span>

          {isAwaitingApproval ? (
            <span className="inline-flex items-center justify-center h-8 px-3 rounded-md border border-warning-border bg-warning-soft text-warning text-[12px] font-medium shrink-0">
              Awaiting approval
            </span>
          ) : quantity === 0 ? (
            <button
              type="button"
              disabled={pending}
              onClick={() => void handleAdd()}
              className="inline-flex items-center justify-center gap-1.5 h-8 px-3 rounded-md border border-forest/30 bg-forest-soft text-forest text-[12.5px] font-medium hover:bg-forest hover:text-white disabled:opacity-60 cursor-pointer shrink-0"
            >
              {pending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {pending ? "Adding…" : "Add to cart"}
            </button>
          ) : (
            <div
              className="inline-flex items-center border border-forest/35 rounded-md bg-forest-soft overflow-hidden shrink-0"
              role="group"
              aria-label={`Quantity controls for ${dish.name}`}
            >
              <button
                type="button"
                disabled={pending}
                onClick={() => {
                  if (quantity <= 1) {
                    void removeItem(dish.id);
                  } else {
                    void updateItemQuantity(dish.id, quantity - 1);
                  }
                }}
                aria-label={`Decrease quantity of ${dish.name}`}
                className="h-8 w-8 inline-flex items-center justify-center text-forest hover:bg-forest hover:text-white disabled:opacity-50 cursor-pointer"
              >
                <Minus className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <span className="min-w-[26px] text-center text-[12.5px] font-medium text-forest tabular-nums px-1">
                {pending ? (
                  <Loader2
                    className="h-3 w-3 animate-spin mx-auto"
                    aria-label="Updating"
                  />
                ) : (
                  quantity
                )}
              </span>
              <button
                type="button"
                disabled={pending || quantity >= 20}
                onClick={() => void updateItemQuantity(dish.id, quantity + 1, dish.name)}
                aria-label={`Increase quantity of ${dish.name}`}
                className="h-8 w-8 inline-flex items-center justify-center text-forest hover:bg-forest hover:text-white disabled:opacity-50 cursor-pointer"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          )}
        </div>

        {dishError && (
          <p role="alert" className="text-[11.5px] text-danger leading-4">
            {dishError}
          </p>
        )}
      </div>
      </div>
    </article>
  );
}
