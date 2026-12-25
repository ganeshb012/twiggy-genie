"""Order preview, snapshot-bound multi-stage confirmation, and atomic placement.

Security properties:
- Confirmation IDs are cryptographically random (``secrets.token_urlsafe(32)``).
  Only SHA-256 hashes are stored in PostgreSQL; raw tokens are never logged.
- Each confirmation is bound to a canonical SHA-256 snapshot fingerprint covering
  user, cart, cart version, exact items/quantities, authoritative prices, total,
  delivery address/coordinates, effective diet, excluded allergens, and budgets.
- Multi-stage enforcement:
    1. Default profile budget exceeded -> ``BUDGET_APPROVAL_REQUIRED`` with new token
    2. Total strictly > Rs 2000.00     -> ``ADDITIONAL_CONFIRMATION_REQUIRED`` with new token
    3. Final placement                 -> Atomic Order + OrderItems + History + consume + checkout
- NOTE: Backend token validation proves the caller holds a fresh stage-specific
  single-use challenge bound to the exact snapshot; external MCP/AI clients MUST
  obtain explicit human consent between stages before invoking the next stage.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import secrets
from typing import Any

from sqlalchemy import inspect as sa_inspect, text, update
from sqlalchemy.orm import Session, selectinload

from backend.app.config import get_settings
from backend.app.models.cart import Cart, CartItem
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.order import (
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
)
from backend.app.models.user import UserProfile
from backend.app.schemas.cart import HIGH_VALUE_CONFIRMATION_THRESHOLD, CartResponse
from backend.app.schemas.order import (
    DeliveryAddressSnapshot,
    OrderItemResponse,
    OrderPreviewItem,
    OrderPreviewResponse,
    OrderResponse,
)
from backend.app.services.cart import _query_active_cart, build_cart_response
from backend.app.services.eta import resolve_user_coordinates


class OrderServiceError(Exception):
    """Structured domain error raised by order preview/placement operations."""

    def __init__(
        self,
        *,
        status_code: int,
        error_code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.details = details or {}

    def to_payload(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "details": self.details,
        }


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes loaded from SQLite as UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _generate_confirmation_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, _hash_token(raw)


def _supports_for_update(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name != "sqlite"


def _resolve_delivery_address(user_profile: UserProfile) -> DeliveryAddressSnapshot:
    addr = (user_profile.address or "").strip()
    if not addr:
        raise OrderServiceError(
            status_code=422,
            error_code="INVALID_DELIVERY_ADDRESS",
            message="Please set a valid delivery address in your profile before ordering.",
        )
    city = (user_profile.city or "").strip()
    if not city:
        raise OrderServiceError(
            status_code=422,
            error_code="INVALID_DELIVERY_ADDRESS",
            message="Delivery city is missing from your profile.",
        )
    lat, lng = resolve_user_coordinates(user_profile)
    return DeliveryAddressSnapshot(
        city=city,
        address=addr,
        latitude=lat,
        longitude=lng,
    )


SUPPORTED_PAYMENT_METHODS: frozenset[str] = frozenset({"cod"})
DEFAULT_PAYMENT_METHOD = "cod"
_PAYMENT_COL_CACHE: dict[int, bool] = {}


def validate_payment_method(raw: str | None) -> str:
    """Validate and normalize a requested payment method.

    Only Cash on delivery (``"cod"``) is currently supported. Omitted values
    default to ``"cod"`` for backwards compatibility with existing MCP tools.
    """
    if raw is None or not str(raw).strip():
        return DEFAULT_PAYMENT_METHOD
    normalized = str(raw).strip().lower()
    if normalized not in SUPPORTED_PAYMENT_METHODS:
        raise OrderServiceError(
            status_code=422,
            error_code="UNSUPPORTED_PAYMENT_METHOD",
            message=(
                "Only Cash on delivery is currently supported. "
                "Online payment methods are coming soon."
            ),
            details={"requested_payment_method": normalized, "supported": ["cod"]},
        )
    return normalized


def _has_orders_payment_method_column(db: Session) -> bool:
    """Return True iff the connected DB's ``orders`` table has ``payment_method``."""
    bind = db.get_bind()
    if bind is None:
        return False
    cache_key = id(bind)
    cached = _PAYMENT_COL_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        cols = {c["name"] for c in sa_inspect(bind).get_columns("orders")}
        exists = "payment_method" in cols
    except Exception:
        exists = False
    _PAYMENT_COL_CACHE[cache_key] = exists
    return exists


