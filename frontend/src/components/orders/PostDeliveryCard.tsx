import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CheckCircle2, MessageSquarePlus, RotateCcw, Star } from "lucide-react";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { useCart } from "../../context/CartContext";
import { api, ApiError } from "../../lib/apiClient";
import type { CartResponse } from "../../types/cart";

interface PostDeliveryCardProps {
  orderId: string;
}

export function PostDeliveryCard({ orderId }: PostDeliveryCardProps) {
  const navigate = useNavigate();
  const { applyAuthoritativeCart, refreshCart } = useCart();

  const [selectedRating, setSelectedRating] = useState<number>(0);
  const [hoveredRating, setHoveredRating] = useState<number>(0);
  const [submittedRating, setSubmittedRating] = useState<number | null>(null);
  const [skipped, setSkipped] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);

  const [isReordering, setIsReordering] = useState(false);
  const [reorderNotice, setReorderNotice] = useState<string | null>(null);
  const [reorderError, setReorderError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.orders
      .getFeedback(orderId)
      .then((resp) => {
        if (!cancelled && resp.submitted && resp.rating !== null) {
          setSubmittedRating(resp.rating);
        }
      })
      .catch(() => {
        // Non-blocking if feedback table migration hasn't been applied yet
      });
    return () => {
      cancelled = true;
    };
  }, [orderId]);

  const handleSubmit = async () => {
    if (selectedRating < 1 || selectedRating > 5 || isSubmitting) return;
    setFeedbackError(null);
    setIsSubmitting(true);
    try {
      const resp = await api.orders.submitFeedback(orderId, selectedRating);
      setSubmittedRating(resp.rating ?? selectedRating);
    } catch (err: unknown) {
      setFeedbackError(
        err instanceof ApiError ? err.message : "Could not submit your rating."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleOrderAgain = async () => {
    if (isReordering) return;
    setReorderError(null);
    setReorderNotice(null);
    setIsReordering(true);
    try {
      const resp = await api.orders.reorder(orderId);
      const cartData = resp.cart as unknown as CartResponse;
      if (cartData && Array.isArray(cartData.items)) {
        applyAuthoritativeCart(cartData, { force: true });
      } else {
        void refreshCart();
      }
      if (resp.skipped_items.length > 0) {
        const skippedNames = resp.skipped_items.map((s) => s.dish_name).join(", ");
        setReorderNotice(
          `Added ${resp.added_count} item${resp.added_count === 1 ? "" : "s"} to your cart. Skipped unavailable or restricted items: ${skippedNames}. Please review before ordering.`
        );
      } else {
        setReorderNotice(
          `Added ${resp.added_count} item${resp.added_count === 1 ? "" : "s"} to your cart. Open your cart to review and confirm.`
        );
      }
    } catch (err: unknown) {
      setReorderError(
        err instanceof ApiError
          ? err.message
          : "Could not add items from this order to your cart."
      );
    } finally {
      setIsReordering(false);
    }
  };

  const displayRating = hoveredRating || selectedRating;

  return (
    <div className="border-t border-border pt-4 space-y-4">
      {/* Feedback section */}
      {submittedRating !== null ? (
        <div
          role="status"
          className="flex items-center gap-2 px-3 py-2.5 rounded-lg bg-forest-soft border border-forest/20 text-[13px] text-forest"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="font-medium">
            Thank you for rating your order ({submittedRating}/5).
          </span>
        </div>
      ) : !skipped ? (
        <div className="space-y-2.5">
          <p className="text-[13.5px] font-medium text-ink">
            How was your experience?
          </p>
          <div
            className="flex items-center gap-1"
            role="radiogroup"
            aria-label="Order rating"
          >
            {[1, 2, 3, 4, 5].map((star) => {
              const filled = star <= displayRating;
              return (
                <button
                  key={star}
                  type="button"
                  role="radio"
                  aria-checked={selectedRating === star}
                  aria-label={`Rate ${star} out of 5`}
                  onMouseEnter={() => setHoveredRating(star)}
                  onMouseLeave={() => setHoveredRating(0)}
                  onClick={() => {
                    setSelectedRating(star);
                    setFeedbackError(null);
                  }}
                  className="p-1 rounded hover:bg-ivory cursor-pointer focus-visible:outline-forest"
                >
                  <Star
                    className={`h-5 w-5 transition-colors ${
                      filled
                        ? "text-[#263F34] fill-[#263F34]"
                        : "text-ink-tertiary"
                    }`}
                    strokeWidth={1.6}
                    aria-hidden="true"
                  />
                </button>
              );
            })}
          </div>

          {feedbackError && <Alert variant="error">{feedbackError}</Alert>}

          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={selectedRating === 0}
              isLoading={isSubmitting}
              onClick={() => void handleSubmit()}
            >
              Submit feedback
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={isSubmitting}
              onClick={() => setSkipped(true)}
            >
              Skip
            </Button>
          </div>
        </div>
      ) : null}

      {reorderNotice && <Alert variant="success">{reorderNotice}</Alert>}
      {reorderError && <Alert variant="error">{reorderError}</Alert>}

      {/* Reorder / New order actions */}
      <div className="flex flex-col sm:flex-row gap-2 pt-1">
        <Button
          type="button"
          size="sm"
          variant="secondary"
          isLoading={isReordering}
          onClick={() => void handleOrderAgain()}
          className="w-full sm:w-auto"
        >
          {!isReordering && <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />}
          Order again
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          onClick={() => navigate("/")}
          className="w-full sm:w-auto"
        >
          <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
          New order
        </Button>
      </div>
    </div>
  );
}
