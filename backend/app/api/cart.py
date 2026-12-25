"""Authenticated cart management REST endpoints."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.agents.memory import (
    load_conversation_memory,
    save_conversation_memory,
)
from backend.app.auth.dependencies import get_current_user
from backend.app.database.session import get_db
from backend.app.models.user import User
from backend.app.schemas.cart import (
    CartAddItemRequest,
    CartBudgetApprovalRequest,
    CartResponse,
    CartUpdateItemRequest,
)
from backend.app.services.cart import (
    CartServiceError,
    _evaluate_budget,
    add_item_to_cart,
    approve_cart_budget,
    clear_cart,
    get_cart_for_user,
    remove_cart_item,
    update_cart_item,
)
from backend.app.services.conversation import ConversationNotFoundError

router = APIRouter(prefix="/api/cart", tags=["cart"])


def _load_conv_budget(
    db: Session,
    user_id: str,
    conversation_id: str | None,
) -> Decimal | None:
    if not conversation_id:
        return None
    try:
        mem = load_conversation_memory(db, user_id, conversation_id)
    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    if mem.explicit_budget is None:
        return None
    return Decimal(str(mem.explicit_budget))


def _tighten_budget(
    explicit: Decimal | None,
    conv_budget: Decimal | None,
) -> Decimal | None:
    if explicit is not None and conv_budget is not None:
        return min(explicit, conv_budget)
    return explicit if explicit is not None else conv_budget


@router.get("", response_model=CartResponse)
def get_cart(
    conversation_id: str | None = Query(default=None, min_length=1, max_length=64),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """View the authenticated user's active cart (revalidated against profile & conversation budget)."""
    resp = get_cart_for_user(db, current_user.profile)
    conv_budget = _load_conv_budget(db, current_user.id, conversation_id)
    if conv_budget is not None:
        effective_exp = _tighten_budget(resp.budget.explicit_max_budget, conv_budget)
        if effective_exp != resp.budget.explicit_max_budget:
            resp = resp.model_copy(
                update={
                    "budget": _evaluate_budget(
                        total=resp.total,
                        explicit_max_budget=effective_exp,
                        profile_default_budget=current_user.profile.default_budget,
                        budget_override_approved=resp.budget.budget_override_approved,
                    )
                }
            )
    return resp


@router.post("/items", response_model=CartResponse)
def add_cart_item(
    payload: CartAddItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Add a dish to the active cart (or increment quantity if already present)."""
    conv_budget = _load_conv_budget(db, current_user.id, payload.conversation_id)
    effective_budget = _tighten_budget(payload.max_budget, conv_budget)
    if effective_budget != payload.max_budget:
        payload = payload.model_copy(update={"max_budget": effective_budget})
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
    conv_budget = _load_conv_budget(db, current_user.id, payload.conversation_id)
    effective_budget = _tighten_budget(payload.max_budget, conv_budget)
    if effective_budget != payload.max_budget:
        payload = payload.model_copy(update={"max_budget": effective_budget})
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


@router.post("/budget-approval", response_model=CartResponse)
def post_cart_budget_approval(
    payload: CartBudgetApprovalRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    """Approve an order-specific budget increase bound to cart ID, version, and total.

    Synchronizes the approved order-specific budget with active conversation memory
    when ``conversation_id`` is provided, never modifies the user's saved profile
    budget, never bypasses dietary or allergen guardrails, and never places an order.
    """
    conv_mem = None
    if payload.conversation_id:
        try:
            conv_mem = load_conversation_memory(db, current_user.id, payload.conversation_id)
        except ConversationNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc

    try:
        updated = approve_cart_budget(db, current_user.profile, payload)
    except CartServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.to_payload(),
        ) from exc

    if conv_mem is not None and payload.conversation_id:
        approved_val = float(updated.total)
        if conv_mem.explicit_budget is None or approved_val > conv_mem.explicit_budget:
            conv_mem.explicit_budget = approved_val
        conv_mem.pending_budget_approval = None
        save_conversation_memory(db, current_user.id, payload.conversation_id, conv_mem)

    return updated
