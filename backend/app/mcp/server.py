"""Official MCP Python SDK (v1.30.0) Streamable HTTP server for Twiggy Genie.

Phase 3A exposes strictly the two catalogue tools:
- ``search_restaurants``
- ``get_menu``

Mounted at the exact endpoint ``/mcp`` with per-request Bearer JWT authentication
and allowlisted structured outputs (never forwarding raw restaurant descriptions).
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
    MCPDishItem,
    MCPMenuOutput,
    MCPRestaurantItem,
    MCPRestaurantSearchOutput,
)
from backend.app.models.catalogue import Restaurant
from backend.app.models.user import User
from backend.app.services.catalogue import (
    DishFilterParams,
    RestaurantSearchParams,
    get_restaurant_menu,
    search_restaurants as search_restaurants_service,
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

    return mcp


def build_protected_mcp_asgi_app(
    mcp_server: FastMCP,
    db_provider_getter=None,
) -> tuple[MCPBearerAuthMiddleware, object]:
    """Return ``(protected_asgi_app, mcp_streamable_starlette_app)``."""
    raw_mcp_app = mcp_server.streamable_http_app()
    protected = MCPBearerAuthMiddleware(raw_mcp_app, db_provider_getter=db_provider_getter)
    return protected, raw_mcp_app
