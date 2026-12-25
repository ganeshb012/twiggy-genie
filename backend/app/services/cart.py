"""Reusable cart management, pricing, budget validation, and revalidation service.

Shared across REST APIs (Phase 2C), order preview/placement (Phase 2D),
remote MCP tools (Phase 3), and the LangGraph Genie agent (Phase 4).
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.guardrails import (
    AllergenNormalizationError,
    resolve_effective_allergens,
    resolve_effective_diet,
    validate_dish_for_user,
)
from backend.app.models.cart import Cart, CartItem
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.user import UserProfile
from backend.app.schemas.cart import (
    HIGH_VALUE_CONFIRMATION_THRESHOLD,
    MAX_CART_ITEM_QUANTITY,
    CartAddItemRequest,
    CartBudgetApprovalRequest,
    CartBudgetStatus,
    CartItemResponse,
    CartResponse,
    CartRestaurantInfo,
    CartUpdateItemRequest,
    CartValidationIssue,
)
from backend.app.services.eta import (
    estimate_travel_minutes,
    haversine_km,
    resolve_user_coordinates,
)

# Official dataset defines no extra delivery fee or tax; default to zero for simulation.
DEFAULT_DELIVERY_FEE = Decimal("0.00")
DEFAULT_TAX_RATE = Decimal("0.00")


def _money(value: Decimal | int | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CartServiceError(Exception):
    """Structured domain error raised by cart operations."""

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


def _supports_for_update(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name != "sqlite"


def _query_active_cart(db: Session, user_id: str, *, for_update: bool = False) -> Cart | None:
    query = (
        db.query(Cart)
        .options(
            selectinload(Cart.restaurant),
            selectinload(Cart.items).selectinload(CartItem.dish),
        )
        .execution_options(populate_existing=True)
        .filter(Cart.user_id == user_id, Cart.status == "active")
    )
    if for_update and _supports_for_update(db):
        query = query.with_for_update()
    return query.first()


def get_or_create_active_cart(db: Session, user_id: str) -> Cart:
    """Return the user's single active cart, creating it safely under concurrency."""
    cart = _query_active_cart(db, user_id, for_update=True)
    if cart is not None:
        return cart

    new_cart = Cart(user_id=user_id, status="active", version=1, extra_allergens=[])
    db.add(new_cart)
    try:
        db.commit()
    except IntegrityError:
        # Another concurrent request won the partial unique index race.
        db.rollback()
        existing = _query_active_cart(db, user_id, for_update=True)
        if existing is not None:
            return existing
        raise

    return _query_active_cart(db, user_id, for_update=True) or new_cart


