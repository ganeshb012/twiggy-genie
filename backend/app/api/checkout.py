"""Authenticated interactive checkout endpoints (Phase 5C2).

Keeps raw confirmation tokens strictly server-side inside the encrypted
``DatabasePendingConfirmationStore`` while supporting order-specific delivery
address overrides without silently overwriting the user's saved profile address.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.agents.confirmation import PendingConfirmation
from backend.app.agents.db_confirmation_store import build_default_confirmation_store
from backend.app.agents.memory import load_conversation_memory
from backend.app.auth.dependencies import get_current_user
from backend.app.constants import get_city_center
from backend.app.database.session import get_db, get_session_factory
from backend.app.models.user import User
from backend.app.schemas.order import (
    ConfirmationStage,
    DeliveryAddressSnapshot,
    OrderPreviewItem,
    OrderResponse,
)
from backend.app.services.cart import _query_active_cart, build_cart_response
from backend.app.services.conversation import (
    ConversationNotFoundError,
    get_owned_conversation,
)
from backend.app.services.order import (
    DEFAULT_PAYMENT_METHOD,
    OrderServiceError,
    place_order,
    preview_order,
    validate_payment_method,
)

router = APIRouter(prefix="/api/checkout", tags=["checkout"])


class DeliveryAddressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(..., min_length=3, max_length=500)
    city: str = Field(..., min_length=1, max_length=80)


class CheckoutPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(..., min_length=1, max_length=64)
    delivery_address: DeliveryAddressInput | None = None
    payment_method: str | None = Field(default=DEFAULT_PAYMENT_METHOD, max_length=32)


class CheckoutPreviewResponse(BaseModel):
    """Safe preview payload — intentionally omits raw ``confirmation_id``."""

    stage: ConfirmationStage = "initial"
    cart_id: str
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: list[OrderPreviewItem]
    subtotal: Decimal
    delivery_fee: Decimal
    tax: Decimal
    total: Decimal
    estimated_eta_minutes: int
    delivery_address: DeliveryAddressSnapshot
    payment_method: str = DEFAULT_PAYMENT_METHOD
    expires_at: datetime
    requires_budget_approval: bool
    requires_additional_confirmation: bool
    budget_override_approved: bool = False
    budget_message: str | None = None


class CheckoutConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(..., min_length=1, max_length=64)
    stage: ConfirmationStage = "initial"
    payment_method: str | None = Field(default=None, max_length=32)


class CheckoutConfirmResponse(BaseModel):
    order_placed: bool
    stage: ConfirmationStage | None = None
    message: str
    order: OrderResponse | None = None
    expires_at: str | None = None
    total: Decimal | None = None
    requires_budget_approval: bool = False
    requires_additional_confirmation: bool = False


class CheckoutCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(..., min_length=1, max_length=64)


def _get_store(request: Request):
    custom_store = getattr(request.app.state, "chat_confirmation_store", None)
    if custom_store is not None:
        return custom_store
    custom_factory = getattr(request.app.state, "chat_db_factory", None)
    if custom_factory is not None:
        from backend.app.agents.db_confirmation_store import DatabasePendingConfirmationStore
        from backend.app.config import get_settings

        settings = get_settings()
        return DatabasePendingConfirmationStore(
            custom_factory,
            settings.confirmation_encryption_key,
            jwt_secret=settings.jwt_secret_key,
            in_flight_timeout_seconds=settings.confirmation_in_flight_timeout_seconds,
        )
    return build_default_confirmation_store()


def _resolve_override(payload: DeliveryAddressInput | None) -> DeliveryAddressSnapshot | None:
    if payload is None:
        return None
    clean_address = payload.address.strip()
    clean_city = payload.city.strip()
    if len(clean_address) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "error_code": "INVALID_ADDRESS",
                "message": "Please enter a valid delivery address (at least 3 characters).",
            },
        )
    try:
        lat, lng = get_city_center(clean_city)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "error_code": "UNSUPPORTED_CITY",
                "message": str(exc),
            },
        ) from exc
    return DeliveryAddressSnapshot(
        city=clean_city,
        address=clean_address,
        latitude=lat,
        longitude=lng,
    )


def _parse_dt(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str) and raw.strip():
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def _extract_stored_override(preview_summary: dict[str, Any] | None) -> DeliveryAddressSnapshot | None:
    if not isinstance(preview_summary, dict):
        return None
    ov = preview_summary.get("_delivery_override")
    if not isinstance(ov, dict):
        return None
    try:
        return DeliveryAddressSnapshot(
            city=str(ov["city"]),
            address=str(ov["address"]),
            latitude=Decimal(str(ov["latitude"])),
            longitude=Decimal(str(ov["longitude"])),
        )
    except (KeyError, ValueError, TypeError):
        return None


@router.post("/preview", response_model=CheckoutPreviewResponse)
async def post_checkout_preview(
    payload: CheckoutPreviewRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CheckoutPreviewResponse:
    """Create a snapshot-bound preview and store its confirmation token server-side."""
    try:
        get_owned_conversation(db, current_user.id, payload.conversation_id)
        mem = load_conversation_memory(db, current_user.id, payload.conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    try:
        validated_payment_method = validate_payment_method(payload.payment_method)
    except OrderServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc

    delivery_override = _resolve_override(payload.delivery_address)

    # Check active cart against conversation explicit budget before issuing preview
    cart = _query_active_cart(db, current_user.id)
    cart_resp = build_cart_response(db, current_user.profile, cart)
    if (
        mem.explicit_budget is not None
        and cart_resp.total > Decimal(str(mem.explicit_budget))
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "error_code": "EXPLICIT_BUDGET_EXCEEDED",
                "message": (
                    f"Order total (Rs {cart_resp.total}) exceeds your conversation budget "
                    f"of Rs {Decimal(str(mem.explicit_budget)):.2f}. Please approve the extra amount first."
                ),
                "details": {
                    "projected_total": str(cart_resp.total),
                    "explicit_max_budget": f"{Decimal(str(mem.explicit_budget)):.2f}",
                },
            },
        )

    try:
        preview = preview_order(
            db,
            current_user.profile,
            delivery_override=delivery_override,
            payment_method=validated_payment_method,
        )
    except OrderServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc

    safe_summary: dict[str, Any] = {
        k: v for k, v in preview.model_dump(mode="json").items() if k != "confirmation_id"
    }
    safe_summary["_payment_method"] = validated_payment_method
    if delivery_override is not None:
        safe_summary["_delivery_override"] = {
            "city": delivery_override.city,
            "address": delivery_override.address,
            "latitude": str(delivery_override.latitude),
            "longitude": str(delivery_override.longitude),
        }

    store = _get_store(request)
    await store.set(
        PendingConfirmation(
            user_id=current_user.id,
            conversation_id=payload.conversation_id,
            confirmation_id=preview.confirmation_id,
            stage=preview.confirmation_stage,
            cart_id=preview.cart_id,
            cart_version=preview.cart_version,
            total=str(preview.total),
            expires_at=preview.expires_at,
            requires_budget_approval=preview.requires_budget_approval,
            requires_additional_confirmation=preview.requires_additional_confirmation,
            preview_summary=safe_summary,
        )
    )

    return CheckoutPreviewResponse(
        stage=preview.confirmation_stage,
        cart_id=preview.cart_id,
        cart_version=preview.cart_version,
        restaurant_id=preview.restaurant_id,
        restaurant_name=preview.restaurant_name,
        items=preview.items,
        subtotal=preview.subtotal,
        delivery_fee=preview.delivery_fee,
        tax=preview.tax,
        total=preview.total,
        estimated_eta_minutes=preview.estimated_eta_minutes,
        delivery_address=preview.delivery_address,
        payment_method=preview.payment_method,
        expires_at=preview.expires_at,
        requires_budget_approval=preview.requires_budget_approval,
        requires_additional_confirmation=preview.requires_additional_confirmation,
        budget_override_approved=cart_resp.budget.budget_override_approved,
        budget_message=preview.budget_message,
    )


@router.post("/confirm", response_model=CheckoutConfirmResponse)
async def post_checkout_confirm(
    payload: CheckoutConfirmRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CheckoutConfirmResponse:
    """Explicit human confirmation using the server-side encrypted confirmation token."""
    try:
        get_owned_conversation(db, current_user.id, payload.conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    store = _get_store(request)
    pending = await store.get(current_user.id, payload.conversation_id)
    if pending is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "CONFIRMATION_MISSING",
                "message": "No active order preview found. Please review and preview your order again.",
            },
        )
    if pending.stage != payload.stage:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "CONFIRMATION_STAGE_MISMATCH",
                "message": "Please complete the current confirmation step before placing the order.",
            },
        )

    claimed, claim_err = await store.claim(current_user.id, payload.conversation_id)
    if claimed is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": claim_err or "CONFIRMATION_IN_PROGRESS",
                "message": "Order confirmation is already being processed or is no longer valid.",
            },
        )

    delivery_override = _extract_stored_override(claimed.preview_summary)
    stored_pm = (
        str(claimed.preview_summary.get("_payment_method") or DEFAULT_PAYMENT_METHOD)
        if isinstance(claimed.preview_summary, dict)
        else DEFAULT_PAYMENT_METHOD
    )
    if payload.payment_method is not None:
        try:
            requested_pm = validate_payment_method(payload.payment_method)
        except OrderServiceError as exc:
            await store.set(
                PendingConfirmation(
                    user_id=current_user.id,
                    conversation_id=payload.conversation_id,
                    confirmation_id=claimed.confirmation_id,
                    stage=claimed.stage,
                    cart_id=claimed.cart_id,
                    cart_version=claimed.cart_version,
                    total=claimed.total,
                    expires_at=claimed.expires_at,
                    requires_budget_approval=claimed.requires_budget_approval,
                    requires_additional_confirmation=claimed.requires_additional_confirmation,
                    preview_summary=claimed.preview_summary,
                )
            )
            raise HTTPException(
                status_code=exc.status_code,
                detail=exc.to_payload(),
            ) from exc
        if requested_pm != stored_pm:
            await store.mark_consumed(current_user.id, payload.conversation_id)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "CONFIRMATION_STALE",
                    "message": "Payment method changed after preview. Please review and confirm again.",
                },
            )

    try:
        order = place_order(
            db,
            current_user.profile,
            claimed.confirmation_id,
            delivery_override=delivery_override,
            payment_method=stored_pm,
        )
    except OrderServiceError as exc:
        if exc.error_code in ("BUDGET_APPROVAL_REQUIRED", "ADDITIONAL_CONFIRMATION_REQUIRED"):
            next_token = str(exc.details.get("confirmation_id") or "")
            next_stage = str(exc.details.get("confirmation_stage") or (
                "budget_approval" if exc.error_code == "BUDGET_APPROVAL_REQUIRED" else "high_value"
            ))
            next_expires = _parse_dt(exc.details.get("expires_at"))
            next_summary = dict(claimed.preview_summary or {})
            await store.set(
                PendingConfirmation(
                    user_id=current_user.id,
                    conversation_id=payload.conversation_id,
                    confirmation_id=next_token,
                    stage=next_stage,
                    cart_id=claimed.cart_id,
                    cart_version=claimed.cart_version,
                    total=str(exc.details.get("total") or claimed.total),
                    expires_at=next_expires,
                    requires_budget_approval=next_stage == "budget_approval",
                    requires_additional_confirmation=bool(
                        exc.details.get("requires_additional_confirmation")
                    ),
                    preview_summary=next_summary,
                )
            )
            return CheckoutConfirmResponse(
                order_placed=False,
                stage=next_stage,  # type: ignore[arg-type]
                message=exc.message,
                expires_at=next_expires.isoformat(),
                total=Decimal(str(exc.details.get("total") or claimed.total)),
                requires_budget_approval=next_stage == "budget_approval",
                requires_additional_confirmation=bool(
                    exc.details.get("requires_additional_confirmation")
                ),
            )
        # Clear consumed/stale/error claim
        await store.mark_consumed(current_user.id, payload.conversation_id)
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc

    await store.mark_consumed(current_user.id, payload.conversation_id, order_id=order.order_id)

    return CheckoutConfirmResponse(
        order_placed=True,
        stage=None,
        message=f"Order {order.order_id} placed successfully.",
        order=order,
        total=order.total,
    )


@router.post("/cancel")
async def post_checkout_cancel(
    payload: CheckoutCancelRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Cancel any active pending order preview for the owned conversation."""
    try:
        get_owned_conversation(db, current_user.id, payload.conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    store = _get_store(request)
    clear_fn = getattr(store, "clear", None)
    if callable(clear_fn):
        await clear_fn(current_user.id, payload.conversation_id)
    return {"cancelled": True}
