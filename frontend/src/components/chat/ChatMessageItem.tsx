import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { Alert } from "../ui/Alert";
import { OrderTrackingCard } from "../orders/OrderTrackingCard";
import { ConfirmationNotice } from "./ConfirmationNotice";
import { DishCard } from "./DishCard";
import { MarkdownText } from "./MarkdownText";
import { RestaurantCard } from "./RestaurantCard";
import { ToolActivityRow } from "./ToolActivityRow";
import type { ChatTurnMessage, MCPRestaurantItem } from "../../types/chat";

const INITIAL_CARD_LIMIT = 6;

interface ChatMessageItemProps {
  message: ChatTurnMessage;
  disableActions?: boolean;
  onViewMenu: (restaurant: MCPRestaurantItem) => void;
}

export function ChatMessageItem({
  message,
  disableActions = false,
  onViewMenu,
}: ChatMessageItemProps) {
  const [showAllRestaurants, setShowAllRestaurants] = useState(false);
  const [showAllDishes, setShowAllDishes] = useState(false);

  if (message.role === "user") {
    return (
      <article className="flex justify-end w-full min-w-0">
        <div className="max-w-[88%] sm:max-w-[78%] rounded-xl rounded-br-sm bg-forest-soft border border-forest/15 px-4 py-2.5 text-[14.5px] leading-6 text-ink whitespace-pre-wrap break-words">
          {message.content}
        </div>
      </article>
    );
  }

  const allRestaurants = message.restaurants ?? [];
  const visibleRestaurants = showAllRestaurants
    ? allRestaurants
    : allRestaurants.slice(0, INITIAL_CARD_LIMIT);
  const hiddenRestaurantCount = Math.max(0, allRestaurants.length - visibleRestaurants.length);

  const allDishes = message.menu?.items ?? [];
  const visibleDishes = showAllDishes
    ? allDishes
    : allDishes.slice(0, INITIAL_CARD_LIMIT);
  const hiddenDishCount = Math.max(0, allDishes.length - visibleDishes.length);

  const showThinking =
    message.isStreaming &&
    !message.content &&
    (!message.toolActivities || message.toolActivities.length === 0);

  return (
    <article className="flex flex-col gap-3 w-full min-w-0">
      <div className="flex items-center gap-2">
        <span className="h-2 w-2 rounded-full bg-forest shrink-0" aria-hidden="true" />
        <span className="text-[12px] font-medium text-ink-secondary tracking-[0.01em]">
          Twiggy Genie
        </span>
      </div>

      {message.toolActivities && message.toolActivities.length > 0 && (
        <ToolActivityRow activities={message.toolActivities} />
      )}

      {showThinking && (
        <p className="text-[14px] text-ink-tertiary leading-6">
          Thinking<span className="animate-pulse">…</span>
        </p>
      )}

      {message.content && (
        <MarkdownText content={message.content} isStreaming={message.isStreaming} />
      )}

      {allRestaurants.length > 0 && (
        <section aria-label="Recommended restaurants" className="space-y-2.5 pt-1">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {visibleRestaurants.map((restaurant) => (
              <RestaurantCard
                key={restaurant.id}
                restaurant={restaurant}
                disabled={disableActions}
                onViewMenu={onViewMenu}
              />
            ))}
          </div>

          <p className="text-[11px] text-ink-tertiary">
            Representative food photography.
          </p>

          {allRestaurants.length > INITIAL_CARD_LIMIT && (
            <button
              type="button"
              onClick={() => setShowAllRestaurants((prev) => !prev)}
              className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-forest hover:text-forest-hover cursor-pointer"
            >
              {showAllRestaurants ? (
                <>
                  <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                  Show fewer restaurants
                </>
              ) : (
                <>
                  <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                  Show more ({hiddenRestaurantCount} more)
                </>
              )}
            </button>
          )}
        </section>
      )}

      {allDishes.length > 0 && message.menu && (
        <section
          aria-label={`Menu for ${message.menu.restaurant.name}`}
          className="space-y-2.5 pt-1"
        >
          <div className="flex items-baseline justify-between gap-2">
            <h3 className="text-[13px] font-medium text-ink">
              {message.menu.restaurant.name} — Menu
            </h3>
            <span className="text-[12px] text-ink-tertiary tabular-nums">
              {visibleDishes.length} of {allDishes.length}
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {visibleDishes.map((dish) => (
              <DishCard
                key={dish.id}
                dish={dish}
                cuisine={message.menu?.restaurant.cuisine}
              />
            ))}
          </div>

          <p className="text-[11px] text-ink-tertiary">
            Representative food photography.
          </p>

          {allDishes.length > INITIAL_CARD_LIMIT && (
            <button
              type="button"
              onClick={() => setShowAllDishes((prev) => !prev)}
              className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-forest hover:text-forest-hover cursor-pointer"
            >
              {showAllDishes ? (
                <>
                  <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                  Show fewer dishes
                </>
              ) : (
                <>
                  <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                  Show more ({hiddenDishCount} more)
                </>
              )}
            </button>
          )}
        </section>
      )}

      {(message.confirmation || (message.orderPlaced && !message.orderPlaced.order_id)) && (
        <ConfirmationNotice
          confirmation={message.confirmation}
          orderPlaced={message.orderPlaced}
        />
      )}

      {message.trackedOrder?.order_id ? (
        <OrderTrackingCard
          orderId={message.trackedOrder.order_id}
          initialOrder={message.trackedOrder}
        />
      ) : message.orderPlaced?.order_id ? (
        <OrderTrackingCard orderId={message.orderPlaced.order_id} />
      ) : null}

      {message.error && (
        <Alert variant="error" title="Could not complete request">
          {message.error.message}
        </Alert>
      )}
    </article>
  );
}