def _compute_totals(items: list[tuple[Decimal, int]]) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Compute (subtotal, delivery_fee, tax, total) using exact Decimal math."""
    subtotal = sum((_money(price) * qty for price, qty in items), Decimal("0.00"))
    subtotal = _money(subtotal)
    delivery_fee = _money(DEFAULT_DELIVERY_FEE)
    tax = _money(subtotal * DEFAULT_TAX_RATE)
    total = _money(subtotal + delivery_fee + tax)
    return subtotal, delivery_fee, tax, total


def _resolve_effective_max_budget(
    existing_cap: Decimal | None,
    requested_cap: Decimal | None,
) -> Decimal | None:
    """Merge explicit hard budget caps conservatively (can only tighten, never raise)."""
    if existing_cap is None and requested_cap is None:
        return None
    if existing_cap is None:
        return _money(requested_cap)  # type: ignore[arg-type]
    if requested_cap is None:
        return _money(existing_cap)
    return min(_money(existing_cap), _money(requested_cap))


def _evaluate_budget(
    *,
    total: Decimal,
    explicit_max_budget: Decimal | None,
    profile_default_budget: Decimal | None,
    budget_override_approved: bool,
) -> CartBudgetStatus:
    """Evaluate both explicit hard budget cap AND default profile budget.

    An explicit ``max_budget`` can NEVER silently bypass a lower default profile
    budget: exceeding ``profile_default_budget`` still requires explicit approval
    (``requires_budget_override_approval = True``).
    """
    exp_cap = _money(explicit_max_budget) if explicit_max_budget is not None else None
    def_cap = _money(profile_default_budget) if profile_default_budget is not None else None

    if exp_cap is None and def_cap is None:
        return CartBudgetStatus(
            explicit_max_budget=None,
            default_profile_budget=None,
            applicable_budget=None,
            budget_source=None,
            budget_compliant=True,
            requires_budget_override_approval=False,
            budget_override_approved=budget_override_approved,
            budget_message=None,
        )

    exceeds_explicit = exp_cap is not None and total > exp_cap
    exceeds_default = def_cap is not None and total > def_cap
    needs_default_approval = exceeds_default and (not budget_override_approved)

    if exp_cap is not None and def_cap is not None:
        if exp_cap <= def_cap:
            applicable = exp_cap
            source = "explicit"
        elif needs_default_approval:
            applicable = def_cap
            source = "profile_default"
        else:
            applicable = exp_cap
            source = "explicit"
    elif exp_cap is not None:
        applicable = exp_cap
        source = "explicit"
    else:
        applicable = def_cap
        source = "profile_default"

    compliant = (not exceeds_explicit) and (not needs_default_approval)
    messages: list[str] = []
    if exceeds_explicit:
        messages.append(
            f"Cart total (Rs {total}) exceeds your explicit maximum budget (Rs {exp_cap})."
        )
    if needs_default_approval:
        messages.append(
            f"Cart total (Rs {total}) exceeds your default profile budget (Rs {def_cap}). "
            "Explicit approval is required to exceed it."
        )
    elif exceeds_default and budget_override_approved:
        messages.append(
            f"Budget override approved for total Rs {total} (default Rs {def_cap})."
        )

    return CartBudgetStatus(
        explicit_max_budget=exp_cap,
        default_profile_budget=def_cap,
        applicable_budget=applicable,
        budget_source=source,
        budget_compliant=compliant,
        requires_budget_override_approval=needs_default_approval,
        budget_override_approved=budget_override_approved,
        budget_message=" ".join(messages) if messages else None,
    )


def _check_explicit_budget_or_raise(
    *,
    projected_total: Decimal,
    explicit_max_budget: Decimal | None,
) -> None:
    if explicit_max_budget is not None and projected_total > _money(explicit_max_budget):
        cap = _money(explicit_max_budget)
        raise CartServiceError(
            status_code=422,
            error_code="EXPLICIT_BUDGET_EXCEEDED",
            message=(
                f"Projected cart total (Rs {projected_total}) exceeds your explicit "
                f"maximum budget of Rs {cap}."
            ),
            details={
                "projected_total": str(projected_total),
                "explicit_max_budget": str(cap),
            },
        )


def _build_empty_response(user_profile: UserProfile, cart: Cart | None = None) -> CartResponse:
    effective_diet = resolve_effective_diet(
        user_profile.diet, cart.explicit_diet if cart else None
    )
    excluded = resolve_effective_allergens(
        user_profile.allergens, cart.extra_allergens if cart else []
    )
    budget = _evaluate_budget(
        total=Decimal("0.00"),
        explicit_max_budget=cart.explicit_max_budget if cart else None,
        profile_default_budget=user_profile.default_budget,
        budget_override_approved=cart.budget_override_approved if cart else False,
    )
    return CartResponse(
        cart_id=cart.id if cart else None,
        cart_version=cart.version if cart else 0,
        restaurant=None,
        items=[],
        subtotal=Decimal("0.00"),
        delivery_fee=Decimal("0.00"),
        tax=Decimal("0.00"),
        total=Decimal("0.00"),
        estimated_eta_minutes=None,
        travel_minutes=None,
        distance_km=None,
        applied_diet=effective_diet,  # type: ignore[arg-type]
        applied_excluded_allergens=excluded,
        budget=budget,
        guardrail_valid=True,
        validation_issues=[],
        requires_additional_confirmation=False,
    )


def build_cart_response(
    db: Session,
    user_profile: UserProfile,
    cart: Cart | None,
) -> CartResponse:
    """Revalidate all cart items against current profile & catalogue and compute totals."""
    if cart is None or not cart.items:
        return _build_empty_response(user_profile, cart)

    restaurant = cart.restaurant or (
        db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    )
    effective_diet = resolve_effective_diet(user_profile.diet, cart.explicit_diet)
    excluded_allergens = resolve_effective_allergens(
        user_profile.allergens, cart.extra_allergens or []
    )

    price_pairs: list[tuple[Decimal, int]] = []
    item_responses: list[CartItemResponse] = []
    issues: list[CartValidationIssue] = []
    max_prep = 0

    for ci in sorted(cart.items, key=lambda x: x.dish_id):
        dish = ci.dish or db.get(Dish, ci.dish_id)
        if dish is None:
            issues.append(
                CartValidationIssue(
                    dish_id=ci.dish_id,
                    error_code="DISH_NOT_FOUND",
                    message=f"Dish '{ci.dish_id}' is no longer available in the catalogue.",
                )
            )
            item_responses.append(
                CartItemResponse(
                    dish_id=ci.dish_id,
                    dish_name="Unavailable dish",
                    veg_type="unknown",
                    jain_friendly=False,
                    allergens=[],
                    quantity=ci.quantity,
                    unit_price=_money(ci.unit_price),
                    line_total=_money(ci.unit_price) * ci.quantity,
                    prep_minutes=0,
                    guardrail_valid=False,
                    guardrail_error_code="DISH_NOT_FOUND",
                    guardrail_message="Dish is no longer available in the catalogue.",
                )
            )
            price_pairs.append((_money(ci.unit_price), ci.quantity))
            continue

        # Always use authoritative catalogue price from PostgreSQL.
        unit_price = _money(dish.price)
        line_total = _money(unit_price * ci.quantity)
        price_pairs.append((unit_price, ci.quantity))
        max_prep = max(max_prep, dish.prep_minutes)

        check = validate_dish_for_user(
            dish,
            restaurant,
            user_profile,
            requested_diet=cart.explicit_diet,
            requested_allergens=cart.extra_allergens or [],
        )
        if not check.allowed:
            issues.append(
                CartValidationIssue(
                    dish_id=dish.id,
                    error_code=check.error_code or "DIET_VIOLATION",
                    message=check.message,
                    details=check.details,
                )
            )

        item_responses.append(
            CartItemResponse(
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens or []),
                quantity=ci.quantity,
                unit_price=unit_price,
                line_total=line_total,
                prep_minutes=dish.prep_minutes,
                guardrail_valid=check.allowed,
                guardrail_error_code=check.error_code,
                guardrail_message=None if check.allowed else check.message,
            )
        )

    subtotal, delivery_fee, tax, total = _compute_totals(price_pairs)

    dist_km: float | None = None
    travel_min: int | None = None
    eta_min: int | None = None
    rest_info: CartRestaurantInfo | None = None

    if restaurant is not None:
        user_lat, user_lng = resolve_user_coordinates(user_profile)
        raw_dist = haversine_km(
            float(restaurant.lat),
            float(restaurant.lng),
            float(user_lat),
            float(user_lng),
        )
        dist_km = round(raw_dist, 2)
        travel_min = estimate_travel_minutes(raw_dist)
        # Multi-dish ETA assumption: max(prep_minutes) + travel_minutes
        eta_min = max_prep + travel_min
        rest_info = CartRestaurantInfo(
            id=restaurant.id,
            name=restaurant.name,
            city=restaurant.city,
            cuisine=restaurant.cuisine,
            is_open=restaurant.is_open,
            open_hours=restaurant.open_hours,
        )

    budget = _evaluate_budget(
        total=total,
        explicit_max_budget=cart.explicit_max_budget,
        profile_default_budget=user_profile.default_budget,
        budget_override_approved=cart.budget_override_approved,
    )

    return CartResponse(
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant=rest_info,
        items=item_responses,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        tax=tax,
        total=total,
        estimated_eta_minutes=eta_min,
        travel_minutes=travel_min,
        distance_km=dist_km,
        applied_diet=effective_diet,  # type: ignore[arg-type]
        applied_excluded_allergens=excluded_allergens,
        budget=budget,
        guardrail_valid=len(issues) == 0,
        validation_issues=issues,
        requires_additional_confirmation=total > HIGH_VALUE_CONFIRMATION_THRESHOLD,
    )


def get_cart_for_user(db: Session, user_profile: UserProfile) -> CartResponse:
    """Return the authenticated user's active cart (revalidated) or an empty cart."""
    cart = _query_active_cart(db, user_profile.user_id)
    return build_cart_response(db, user_profile, cart)


