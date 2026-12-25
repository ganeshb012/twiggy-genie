"""Reusable order lifecycle, tracking, and cancellation service.

Shared across:
- FastAPI REST endpoints (Phase 2E)
- Future MCP tools: ``track_order`` and ``cancel_order`` (Phase 3)
- Future SSE live tracking stream in Genie chat (Phase 4)
"""

from datetime import datetime, timezone
from decimal import Decimal
import math
from typing import Literal

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.models.catalogue import Restaurant
from backend.app.models.order import Order, OrderStatusHistory
from backend.app.schemas.order import (
    DeliveryAddressSnapshot,
    OrderDetailResponse,
    OrderItemResponse,
    OrderListResponse,
    OrderRestaurantInfo,
    OrderStatusHistoryEntry,
)
from backend.app.services.order import (
    DEFAULT_PAYMENT_METHOD,
    OrderServiceError,
    _has_orders_payment_method_column,
)
from sqlalchemy import text

# Exact competition lifecycle states and strict forward transitions.
VALID_TRANSITIONS: dict[str, frozenset[str]] = {
    "PLACED": frozenset({"ACCEPTED", "CANCELLED"}),
    "ACCEPTED": frozenset({"PREPARING", "CANCELLED"}),
    "PREPARING": frozenset({"OUT_FOR_DELIVERY"}),
    "OUT_FOR_DELIVERY": frozenset({"DELIVERED"}),
    "DELIVERED": frozenset(),
    "CANCELLED": frozenset(),
}

CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED"})
TERMINAL_STATUSES: frozenset[str] = frozenset({"DELIVERED", "CANCELLED"})
ACTIVE_SIMULATION_ORDER: tuple[tuple[str, str], ...] = (
    ("PLACED", "ACCEPTED"),
    ("ACCEPTED", "PREPARING"),
    ("PREPARING", "OUT_FOR_DELIVERY"),
    ("OUT_FOR_DELIVERY", "DELIVERED"),
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_valid_transition(from_status: str, to_status: str) -> bool:
    """Return True iff ``from_status -> to_status`` is permitted."""
    return to_status in VALID_TRANSITIONS.get(from_status, frozenset())


def _read_persisted_payment_method(db: Session | None, order_id: str) -> str:
    if db is None or not _has_orders_payment_method_column(db):
        return DEFAULT_PAYMENT_METHOD
    val = db.execute(
        text("SELECT payment_method FROM orders WHERE id = :oid"),
        {"oid": order_id},
    ).scalar_one_or_none()
    return str(val) if val else DEFAULT_PAYMENT_METHOD


def serialize_order_detail(order: Order, db: Session | None = None) -> OrderDetailResponse:
    """Convert an Order ORM entity (with loaded relations) into a typed response."""
    restaurant = order.restaurant
    rest_info = OrderRestaurantInfo(
        id=restaurant.id if restaurant else order.restaurant_id,
        name=restaurant.name if restaurant else order.restaurant_id,
        city=restaurant.city if restaurant else order.delivery_city,
        cuisine=restaurant.cuisine if restaurant else "",
    )
    history = sorted(
        order.status_history,
        key=lambda h: (h.created_at, h.id),
    )
    return OrderDetailResponse(
        order_id=order.id,
        user_id=order.user_id,
        restaurant=rest_info,
        items=[
            OrderItemResponse(
                dish_id=item.dish_id,
                dish_name=item.dish_name_snapshot,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.line_total,
            )
            for item in sorted(order.items, key=lambda i: i.dish_id)
        ],
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        tax=order.tax,
        total=order.total,
        delivery_address=DeliveryAddressSnapshot(
            city=order.delivery_city,
            address=order.delivery_address or "",
            latitude=order.delivery_lat if order.delivery_lat is not None else Decimal("0.000000"),
            longitude=order.delivery_lng if order.delivery_lng is not None else Decimal("0.000000"),
        ),
        payment_method=_read_persisted_payment_method(db, order.id),
        estimated_eta_minutes=order.estimated_eta_minutes or 0,
        status=order.status,
        can_cancel=order.status in CANCELLABLE_STATUSES,
        status_updated_at=order.status_updated_at,
        cancelled_at=order.cancelled_at,
        cancellation_reason=order.cancellation_reason,
        created_at=order.created_at,
        status_history=[
            OrderStatusHistoryEntry(
                from_status=h.from_status,
                to_status=h.to_status,
                note=h.note,
                created_at=h.created_at,
            )
            for h in history
        ],
    )


def _base_order_query(db: Session):
    return (
        db.query(Order)
        .options(
            selectinload(Order.restaurant),
            selectinload(Order.items),
            selectinload(Order.status_history),
        )
        .execution_options(populate_existing=True)
    )


def list_orders_for_user(
    db: Session,
    user_id: str,
    *,
    status_filter: str | None = None,
    sort_order: Literal["asc", "desc"] = "desc",
    page: int = 1,
    page_size: int = 20,
) -> OrderListResponse:
    """List persisted orders strictly scoped to the authenticated user."""
    query = _base_order_query(db).filter(Order.user_id == user_id)
    if status_filter:
        query = query.filter(Order.status == status_filter.strip().upper())

    total = query.count()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 0

    if sort_order == "asc":
        query = query.order_by(Order.created_at.asc(), Order.id.asc())
    else:
        query = query.order_by(Order.created_at.desc(), Order.id.desc())

    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return OrderListResponse(
        items=[serialize_order_detail(o) for o in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_order_detail(
    db: Session,
    user_id: str,
    order_id: str,
) -> OrderDetailResponse:
    """Fetch a single order strictly owned by ``user_id`` (404 otherwise)."""
    order = (
        _base_order_query(db)
        .filter(Order.id == order_id.strip(), Order.user_id == user_id)
        .first()
    )
    if order is None:
        raise OrderServiceError(
            status_code=404,
            error_code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found.",
            details={"order_id": order_id},
        )
    return serialize_order_detail(order)


def transition_order_status(
    db: Session,
    order_id: str,
    target_status: str,
    *,
    note: str | None = None,
    transition_time: datetime | None = None,
) -> bool:
    """Atomically advance an order along a valid forward transition.

    Uses conditional ``UPDATE orders WHERE id = :id AND status = :expected`` plus
    the unique ``(order_id, to_status)`` constraint on ``order_status_history`` so
    duplicate transitions are impossible even across simultaneous simulator instances.
    """
    current = (
        db.query(Order.id, Order.status)
        .filter(Order.id == order_id)
        .first()
    )
    if current is None:
        return False

    _, from_status = current
    if not is_valid_transition(from_status, target_status):
        return False

    when = transition_time or _utcnow()
    result = db.execute(
        update(Order)
        .where(Order.id == order_id, Order.status == from_status)
        .values(status=target_status, status_updated_at=when, updated_at=when)
    )
    if result.rowcount != 1:
        db.rollback()
        return False

    db.add(
        OrderStatusHistory(
            order_id=order_id,
            from_status=from_status,
            to_status=target_status,
            note=note,
            created_at=when,
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True


def cancel_order(
    db: Session,
    user_id: str,
    order_id: str,
    *,
    reason: str | None = None,
    now: datetime | None = None,
) -> OrderDetailResponse:
    """Atomically cancel a PLACED or ACCEPTED order owned by ``user_id``.

    Cancellation policy:
    - ``PLACED`` / ``ACCEPTED`` -> allowed
    - ``CANCELLED`` -> idempotent safe return (no duplicate history row)
    - ``PREPARING`` / ``OUT_FOR_DELIVERY`` / ``DELIVERED`` -> ``409 ORDER_NOT_CANCELLABLE``
    """
    oid = order_id.strip()
    existing = (
        db.query(Order.id, Order.status)
        .filter(Order.id == oid, Order.user_id == user_id)
        .first()
    )
    if existing is None:
        raise OrderServiceError(
            status_code=404,
            error_code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found.",
            details={"order_id": order_id},
        )

    _, current_status = existing
    if current_status == "CANCELLED":
        # Safe idempotent repeat cancellation
        return get_order_detail(db, user_id, oid)

    if current_status not in CANCELLABLE_STATUSES:
        raise OrderServiceError(
            status_code=409,
            error_code="ORDER_NOT_CANCELLABLE",
            message=(
                f"Order cannot be cancelled while in status '{current_status}'. "
                "Cancellation is only allowed in PLACED or ACCEPTED status."
            ),
            details={"order_id": oid, "status": current_status},
        )

    when = now or _utcnow()
    clean_reason = reason.strip() if reason and reason.strip() else None

    result = db.execute(
        update(Order)
        .where(
            Order.id == oid,
            Order.user_id == user_id,
            Order.status.in_(tuple(CANCELLABLE_STATUSES)),
        )
        .values(
            status="CANCELLED",
            status_updated_at=when,
            cancelled_at=when,
            cancellation_reason=clean_reason,
            updated_at=when,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        # Re-read actual status after race with simulator or parallel cancel
        refreshed = get_order_detail(db, user_id, oid)
        if refreshed.status == "CANCELLED":
            return refreshed
        raise OrderServiceError(
            status_code=409,
            error_code="ORDER_NOT_CANCELLABLE",
            message=(
                f"Order transitioned to '{refreshed.status}' before cancellation could "
                "complete."
            ),
            details={"order_id": oid, "status": refreshed.status},
        )

    db.add(
        OrderStatusHistory(
            order_id=oid,
            from_status=current_status,
            to_status="CANCELLED",
            note=clean_reason or "Cancelled by user.",
            created_at=when,
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()

    return get_order_detail(db, user_id, oid)
