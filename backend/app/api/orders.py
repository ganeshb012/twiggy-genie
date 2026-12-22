"""Authenticated order preview and placement REST endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.database.session import get_db
from backend.app.models.user import User
from backend.app.schemas.order import (
    OrderPlaceRequest,
    OrderPreviewResponse,
    OrderResponse,
)
from backend.app.services.order import OrderServiceError, place_order, preview_order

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
