"""Pydantic schemas for order preview, confirmation stages, and order placement."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ConfirmationStage = Literal["initial", "budget_approval", "high_value"]
PaymentMethodType = Literal["cod"]
OrderStatusType = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]


class DeliveryAddressSnapshot(BaseModel):
    city: str
    address: str
    latitude: Decimal
    longitude: Decimal


class OrderPreviewItem(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    confirmation_stage: ConfirmationStage = "initial"
    cart_id: str
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: list[OrderPreviewItem]
    subtotal: Decimal
    delivery_fee: Decimal
    tax: Decimal
    total: Decimal
    estimated_eta_minutes: int
    delivery_address: DeliveryAddressSnapshot
    payment_method: str = "cod"
    expires_at: datetime
    requires_budget_approval: bool
    requires_additional_confirmation: bool
    budget_message: str | None = None


class OrderPlaceRequest(BaseModel):
    """Exact contract for POST /api/orders/place (forbids client-supplied totals/user IDs)."""

    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(..., min_length=16, max_length=256)


class OrderItemResponse(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderResponse(BaseModel):
    order_id: str
    status: str
    user_id: str
    restaurant_id: str
    items: list[OrderItemResponse]
    subtotal: Decimal
    delivery_fee: Decimal
    tax: Decimal
    total: Decimal
    delivery_address: DeliveryAddressSnapshot
    payment_method: str = "cod"
    estimated_eta_minutes: int
    created_at: datetime


class OrderRestaurantInfo(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str


class OrderStatusHistoryEntry(BaseModel):
    from_status: str | None = None
    to_status: str
    note: str | None = None
    created_at: datetime


class OrderDetailResponse(BaseModel):
    order_id: str
    user_id: str
    restaurant: OrderRestaurantInfo
    items: list[OrderItemResponse]
    subtotal: Decimal
    delivery_fee: Decimal
    tax: Decimal
    total: Decimal
    delivery_address: DeliveryAddressSnapshot
    payment_method: str = "cod"
    estimated_eta_minutes: int
    status: str
    can_cancel: bool
    status_updated_at: datetime
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    created_at: datetime
    status_history: list[OrderStatusHistoryEntry]


class OrderListResponse(BaseModel):
    items: list[OrderDetailResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class OrderCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)


class OrderFeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int = Field(..., ge=1, le=5)


class OrderFeedbackResponse(BaseModel):
    submitted: bool
    order_id: str
    rating: int | None = None
    created_at: datetime | None = None


class ReorderSkippedItem(BaseModel):
    dish_id: str
    dish_name: str
    error_code: str
    message: str


class ReorderResponse(BaseModel):
    order_id: str
    added_count: int
    skipped_items: list[ReorderSkippedItem] = Field(default_factory=list)
    requires_review: bool = True
    cart: dict
