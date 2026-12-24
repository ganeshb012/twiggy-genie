"""Read-only personalized preference memory derived from verified user data (Phase 4C2).

Security invariants:
- Strictly scoped by authenticated ``user_id``.
- Clearly separates ``profile_constraints`` (authoritative guardrails),
  ``explicit_preferences`` (user-stated), and ``inferred_preferences``
  (read-only summaries derived from past non-cancelled orders).
- NEVER infers that a user has no allergy from past orders.
"""

from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.order import Order, OrderItem
from backend.app.models.user import UserProfile


def build_user_preference_summary(db: Session, user_id: str) -> dict[str, Any]:
    """Build a strictly user-isolated preference summary from profile + past orders."""
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))

    orders = list(
        db.scalars(
            select(Order)
            .where(Order.user_id == user_id, Order.status != "CANCELLED")
            .order_by(Order.created_at.desc())
            .limit(50)
        ).all()
    )

    cuisine_counts: Counter[str] = Counter()
    dish_counts: Counter[str] = Counter()
    spice_values: list[int] = []
    totals: list[float] = []

    if orders:
        order_ids = [o.id for o in orders]
        rest_ids = {o.restaurant_id for o in orders if o.restaurant_id}
        restaurants = {
            r.id: r
            for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids))).all()
        }
        items = list(
            db.scalars(select(OrderItem).where(OrderItem.order_id.in_(order_ids))).all()
        )
        dish_ids = {it.dish_id for it in items if it.dish_id}
        dishes = {
            d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()
        }

        for order in orders:
            totals.append(float(order.total))
            rest = restaurants.get(order.restaurant_id)
            if rest and rest.cuisine:
                cuisine_counts[rest.cuisine] += 1

        for it in items:
            dish_counts[it.dish_name_snapshot] += int(it.quantity or 1)
            dish = dishes.get(it.dish_id)
            if dish is not None and dish.spice_level is not None:
                spice_values.append(int(dish.spice_level))

    avg_total = round(sum(totals) / len(totals), 2) if totals else None
    spice_range = (
        f"{min(spice_values)}-{max(spice_values)}" if spice_values else None
    )

    return {
        "profile_constraints": {
            "diet": profile.diet if profile else None,
            "allergens": list(profile.allergens or []) if profile else [],
            "city": profile.city if profile else None,
            "default_budget": float(profile.default_budget) if profile and profile.default_budget is not None else None,
        },
        "inferred_preferences": {
            "past_order_count": len(orders),
            "top_cuisines": [c for c, _ in cuisine_counts.most_common(3)],
            "frequent_dishes": [d for d, _ in dish_counts.most_common(5)],
            "average_order_total": avg_total,
            "preferred_spice_range": spice_range,
            "most_recent_order_id": orders[0].id if orders else None,
        },
        "safety_note": (
            "Allergen safety is NEVER inferred from past orders. "
            "Always enforce profile allergens and explicit exclusions."
        ),
    }


def build_repeat_order_context(
    db: Session,
    user_id: str,
    *,
    order_id: str | None = None,
) -> dict[str, Any] | None:
    """Retrieve a user's most recent non-cancelled order for repeat-order assistance.

    Returns read-only reference metadata only — never creates a cart mutation or order.
    """
    stmt = select(Order).where(Order.user_id == user_id, Order.status != "CANCELLED")
    if order_id:
        stmt = stmt.where(Order.id == order_id)
    order = db.scalar(stmt.order_by(Order.created_at.desc()).limit(1))
    if order is None:
        return None

    items = list(
        db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    )
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "previous_total": f"{order.total:.2f}",
        "status": order.status,
        "items": [
            {
                "dish_id": it.dish_id,
                "dish_name": it.dish_name_snapshot,
                "quantity": int(it.quantity),
                "previous_unit_price": f"{it.unit_price:.2f}",
            }
            for it in items
        ],
    }
