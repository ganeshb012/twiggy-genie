"""Reusable restaurant search, menu retrieval, and dietary filtering services.

Designed to be shared by:
- FastAPI REST endpoints (Phase 2A)
- Remote MCP server tools (Phase 3)
- LangGraph Genie AI agent (Phase 4)
"""

from dataclasses import dataclass
from decimal import Decimal
import math

from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from backend.app.constants import SUPPORTED_ALLERGENS
from backend.app.guardrails.text_safety import sanitize_untrusted_description
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.user import UserProfile
from backend.app.schemas.catalogue import (
    DishResponse,
    DishSortBy,
    MenuResponse,
    RestaurantDetail,
    RestaurantListResponse,
    RestaurantSortBy,
    RestaurantSummary,
    SortOrder,
)
from backend.app.services.eta import (
    calculate_delivery_eta,
    estimate_travel_minutes,
    haversine_km,
    resolve_user_coordinates,
)

# Restrictiveness rank: higher number = stricter dietary restriction.
_DIET_STRICTNESS: dict[str, int] = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}


@dataclass(frozen=True)
class DishFilterParams:
    dish_name: str | None = None
    diet: str | None = None
    jain_friendly: bool | None = None
    exclude_allergens: tuple[str, ...] = ()
    max_price: Decimal | None = None
    min_rating: Decimal | None = None
    spice_level: int | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    max_eta: int | None = None


@dataclass(frozen=True)
class RestaurantSearchParams:
    city: str | None = None
    name: str | None = None
    cuisine: str | None = None
    min_rating: Decimal | None = None
    include_closed: bool = False
    dish_filters: DishFilterParams = DishFilterParams()
    sort_by: RestaurantSortBy = "rating"
    sort_order: SortOrder | None = None
    page: int = 1
    page_size: int = 20


def resolve_effective_diet(profile_diet: str, requested_diet: str | None) -> str:
    """Return the strictest diet between the user profile and the query filter."""
    if not requested_diet:
        return profile_diet
    p_rank = _DIET_STRICTNESS.get(profile_diet, 2)
    r_rank = _DIET_STRICTNESS.get(requested_diet, 0)
    return profile_diet if p_rank >= r_rank else requested_diet


def resolve_effective_allergens(
    profile_allergens: list[str] | None,
    requested_allergens: tuple[str, ...],
) -> list[str]:
    """Return the sorted union of profile allergens and query allergen exclusions."""
    merged: set[str] = set()
    for item in list(profile_allergens or []) + list(requested_allergens):
        normalized = item.strip().lower()
        if normalized:
            if normalized not in SUPPORTED_ALLERGENS:
                raise ValueError(
                    f"Unsupported allergen '{item}'. "
                    f"Supported: {', '.join(SUPPORTED_ALLERGENS)}"
                )
            merged.add(normalized)
    return sorted(merged)


def dish_matches_filters(
    dish: Dish,
    *,
    effective_diet: str,
    excluded_allergens: set[str],
    filters: DishFilterParams,
    travel_minutes: int,
    apply_min_rating: bool = False,
) -> bool:
    """Check whether a single dish simultaneously satisfies ALL active constraints."""
    # Dietary restriction
    if effective_diet == "jain":
        if dish.veg_type != "veg" or not dish.jain_friendly:
            return False
    elif effective_diet == "veg":
        if dish.veg_type != "veg":
            return False
    elif effective_diet == "eggetarian":
        if dish.veg_type not in ("veg", "egg"):
            return False

    if filters.jain_friendly is True and not dish.jain_friendly:
        return False
    if filters.jain_friendly is False and dish.jain_friendly:
        return False

    # Allergen exclusion
    if excluded_allergens:
        dish_allergens = {str(a).strip().lower() for a in (dish.allergens or [])}
        if dish_allergens & excluded_allergens:
            return False

    # Dish name substring match
    if filters.dish_name:
        if filters.dish_name.strip().lower() not in dish.name.lower():
            return False

    # Price
    if filters.max_price is not None and dish.price > filters.max_price:
        return False

    # Rating (used directly in menu search; restaurant search filters restaurant rating)
    if apply_min_rating and filters.min_rating is not None:
        if dish.rating < filters.min_rating:
            return False

    # Spice level (exact or range, supporting 0..5)
    if filters.spice_level is not None and dish.spice_level != filters.spice_level:
        return False
    if filters.min_spice is not None and dish.spice_level < filters.min_spice:
        return False
    if filters.max_spice is not None and dish.spice_level > filters.max_spice:
        return False

    # Delivery ETA = prep_minutes + travel_minutes
    if filters.max_eta is not None and (dish.prep_minutes + travel_minutes) > filters.max_eta:
        return False

    return True


def _has_active_dish_filters(filters: DishFilterParams) -> bool:
    return any(
        [
            filters.dish_name is not None,
            filters.diet is not None,
            filters.jain_friendly is not None,
            len(filters.exclude_allergens) > 0,
            filters.max_price is not None,
            filters.spice_level is not None,
            filters.min_spice is not None,
            filters.max_spice is not None,
            filters.max_eta is not None,
        ]
    )


