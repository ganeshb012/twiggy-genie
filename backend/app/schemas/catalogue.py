"""Pydantic schemas for restaurant search, details, menus, and delivery ETA."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from backend.app.constants import AllergenType, DietType

RestaurantSortBy = Literal["rating", "eta", "name", "price", "price_band"]
DishSortBy = Literal["rating", "price", "eta", "spice_level", "name"]
SortOrder = Literal["asc", "desc"]


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: Decimal
    lng: Decimal
    rating: Decimal
    open_hours: str
    is_open: bool
    is_deliverable: bool
    unavailable_reason: str | None = None
    price_band: int
    distance_km: float
    travel_minutes: int
    estimated_eta_minutes: int | None = None
    min_matching_price: Decimal | None = None
    matching_dish_count: int
    has_untrusted_description: bool = False


class RestaurantDetail(RestaurantSummary):
    total_dishes: int


class RestaurantListResponse(BaseModel):
    items: list[RestaurantSummary]
    total: int
    page: int
    page_size: int
    total_pages: int
    applied_city: str
    applied_diet: DietType
    applied_excluded_allergens: list[AllergenType]
    include_closed: bool


class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: Decimal
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    rating: Decimal


class MenuResponse(BaseModel):
    restaurant: RestaurantSummary
    items: list[DishResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    applied_diet: DietType
    applied_excluded_allergens: list[AllergenType]
