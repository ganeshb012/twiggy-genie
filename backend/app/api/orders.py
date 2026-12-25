"""Authenticated order preview, placement, history, tracking, cancellation, feedback, and reorder APIs."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.database.session import get_db
from backend.app.models.feedback import OrderFeedback
from backend.app.models.order import Order
from backend.app.models.user import User
from backend.app.schemas.cart import CartAddItemRequest
from backend.app.schemas.order import (
    OrderCancelRequest,
    OrderDetailResponse,
    OrderFeedbackRequest,
    OrderFeedbackResponse,
    OrderListResponse,
    OrderPlaceRequest,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatusType,
    ReorderResponse,
    ReorderSkippedItem,
)
from backend.app.services.cart import (
    CartServiceError,
    add_item_to_cart,
    get_cart_for_user,
)
from backend.app.services.order import OrderServiceError, place_order, preview_order
from backend.app.services.order_lifecycle import (
    cancel_order,
    get_order_detail,
    list_orders_for_user,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreviewResponse)
def post_order_preview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    """Validate the active cart and return a snapshot-bound preview & confirmation ID."""
    try:
        return preview_order(db, current_user.profile)
    except OrderServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc


@router.post("/place", response_model=OrderResponse, status_code=201)
def post_order_place(
    payload: OrderPlaceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Place an order atomically after all required confirmation stages succeed."""
    try:
        return place_order(db, current_user.profile, payload.confirmation_id)
    except OrderServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc


@router.get("", response_model=OrderListResponse)
def get_orders(
    status: OrderStatusType | None = Query(default=None),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    """Return paginated order history strictly scoped to the authenticated user."""
    return list_orders_for_user(
        db,
        current_user.id,
        status_filter=status,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get("/{order_id}", response_model=OrderDetailResponse)
def get_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderDetailResponse:
    """Return full order details, status history, and cancellation eligibility."""
    try:
        return get_order_detail(db, current_user.id, order_id)
    except OrderServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc


@router.post("/{order_id}/cancel", response_model=OrderDetailResponse)
def post_cancel_order(
    order_id: str,
    payload: OrderCancelRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderDetailResponse:
    """Cancel an order owned by the authenticated user (PLACED or ACCEPTED only)."""
    try:
        return cancel_order(
            db,
            current_user.id,
            order_id,
            reason=payload.reason if payload is not None else None,
        )
    except OrderServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc


@router.get("/{order_id}/feedback", response_model=OrderFeedbackResponse)
def get_order_feedback(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderFeedbackResponse:
    """Retrieve the authenticated user's feedback for a delivered order."""
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == current_user.id)
    )
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )
    fb = db.scalar(
        select(OrderFeedback).where(
            OrderFeedback.order_id == order_id,
            OrderFeedback.user_id == current_user.id,
        )
    )
    if fb is None:
        return OrderFeedbackResponse(submitted=False, order_id=order_id)
    return OrderFeedbackResponse(
        submitted=True,
        order_id=order_id,
        rating=fb.rating,
        created_at=fb.created_at,
    )


@router.post(
    "/{order_id}/feedback",
    response_model=OrderFeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_order_feedback(
    order_id: str,
    payload: OrderFeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderFeedbackResponse:
    """Record a 1–5 star rating for a delivered order without altering catalogue ratings."""
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == current_user.id)
    )
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found.",
        )
    if order.status != "DELIVERED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "ORDER_NOT_DELIVERED",
                "message": "Feedback can only be submitted after an order is delivered.",
            },
        )
    existing = db.scalar(
        select(OrderFeedback.id).where(OrderFeedback.order_id == order_id)
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "FEEDBACK_ALREADY_SUBMITTED",
                "message": "Feedback has already been submitted for this order.",
            },
        )

    fb = OrderFeedback(
        order_id=order_id,
        user_id=current_user.id,
        rating=payload.rating,
    )
    db.add(fb)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "FEEDBACK_ALREADY_SUBMITTED",
                "message": "Feedback has already been submitted for this order.",
            },
        ) from exc
    db.refresh(fb)
    return OrderFeedbackResponse(
        submitted=True,
        order_id=order_id,
        rating=fb.rating,
        created_at=fb.created_at,
    )


@router.post("/{order_id}/reorder", response_model=ReorderResponse)
def reorder_previous_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReorderResponse:
    """Revalidate and add items from a past order to the cart. Never places an order."""
    try:
        detail = get_order_detail(db, current_user.id, order_id)
    except OrderServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc

    added_count = 0
    skipped: list[ReorderSkippedItem] = []

    for item in detail.items:
        try:
            add_item_to_cart(
                db,
                current_user.profile,
                CartAddItemRequest(
                    dish_id=item.dish_id,
                    restaurant_id=detail.restaurant.id,
                    quantity=item.quantity,
                ),
            )
            added_count += 1
        except CartServiceError as exc:
            if exc.error_code == "CART_RESTAURANT_CONFLICT":
                raise HTTPException(
                    status_code=exc.status_code,
                    detail=exc.to_payload(),
                ) from exc
            skipped.append(
                ReorderSkippedItem(
                    dish_id=item.dish_id,
                    dish_name=item.dish_name,
                    error_code=exc.error_code,
                    message=exc.message,
                )
            )

    current_cart = get_cart_for_user(db, current_user.profile)
    return ReorderResponse(
        order_id=order_id,
        added_count=added_count,
        skipped_items=skipped,
        requires_review=True,
        cart=current_cart.model_dump(mode="json"),
    )
