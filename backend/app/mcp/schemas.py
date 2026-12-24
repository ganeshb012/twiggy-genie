"""Typed allowlisted Pydantic output schemas for Phase 3A & 3B MCP tools.

Intentionally excludes raw ``restaurant.description`` so untrusted prompt-injection
payloads can never reach MCP clients or LLM contexts.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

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


class MCPCartRestaurantInfo(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    is_open: bool
    open_hours: str


class MCPCartItem(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    prep_minutes: int
    guardrail_valid: bool
    guardrail_error_code: str | None = None
    guardrail_message: str | None = None


class MCPCartValidationIssue(BaseModel):
    dish_id: str
    error_code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class MCPCartBudgetStatus(BaseModel):
    explicit_max_budget: Decimal | None = None
    default_profile_budget: Decimal | None = None
    applicable_budget: Decimal | None = None
    budget_source: str | None = None
    budget_compliant: bool = True
    requires_budget_override_approval: bool = False
    budget_override_approved: bool = False
    budget_message: str | None = None


class MCPCartOutput(BaseModel):
    cart_id: str | None = None
    cart_version: int = 0
    restaurant: MCPCartRestaurantInfo | None = None
    items: list[MCPCartItem] = Field(default_factory=list)
    subtotal: Decimal = Decimal("0.00")
    delivery_fee: Decimal = Decimal("0.00")
    tax: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    estimated_eta_minutes: int | None = None
    travel_minutes: int | None = None
    distance_km: float | None = None
    applied_diet: DietType
    applied_excluded_allergens: list[str] = Field(default_factory=list)
    budget: MCPCartBudgetStatus
    guardrail_valid: bool = True
    validation_issues: list[MCPCartValidationIssue] = Field(default_factory=list)
    requires_additional_confirmation: bool = False
    confirmation_threshold: Decimal = Decimal("2000.00")


class MCPDeliveryAddress(BaseModel):
    city: str
    address: str
    latitude: Decimal
    longitude: Decimal


class MCPOrderItem(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class MCPOrderPreviewOutput(BaseModel):
    confirmation_id: str
    confirmation_stage: str = "initial"
    cart_id: str
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: list[MCPOrderItem]
    subtotal: Decimal
    delivery_fee: Decimal
    tax: Decimal
    total: Decimal
    estimated_eta_minutes: int
    delivery_address: MCPDeliveryAddress
    expires_at: datetime
    requires_budget_approval: bool
    requires_additional_confirmation: bool
    budget_message: str | None = None


class MCPPlacedOrder(BaseModel):
    order_id: str
    status: str
    user_id: str
    restaurant_id: str
    items: list[MCPOrderItem]
    subtotal: Decimal
    delivery_fee: Decimal
    tax: Decimal
    total: Decimal
    delivery_address: MCPDeliveryAddress
    estimated_eta_minutes: int
    created_at: datetime


class MCPPlaceOrderOutput(BaseModel):
    """Structured outcome distinguishing final placement vs required approval stages."""

    status: Literal[
        "PLACED",
        "BUDGET_APPROVAL_REQUIRED",
        "ADDITIONAL_CONFIRMATION_REQUIRED",
    ]
    order_placed: bool
    message: str
    error_code: str | None = None
    order: MCPPlacedOrder | None = None
    confirmation_id: str | None = None
    confirmation_stage: str | None = None
    expires_at: str | None = None
    total: Decimal | None = None
    requires_additional_confirmation: bool = False


class MCPOrderRestaurantInfo(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str


class MCPOrderStatusHistoryEntry(BaseModel):
    from_status: str | None = None
    to_status: str
    note: str | None = None
    created_at: datetime


class MCPOrderDetailOutput(BaseModel):
    order_id: str
    user_id: str
    restaurant: MCPOrderRestaurantInfo
    items: list[MCPOrderItem]
    subtotal: Decimal
    delivery_fee: Decimal
    tax: Decimal
    total: Decimal
    delivery_address: MCPDeliveryAddress
    estimated_eta_minutes: int
    status: str
    can_cancel: bool
    status_updated_at: datetime
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    created_at: datetime
    status_history: list[MCPOrderStatusHistoryEntry]


class MCPCancelOrderOutput(BaseModel):
    order_id: str
    status: str
    cancelled: bool
    message: str
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    order: MCPOrderDetailOutput
