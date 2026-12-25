"""Pydantic schemas for cart management, pricing, and budget validation."""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.constants import DietType

MAX_CART_ITEM_QUANTITY = 20
HIGH_VALUE_CONFIRMATION_THRESHOLD = Decimal("2000.00")


class CartAddItemRequest(BaseModel):
    """Request body for POST /api/cart/items.

    Forbids client-supplied prices, totals, or user IDs to prevent tampering.
    """

    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(..., min_length=1, max_length=32)
    restaurant_id: str | None = Field(default=None, min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=1, le=MAX_CART_ITEM_QUANTITY)
    requested_diet: DietType | None = None
    exclude_allergens: list[str] = Field(default_factory=list)
    max_budget: Decimal | None = Field(default=None, ge=Decimal("0"))
    replace_cart: bool = False
    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)


class CartUpdateItemRequest(BaseModel):
    """Request body for PATCH /api/cart/items/{dish_id} (absolute quantity)."""

    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(..., ge=1, le=MAX_CART_ITEM_QUANTITY)
    requested_diet: DietType | None = None
    exclude_allergens: list[str] | None = None
    max_budget: Decimal | None = Field(default=None, ge=Decimal("0"))
    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)


class PendingBudgetCartAction(BaseModel):
    """Staged over-budget mutation submitted only with explicit user approval."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["add_item", "update_item"]
    dish_id: str = Field(..., min_length=1, max_length=32)
    restaurant_id: str | None = Field(default=None, min_length=1, max_length=32)
    quantity: int = Field(..., ge=1, le=MAX_CART_ITEM_QUANTITY)


class CartBudgetApprovalRequest(BaseModel):
    """Request body for POST /api/cart/budget-approval.

    Bound strictly to the authenticated user, active cart ID, current cart
    version, and exact authoritative approved total. Never alters profile budget.
    """

    model_config = ConfigDict(extra="forbid")

    cart_id: str = Field(..., min_length=1, max_length=64)
    cart_version: int = Field(..., ge=0)
    approved_total: Decimal = Field(..., ge=Decimal("0"))
    pending_action: PendingBudgetCartAction | None = None
    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)


class CartRestaurantInfo(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    is_open: bool
    open_hours: str


class CartItemResponse(BaseModel):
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


class CartValidationIssue(BaseModel):
    dish_id: str
    error_code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class CartBudgetStatus(BaseModel):
    explicit_max_budget: Decimal | None = None
    default_profile_budget: Decimal | None = None
    applicable_budget: Decimal | None = None
    budget_source: str | None = None  # "explicit" | "profile_default" | None
    budget_compliant: bool = True
    requires_budget_override_approval: bool = False
    budget_override_approved: bool = False
    budget_message: str | None = None


class CartResponse(BaseModel):
    cart_id: str | None = None
    cart_version: int = 0
    restaurant: CartRestaurantInfo | None = None
    items: list[CartItemResponse] = Field(default_factory=list)
    subtotal: Decimal = Decimal("0.00")
    delivery_fee: Decimal = Decimal("0.00")
    tax: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")
    estimated_eta_minutes: int | None = None
    travel_minutes: int | None = None
    distance_km: float | None = None
    applied_diet: DietType
    applied_excluded_allergens: list[str] = Field(default_factory=list)
    budget: CartBudgetStatus
    guardrail_valid: bool = True
    validation_issues: list[CartValidationIssue] = Field(default_factory=list)
    requires_additional_confirmation: bool = False
    confirmation_threshold: Decimal = HIGH_VALUE_CONFIRMATION_THRESHOLD