def _compute_deliverability(
    restaurant: Restaurant, user_city: str
) -> tuple[bool, str | None]:
    same_city = restaurant.city.strip().lower() == user_city.strip().lower()
    if restaurant.is_open and same_city:
        return True, None
    if not restaurant.is_open and not same_city:
        return False, "closed_and_outside_delivery_city"
    if not restaurant.is_open:
        return False, "closed"
    return False, "outside_delivery_city"


def _build_restaurant_summary(
    restaurant: Restaurant,
    *,
    user_city: str,
    user_lat: Decimal,
    user_lng: Decimal,
    matching_dishes: list[Dish],
) -> RestaurantSummary:
    dist_km = haversine_km(
        float(restaurant.lat),
        float(restaurant.lng),
        float(user_lat),
        float(user_lng),
    )
    travel_min = estimate_travel_minutes(dist_km)
    safe_desc, flagged = sanitize_untrusted_description(restaurant.description)
    is_deliverable, unavailable_reason = _compute_deliverability(restaurant, user_city)

    min_eta: int | None = None
    min_price: Decimal | None = None
    if matching_dishes:
        min_eta = min(d.prep_minutes + travel_min for d in matching_dishes)
        min_price = min(d.price for d in matching_dishes)

    return RestaurantSummary(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=safe_desc,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        is_deliverable=is_deliverable,
        unavailable_reason=unavailable_reason,
        price_band=restaurant.price_band,
        distance_km=round(dist_km, 2),
        travel_minutes=travel_min,
        estimated_eta_minutes=min_eta,
        min_matching_price=min_price,
        matching_dish_count=len(matching_dishes),
        has_untrusted_description=flagged,
    )


def search_restaurants(
    db: Session,
    user_profile: UserProfile,
    params: RestaurantSearchParams,
) -> RestaurantListResponse:
    """Search restaurants with user-aware dietary/allergen constraints and ETA."""
    user_lat, user_lng = resolve_user_coordinates(user_profile)
    applied_city = (params.city or user_profile.city).strip()
    effective_diet = resolve_effective_diet(user_profile.diet, params.dish_filters.diet)
    excluded_allergens = resolve_effective_allergens(
        user_profile.allergens, params.dish_filters.exclude_allergens
    )
    excluded_set = set(excluded_allergens)

    query = db.query(Restaurant).options(selectinload(Restaurant.dishes))
    query = query.filter(func.lower(Restaurant.city) == applied_city.lower())

    if not params.include_closed:
        query = query.filter(Restaurant.is_open.is_(True))

    if params.name:
        query = query.filter(Restaurant.name.ilike(f"%{params.name.strip()}%"))

    if params.cuisine:
        query = query.filter(func.lower(Restaurant.cuisine) == params.cuisine.strip().lower())

    if params.min_rating is not None:
        query = query.filter(Restaurant.rating >= params.min_rating)

    restaurants = query.all()
    require_match = (
        _has_active_dish_filters(params.dish_filters)
        or effective_diet != "nonveg"
        or len(excluded_set) > 0
    )

    summaries: list[RestaurantSummary] = []
    for restaurant in restaurants:
        dist_km = haversine_km(
            float(restaurant.lat),
            float(restaurant.lng),
            float(user_lat),
            float(user_lng),
        )
        travel_min = estimate_travel_minutes(dist_km)
        matching_dishes = [
            d
            for d in restaurant.dishes
            if dish_matches_filters(
                d,
                effective_diet=effective_diet,
                excluded_allergens=excluded_set,
                filters=params.dish_filters,
                travel_minutes=travel_min,
                apply_min_rating=False,
            )
        ]

        if require_match and not matching_dishes:
            continue

        summaries.append(
            _build_restaurant_summary(
                restaurant,
                user_city=user_profile.city,
                user_lat=user_lat,
                user_lng=user_lng,
                matching_dishes=matching_dishes,
            )
        )

    # Deterministic sorting with restaurant ID as final tie-breaker
    default_order: SortOrder = "desc" if params.sort_by == "rating" else "asc"
    order: SortOrder = params.sort_order or default_order
    reverse = order == "desc"

    def _sort_key(item: RestaurantSummary):
        if params.sort_by == "rating":
            val = float(item.rating)
            return (-val if reverse else val, item.id)
        if params.sort_by == "eta":
            val = item.estimated_eta_minutes if item.estimated_eta_minutes is not None else 10**9
            return (-val if reverse else val, -float(item.rating), item.id)
        if params.sort_by == "price":
            val = float(item.min_matching_price) if item.min_matching_price is not None else 10**9
            return (-val if reverse else val, item.id)
        if params.sort_by == "price_band":
            val = item.price_band
            return (-val if reverse else val, item.id)
        # name
        name_key = item.name.lower()
        return (name_key, item.id)

    if params.sort_by == "name" and reverse:
        summaries.sort(key=lambda x: (x.name.lower(), x.id), reverse=True)
    else:
        summaries.sort(key=_sort_key)

    total = len(summaries)
    total_pages = max(1, math.ceil(total / params.page_size)) if total > 0 else 0
    start = (params.page - 1) * params.page_size
    page_items = summaries[start : start + params.page_size]

    return RestaurantListResponse(
        items=page_items,
        total=total,
        page=params.page,
        page_size=params.page_size,
        total_pages=total_pages,
        applied_city=applied_city,
        applied_diet=effective_diet,  # type: ignore[arg-type]
        applied_excluded_allergens=excluded_allergens,  # type: ignore[arg-type]
        include_closed=params.include_closed,
    )


