"""Authenticated order preview, placement, history, tracking, and cancellation APIs."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.database.session import get_db
from backend.app.models.user import User
from backend.app.schemas.order import (
    OrderCancelRequest,
    OrderDetailResponse,
    OrderListResponse,
    OrderPlaceRequest,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatusType,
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