def add_item_to_cart(
    db: Session,
    user_profile: UserProfile,
    payload: CartAddItemRequest,
    *,
    _retry_on_conflict: bool = True,
) -> CartResponse:
    """Validate and add a dish (or increment quantity) in the user's active cart."""
    dish = db.get(Dish, payload.dish_id.strip())
    if dish is None:
        raise CartServiceError(
            status_code=404,
            error_code="DISH_NOT_FOUND",
            message=f"Dish '{payload.dish_id}' not found.",
            details={"dish_id": payload.dish_id},
        )

    restaurant_id = (payload.restaurant_id or dish.restaurant_id).strip()
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise CartServiceError(
            status_code=404,
            error_code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' not found.",
            details={"restaurant_id": restaurant_id},
        )

    if dish.restaurant_id != restaurant.id:
        raise CartServiceError(
            status_code=404,
            error_code="DISH_NOT_FOUND",
            message=f"Dish '{dish.id}' does not belong to restaurant '{restaurant.id}'.",
            details={"dish_id": dish.id, "restaurant_id": restaurant.id},
        )

    cart = get_or_create_active_cart(db, user_profile.user_id)

    try:
        merged_extra_allergens = resolve_effective_allergens(
            cart.extra_allergens or [], payload.exclude_allergens
        )
    except AllergenNormalizationError as exc:
        raise CartServiceError(
            status_code=422,
            error_code="INVALID_ALLERGEN",
            message=str(exc),
            details=exc.to_details(),
        ) from exc

    # Diet can only tighten, never weaken profile or existing cart diet.
    base_cart_diet = cart.explicit_diet or user_profile.diet
    tightened_diet = resolve_effective_diet(base_cart_diet, payload.requested_diet)
    effective_diet = resolve_effective_diet(user_profile.diet, tightened_diet)

    guardrail_check = validate_dish_for_user(
        dish,
        restaurant,
        user_profile,
        requested_diet=effective_diet,
        requested_allergens=merged_extra_allergens,
    )
    if not guardrail_check.allowed:
        raise CartServiceError(
            status_code=422,
            error_code=guardrail_check.error_code or "DIET_VIOLATION",
            message=guardrail_check.message,
            details=guardrail_check.details,
        )

    # Single-restaurant enforcement
    is_different_restaurant = (
        len(cart.items) > 0
        and cart.restaurant_id is not None
        and cart.restaurant_id != restaurant.id
    )
    if is_different_restaurant and not payload.replace_cart:
        raise CartServiceError(
            status_code=409,
            error_code="CART_RESTAURANT_CONFLICT",
            message=(
                f"Your cart already contains items from restaurant '{cart.restaurant_id}'. "
                "Clear your cart or set replace_cart=true to switch restaurants."
            ),
            details={
                "current_restaurant_id": cart.restaurant_id,
                "requested_restaurant_id": restaurant.id,
                "dish_id": dish.id,
            },
        )

    effective_max_budget = _resolve_effective_max_budget(
        cart.explicit_max_budget, payload.max_budget
    )

    # Compute projected total before mutating
    existing_item = None if is_different_restaurant else next(
        (ci for ci in cart.items if ci.dish_id == dish.id), None
    )
    new_qty = payload.quantity + (existing_item.quantity if existing_item else 0)
    if new_qty > MAX_CART_ITEM_QUANTITY:
        raise CartServiceError(
            status_code=422,
            error_code="INVALID_QUANTITY",
            message=(
                f"Quantity for dish '{dish.id}' cannot exceed {MAX_CART_ITEM_QUANTITY} "
                f"(requested total: {new_qty})."
            ),
            details={"dish_id": dish.id, "max_quantity": MAX_CART_ITEM_QUANTITY, "requested": new_qty},
        )

    projected_pairs: list[tuple[Decimal, int]] = []
    if not is_different_restaurant:
        for ci in cart.items:
            if ci.dish_id == dish.id:
                continue
            other_dish = ci.dish or db.get(Dish, ci.dish_id)
            projected_pairs.append((_money(other_dish.price if other_dish else ci.unit_price), ci.quantity))
    projected_pairs.append((_money(dish.price), new_qty))
    _, _, _, projected_total = _compute_totals(projected_pairs)

    _check_explicit_budget_or_raise(
        projected_total=projected_total,
        explicit_max_budget=effective_max_budget,
    )

    # Apply mutation atomically and increment cart version
    if is_different_restaurant and payload.replace_cart:
        for old_item in list(cart.items):
            db.delete(old_item)
        db.flush()

    cart.restaurant_id = restaurant.id
    if payload.requested_diet is not None or cart.explicit_diet is not None:
        cart.explicit_diet = effective_diet
    cart.extra_allergens = merged_extra_allergens
    if payload.max_budget is not None and cart.explicit_max_budget != effective_max_budget:
        cart.explicit_max_budget = effective_max_budget

    authoritative_price = _money(dish.price)
    if existing_item is not None:
        existing_item.quantity = new_qty
        existing_item.unit_price = authoritative_price
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=new_qty,
                unit_price=authoritative_price,
            )
        )

    # Reset any prior order-specific budget override approval so subsequent
    # additions/increases always require fresh explicit approval.
    cart.budget_override_approved = False
    cart.version += 1
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if _retry_on_conflict:
            return add_item_to_cart(
                db, user_profile, payload, _retry_on_conflict=False
            )
        raise
    refreshed = _query_active_cart(db, user_profile.user_id)
    return build_cart_response(db, user_profile, refreshed)


