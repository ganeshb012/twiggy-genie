"""Official MCP Python SDK (v1.30.0) Streamable HTTP server for Twiggy Genie.

Phase 3A–3D exposes the 8 mandatory tools + 3 supplementary cart-editing tools:
Mandatory:
- ``search_restaurants``
- ``get_menu``
- ``add_to_cart``
- ``view_cart``
- ``preview_order``
- ``place_order``
- ``track_order``
- ``cancel_order``
Supplementary:
- ``update_cart_item``
- ``remove_from_cart``
- ``clear_cart``

Mounted at the exact endpoint ``/mcp`` with per-request Bearer JWT authentication
and allowlisted structured outputs (never forwarding raw restaurant descriptions).

NOTE: Backend confirmation token validation proves possession of a fresh
stage-specific single-use challenge bound to the exact order snapshot.
External MCP / AI clients MUST obtain actual human consent between confirmation
stages before invoking ``place_order``.
"""

from contextlib import contextmanager
from decimal import Decimal
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.orm import Session, joinedload

from backend.app.config import get_settings
from backend.app.constants import DietType
from backend.app.database.session import get_db
from backend.app.guardrails import (
    AllergenNormalizationError,
    build_safe_restaurant_summary,
)
from backend.app.mcp.auth import (
    MCPBearerAuthMiddleware,
    get_current_mcp_db_provider,
    get_current_mcp_user_id,
)
from backend.app.mcp.schemas import (
    MCPCancelOrderOutput,
    MCPCartBudgetStatus,
    MCPCartItem,
    MCPCartOutput,
    MCPCartRestaurantInfo,
    MCPCartValidationIssue,
    MCPDeliveryAddress,
    MCPDishItem,
    MCPMenuOutput,
    MCPOrderDetailOutput,
    MCPOrderItem,
    MCPOrderPreviewOutput,
    MCPOrderRestaurantInfo,
    MCPOrderStatusHistoryEntry,
    MCPPlacedOrder,
    MCPPlaceOrderOutput,
    MCPRestaurantItem,
    MCPRestaurantSearchOutput,
)
from backend.app.models.catalogue import Restaurant
from backend.app.models.user import User
from backend.app.schemas.cart import (
    CartAddItemRequest,
    CartUpdateItemRequest,
    MAX_CART_ITEM_QUANTITY,
)
from backend.app.services.cart import (
    CartServiceError,
    add_item_to_cart,
    clear_cart as clear_cart_service,
    get_cart_for_user,
    remove_cart_item,
    update_cart_item as update_cart_item_service,
)
from backend.app.services.catalogue import (
    DishFilterParams,
    RestaurantSearchParams,
    get_restaurant_menu,
    search_restaurants as search_restaurants_service,
)
from backend.app.services.order import (
    OrderServiceError,
    place_order as place_order_service,
    preview_order as preview_order_service,
)
from backend.app.services.order_lifecycle import (
    cancel_order as cancel_order_service,
    get_order_detail,
)


@contextmanager
def _session_scope():
    """Obtain a DB session using the request-scoped dependency provider."""
    dep = get_current_mcp_db_provider()
    gen = dep()
    try:
        db: Session = next(gen)
        yield db
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def _load_authenticated_profile(db: Session):
    user_id = get_current_mcp_user_id()
    user = (
        db.query(User)
        .options(joinedload(User.profile))
        .filter(User.id == user_id)
        .first()
    )
    if user is None or not user.is_active or user.profile is None:
        raise ToolError("Authenticated user profile could not be loaded.")
    return user.profile


def _to_safe_mcp_restaurant(db: Session, summary) -> MCPRestaurantItem:
    """Build allowlisted MCP restaurant payload without raw description."""
    rest = db.get(Restaurant, summary.id)
    if rest is not None:
        safe = build_safe_restaurant_summary(rest)
        summary_text = safe.summary_text
    else:
        availability = "open" if summary.is_open else "closed"
        summary_text = (
            f"{summary.name} ({summary.id}) — {summary.cuisine} in {summary.city}. "
            f"Rating: {summary.rating}/5. Hours: {summary.open_hours} ({availability})."
        )
    return MCPRestaurantItem(
        id=summary.id,
        name=summary.name,
        city=summary.city,
        cuisine=summary.cuisine,
        rating=summary.rating,
        open_hours=summary.open_hours,
        is_open=summary.is_open,
        is_deliverable=summary.is_deliverable,
        unavailable_reason=summary.unavailable_reason,
        price_band=summary.price_band,
        distance_km=summary.distance_km,
        travel_minutes=summary.travel_minutes,
        estimated_eta_minutes=summary.estimated_eta_minutes,
        min_matching_price=summary.min_matching_price,
        matching_dish_count=summary.matching_dish_count,
        summary_text=summary_text,
    )


