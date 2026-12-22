"""Authenticated restaurant search, detail, and menu REST endpoints."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.constants import DietType
from backend.app.database.session import get_db
from backend.app.models.user import User
from backend.app.schemas.catalogue import (
    DishSortBy,
    MenuResponse,
    RestaurantDetail,
    RestaurantListResponse,
    RestaurantSortBy,
    SortOrder,
)
from backend.app.services.catalogue import (
    DishFilterParams,
    RestaurantSearchParams,
    get_restaurant_detail,
    get_restaurant_menu,
    search_restaurants,
)

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


def _parse_allergens(raw: list[str] | None) -> tuple[str, ...]:
    """Support both repeated query params (?a=x&a=y) and comma-separated (?a=x,y)."""
    if not raw:
        return ()
    parsed: list[str] = []
    for entry in raw:
        for part in entry.split(","):
            item = part.strip().lower()
            if item:
                parsed.append(item)
    return tuple(parsed)


@router.get("", response_model=RestaurantListResponse)
def list_restaurants(
    city: str | None = Query(default=None, description="Defaults to user profile city."),
    name: str | None = Query(default=None, description="Case-insensitive restaurant name match."),
    dish_name: str | None = Query(
        default=None,
        description="Require at least one dish matching this name AND all other dish filters.",
    ),
    cuisine: str | None = Query(default=None, description="Exact cuisine match (case-insensitive)."),
    diet: DietType | None = Query(
        default=None, description="Merged conservatively with user profile diet."
    ),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(
        default=None,
        description="Additional allergens to exclude (merged with user profile allergens).",
    ),
    max_price: Decimal | None = Query(default=None, gt=Decimal("0")),
    min_rating: Decimal | None = Query(default=None, ge=Decimal("0"), le=Decimal("5")),
    spice_level: int | None = Query(default=None, ge=0, le=5),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0, description="Max total ETA in minutes."),
    include_closed: bool = Query(
        default=False,
        description="Exclude closed restaurants by default; set true for catalogue browsing.",
    ),
    sort_by: RestaurantSortBy = Query(default="rating"),
    sort_order: SortOrder | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RestaurantListResponse:
    """Search restaurants with user-aware diet/allergen filtering and deterministic ETA."""
    params = RestaurantSearchParams(
        city=city,
        name=name,
        cuisine=cuisine,
        min_rating=min_rating,
        include_closed=include_closed,
        dish_filters=DishFilterParams(
            dish_name=dish_name,
            diet=diet,
            jain_friendly=jain_friendly,
            exclude_allergens=_parse_allergens(exclude_allergens),
            max_price=max_price,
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
        return search_restaurants(db, current_user.profile, params)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get("/{restaurant_id}", response_model=RestaurantDetail)
def get_restaurant(
    restaurant_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RestaurantDetail:
    """Retrieve details, availability status, and ETA for a single restaurant ID."""
    try:
        detail = get_restaurant_detail(db, restaurant_id, current_user.profile)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )
    return detail


@router.get("/{restaurant_id}/menu", response_model=MenuResponse)
def list_restaurant_menu(
    restaurant_id: str,
    dish_name: str | None = Query(default=None),
    diet: DietType | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    max_price: Decimal | None = Query(default=None, gt=Decimal("0")),
    min_rating: Decimal | None = Query(default=None, ge=Decimal("0"), le=Decimal("5")),
    spice_level: int | None = Query(default=None, ge=0, le=5),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    sort_by: DishSortBy = Query(default="rating"),
    sort_order: SortOrder | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MenuResponse:
    """Retrieve a restaurant's menu filtered by user profile restrictions & query params."""
    filters = DishFilterParams(
        dish_name=dish_name,
        diet=diet,
        jain_friendly=jain_friendly,
        exclude_allergens=_parse_allergens(exclude_allergens),
        max_price=max_price,
        min_rating=min_rating,
        spice_level=spice_level,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta=max_eta,
    )
    try:
        menu = get_restaurant_menu(
            db,
            restaurant_id,
            current_user.profile,
            filters,
            sort_by=sort_by,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    if menu is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )
    return menu