def update_cart_item(
    db: Session,
    user_profile: UserProfile,
    dish_id: str,
    payload: CartUpdateItemRequest,
) -> CartResponse:
    """Update a cart item's absolute quantity, revalidating guardrails & budget."""
    cart = _query_active_cart(db, user_profile.user_id, for_update=True)
    if cart is None:
        raise CartServiceError(
            status_code=404,
            error_code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' is not in your cart.",
            details={"dish_id": dish_id},
        )

    target_id = dish_id.strip()
    item = next((ci for ci in cart.items if ci.dish_id == target_id), None)
    if item is None:
        raise CartServiceError(
            status_code=404,
            error_code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' is not in your cart.",
            details={"dish_id": dish_id},
        )

    dish = item.dish or db.get(Dish, item.dish_id)
    restaurant = cart.restaurant or (
        db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    )

    try:
        merged_extra_allergens = resolve_effective_allergens(
            cart.extra_allergens or [],
            payload.exclude_allergens if payload.exclude_allergens is not None else [],
        )
    except AllergenNormalizationError as exc:
        raise CartServiceError(
            status_code=422,
            error_code="INVALID_ALLERGEN",
            message=str(exc),
            details=exc.to_details(),
        ) from exc

    base_cart_diet = cart.explicit_diet or user_profile.diet
    tightened_diet = resolve_effective_diet(base_cart_diet, payload.requested_diet)
    effective_diet = resolve_effective_diet(user_profile.diet, tightened_diet)

    # Revalidate guardrails when setting quantity (especially increases)
    if payload.quantity >= item.quantity:
        check = validate_dish_for_user(
            dish,
            restaurant,
            user_profile,
            requested_diet=effective_diet,
            requested_allergens=merged_extra_allergens,
        )
        if not check.allowed:
            raise CartServiceError(
                status_code=422,
                error_code=check.error_code or "DIET_VIOLATION",
                message=check.message,
                details=check.details,
            )

    effective_max_budget = _resolve_effective_max_budget(
        cart.explicit_max_budget, payload.max_budget
    )

    projected_pairs: list[tuple[Decimal, int]] = []
    for ci in cart.items:
        d_obj = ci.dish or db.get(Dish, ci.dish_id)
        price = _money(d_obj.price if d_obj else ci.unit_price)
        qty = payload.quantity if ci.dish_id == target_id else ci.quantity
        projected_pairs.append((price, qty))
    _, _, _, projected_total = _compute_totals(projected_pairs)

    _check_explicit_budget_or_raise(
        projected_total=projected_total,
        explicit_max_budget=effective_max_budget,
    )

    mutated = False
    if item.quantity != payload.quantity:
        item.quantity = payload.quantity
        mutated = True
    if dish is not None and _money(item.unit_price) != _money(dish.price):
        item.unit_price = _money(dish.price)
        mutated = True
    if payload.requested_diet is not None and cart.explicit_diet != effective_diet:
        cart.explicit_diet = effective_diet
        mutated = True
    if payload.exclude_allergens is not None and (cart.extra_allergens or []) != merged_extra_allergens:
        cart.extra_allergens = merged_extra_allergens
        mutated = True
    if payload.max_budget is not None and cart.explicit_max_budget != effective_max_budget:
        cart.explicit_max_budget = effective_max_budget
        mutated = True

    if mutated:
        # Reset any prior order-specific budget override approval so subsequent
        # additions/increases always require fresh explicit approval.
        cart.budget_override_approved = False
        cart.version += 1
        db.commit()

    refreshed = _query_active_cart(db, user_profile.user_id)
    return build_cart_response(db, user_profile, refreshed)