def get_restaurant_detail(
    db: Session,
    restaurant_id: str,
    user_profile: UserProfile,
) -> RestaurantDetail | None:
    """Fetch a single restaurant by exact ID, including availability & ETA metadata."""
    restaurant = (
        db.query(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .filter(Restaurant.id == restaurant_id.strip())
        .first()
    )
    if restaurant is None:
        return None

    user_lat, user_lng = resolve_user_coordinates(user_profile)
    dist_km = haversine_km(
        float(restaurant.lat),
        float(restaurant.lng),
        float(user_lat),
        float(user_lng),
    )
    travel_min = estimate_travel_minutes(dist_km)
    effective_diet = resolve_effective_diet(user_profile.diet, None)
    excluded_set = set(resolve_effective_allergens(user_profile.allergens, ()))

    matching_dishes = [
        d
        for d in restaurant.dishes
        if dish_matches_filters(
            d,
            effective_diet=effective_diet,
            excluded_allergens=excluded_set,
            filters=DishFilterParams(),
            travel_minutes=travel_min,
            apply_min_rating=False,
        )
    ]

    summary = _build_restaurant_summary(
        restaurant,
        user_city=user_profile.city,
        user_lat=user_lat,
        user_lng=user_lng,
        matching_dishes=matching_dishes,
    )
    return RestaurantDetail(**summary.model_dump(), total_dishes=len(restaurant.dishes))


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    user_profile: UserProfile,
    filters: DishFilterParams,
    *,
    sort_by: DishSortBy = "rating",
    sort_order: SortOrder | None = None,
    page: int = 1,
    page_size: int = 25,
) -> MenuResponse | None:
    """Fetch a restaurant's menu filtered by profile restrictions & query criteria."""
    restaurant = (
        db.query(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .filter(Restaurant.id == restaurant_id.strip())
        .first()
    )
    if restaurant is None:
        return None

    user_lat, user_lng = resolve_user_coordinates(user_profile)
    effective_diet = resolve_effective_diet(user_profile.diet, filters.diet)
    excluded_allergens = resolve_effective_allergens(
        user_profile.allergens, filters.exclude_allergens
    )
    excluded_set = set(excluded_allergens)

    dist_km = haversine_km(
        float(restaurant.lat),
        float(restaurant.lng),
        float(user_lat),
        float(user_lng),
    )
    travel_min = estimate_travel_minutes(dist_km)

    matched: list[Dish] = [
        d
        for d in restaurant.dishes
        if dish_matches_filters(
            d,
            effective_diet=effective_diet,
            excluded_allergens=excluded_set,
            filters=filters,
            travel_minutes=travel_min,
            apply_min_rating=True,
        )
    ]

    default_order: SortOrder = "desc" if sort_by == "rating" else "asc"
    order: SortOrder = sort_order or default_order
    reverse = order == "desc"

    def _dish_sort_key(d: Dish):
        if sort_by == "rating":
            val = float(d.rating)
            return (-val if reverse else val, d.id)
        if sort_by == "price":
            val = float(d.price)
            return (-val if reverse else val, d.id)
        if sort_by == "eta":
            val = d.prep_minutes + travel_min
            return (-val if reverse else val, d.id)
        if sort_by == "spice_level":
            val = d.spice_level
            return (-val if reverse else val, d.id)
        return (d.name.lower(), d.id)

    if sort_by == "name" and reverse:
        matched.sort(key=lambda d: (d.name.lower(), d.id), reverse=True)
    else:
        matched.sort(key=_dish_sort_key)

    total = len(matched)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 0
    start = (page - 1) * page_size
    page_dishes = matched[start : start + page_size]

    dish_items: list[DishResponse] = []
    for d in page_dishes:
        est = calculate_delivery_eta(
            prep_minutes=d.prep_minutes,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            user_lat=user_lat,
            user_lng=user_lng,
        )
        dish_items.append(
            DishResponse(
                id=d.id,
                restaurant_id=d.restaurant_id,
                name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=d.price,
                prep_minutes=est.prep_minutes,
                travel_minutes=est.travel_minutes,
                eta_minutes=est.eta_minutes,
                rating=d.rating,
            )
        )

    summary = _build_restaurant_summary(
        restaurant,
        user_city=user_profile.city,
        user_lat=user_lat,
        user_lng=user_lng,
        matching_dishes=matched,
    )

    return MenuResponse(
        restaurant=summary,
        items=dish_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        applied_diet=effective_diet,  # type: ignore[arg-type]
        applied_excluded_allergens=excluded_allergens,  # type: ignore[arg-type]
    )