def _compute_snapshot_hash(
    *,
    user_id: str,
    cart_response: CartResponse,
    delivery: DeliveryAddressSnapshot,
    payment_method: str = DEFAULT_PAYMENT_METHOD,
) -> str:
    canonical = {
        "user_id": user_id,
        "cart_id": cart_response.cart_id,
        "cart_version": cart_response.cart_version,
        "payment_method": payment_method,
        "restaurant_id": cart_response.restaurant.id if cart_response.restaurant else None,
        "items": [
            {
                "dish_id": item.dish_id,
                "quantity": item.quantity,
                "unit_price": str(item.unit_price),
                "line_total": str(item.line_total),
            }
            for item in sorted(cart_response.items, key=lambda i: i.dish_id)
        ],
        "subtotal": str(cart_response.subtotal),
        "delivery_fee": str(cart_response.delivery_fee),
        "tax": str(cart_response.tax),
        "total": str(cart_response.total),
        "delivery_city": delivery.city.strip().lower(),
        "delivery_address": delivery.address.strip(),
        "delivery_lat": f"{delivery.latitude:.6f}",
        "delivery_lng": f"{delivery.longitude:.6f}",
        "effective_diet": cart_response.applied_diet,
        "excluded_allergens": sorted(cart_response.applied_excluded_allergens),
        "explicit_max_budget": (
            str(cart_response.budget.explicit_max_budget)
            if cart_response.budget.explicit_max_budget is not None
            else None
        ),
        "default_profile_budget": (
            str(cart_response.budget.default_profile_budget)
            if cart_response.budget.default_profile_budget is not None
            else None
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_cart_for_checkout(
    db: Session,
    user_profile: UserProfile,
    cart: Cart | None,
    delivery_override: DeliveryAddressSnapshot | None = None,
) -> tuple[CartResponse, DeliveryAddressSnapshot]:
    """Run all mandatory pre-preview / pre-placement validations."""
    if cart is None or cart.status != "active" or not cart.items:
        raise OrderServiceError(
            status_code=422,
            error_code="EMPTY_CART",
            message="Your cart is empty. Add items before previewing or placing an order.",
        )

    delivery = delivery_override if delivery_override is not None else _resolve_delivery_address(user_profile)
    cart_resp = build_cart_response(db, user_profile, cart)

    if cart_resp.restaurant is not None and delivery.city.strip().lower() != cart_resp.restaurant.city.strip().lower():
        raise OrderServiceError(
            status_code=422,
            error_code="OUTSIDE_DELIVERY_CITY",
            message=(
                f"{cart_resp.restaurant.name} delivers in {cart_resp.restaurant.city}, "
                f"not {delivery.city}."
            ),
            details={
                "restaurant_city": cart_resp.restaurant.city,
                "delivery_city": delivery.city,
            },
        )

    if not cart_resp.guardrail_valid:
        first = cart_resp.validation_issues[0]
        raise OrderServiceError(
            status_code=422,
            error_code=first.error_code,
            message=first.message,
            details={
                "validation_issues": [i.model_dump() for i in cart_resp.validation_issues]
            },
        )

    if cart_resp.restaurant is None or not cart_resp.restaurant.is_open:
        raise OrderServiceError(
            status_code=422,
            error_code="RESTAURANT_CLOSED",
            message="Restaurant is currently closed and cannot accept orders.",
        )

    # Hard explicit maximum budget can NEVER be bypassed by any confirmation stage.
    if (
        cart_resp.budget.explicit_max_budget is not None
        and cart_resp.total > cart_resp.budget.explicit_max_budget
    ):
        raise OrderServiceError(
            status_code=422,
            error_code="EXPLICIT_BUDGET_EXCEEDED",
            message=(
                f"Order total (Rs {cart_resp.total}) exceeds your explicit maximum "
                f"budget of Rs {cart_resp.budget.explicit_max_budget}."
            ),
            details={
                "total": str(cart_resp.total),
                "explicit_max_budget": str(cart_resp.budget.explicit_max_budget),
            },
        )

    return cart_resp, delivery


def _cancel_pending_confirmations_for_cart(db: Session, cart_id: str) -> None:
    """Cancel pending confirmations for a cart in deterministic ID order."""
    pending_ids_q = (
        db.query(OrderConfirmation.id)
        .filter(
            OrderConfirmation.cart_id == cart_id,
            OrderConfirmation.status == "pending",
        )
        .order_by(OrderConfirmation.id.asc())
    )
    if _supports_for_update(db):
        pending_ids_q = pending_ids_q.with_for_update()
    pending_ids = [row[0] for row in pending_ids_q.all()]
    if pending_ids:
        db.execute(
            update(OrderConfirmation)
            .where(
                OrderConfirmation.id.in_(pending_ids),
                OrderConfirmation.status == "pending",
            )
            .values(status="cancelled")
        )


def _issue_confirmation(
    db: Session,
    *,
    user_id: str,
    cart_id: str,
    cart_version: int,
    snapshot_hash: str,
    total_amount: Decimal,
    stage: str,
    budget_approved: bool = False,
    high_value_approved: bool = False,
) -> tuple[str, OrderConfirmation]:
    raw_token, token_hash = _generate_confirmation_token()
    expires_at = _utcnow() + timedelta(
        minutes=get_settings().order_confirmation_expire_minutes
    )
    conf = OrderConfirmation(
        user_id=user_id,
        cart_id=cart_id,
        cart_version=cart_version,
        token_hash=token_hash,
        snapshot_hash=snapshot_hash,
        stage=stage,
        budget_approved=budget_approved,
        high_value_approved=high_value_approved,
        total_amount=total_amount,
        status="pending",
        expires_at=expires_at,
    )
    db.add(conf)
    return raw_token, conf


def preview_order(
    db: Session,
    user_profile: UserProfile,
    *,
    delivery_override: DeliveryAddressSnapshot | None = None,
    payment_method: str | None = None,
) -> OrderPreviewResponse:
    """Validate the active cart and issue a snapshot-bound single-use preview token.

    Consistent lock order (deadlock avoidance across preview, place, cart & profile):
      1. ``Cart``
      2. ``OrderConfirmation`` (ordered by ``id`` asc)
      3. ``UserProfile``

    Never creates an order. Safely invalidates earlier pending confirmations for the cart.
    """
    validated_payment_method = validate_payment_method(payment_method)
    # 1. Lock active cart first
    cart = _query_active_cart(db, user_profile.user_id, for_update=True)
    # 3. Reload profile fresh (after cart lock; preview cancels confirmations next)
    cart_resp, delivery = _validate_cart_for_checkout(
        db, user_profile, cart, delivery_override=delivery_override
    )
    assert cart is not None and cart_resp.restaurant is not None

    snapshot_hash = _compute_snapshot_hash(
        user_id=user_profile.user_id,
        cart_response=cart_resp,
        delivery=delivery,
        payment_method=validated_payment_method,
    )

    # 2. Lock & cancel pending confirmations for this cart in ID order
    _cancel_pending_confirmations_for_cart(db, cart.id)
    raw_token, conf = _issue_confirmation(
        db,
        user_id=user_profile.user_id,
        cart_id=cart.id,
        cart_version=cart.version,
        snapshot_hash=snapshot_hash,
        total_amount=cart_resp.total,
        stage="initial",
        budget_approved=False,
        high_value_approved=False,
    )
    db.commit()

    return OrderPreviewResponse(
        confirmation_id=raw_token,
        confirmation_stage="initial",
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=cart_resp.restaurant.id,
        restaurant_name=cart_resp.restaurant.name,
        items=[
            OrderPreviewItem(
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                quantity=i.quantity,
                unit_price=i.unit_price,
                line_total=i.line_total,
            )
            for i in cart_resp.items
        ],
        subtotal=cart_resp.subtotal,
        delivery_fee=cart_resp.delivery_fee,
        tax=cart_resp.tax,
        total=cart_resp.total,
        estimated_eta_minutes=cart_resp.estimated_eta_minutes or 0,
        delivery_address=delivery,
        payment_method=validated_payment_method,
        expires_at=conf.expires_at,
        requires_budget_approval=cart_resp.budget.requires_budget_override_approval,
        requires_additional_confirmation=cart_resp.total > HIGH_VALUE_CONFIRMATION_THRESHOLD,
        budget_message=cart_resp.budget.budget_message,
    )


def place_order(
    db: Session,
    user_profile: UserProfile,
    confirmation_id: str,
    *,
    delivery_override: DeliveryAddressSnapshot | None = None,
    payment_method: str | None = None,
) -> OrderResponse:
    """Validate confirmation, enforce multi-stage approvals, and atomically create order.

    Consistent lock order (matches ``preview_order`` to eliminate AB-BA deadlocks):
      1. ``Cart``
      2. ``OrderConfirmation``
      3. ``UserProfile``
    """
    validated_payment_method = validate_payment_method(payment_method)
    raw_token = confirmation_id.strip()
    if not raw_token:
        raise OrderServiceError(
            status_code=400,
            error_code="CONFIRMATION_INVALID",
            message="Confirmation ID is required.",
        )

    token_hash = _hash_token(raw_token)
    now = _utcnow()

    # Unlocked lookup solely to discover (conf_id, cart_id, owner) before locking in canonical order.
    conf_meta = (
        db.query(
            OrderConfirmation.id,
            OrderConfirmation.user_id,
            OrderConfirmation.cart_id,
        )
        .filter(OrderConfirmation.token_hash == token_hash)
        .first()
    )
    if conf_meta is None:
        raise OrderServiceError(
            status_code=404,
            error_code="CONFIRMATION_NOT_FOUND",
            message="Confirmation ID is invalid or unknown.",
        )
    conf_id, conf_owner_id, conf_cart_id = conf_meta

    if conf_owner_id != user_profile.user_id:
        raise OrderServiceError(
            status_code=403,
            error_code="CONFIRMATION_FORBIDDEN",
            message="This confirmation ID does not belong to your account.",
        )

    # 1. Lock Cart first
    cart = None
    if conf_cart_id is not None:
        cart_q = (
            db.query(Cart)
            .options(
                selectinload(Cart.restaurant),
                selectinload(Cart.items).selectinload(CartItem.dish),
            )
            .execution_options(populate_existing=True)
            .filter(Cart.id == conf_cart_id, Cart.user_id == user_profile.user_id)
        )
        if _supports_for_update(db):
            cart_q = cart_q.with_for_update()
        cart = cart_q.first()

    # 2. Lock OrderConfirmation second
    conf_q = (
        db.query(OrderConfirmation)
        .execution_options(populate_existing=True)
        .filter(OrderConfirmation.id == conf_id)
    )
    if _supports_for_update(db):
        conf_q = conf_q.with_for_update()
    conf = conf_q.first()

    if conf is None:
        raise OrderServiceError(
            status_code=404,
            error_code="CONFIRMATION_NOT_FOUND",
            message="Confirmation ID is invalid or unknown.",
        )

    if conf.status != "pending" or conf.consumed_at is not None:
        raise OrderServiceError(
            status_code=409,
            error_code="CONFIRMATION_ALREADY_USED",
            message="This confirmation ID has already been used or invalidated.",
        )

    if _as_utc(conf.expires_at) <= now:
        conf.status = "expired"
        db.commit()
        raise OrderServiceError(
            status_code=409,
            error_code="CONFIRMATION_EXPIRED",
            message="This confirmation ID has expired. Please request a new order preview.",
        )

    if cart is None or cart.status != "active":
        raise OrderServiceError(
            status_code=409,
            error_code="CONFIRMATION_STALE",
            message="Cart is no longer active or has already been checked out.",
        )

    # 3. Lock & reload UserProfile third
    prof_q = (
        db.query(UserProfile)
        .execution_options(populate_existing=True)
        .filter(UserProfile.user_id == user_profile.user_id)
    )
    if _supports_for_update(db):
        prof_q = prof_q.with_for_update()
    fresh_profile = prof_q.first() or user_profile

    if cart.version != conf.cart_version:
        raise OrderServiceError(
            status_code=409,
            error_code="CONFIRMATION_STALE",
            message="Cart was modified after preview. Please request a new order preview.",
        )

    # Full live revalidation (guardrails, restaurant open, prices, hard budget, address)
    cart_resp, delivery = _validate_cart_for_checkout(
        db, fresh_profile, cart, delivery_override=delivery_override
    )
    assert cart_resp.restaurant is not None

    live_snapshot_hash = _compute_snapshot_hash(
        user_id=fresh_profile.user_id,
        cart_response=cart_resp,
        delivery=delivery,
        payment_method=validated_payment_method,
    )
    if live_snapshot_hash != conf.snapshot_hash:
        raise OrderServiceError(
            status_code=409,
            error_code="CONFIRMATION_STALE",
            message=(
                "Order details (items, prices, profile restrictions, budget, or delivery "
                "address) changed after preview. Please request a new order preview."
            ),
        )

    # Stage 2: Default profile budget override approval (no order created yet)
    if cart_resp.budget.requires_budget_override_approval and not conf.budget_approved:
        consume_res = db.execute(
            update(OrderConfirmation)
            .where(OrderConfirmation.id == conf.id, OrderConfirmation.status == "pending")
            .values(status="confirmed", confirmed_at=now, consumed_at=now)
        )
        if consume_res.rowcount != 1:
            db.rollback()
            raise OrderServiceError(
                status_code=409,
                error_code="CONFIRMATION_ALREADY_USED",
                message="This confirmation ID has already been consumed.",
            )
        next_token, next_conf = _issue_confirmation(
            db,
            user_id=fresh_profile.user_id,
            cart_id=cart.id,
            cart_version=cart.version,
            snapshot_hash=live_snapshot_hash,
            total_amount=cart_resp.total,
            stage="budget_approval",
            budget_approved=True,
            high_value_approved=conf.high_value_approved,
        )
        db.commit()
        raise OrderServiceError(
            status_code=409,
            error_code="BUDGET_APPROVAL_REQUIRED",
            message=(
                f"Order total (Rs {cart_resp.total}) exceeds your default profile budget "
                f"(Rs {cart_resp.budget.default_profile_budget}). Explicit approval is "
                "required before placing this order."
            ),
            details={
                "confirmation_id": next_token,
                "confirmation_stage": "budget_approval",
                "expires_at": next_conf.expires_at.isoformat(),
                "total": str(cart_resp.total),
                "default_profile_budget": str(cart_resp.budget.default_profile_budget),
                "requires_additional_confirmation": cart_resp.total > HIGH_VALUE_CONFIRMATION_THRESHOLD,
            },
        )

    # Stage 3: High-value order (> Rs 2000) additional confirmation (no order created yet)
    if cart_resp.total > HIGH_VALUE_CONFIRMATION_THRESHOLD and not conf.high_value_approved:
        consume_res = db.execute(
            update(OrderConfirmation)
            .where(OrderConfirmation.id == conf.id, OrderConfirmation.status == "pending")
            .values(status="confirmed", confirmed_at=now, consumed_at=now)
        )
        if consume_res.rowcount != 1:
            db.rollback()
            raise OrderServiceError(
                status_code=409,
                error_code="CONFIRMATION_ALREADY_USED",
                message="This confirmation ID has already been consumed.",
            )
        next_token, next_conf = _issue_confirmation(
            db,
            user_id=fresh_profile.user_id,
            cart_id=cart.id,
            cart_version=cart.version,
            snapshot_hash=live_snapshot_hash,
            total_amount=cart_resp.total,
            stage="high_value",
            budget_approved=True,
            high_value_approved=True,
        )
        db.commit()
        raise OrderServiceError(
            status_code=409,
            error_code="ADDITIONAL_CONFIRMATION_REQUIRED",
            message=(
                f"Order total (Rs {cart_resp.total}) exceeds Rs "
                f"{HIGH_VALUE_CONFIRMATION_THRESHOLD}. A separate second confirmation "
                "is required before placing this order."
            ),
            details={
                "confirmation_id": next_token,
                "confirmation_stage": "high_value",
                "expires_at": next_conf.expires_at.isoformat(),
                "total": str(cart_resp.total),
                "confirmation_threshold": str(HIGH_VALUE_CONFIRMATION_THRESHOLD),
            },
        )

    # Final atomic conditional transition: consume confirmation & check out cart
    conf_update = db.execute(
        update(OrderConfirmation)
        .where(OrderConfirmation.id == conf.id, OrderConfirmation.status == "pending")
        .values(status="confirmed", confirmed_at=now, consumed_at=now)
    )
    if conf_update.rowcount != 1:
        db.rollback()
        raise OrderServiceError(
            status_code=409,
            error_code="CONFIRMATION_ALREADY_USED",
            message="This confirmation ID has already been consumed.",
        )

    cart_update = db.execute(
        update(Cart)
        .where(
            Cart.id == cart.id,
            Cart.status == "active",
            Cart.version == conf.cart_version,
        )
        .values(status="checked_out")
    )
    if cart_update.rowcount != 1:
        db.rollback()
        raise OrderServiceError(
            status_code=409,
            error_code="CONFIRMATION_STALE",
            message="Cart has already been checked out or modified.",
        )

    order = Order(
        user_id=fresh_profile.user_id,
        restaurant_id=cart_resp.restaurant.id,
        status="PLACED",
        status_updated_at=now,
        subtotal=cart_resp.subtotal,
        delivery_fee=cart_resp.delivery_fee,
        tax=cart_resp.tax,
        total=cart_resp.total,
        delivery_city=delivery.city,
        delivery_address=delivery.address,
        delivery_lat=delivery.latitude,
        delivery_lng=delivery.longitude,
        estimated_eta_minutes=cart_resp.estimated_eta_minutes,
    )
    db.add(order)
    db.flush()

    if _has_orders_payment_method_column(db):
        db.execute(
            text("UPDATE orders SET payment_method = :pm WHERE id = :oid"),
            {"pm": validated_payment_method, "oid": order.id},
        )

    order_items_resp: list[OrderItemResponse] = []
    for item in cart_resp.items:
        oi = OrderItem(
            order_id=order.id,
            dish_id=item.dish_id,
            dish_name_snapshot=item.dish_name,
            quantity=item.quantity,
            unit_price=item.unit_price,
            line_total=item.line_total,
        )
        db.add(oi)
        order_items_resp.append(
            OrderItemResponse(
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.line_total,
            )
        )

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=None,
            to_status="PLACED",
            note="Order placed after completing required confirmation stages.",
        )
    )

    # Link confirmation to the created order
    db.execute(
        update(OrderConfirmation)
        .where(OrderConfirmation.id == conf.id)
        .values(order_id=order.id)
    )

    db.commit()
    db.refresh(order)

    return OrderResponse(
        order_id=order.id,
        status=order.status,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        items=order_items_resp,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        tax=order.tax,
        total=order.total,
        delivery_address=delivery,
        payment_method=validated_payment_method,
        estimated_eta_minutes=order.estimated_eta_minutes or 0,
        created_at=order.created_at,
    )