def remove_cart_item(
    db: Session,
    user_profile: UserProfile,
    dish_id: str,
) -> CartResponse:
    """Remove a dish from the authenticated user's active cart (even if unsafe)."""
    cart = _query_active_cart(db, user_profile.user_id, for_update=True)
    if cart is None:
        raise CartServiceError(
            status_code=404,
            error_code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' is not in your cart.",
            details={"dish_id": dish_id},
        )

    target_id = dish_id.strip()
    item = next((ci for ci in cart.items if ci.dish_id == target_id), None)
    if item is None:
        raise CartServiceError(
            status_code=404,
            error_code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' is not in your cart.",
            details={"dish_id": dish_id},
        )

    db.delete(item)
    db.flush()

    remaining = [ci for ci in cart.items if ci.dish_id != target_id]
    if not remaining:
        cart.restaurant_id = None
    # Reset any prior order-specific budget override approval so subsequent
    # additions/increases always require fresh explicit approval.
    cart.budget_override_approved = False
    cart.version += 1
    db.commit()

    refreshed = _query_active_cart(db, user_profile.user_id)
    return build_cart_response(db, user_profile, refreshed)


def clear_cart(db: Session, user_profile: UserProfile) -> CartResponse:
    """Clear all items and reset restaurant link on the user's active cart."""
    cart = _query_active_cart(db, user_profile.user_id, for_update=True)
    if cart is None:
        return _build_empty_response(user_profile, None)

    if cart.items or cart.restaurant_id is not None:
        for item in list(cart.items):
            db.delete(item)
        cart.restaurant_id = None
        cart.budget_override_approved = False
        cart.version += 1
        db.commit()

    refreshed = _query_active_cart(db, user_profile.user_id)
    return build_cart_response(db, user_profile, refreshed)


