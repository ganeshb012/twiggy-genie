"""Authenticated REST endpoints for Phase 5D3 shared group ordering."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.database.session import get_db
from backend.app.models.user import User
from backend.app.services.group_order import (
    GroupOrderError,
    add_group_item,
    close_group_order,
    confirm_group_checkout,
    create_group_order,
    get_group_detail,
    join_group_by_token,
    list_user_groups,
    preview_group_checkout,
    remove_group_item,
    revoke_group_invite,
    update_group_item,
)

router = APIRouter(prefix="/api/groups", tags=["groups"])


class CreateGroupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str = Field(..., min_length=1, max_length=32)


class GroupItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(..., min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=20)


class GroupItemUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(..., ge=1, le=20)


class GroupPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_address: str | None = Field(default=None, max_length=500)
    delivery_city: str | None = Field(default=None, max_length=80)
    payment_method: str | None = Field(default="cod", max_length=32)


class GroupConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str = Field(default="initial", max_length=32)
    payment_method: str | None = Field(default="cod", max_length=32)


def _raise(exc: GroupOrderError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=exc.to_payload()) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
def post_create_group(
    payload: CreateGroupRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return create_group_order(db, current_user.profile, payload.restaurant_id)
    except GroupOrderError as exc:
        _raise(exc)


@router.get("")
def get_groups(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"items": list_user_groups(db, current_user.id)}


@router.post("/join/{token}")
def post_join_group(
    token: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return join_group_by_token(db, token, current_user.profile)
    except GroupOrderError as exc:
        _raise(exc)


@router.get("/{group_id}")
def get_group(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return get_group_detail(db, group_id, current_user.id)
    except GroupOrderError as exc:
        _raise(exc)


@router.post("/{group_id}/items")
def post_group_item(
    group_id: str,
    payload: GroupItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return add_group_item(
            db, group_id, current_user.profile, payload.dish_id, payload.quantity
        )
    except GroupOrderError as exc:
        _raise(exc)


@router.patch("/{group_id}/items/{dish_id}")
def patch_group_item(
    group_id: str,
    dish_id: str,
    payload: GroupItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return update_group_item(
            db, group_id, current_user.profile, dish_id, payload.quantity
        )
    except GroupOrderError as exc:
        _raise(exc)


@router.delete("/{group_id}/items/{dish_id}")
def delete_group_item(
    group_id: str,
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return remove_group_item(db, group_id, current_user.id, dish_id)
    except GroupOrderError as exc:
        _raise(exc)


@router.post("/{group_id}/close")
def post_close_group(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return close_group_order(db, group_id, current_user.id)
    except GroupOrderError as exc:
        _raise(exc)


@router.post("/{group_id}/revoke-invite")
def post_revoke_invite(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return revoke_group_invite(db, group_id, current_user.id)
    except GroupOrderError as exc:
        _raise(exc)


@router.post("/{group_id}/checkout/preview")
def post_group_checkout_preview(
    group_id: str,
    payload: GroupPreviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return preview_group_checkout(
            db,
            group_id,
            current_user.profile,
            delivery_address=payload.delivery_address,
            delivery_city=payload.delivery_city,
            payment_method=payload.payment_method,
        )
    except GroupOrderError as exc:
        _raise(exc)


@router.post("/{group_id}/checkout/confirm")
def post_group_checkout_confirm(
    group_id: str,
    payload: GroupConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return confirm_group_checkout(
            db,
            group_id,
            current_user.profile,
            stage=payload.stage,
            payment_method=payload.payment_method,
        )
    except GroupOrderError as exc:
        _raise(exc)
