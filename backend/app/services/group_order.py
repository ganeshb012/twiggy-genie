"""Service layer for Phase 5D3 shared group ordering.

Security & guardrail invariants:
- Group carts are completely isolated from personal carts (``carts`` / ``cart_items``).
- Invite tokens are cryptographically random (``secrets.token_urlsafe(32)``);
  only SHA-256 hashes are stored in the database.
- Members can ONLY modify their own dish contributions.
- Only the host can close the session, revoke invites, preview, or place the order.
- Combined dietary (strictest across all members) and allergen (union across all
  members) protections are enforced conservatively WITHOUT exposing any member's
  private allergy profile, diet, email, or delivery address to other participants.
- Checkout binds to exact ``cart_version``, items, authoritative prices, delivery
  address, and COD payment method, enforcing budget approval (> host default) and
  high-value confirmation (> Rs 2000).
- Places at most ONE real ``Order`` (reusing existing lifecycle & SSE tracking).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import secrets
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.constants import get_city_center
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.group_order import (
    GroupOrder,
    GroupOrderItem,
    GroupOrderMember,
)
from backend.app.models.order import Order, OrderItem, OrderStatusHistory
from backend.app.models.user import UserProfile
from backend.app.schemas.cart import HIGH_VALUE_CONFIRMATION_THRESHOLD
from backend.app.services.cart import _compute_totals, _money
from backend.app.services.eta import resolve_user_coordinates
from backend.app.guardrails import validate_dish_for_user
from backend.app.services.order import (
    DEFAULT_PAYMENT_METHOD,
    OrderServiceError,
    _has_orders_payment_method_column,
    validate_payment_method,
)

INVITE_TTL_HOURS = 24
PREVIEW_TTL_MINUTES = 10
MAX_ITEM_QTY = 20

_DIET_STRICTNESS: dict[str, int] = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}


class GroupOrderError(Exception):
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


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _make_initials(name: str | None) -> str:
    parts = [p for p in (name or "").strip().split() if p]
    if not parts:
        return "G"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def _load_group(db: Session, group_id: str) -> GroupOrder:
    group = (
        db.query(GroupOrder)
        .execution_options(populate_existing=True)
        .options(
            selectinload(GroupOrder.members),
            selectinload(GroupOrder.items),
        )
        .filter(GroupOrder.id == group_id)
        .first()
    )
    if group is None:
        raise GroupOrderError(
            status_code=404,
            error_code="GROUP_NOT_FOUND",
            message="Group order not found.",
        )
    return group


def _require_member(group: GroupOrder, user_id: str) -> GroupOrderMember:
    for m in group.members:
        if m.user_id == user_id:
            return m
    raise GroupOrderError(
        status_code=403,
        error_code="GROUP_FORBIDDEN",
        message="You are not a member of this group order.",
    )


def _require_host(group: GroupOrder, user_id: str) -> None:
    if group.host_user_id != user_id:
        raise GroupOrderError(
            status_code=403,
            error_code="HOST_ONLY",
            message="Only the group host can perform this action.",
        )


def _combined_group_restrictions(
    db: Session, group: GroupOrder
) -> tuple[str, list[str]]:
    """Compute strictest diet & union of allergen exclusions across all members."""
    member_ids = [m.user_id for m in group.members]
    profiles = (
        db.query(UserProfile).filter(UserProfile.user_id.in_(member_ids)).all()
        if member_ids
        else []
    )
    strictest = "nonveg"
    allergens: set[str] = set()
    for p in profiles:
        p_diet = (p.diet or "nonveg").strip().lower()
        if _DIET_STRICTNESS.get(p_diet, 0) > _DIET_STRICTNESS.get(strictest, 0):
            strictest = p_diet
        for a in (p.allergens or []):
            allergens.add(str(a).strip().lower())
    return strictest, sorted(allergens)


def _validate_dish_for_group(
    db: Session,
    group: GroupOrder,
    dish: Dish | None,
    restaurant: Restaurant | None,
    member_profile: UserProfile,
) -> None:
    if dish is None or restaurant is None or dish.restaurant_id != group.restaurant_id:
        raise GroupOrderError(
            status_code=404,
            error_code="DISH_NOT_FOUND",
            message="Dish not found at this group's restaurant.",
        )
    if not restaurant.is_open:
        raise GroupOrderError(
            status_code=422,
            error_code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed.",
        )
    effective_diet, excluded_allergens = _combined_group_restrictions(db, group)
    check = validate_dish_for_user(
        dish,
        restaurant,
        member_profile,
        requested_diet=effective_diet,  # type: ignore[arg-type]
        requested_allergens=excluded_allergens,
    )
    if not check.allowed:
        # Privacy: do NOT reveal which member holds the restriction or allergy!
        code = check.error_code or "GROUP_RESTRICTION_VIOLATION"
        msg = (
            "This dish does not match the combined dietary restrictions for this group."
            if "DIET" in code or "JAIN" in code
            else "This dish contains an ingredient excluded by the group's combined allergen preferences."
            if "ALLERGEN" in code
            else check.message
        )
        raise GroupOrderError(
            status_code=422,
            error_code=code,
            message=msg,
        )


def _invalidate_preview(group: GroupOrder) -> None:
    group.pending_preview_hash = None
    group.pending_preview_expires_at = None
    group.pending_preview_stage = None
    group.pending_preview_budget_approved = False
    group.pending_preview_high_value_approved = False
    group.pending_delivery_address = None
    group.pending_delivery_city = None


def _compute_group_snapshot_hash(
    *,
    group: GroupOrder,
    items_summary: list[tuple[str, str, int, Decimal]],
    total: Decimal,
    delivery_address: str,
    delivery_city: str,
    payment_method: str,
    effective_diet: str,
    excluded_allergens: list[str],
) -> str:
    canonical = {
        "group_id": group.id,
        "cart_version": group.cart_version,
        "restaurant_id": group.restaurant_id,
        "items": [
            {
                "member_user_id": mid,
                "dish_id": did,
                "quantity": qty,
                "unit_price": str(price),
            }
            for mid, did, qty, price in sorted(items_summary)
        ],
        "total": str(total),
        "delivery_address": delivery_address.strip(),
        "delivery_city": delivery_city.strip().lower(),
        "payment_method": payment_method,
        "effective_diet": effective_diet,
        "excluded_allergens": sorted(excluded_allergens),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _serialize_group(
    db: Session,
    group: GroupOrder,
    viewer_user_id: str,
    *,
    invite_token: str | None = None,
) -> dict[str, Any]:
    restaurant = db.get(Restaurant, group.restaurant_id)
    member_ids = [m.user_id for m in group.members]
    profiles = (
        {
            p.user_id: p
            for p in db.query(UserProfile).filter(UserProfile.user_id.in_(member_ids)).all()
        }
        if member_ids
        else {}
    )
    dish_ids = sorted({i.dish_id for i in group.items})
    dishes = (
        {d.id: d for d in db.query(Dish).filter(Dish.id.in_(dish_ids)).all()}
        if dish_ids
        else {}
    )

    items_by_member: dict[str, list[dict[str, Any]]] = {mid: [] for mid in member_ids}
    all_pairs: list[tuple[Decimal, int]] = []
    for item in sorted(group.items, key=lambda x: (x.member_user_id, x.dish_id)):
        dish = dishes.get(item.dish_id)
        unit = _money(dish.price if dish is not None else item.unit_price)
        line_total = _money(unit * item.quantity)
        all_pairs.append((unit, item.quantity))
        items_by_member.setdefault(item.member_user_id, []).append(
            {
                "dish_id": item.dish_id,
                "dish_name": dish.name if dish is not None else item.dish_id,
                "quantity": item.quantity,
                "unit_price": str(unit),
                "line_total": str(line_total),
                "veg_type": dish.veg_type if dish is not None else "veg",
                "jain_friendly": bool(dish.jain_friendly) if dish is not None else False,
                "can_edit": (
                    group.status == "open" and item.member_user_id == viewer_user_id
                ),
            }
        )

    members_out: list[dict[str, Any]] = []
    for m in sorted(group.members, key=lambda x: (0 if x.role == "host" else 1, x.joined_at)):
        prof = profiles.get(m.user_id)
        display_name = prof.name if prof is not None else "Guest"
        m_items = items_by_member.get(m.user_id, [])
        m_subtotal = sum((Decimal(i["line_total"]) for i in m_items), Decimal("0.00"))
        # Privacy: NEVER include private allergies, diet, email, or delivery address!
        members_out.append(
            {
                "user_id": m.user_id,
                "display_name": display_name,
                "initials": _make_initials(display_name),
                "role": m.role,
                "is_you": m.user_id == viewer_user_id,
                "subtotal": str(_money(m_subtotal)),
                "items": m_items,
            }
        )

    subtotal, delivery_fee, tax, total = _compute_totals(all_pairs)
    effective_diet, excluded_allergens = _combined_group_restrictions(db, group)

    # Filter menu by conservative combined group rules so members see safe dishes
    # (never revealing which member has a specific restriction).
    menu_rows = (
        db.query(Dish)
        .filter(Dish.restaurant_id == group.restaurant_id)
        .order_by(Dish.name.asc())
        .all()
    )
    viewer_prof = profiles.get(viewer_user_id)
    menu_out: list[dict[str, Any]] = []
    for d in menu_rows:
        if viewer_prof is not None and restaurant is not None:
            chk = validate_dish_for_user(
                d,
                restaurant,
                viewer_prof,
                requested_diet=effective_diet,  # type: ignore[arg-type]
                requested_allergens=excluded_allergens,
            )
            if not chk.allowed:
                continue
        menu_out.append(
            {
                "id": d.id,
                "restaurant_id": d.restaurant_id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": bool(d.jain_friendly),
                "spice_level": d.spice_level,
                "allergens": list(d.allergens or []),
                "price": str(_money(d.price)),
                "prep_minutes": d.prep_minutes,
                "rating": str(d.rating),
            }
        )

    out: dict[str, Any] = {
        "group_id": group.id,
        "status": group.status,
        "cart_version": group.cart_version,
        "is_host": group.host_user_id == viewer_user_id,
        "host_user_id": group.host_user_id,
        "invite_revoked": bool(group.invite_revoked),
        "invite_expires_at": group.invite_expires_at.isoformat(),
        "placed_order_id": group.placed_order_id,
        "restaurant": {
            "id": restaurant.id if restaurant else group.restaurant_id,
            "name": restaurant.name if restaurant else group.restaurant_id,
            "city": restaurant.city if restaurant else "",
            "cuisine": restaurant.cuisine if restaurant else "",
            "open_hours": restaurant.open_hours if restaurant else "",
            "is_open": bool(restaurant.is_open) if restaurant else False,
        },
        "members": members_out,
        "subtotal": str(subtotal),
        "delivery_fee": str(delivery_fee),
        "tax": str(tax),
        "total": str(total),
        "item_count": sum(i.quantity for i in group.items),
        "group_diet_applied": effective_diet,
        "has_combined_allergen_filter": bool(excluded_allergens),
        "requires_additional_confirmation": total > HIGH_VALUE_CONFIRMATION_THRESHOLD,
        "menu": menu_out,
    }
    if invite_token is not None:
        out["invite_token"] = invite_token
    return out


def create_group_order(
    db: Session, host_profile: UserProfile, restaurant_id: str
) -> dict[str, Any]:
    restaurant = db.get(Restaurant, restaurant_id.strip())
    if restaurant is None:
        raise GroupOrderError(
            status_code=404,
            error_code="RESTAURANT_NOT_FOUND",
            message="Restaurant not found.",
        )
    if not restaurant.is_open:
        raise GroupOrderError(
            status_code=422,
            error_code="RESTAURANT_CLOSED",
            message="Cannot create a group order for a closed restaurant.",
        )
    raw_token = secrets.token_urlsafe(32)
    group = GroupOrder(
        host_user_id=host_profile.user_id,
        restaurant_id=restaurant.id,
        status="open",
        invite_token_hash=_hash_token(raw_token),
        invite_expires_at=_utcnow() + timedelta(hours=INVITE_TTL_HOURS),
        invite_revoked=False,
        cart_version=1,
    )
    db.add(group)
    db.flush()
    db.add(
        GroupOrderMember(
            group_order_id=group.id,
            user_id=host_profile.user_id,
            role="host",
        )
    )
    db.commit()
    loaded = _load_group(db, group.id)
    return _serialize_group(db, loaded, host_profile.user_id, invite_token=raw_token)


def list_user_groups(db: Session, user_id: str) -> list[dict[str, Any]]:
    member_rows = (
        db.query(GroupOrderMember)
        .filter(GroupOrderMember.user_id == user_id)
        .all()
    )
    group_ids = [m.group_order_id for m in member_rows]
    if not group_ids:
        return []
    groups = (
        db.query(GroupOrder)
        .options(selectinload(GroupOrder.members), selectinload(GroupOrder.items))
        .filter(GroupOrder.id.in_(group_ids))
        .order_by(GroupOrder.updated_at.desc())
        .all()
    )
    out = []
    for g in groups:
        rest = db.get(Restaurant, g.restaurant_id)
        pairs = [(_money(i.unit_price), i.quantity) for i in g.items]
        _, _, _, total = _compute_totals(pairs)
        out.append(
            {
                "group_id": g.id,
                "status": g.status,
                "is_host": g.host_user_id == user_id,
                "restaurant_id": g.restaurant_id,
                "restaurant_name": rest.name if rest else g.restaurant_id,
                "member_count": len(g.members),
                "item_count": sum(i.quantity for i in g.items),
                "total": str(total),
                "placed_order_id": g.placed_order_id,
                "updated_at": g.updated_at.isoformat(),
            }
        )
    return out


def get_group_detail(db: Session, group_id: str, user_id: str) -> dict[str, Any]:
    group = _load_group(db, group_id)
    _require_member(group, user_id)
    return _serialize_group(db, group, user_id)


def join_group_by_token(
    db: Session, raw_token: str, user_profile: UserProfile
) -> dict[str, Any]:
    token_hash = _hash_token(raw_token.strip())
    group = (
        db.query(GroupOrder)
        .execution_options(populate_existing=True)
        .options(selectinload(GroupOrder.members), selectinload(GroupOrder.items))
        .filter(GroupOrder.invite_token_hash == token_hash)
        .first()
    )
    if group is None:
        raise GroupOrderError(
            status_code=404,
            error_code="INVITE_INVALID",
            message="This group invite link is invalid.",
        )
    if group.invite_revoked:
        raise GroupOrderError(
            status_code=410,
            error_code="INVITE_REVOKED",
            message="This group invite link has been revoked by the host.",
        )
    exp = _as_utc(group.invite_expires_at)
    if exp is not None and exp <= _utcnow():
        raise GroupOrderError(
            status_code=410,
            error_code="INVITE_EXPIRED",
            message="This group invite link has expired.",
        )
    if group.status != "open":
        raise GroupOrderError(
            status_code=409,
            error_code="GROUP_NOT_OPEN",
            message="This group order is no longer accepting new members.",
        )

    # Idempotent join — check DB directly and guard against concurrent duplicate inserts
    existing_member = (
        db.query(GroupOrderMember)
        .filter(
            GroupOrderMember.group_order_id == group.id,
            GroupOrderMember.user_id == user_profile.user_id,
        )
        .first()
    )
    if existing_member is None:
        db.add(
            GroupOrderMember(
                group_order_id=group.id,
                user_id=user_profile.user_id,
                role="member",
            )
        )
        # Revalidation invariant: membership change bumps version & invalidates stale preview
        group.cart_version += 1
        _invalidate_preview(group)
        try:
            db.commit()
        except IntegrityError:
            # Concurrent duplicate join succeeded first — treat as idempotent join
            db.rollback()
    loaded = _load_group(db, group.id)
    return _serialize_group(db, loaded, user_profile.user_id)


def add_group_item(
    db: Session,
    group_id: str,
    member_profile: UserProfile,
    dish_id: str,
    quantity: int,
) -> dict[str, Any]:
    if quantity < 1 or quantity > MAX_ITEM_QTY:
        raise GroupOrderError(
            status_code=422,
            error_code="INVALID_QUANTITY",
            message=f"Quantity must be between 1 and {MAX_ITEM_QTY}.",
        )
    group = _load_group(db, group_id)
    _require_member(group, member_profile.user_id)
    if group.status != "open":
        raise GroupOrderError(
            status_code=409,
            error_code="GROUP_NOT_OPEN",
            message="This group order is closed and cannot be modified.",
        )

    dish = db.get(Dish, dish_id.strip())
    restaurant = db.get(Restaurant, group.restaurant_id)
    _validate_dish_for_group(db, group, dish, restaurant, member_profile)
    assert dish is not None

    existing = next(
        (
            i
            for i in group.items
            if i.member_user_id == member_profile.user_id and i.dish_id == dish.id
        ),
        None,
    )
    if existing is not None:
        new_qty = existing.quantity + quantity
        if new_qty > MAX_ITEM_QTY:
            raise GroupOrderError(
                status_code=422,
                error_code="INVALID_QUANTITY",
                message=f"Maximum quantity per dish is {MAX_ITEM_QTY}.",
            )
        existing.quantity = new_qty
        existing.unit_price = _money(dish.price)
    else:
        db.add(
            GroupOrderItem(
                group_order_id=group.id,
                member_user_id=member_profile.user_id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price=_money(dish.price),
            )
        )

    group.cart_version += 1
    _invalidate_preview(group)
    db.commit()
    loaded = _load_group(db, group.id)
    return _serialize_group(db, loaded, member_profile.user_id)


def update_group_item(
    db: Session,
    group_id: str,
    member_profile: UserProfile,
    dish_id: str,
    quantity: int,
) -> dict[str, Any]:
    if quantity < 1 or quantity > MAX_ITEM_QTY:
        raise GroupOrderError(
            status_code=422,
            error_code="INVALID_QUANTITY",
            message=f"Quantity must be between 1 and {MAX_ITEM_QTY}.",
        )
    group = _load_group(db, group_id)
    _require_member(group, member_profile.user_id)
    if group.status != "open":
        raise GroupOrderError(
            status_code=409,
            error_code="GROUP_NOT_OPEN",
            message="This group order is closed.",
        )

    target = next(
        (
            i
            for i in group.items
            if i.member_user_id == member_profile.user_id and i.dish_id == dish_id.strip()
        ),
        None,
    )
    if target is None:
        raise GroupOrderError(
            status_code=404,
            error_code="ITEM_NOT_FOUND",
            message="You do not have this dish in the group order.",
        )
    dish = db.get(Dish, target.dish_id)
    restaurant = db.get(Restaurant, group.restaurant_id)
    _validate_dish_for_group(db, group, dish, restaurant, member_profile)
    assert dish is not None

    target.quantity = quantity
    target.unit_price = _money(dish.price)
    group.cart_version += 1
    _invalidate_preview(group)
    db.commit()
    loaded = _load_group(db, group.id)
    return _serialize_group(db, loaded, member_profile.user_id)


def remove_group_item(
    db: Session, group_id: str, user_id: str, dish_id: str
) -> dict[str, Any]:
    group = _load_group(db, group_id)
    _require_member(group, user_id)
    if group.status != "open":
        raise GroupOrderError(
            status_code=409,
            error_code="GROUP_NOT_OPEN",
            message="This group order is closed.",
        )
    target = next(
        (
            i
            for i in group.items
            if i.member_user_id == user_id and i.dish_id == dish_id.strip()
        ),
        None,
    )
    if target is None:
        raise GroupOrderError(
            status_code=404,
            error_code="ITEM_NOT_FOUND",
            message="You do not have this dish in the group order.",
        )
    db.delete(target)
    group.cart_version += 1
    _invalidate_preview(group)
    db.commit()
    loaded = _load_group(db, group.id)
    return _serialize_group(db, loaded, user_id)


def close_group_order(db: Session, group_id: str, user_id: str) -> dict[str, Any]:
    group = _load_group(db, group_id)
    _require_host(group, user_id)
    if group.status == "ordered":
        raise GroupOrderError(
            status_code=409,
            error_code="GROUP_ALREADY_ORDERED",
            message="This group order has already been placed.",
        )
    group.status = "closed"
    group.invite_revoked = True
    _invalidate_preview(group)
    db.commit()
    loaded = _load_group(db, group.id)
    return _serialize_group(db, loaded, user_id)


def revoke_group_invite(db: Session, group_id: str, user_id: str) -> dict[str, Any]:
    group = _load_group(db, group_id)
    _require_host(group, user_id)
    group.invite_revoked = True
    db.commit()
    loaded = _load_group(db, group.id)
    return _serialize_group(db, loaded, user_id)


def _revalidate_group_for_checkout(
    db: Session,
    group: GroupOrder,
    host_profile: UserProfile,
    delivery_address: str | None,
    delivery_city: str | None,
):
    if group.status != "open":
        raise GroupOrderError(
            status_code=409,
            error_code="GROUP_NOT_OPEN",
            message="Group order is no longer open for checkout.",
        )
    if group.placed_order_id is not None:
        raise GroupOrderError(
            status_code=409,
            error_code="GROUP_ALREADY_ORDERED",
            message="This group order has already been placed.",
        )
    if not group.items:
        raise GroupOrderError(
            status_code=422,
            error_code="EMPTY_GROUP_CART",
            message="Add at least one dish before checking out.",
        )
    restaurant = db.get(Restaurant, group.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise GroupOrderError(
            status_code=422,
            error_code="RESTAURANT_CLOSED",
            message="This restaurant is currently closed.",
        )

    addr = (delivery_address or host_profile.address or "").strip()
    city = (delivery_city or host_profile.city or "").strip()
    if len(addr) < 3 or not city:
        raise GroupOrderError(
            status_code=422,
            error_code="INVALID_DELIVERY_ADDRESS",
            message="Please provide a valid delivery address and city.",
        )
    if city.lower() != restaurant.city.strip().lower():
        raise GroupOrderError(
            status_code=422,
            error_code="OUTSIDE_DELIVERY_CITY",
            message=f"{restaurant.name} delivers in {restaurant.city}, not {city}.",
        )
    try:
        lat, lng = get_city_center(city)
    except ValueError as exc:
        raise GroupOrderError(
            status_code=422,
            error_code="UNSUPPORTED_CITY",
            message=str(exc),
        ) from exc

    effective_diet, excluded_allergens = _combined_group_restrictions(db, group)
    items_summary: list[tuple[str, str, int, Decimal]] = []
    pairs: list[tuple[Decimal, int]] = []
    for item in group.items:
        dish = db.get(Dish, item.dish_id)
        _validate_dish_for_group(db, group, dish, restaurant, host_profile)
        assert dish is not None
        unit = _money(dish.price)
        items_summary.append((item.member_user_id, dish.id, item.quantity, unit))
        pairs.append((unit, item.quantity))

    subtotal, delivery_fee, tax, total = _compute_totals(pairs)
    return (
        restaurant,
        addr,
        city,
        lat,
        lng,
        effective_diet,
        excluded_allergens,
        items_summary,
        subtotal,
        delivery_fee,
        tax,
        total,
    )


def preview_group_checkout(
    db: Session,
    group_id: str,
    host_profile: UserProfile,
    *,
    delivery_address: str | None = None,
    delivery_city: str | None = None,
    payment_method: str | None = None,
) -> dict[str, Any]:
    group = _load_group(db, group_id)
    _require_host(group, host_profile.user_id)
    try:
        pm = validate_payment_method(payment_method)
    except OrderServiceError as exc:
        raise GroupOrderError(
            status_code=exc.status_code,
            error_code=exc.error_code,
            message=exc.message,
            details=exc.details,
        ) from exc

    (
        restaurant,
        addr,
        city,
        _lat,
        _lng,
        effective_diet,
        excluded_allergens,
        items_summary,
        subtotal,
        delivery_fee,
        tax,
        total,
    ) = _revalidate_group_for_checkout(
        db, group, host_profile, delivery_address, delivery_city
    )

    snap_hash = _compute_group_snapshot_hash(
        group=group,
        items_summary=items_summary,
        total=total,
        delivery_address=addr,
        delivery_city=city,
        payment_method=pm,
        effective_diet=effective_diet,
        excluded_allergens=excluded_allergens,
    )
    expires_at = _utcnow() + timedelta(minutes=PREVIEW_TTL_MINUTES)
    group.pending_preview_hash = snap_hash
    group.pending_preview_expires_at = expires_at
    group.pending_preview_stage = "initial"
    group.pending_preview_budget_approved = False
    group.pending_preview_high_value_approved = False
    group.pending_delivery_address = addr
    group.pending_delivery_city = city
    db.commit()

    requires_budget = (
        host_profile.default_budget is not None
        and total > _money(host_profile.default_budget)
    )
    requires_hv = total > HIGH_VALUE_CONFIRMATION_THRESHOLD
    return {
        "group_id": group.id,
        "cart_version": group.cart_version,
        "stage": "initial",
        "restaurant_name": restaurant.name,
        "delivery_address": addr,
        "delivery_city": city,
        "payment_method": pm,
        "subtotal": str(subtotal),
        "delivery_fee": str(delivery_fee),
        "tax": str(tax),
        "total": str(total),
        "requires_budget_approval": requires_budget,
        "requires_additional_confirmation": requires_hv,
        "expires_at": expires_at.isoformat(),
    }


def confirm_group_checkout(
    db: Session,
    group_id: str,
    host_profile: UserProfile,
    *,
    stage: str = "initial",
    payment_method: str | None = None,
) -> dict[str, Any]:
    group = _load_group(db, group_id)
    _require_host(group, host_profile.user_id)
    try:
        pm = validate_payment_method(payment_method)
    except OrderServiceError as exc:
        raise GroupOrderError(
            status_code=exc.status_code,
            error_code=exc.error_code,
            message=exc.message,
        ) from exc

    if not group.pending_preview_hash or not group.pending_preview_stage:
        raise GroupOrderError(
            status_code=409,
            error_code="CONFIRMATION_MISSING",
            message="No active group order preview found. Please review your order first.",
        )
    exp = _as_utc(group.pending_preview_expires_at)
    if exp is not None and exp <= _utcnow():
        _invalidate_preview(group)
        db.commit()
        raise GroupOrderError(
            status_code=409,
            error_code="CONFIRMATION_EXPIRED",
            message="Group order preview expired. Please preview again.",
        )
    if group.pending_preview_stage != stage:
        raise GroupOrderError(
            status_code=409,
            error_code="CONFIRMATION_STAGE_MISMATCH",
            message="Please complete the current confirmation step.",
        )

    (
        restaurant,
        addr,
        city,
        lat,
        lng,
        effective_diet,
        excluded_allergens,
        items_summary,
        subtotal,
        delivery_fee,
        tax,
        total,
    ) = _revalidate_group_for_checkout(
        db,
        group,
        host_profile,
        group.pending_delivery_address,
        group.pending_delivery_city,
    )

    live_hash = _compute_group_snapshot_hash(
        group=group,
        items_summary=items_summary,
        total=total,
        delivery_address=addr,
        delivery_city=city,
        payment_method=pm,
        effective_diet=effective_diet,
        excluded_allergens=excluded_allergens,
    )
    if live_hash != group.pending_preview_hash:
        _invalidate_preview(group)
        db.commit()
        raise GroupOrderError(
            status_code=409,
            error_code="CONFIRMATION_STALE",
            message="Group cart changed after preview. Please review and confirm again.",
        )

    # Multi-stage 1: Default profile budget approval for host
    if (
        host_profile.default_budget is not None
        and total > _money(host_profile.default_budget)
        and not group.pending_preview_budget_approved
    ):
        group.pending_preview_budget_approved = True
        group.pending_preview_stage = "budget_approval"
        db.commit()
        return {
            "order_placed": False,
            "stage": "budget_approval",
            "total": str(total),
            "requires_budget_approval": True,
            "requires_additional_confirmation": total > HIGH_VALUE_CONFIRMATION_THRESHOLD,
            "message": (
                f"Group total (₹{total:g}) exceeds your default budget "
                f"(₹{_money(host_profile.default_budget):g}). Please confirm explicitly to continue."
            ),
        }

    # Multi-stage 2: Additional confirmation above Rs 2000
    if (
        total > HIGH_VALUE_CONFIRMATION_THRESHOLD
        and not group.pending_preview_high_value_approved
    ):
        group.pending_preview_budget_approved = True
        group.pending_preview_high_value_approved = True
        group.pending_preview_stage = "high_value"
        db.commit()
        return {
            "order_placed": False,
            "stage": "high_value",
            "total": str(total),
            "requires_budget_approval": False,
            "requires_additional_confirmation": True,
            "message": (
                f"Group total (₹{total:g}) exceeds ₹2,000. "
                "Please confirm once more to place the order."
            ),
        }

    # Atomically create exactly ONE real Order (never touches any personal cart!)
    from sqlalchemy import text

    now = _utcnow()
    # Aggregate dish quantities across all members into OrderItems
    agg: dict[str, list[Any]] = {}
    for _mid, did, qty, unit in items_summary:
        if did not in agg:
            d_obj = db.get(Dish, did)
            agg[did] = [d_obj.name if d_obj else did, 0, unit]
        agg[did][1] += qty

    max_prep = max(
        ((db.get(Dish, did).prep_minutes if db.get(Dish, did) else 20) for did in agg),
        default=20,
    )
    order = Order(
        user_id=host_profile.user_id,
        restaurant_id=restaurant.id,
        status="PLACED",
        status_updated_at=now,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        tax=tax,
        total=total,
        delivery_city=city,
        delivery_address=addr,
        delivery_lat=lat,
        delivery_lng=lng,
        estimated_eta_minutes=max_prep + 15,
    )
    db.add(order)
    db.flush()

    if _has_orders_payment_method_column(db):
        db.execute(
            text("UPDATE orders SET payment_method = :pm WHERE id = :oid"),
            {"pm": pm, "oid": order.id},
        )

    for did, (d_name, qty, unit) in agg.items():
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=did,
                dish_name_snapshot=d_name,
                quantity=qty,
                unit_price=unit,
                line_total=_money(unit * qty),
            )
        )

    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=None,
            to_status="PLACED",
            note=f"Group order placed ({len(group.members)} members).",
        )
    )

    group.status = "ordered"
    group.invite_revoked = True
    group.placed_order_id = order.id
    _invalidate_preview(group)
    db.commit()

    return {
        "order_placed": True,
        "stage": None,
        "order_id": order.id,
        "payment_method": pm,
        "total": str(total),
        "message": "Group order placed successfully!",
    }