def approve_cart_budget(
    db: Session,
    user_profile: UserProfile,
    payload: CartBudgetApprovalRequest,
) -> CartResponse:
    """Explicitly approve an order-specific budget increase bound to cart ID, version, and total.

    Security invariants:
    - Never alters ``user_profile.default_budget``.
    - Strictly bound to the authenticated user's active ``cart_id`` and exact ``cart_version``.
    - Re-runs ALL dietary, allergen, city, availability, and single-restaurant guardrails
      before committing any staged mutation or approval.
    - Verifies ``approved_total`` matches the exact DB-computed authoritative total.
    - Increments ``cart.version`` so any older order confirmations become stale automatically.
    - Never places an order.
    """
    cart = _query_active_cart(db, user_profile.user_id, for_update=True)
    if cart is None or cart.id != payload.cart_id:
        raise CartServiceError(
            status_code=409,
            error_code="STALE_CART_VERSION",
            message="Your cart has changed. Please refresh and review the updated total.",
        )

    if cart.version != payload.cart_version:
        raise CartServiceError(
            status_code=409,
            error_code="STALE_CART_VERSION",
            message="Your cart has been updated since this warning was shown. Please review the latest total.",
            details={"expected_version": payload.cart_version, "current_version": cart.version},
        )

    approved_total = _money(payload.approved_total)

    if payload.pending_action is not None:
        act = payload.pending_action
        effective_diet = resolve_effective_diet(user_profile.diet, cart.explicit_diet)
        merged_extra_allergens = resolve_effective_allergens([], cart.extra_allergens or [])

        if act.action == "add_item":
            dish = db.get(Dish, act.dish_id.strip())
            restaurant = (
                db.get(Restaurant, dish.restaurant_id)
                if dish is not None
                else None
            )
            if act.restaurant_id and dish is not None and dish.restaurant_id != act.restaurant_id.strip():
                raise CartServiceError(
                    status_code=422,
                    error_code="DISH_NOT_FOUND",
                    message=f"Dish '{act.dish_id}' does not belong to restaurant '{act.restaurant_id}'.",
                )

            check = validate_dish_for_user(
                dish,
                restaurant,
                user_profile,
                requested_diet=effective_diet,
                requested_allergens=merged_extra_allergens,
            )
            if not check.allowed:
                raise CartServiceError(
                    status_code=422,
                    error_code=check.error_code or "DIET_VIOLATION",
                    message=check.message,
                    details=check.details,
                )
            assert dish is not None and restaurant is not None

            if cart.restaurant_id and cart.items and cart.restaurant_id != restaurant.id:
                raise CartServiceError(
                    status_code=409,
                    error_code="CART_RESTAURANT_CONFLICT",
                    message="Your cart already contains items from another restaurant.",
                )

            existing_item = next((ci for ci in cart.items if ci.dish_id == dish.id), None)
            new_qty = (existing_item.quantity if existing_item else 0) + act.quantity
            if new_qty > MAX_CART_ITEM_QUANTITY:
                raise CartServiceError(
                    status_code=422,
                    error_code="MAX_QUANTITY_EXCEEDED",
                    message=f"Maximum quantity per dish is {MAX_CART_ITEM_QUANTITY}.",
                )

            projected_pairs: list[tuple[Decimal, int]] = []
            for ci in cart.items:
                if ci.dish_id == dish.id:
                    continue
                other_dish = ci.dish or db.get(Dish, ci.dish_id)
                projected_pairs.append((_money(other_dish.price if other_dish else ci.unit_price), ci.quantity))
            projected_pairs.append((_money(dish.price), new_qty))
            _, _, _, projected_total = _compute_totals(projected_pairs)

            if approved_total != projected_total:
                raise CartServiceError(
                    status_code=409,
                    error_code="BUDGET_AMOUNT_MISMATCH",
                    message="The proposed total has changed. Please review the latest amount before approving.",
                    details={"approved_total": str(approved_total), "projected_total": str(projected_total)},
                )

            cart.restaurant_id = restaurant.id
            if cart.explicit_max_budget is not None and projected_total > _money(cart.explicit_max_budget):
                cart.explicit_max_budget = projected_total
            cart.budget_override_approved = True

            authoritative_price = _money(dish.price)
            if existing_item is not None:
                existing_item.quantity = new_qty
                existing_item.unit_price = authoritative_price
            else:
                db.add(
                    CartItem(
                        cart_id=cart.id,
                        dish_id=dish.id,
                        quantity=new_qty,
                        unit_price=authoritative_price,
                    )
                )
            cart.version += 1
            db.commit()

        elif act.action == "update_item":
            target_id = act.dish_id.strip()
            item = next((ci for ci in cart.items if ci.dish_id == target_id), None)
            if item is None:
                raise CartServiceError(
                    status_code=404,
                    error_code="DISH_NOT_FOUND",
                    message=f"Dish '{target_id}' is not in your cart.",
                )
            dish = item.dish or db.get(Dish, item.dish_id)
            restaurant = cart.restaurant or (
                db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
            )

            check = validate_dish_for_user(
                dish,
                restaurant,
                user_profile,
                requested_diet=effective_diet,
                requested_allergens=merged_extra_allergens,
            )
            if not check.allowed:
                raise CartServiceError(
                    status_code=422,
                    error_code=check.error_code or "DIET_VIOLATION",
                    message=check.message,
                    details=check.details,
                )

            projected_pairs = []
            for ci in cart.items:
                d_obj = ci.dish or db.get(Dish, ci.dish_id)
                price = _money(d_obj.price if d_obj else ci.unit_price)
                qty = act.quantity if ci.dish_id == target_id else ci.quantity
                projected_pairs.append((price, qty))
            _, _, _, projected_total = _compute_totals(projected_pairs)

            if approved_total != projected_total:
                raise CartServiceError(
                    status_code=409,
                    error_code="BUDGET_AMOUNT_MISMATCH",
                    message="The proposed total has changed. Please review the latest amount before approving.",
                    details={"approved_total": str(approved_total), "projected_total": str(projected_total)},
                )

            item.quantity = act.quantity
            if dish is not None:
                item.unit_price = _money(dish.price)
            if cart.explicit_max_budget is not None and projected_total > _money(cart.explicit_max_budget):
                cart.explicit_max_budget = projected_total
            cart.budget_override_approved = True
            cart.version += 1
            db.commit()
    else:
        current = build_cart_response(db, user_profile, cart)
        if not current.items:
            raise CartServiceError(
                status_code=422,
                error_code="EMPTY_CART",
                message="Cannot approve a budget increase for an empty cart.",
            )
        if not current.guardrail_valid:
            first_issue = current.validation_issues[0] if current.validation_issues else None
            raise CartServiceError(
                status_code=422,
                error_code=first_issue.error_code if first_issue else "DIET_VIOLATION",
                message=(
                    first_issue.message
                    if first_issue
                    else "Budget approval cannot bypass dietary or allergen restrictions."
                ),
            )
        current_total = _money(current.total)
        if approved_total != current_total:
            raise CartServiceError(
                status_code=409,
                error_code="BUDGET_AMOUNT_MISMATCH",
                message="Your cart total has changed. Please review the latest total before approving.",
                details={"approved_total": str(approved_total), "current_total": str(current_total)},
            )
        if cart.explicit_max_budget is not None and current_total > _money(cart.explicit_max_budget):
            cart.explicit_max_budget = current_total
        cart.budget_override_approved = True
        cart.version += 1
        db.commit()

    refreshed = _query_active_cart(db, user_profile.user_id)
    return build_cart_response(db, user_profile, refreshed)