def create_mcp_server() -> FastMCP:
    settings = get_settings()
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=settings.mcp_allowed_host_list,
        allowed_origins=settings.mcp_allowed_origin_list,
    )

    mcp = FastMCP(
        name="Twiggy Genie MCP",
        instructions=(
            "Food ordering catalogue tools for Twiggy Genie. "
            "All dietary, allergen, and city restrictions from the authenticated "
            "user's profile are enforced automatically on the server."
        ),
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=False,
        transport_security=transport_security,
    )

    @mcp.tool(
        name="search_restaurants",
        description=(
            "Search restaurants in the Twiggy catalogue using the authenticated "
            "user's profile restrictions (city, diet, allergens) and optional filters. "
            "Closed restaurants are excluded unless include_closed=true."
        ),
    )
    def search_restaurants(
        city: str | None = None,
        name: str | None = None,
        dish_name: str | None = None,
        cuisine: str | None = None,
        diet: DietType | None = None,
        jain_friendly: bool | None = None,
        exclude_allergens: list[str] | None = None,
        max_price: float | None = None,
        min_rating: float | None = None,
        spice_level: int | None = None,
        min_spice: int | None = None,
        max_spice: int | None = None,
        max_eta: int | None = None,
        include_closed: bool = False,
        sort_by: Literal["rating", "eta", "name", "price", "price_band"] = "rating",
        sort_order: Literal["asc", "desc"] | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> MCPRestaurantSearchOutput:
        if page < 1:
            raise ToolError("page must be >= 1.")
        if page_size < 1 or page_size > 100:
            raise ToolError("page_size must be between 1 and 100.")
        if max_price is not None and max_price <= 0:
            raise ToolError("max_price must be greater than 0.")
        if min_rating is not None and not (0 <= min_rating <= 5):
            raise ToolError("min_rating must be between 0 and 5.")
        for label, val in (
            ("spice_level", spice_level),
            ("min_spice", min_spice),
            ("max_spice", max_spice),
        ):
            if val is not None and not (0 <= val <= 5):
                raise ToolError(f"{label} must be between 0 and 5.")
        if max_eta is not None and max_eta <= 0:
            raise ToolError("max_eta must be greater than 0.")

        params = RestaurantSearchParams(
            city=city,
            name=name,
            cuisine=cuisine,
            min_rating=Decimal(str(min_rating)) if min_rating is not None else None,
            include_closed=include_closed,
            dish_filters=DishFilterParams(
                dish_name=dish_name,
                diet=diet,
                jain_friendly=jain_friendly,
                exclude_allergens=tuple(exclude_allergens or []),
                max_price=Decimal(str(max_price)) if max_price is not None else None,
                spice_level=spice_level,
                min_spice=min_spice,
                max_spice=max_spice,
                max_eta=max_eta,
            ),
            sort_by=sort_by,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
        )
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                result = search_restaurants_service(db, profile, params)
                safe_items = [
                    _to_safe_mcp_restaurant(db, item) for item in result.items
                ]
        except AllergenNormalizationError as exc:
            raise ToolError(f"{exc.error_code}: {exc}") from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to search restaurants.") from exc

        return MCPRestaurantSearchOutput(
            items=safe_items,
            total=result.total,
            page=result.page,
            page_size=result.page_size,
            total_pages=result.total_pages,
            applied_city=result.applied_city,
            applied_diet=result.applied_diet,
            applied_excluded_allergens=result.applied_excluded_allergens,
            include_closed=result.include_closed,
        )

    @mcp.tool(
        name="get_menu",
        description=(
            "Retrieve the menu for a specific restaurant ID (e.g. R001) filtered by "
            "the authenticated user's dietary/allergen profile and optional dish filters."
        ),
    )
    def get_menu(
        restaurant_id: str,
        dish_name: str | None = None,
        diet: DietType | None = None,
        jain_friendly: bool | None = None,
        exclude_allergens: list[str] | None = None,
        max_price: float | None = None,
        min_rating: float | None = None,
        spice_level: int | None = None,
        min_spice: int | None = None,
        max_spice: int | None = None,
        max_eta: int | None = None,
        sort_by: Literal["rating", "price", "eta", "spice_level", "name"] = "rating",
        sort_order: Literal["asc", "desc"] | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> MCPMenuOutput:
        rid = restaurant_id.strip()
        if not rid:
            raise ToolError("restaurant_id is required.")
        if page < 1:
            raise ToolError("page must be >= 1.")
        if page_size < 1 or page_size > 100:
            raise ToolError("page_size must be between 1 and 100.")
        if max_price is not None and max_price <= 0:
            raise ToolError("max_price must be greater than 0.")
        if min_rating is not None and not (0 <= min_rating <= 5):
            raise ToolError("min_rating must be between 0 and 5.")
        for label, val in (
            ("spice_level", spice_level),
            ("min_spice", min_spice),
            ("max_spice", max_spice),
        ):
            if val is not None and not (0 <= val <= 5):
                raise ToolError(f"{label} must be between 0 and 5.")
        if max_eta is not None and max_eta <= 0:
            raise ToolError("max_eta must be greater than 0.")

        filters = DishFilterParams(
            dish_name=dish_name,
            diet=diet,
            jain_friendly=jain_friendly,
            exclude_allergens=tuple(exclude_allergens or []),
            max_price=Decimal(str(max_price)) if max_price is not None else None,
            min_rating=Decimal(str(min_rating)) if min_rating is not None else None,
            spice_level=spice_level,
            min_spice=min_spice,
            max_spice=max_spice,
            max_eta=max_eta,
        )
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                menu = get_restaurant_menu(
                    db,
                    rid,
                    profile,
                    filters,
                    sort_by=sort_by,
                    sort_order=sort_order,
                    page=page,
                    page_size=page_size,
                )
                if menu is None:
                    raise ToolError(f"RESTAURANT_NOT_FOUND: Restaurant '{rid}' not found.")
                safe_rest = _to_safe_mcp_restaurant(db, menu.restaurant)
        except AllergenNormalizationError as exc:
            raise ToolError(f"{exc.error_code}: {exc}") from exc
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to retrieve restaurant menu.") from exc

        return MCPMenuOutput(
            restaurant=safe_rest,
            items=[
                MCPDishItem(
                    id=d.id,
                    restaurant_id=d.restaurant_id,
                    name=d.name,
                    veg_type=d.veg_type,
                    jain_friendly=d.jain_friendly,
                    spice_level=d.spice_level,
                    allergens=list(d.allergens),
                    price=d.price,
                    prep_minutes=d.prep_minutes,
                    travel_minutes=d.travel_minutes,
                    eta_minutes=d.eta_minutes,
                    rating=d.rating,
                )
                for d in menu.items
            ],
            total=menu.total,
            page=menu.page,
            page_size=menu.page_size,
            total_pages=menu.total_pages,
            applied_diet=menu.applied_diet,
            applied_excluded_allergens=menu.applied_excluded_allergens,
        )

    def _to_mcp_cart(cart_resp) -> MCPCartOutput:
        return MCPCartOutput(
            cart_id=cart_resp.cart_id,
            cart_version=cart_resp.cart_version,
            restaurant=(
                MCPCartRestaurantInfo(**cart_resp.restaurant.model_dump())
                if cart_resp.restaurant is not None
                else None
            ),
            items=[MCPCartItem(**i.model_dump()) for i in cart_resp.items],
            subtotal=cart_resp.subtotal,
            delivery_fee=cart_resp.delivery_fee,
            tax=cart_resp.tax,
            total=cart_resp.total,
            estimated_eta_minutes=cart_resp.estimated_eta_minutes,
            travel_minutes=cart_resp.travel_minutes,
            distance_km=cart_resp.distance_km,
            applied_diet=cart_resp.applied_diet,
            applied_excluded_allergens=list(cart_resp.applied_excluded_allergens),
            budget=MCPCartBudgetStatus(**cart_resp.budget.model_dump()),
            guardrail_valid=cart_resp.guardrail_valid,
            validation_issues=[
                MCPCartValidationIssue(**v.model_dump())
                for v in cart_resp.validation_issues
            ],
            requires_additional_confirmation=cart_resp.requires_additional_confirmation,
            confirmation_threshold=cart_resp.confirmation_threshold,
        )

    @mcp.tool(
        name="add_to_cart",
        description=(
            "Add a dish (by exact dish_id, e.g. D0001) to the authenticated user's "
            "active cart. Enforces dietary, allergen, availability, single-restaurant, "
            "and budget guardrails on the server. Never accepts client-supplied prices "
            "or user_id, and never silently replaces an existing cart."
        ),
    )
    def add_to_cart(
        dish_id: str,
        quantity: int = 1,
        restaurant_id: str | None = None,
        requested_diet: DietType | None = None,
        exclude_allergens: list[str] | None = None,
        max_budget: float | None = None,
        replace_cart: bool = False,
    ) -> MCPCartOutput:
        did = dish_id.strip()
        if not did:
            raise ToolError("DISH_NOT_FOUND: dish_id is required.")
        if quantity < 1 or quantity > MAX_CART_ITEM_QUANTITY:
            raise ToolError(
                f"INVALID_QUANTITY: quantity must be between 1 and {MAX_CART_ITEM_QUANTITY}."
            )
        if max_budget is not None and max_budget < 0:
            raise ToolError("INVALID_BUDGET: max_budget must be >= 0.")

        payload = CartAddItemRequest(
            dish_id=did,
            restaurant_id=restaurant_id.strip() if restaurant_id else None,
            quantity=quantity,
            requested_diet=requested_diet,
            exclude_allergens=list(exclude_allergens or []),
            max_budget=Decimal(str(max_budget)) if max_budget is not None else None,
            replace_cart=replace_cart,
        )
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                cart_resp = add_item_to_cart(db, profile, payload)
        except CartServiceError as exc:
            raise ToolError(f"{exc.error_code}: {exc.message}") from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to add item to cart.") from exc

        return _to_mcp_cart(cart_resp)

    @mcp.tool(
        name="update_cart_item",
        description=(
            "Supplementary tool: set the absolute quantity of a dish in the "
            "authenticated user's active cart. Enforces guardrails, budget caps, "
            "cart versioning, and invalidates stale order confirmations."
        ),
    )
    def update_cart_item(
        dish_id: str,
        quantity: int,
        requested_diet: DietType | None = None,
        exclude_allergens: list[str] | None = None,
        max_budget: float | None = None,
    ) -> MCPCartOutput:
        did = dish_id.strip()
        if not did:
            raise ToolError("DISH_NOT_FOUND: dish_id is required.")
        if quantity < 1 or quantity > MAX_CART_ITEM_QUANTITY:
            raise ToolError(
                f"INVALID_QUANTITY: quantity must be between 1 and {MAX_CART_ITEM_QUANTITY}."
            )
        if max_budget is not None and max_budget < 0:
            raise ToolError("INVALID_BUDGET: max_budget must be >= 0.")

        payload = CartUpdateItemRequest(
            quantity=quantity,
            requested_diet=requested_diet,
            exclude_allergens=exclude_allergens,
            max_budget=Decimal(str(max_budget)) if max_budget is not None else None,
        )
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                cart_resp = update_cart_item_service(db, profile, did, payload)
        except CartServiceError as exc:
            raise ToolError(f"{exc.error_code}: {exc.message}") from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to update cart item.") from exc

        return _to_mcp_cart(cart_resp)

    @mcp.tool(
        name="remove_from_cart",
        description=(
            "Supplementary tool: remove a specific dish from the authenticated user's "
            "active cart (allowed even if the dish became unavailable or unsafe). "
            "Never removes unrelated items."
        ),
    )
    def remove_from_cart(dish_id: str) -> MCPCartOutput:
        did = dish_id.strip()
        if not did:
            raise ToolError("DISH_NOT_FOUND: dish_id is required.")
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                cart_resp = remove_cart_item(db, profile, did)
        except CartServiceError as exc:
            raise ToolError(f"{exc.error_code}: {exc.message}") from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to remove item from cart.") from exc

        return _to_mcp_cart(cart_resp)

    @mcp.tool(
        name="clear_cart",
        description=(
            "Supplementary tool: clear all items from only the authenticated user's "
            "active cart and increment cart version."
        ),
    )
    def clear_cart() -> MCPCartOutput:
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                cart_resp = clear_cart_service(db, profile)
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to clear cart.") from exc

        return _to_mcp_cart(cart_resp)

    @mcp.tool(
        name="view_cart",
        description=(
            "View the authenticated user's active cart, revalidated against their "
            "latest profile restrictions, catalogue prices, ETA, and budget rules."
        ),
    )
    def view_cart() -> MCPCartOutput:
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                cart_resp = get_cart_for_user(db, profile)
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to load cart.") from exc

        return _to_mcp_cart(cart_resp)

    @mcp.tool(
        name="preview_order",
        description=(
            "Validate the authenticated user's active cart and generate a snapshot-bound "
            "single-use confirmation_id. You MUST display the complete preview (items, "
            "total, ETA, delivery address, and any approval warnings) to the human user "
            "and obtain explicit consent BEFORE calling place_order. "
            "Previewing an order NEVER creates or places an order."
        ),
    )
    def preview_order() -> MCPOrderPreviewOutput:
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                prev = preview_order_service(db, profile)
        except OrderServiceError as exc:
            raise ToolError(f"{exc.error_code}: {exc.message}") from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to preview order.") from exc

        return MCPOrderPreviewOutput(
            confirmation_id=prev.confirmation_id,
            confirmation_stage=prev.confirmation_stage,
            cart_id=prev.cart_id,
            cart_version=prev.cart_version,
            restaurant_id=prev.restaurant_id,
            restaurant_name=prev.restaurant_name,
            items=[MCPOrderItem(**i.model_dump()) for i in prev.items],
            subtotal=prev.subtotal,
            delivery_fee=prev.delivery_fee,
            tax=prev.tax,
            total=prev.total,
            estimated_eta_minutes=prev.estimated_eta_minutes,
            delivery_address=MCPDeliveryAddress(**prev.delivery_address.model_dump()),
            expires_at=prev.expires_at,
            requires_budget_approval=prev.requires_budget_approval,
            requires_additional_confirmation=prev.requires_additional_confirmation,
            budget_message=prev.budget_message,
        )

    @mcp.tool(
        name="place_order",
        description=(
            "Place an order atomically using a valid, unexpired single-use confirmation_id "
            "from preview_order (or from a prior approval stage). NEVER call this without "
            "first obtaining explicit human consent. If the response status is "
            "BUDGET_APPROVAL_REQUIRED or ADDITIONAL_CONFIRMATION_REQUIRED, no order has "
            "been created: present the new confirmation request to the human user and only "
            "call place_order again with the newly returned confirmation_id after approval."
        ),
    )
    def place_order(confirmation_id: str) -> MCPPlaceOrderOutput:
        raw_token = confirmation_id.strip()
        if not raw_token:
            raise ToolError("CONFIRMATION_INVALID: confirmation_id is required.")

        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                placed = place_order_service(db, profile, raw_token)
        except OrderServiceError as exc:
            if exc.error_code in (
                "BUDGET_APPROVAL_REQUIRED",
                "ADDITIONAL_CONFIRMATION_REQUIRED",
            ):
                total_raw = exc.details.get("total")
                return MCPPlaceOrderOutput(
                    status=exc.error_code,  # type: ignore[arg-type]
                    order_placed=False,
                    error_code=exc.error_code,
                    message=exc.message,
                    confirmation_id=str(exc.details.get("confirmation_id", "")),
                    confirmation_stage=str(exc.details.get("confirmation_stage", "")),
                    expires_at=(
                        str(exc.details["expires_at"])
                        if exc.details.get("expires_at") is not None
                        else None
                    ),
                    total=Decimal(str(total_raw)) if total_raw is not None else None,
                    requires_additional_confirmation=bool(
                        exc.details.get("requires_additional_confirmation", False)
                    ),
                )
            raise ToolError(f"{exc.error_code}: {exc.message}") from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to place order.") from exc

        return MCPPlaceOrderOutput(
            status="PLACED",
            order_placed=True,
            message="Order placed successfully.",
            order=MCPPlacedOrder(
                order_id=placed.order_id,
                status=placed.status,
                user_id=placed.user_id,
                restaurant_id=placed.restaurant_id,
                items=[MCPOrderItem(**i.model_dump()) for i in placed.items],
                subtotal=placed.subtotal,
                delivery_fee=placed.delivery_fee,
                tax=placed.tax,
                total=placed.total,
                delivery_address=MCPDeliveryAddress(**placed.delivery_address.model_dump()),
                estimated_eta_minutes=placed.estimated_eta_minutes,
                created_at=placed.created_at,
            ),
        )

    def _to_mcp_order_detail(detail) -> MCPOrderDetailOutput:
        return MCPOrderDetailOutput(
            order_id=detail.order_id,
            user_id=detail.user_id,
            restaurant=MCPOrderRestaurantInfo(**detail.restaurant.model_dump()),
            items=[MCPOrderItem(**i.model_dump()) for i in detail.items],
            subtotal=detail.subtotal,
            delivery_fee=detail.delivery_fee,
            tax=detail.tax,
            total=detail.total,
            delivery_address=MCPDeliveryAddress(**detail.delivery_address.model_dump()),
            estimated_eta_minutes=detail.estimated_eta_minutes,
            status=detail.status,
            can_cancel=detail.can_cancel,
            status_updated_at=detail.status_updated_at,
            cancelled_at=detail.cancelled_at,
            cancellation_reason=detail.cancellation_reason,
            created_at=detail.created_at,
            status_history=[
                MCPOrderStatusHistoryEntry(**h.model_dump())
                for h in detail.status_history
            ],
        )

    @mcp.tool(
        name="track_order",
        description=(
            "Track a persisted order belonging to the authenticated user by exact "
            "order_id. Returns current status (PLACED, ACCEPTED, PREPARING, "
            "OUT_FOR_DELIVERY, DELIVERED, CANCELLED), ordered items, ETA, "
            "persisted status history, and cancellation eligibility."
        ),
    )
    def track_order(order_id: str) -> MCPOrderDetailOutput:
        oid = order_id.strip()
        if not oid:
            raise ToolError("ORDER_NOT_FOUND: order_id is required.")
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                detail = get_order_detail(db, profile.user_id, oid)
        except OrderServiceError as exc:
            raise ToolError(f"{exc.error_code}: {exc.message}") from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to track order.") from exc

        return _to_mcp_order_detail(detail)

    @mcp.tool(
        name="cancel_order",
        description=(
            "Cancel an order belonging to the authenticated user. Cancellation is "
            "allowed ONLY in PLACED or ACCEPTED status (idempotent if already "
            "CANCELLED). Rejected in PREPARING, OUT_FOR_DELIVERY, or DELIVERED."
        ),
    )
    def cancel_order(order_id: str, reason: str | None = None) -> MCPCancelOrderOutput:
        oid = order_id.strip()
        if not oid:
            raise ToolError("ORDER_NOT_FOUND: order_id is required.")
        try:
            with _session_scope() as db:
                profile = _load_authenticated_profile(db)
                detail = cancel_order_service(
                    db,
                    profile.user_id,
                    oid,
                    reason=reason,
                )
        except OrderServiceError as exc:
            raise ToolError(f"{exc.error_code}: {exc.message}") from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError("Failed to cancel order.") from exc

        return MCPCancelOrderOutput(
            order_id=detail.order_id,
            status=detail.status,
            cancelled=detail.status == "CANCELLED",
            message=(
                f"Order '{detail.order_id}' is cancelled."
                if detail.status == "CANCELLED"
                else f"Order '{detail.order_id}' status is {detail.status}."
            ),
            cancelled_at=detail.cancelled_at,
            cancellation_reason=detail.cancellation_reason,
            order=_to_mcp_order_detail(detail),
        )

    return mcp


def build_protected_mcp_asgi_app(
    mcp_server: FastMCP,
    db_provider_getter=None,
) -> tuple[MCPBearerAuthMiddleware, object]:
    """Return ``(protected_asgi_app, mcp_streamable_starlette_app)``."""
    raw_mcp_app = mcp_server.streamable_http_app()
    protected = MCPBearerAuthMiddleware(raw_mcp_app, db_provider_getter=db_provider_getter)
    return protected, raw_mcp_app
