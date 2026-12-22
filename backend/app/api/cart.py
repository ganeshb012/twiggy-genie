"""Authenticated cart management REST endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.database.session import get_db
from backend.app.models.user import User
from backend.app.schemas.cart import (
    CartAddItemRequest,
    CartResponse,
    CartUpdateItemRequest,
)
from backend.app.services.cart import (
    CartServiceError,
    add_item_to_cart,
    clear_cart,
    get_cart_for_user,
    remove_cart_item,
    update_cart_item,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartResponse)
def get_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """View the authenticated user's active cart (revalidated against profile)."""
    return get_cart_for_user(db, current_user.profile)


@router.post("/items", response_model=CartResponse)
def add_cart_item(
    payload: CartAddItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Add a dish to the active cart (or increment quantity if already present)."""
    try:
        return add_item_to_cart(db, current_user.profile, payload)
    except CartServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc


@router.patch("/items/{dish_id}", response_model=CartResponse)
def patch_cart_item(
    dish_id: str,
    payload: CartUpdateItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Set the absolute quantity of a dish in the active cart."""
    try:
        return update_cart_item(db, current_user.profile, dish_id, payload)
    except CartServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc


@router.delete("/items/{dish_id}", response_model=CartResponse)
def delete_cart_item(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Remove a dish from the active cart (allowed even if dish became unsafe)."""
    try:
        return remove_cart_item(db, current_user.profile, dish_id)
    except CartServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc


@router.delete("", response_model=CartResponse)
def delete_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Clear all items from the authenticated user's active cart."""
    return clear_cart(db, current_user.profile)
