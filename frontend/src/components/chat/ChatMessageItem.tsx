import { Alert } from "../ui/Alert";
import { ConfirmationNotice } from "./ConfirmationNotice";
import { DishCard } from "./DishCard";
import { RestaurantCard } from "./RestaurantCard";
import { ToolActivityRow } from "./ToolActivityRow";
import type { ChatTurnMessage, MCPRestaurantItem } from "../../types/chat";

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
  if (message.role === "user") {
    return (
      <article className="flex justify-end w-full min-w-0">
        <div className="max-w-[88%] sm:max-w-[78%] rounded-xl rounded-br-sm bg-forest-soft border border-forest/15 px-4 py-2.5 text-[14.5px] leading-6 text-ink whitespace-pre-wrap break-words">
          {message.content}
        </div>
      </article>
    );
  }

  const hasRestaurants = Boolean(message.restaurants && message.restaurants.length > 0);
  const hasMenuItems = Boolean(message.menu && message.menu.items.length > 0);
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
        <div className="text-[14.5px] leading-[1.68] text-ink whitespace-pre-wrap break-words max-w-[68ch]">
          {message.content}
          {message.isStreaming && (
            <span
              aria-hidden="true"
              className="inline-block w-[2px] h-[1em] align-[-0.15em] ml-0.5 bg-forest animate-pulse"
            />
          )}
        </div>
      )}

      {hasRestaurants && (
        <section
          aria-label="Recommended restaurants"
          className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1"
        >
          {message.restaurants!.map((restaurant) => (
            <RestaurantCard
              key={restaurant.id}
              restaurant={restaurant}
              disabled={disableActions}
              onViewMenu={onViewMenu}
            />
          ))}
        </section>
      )}

      {hasMenuItems && message.menu && (
        <section aria-label={`Menu for ${message.menu.restaurant.name}`} className="space-y-2.5 pt-1">
          <div className="flex items-baseline justify-between gap-2">
            <h3 className="text-[13px] font-medium text-ink">
              {message.menu.restaurant.name} — Menu
            </h3>
            <span className="text-[12px] text-ink-tertiary tabular-nums">
              {message.menu.items.length} shown
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {message.menu.items.map((dish) => (
              <DishCard key={dish.id} dish={dish} />
            ))}
          </div>
        </section>
      )}

      {(message.confirmation || message.orderPlaced) && (
        <ConfirmationNotice
          confirmation={message.confirmation}
          orderPlaced={message.orderPlaced}
        />
      )}

      {message.error && (
        <Alert variant="error" title="Could not complete request">
          {message.error.message}
        </Alert>
      )}
    </article>
  );
}
