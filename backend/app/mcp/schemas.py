"""Typed allowlisted Pydantic output schemas for Phase 3A MCP tools.

Intentionally excludes raw ``restaurant.description`` so untrusted prompt-injection
payloads can never reach MCP clients or LLM contexts.
"""

from decimal import Decimal

from pydantic import BaseModel

from backend.app.constants import AllergenType, DietType


class MCPRestaurantItem(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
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
    summary_text: str


class MCPRestaurantSearchOutput(BaseModel):
    items: list[MCPRestaurantItem]
    total: int
    page: int
    page_size: int
    total_pages: int
    applied_city: str
    applied_diet: DietType
    applied_excluded_allergens: list[AllergenType]
    include_closed: bool


class MCPDishItem(BaseModel):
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


class MCPMenuOutput(BaseModel):
    restaurant: MCPRestaurantItem
    items: list[MCPDishItem]
    total: int
    page: int
    page_size: int
    total_pages: int
    applied_diet: DietType
    applied_excluded_allergens: list[AllergenType]
