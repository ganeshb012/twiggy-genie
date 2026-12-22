"""Typed validation schemas and machine-readable error codes for guardrails."""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

GuardrailErrorCode = Literal[
    "DIET_VIOLATION",
    "ALLERGEN_VIOLATION",
    "INVALID_ALLERGEN",
    "RESTAURANT_CLOSED",
    "OUTSIDE_DELIVERY_CITY",
    "DISH_NOT_FOUND",
    "RESTAURANT_NOT_FOUND",
]


class ValidationResult(BaseModel):
    """Structured outcome returned by all deterministic guardrail checks.

    Suitable for REST API responses, MCP tool payloads, and LLM explanations.
    """

    allowed: bool
    error_code: GuardrailErrorCode | None = None
    message: str
    details: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def ok(
        cls,
        message: str = "Validation passed.",
        details: dict[str, Any] | None = None,
    ) -> "ValidationResult":
        return cls(allowed=True, error_code=None, message=message, details=details or {})

    @classmethod
    def fail(
        cls,
        error_code: GuardrailErrorCode,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> "ValidationResult":
        return cls(
            allowed=False,
            error_code=error_code,
            message=message,
            details=details or {},
        )


class SafeRestaurantSummary(BaseModel):
    """Allowlisted, structured-only restaurant summary for MCP and LLM tool outputs.

    Intentionally excludes raw ``description`` text so even unseen prompt-injection
    payloads in catalogue descriptions can never enter an LLM prompt context.
    """

    id: str
    name: str
    city: str
    cuisine: str
    rating: Decimal
    open_hours: str
    is_open: bool
    price_band: int
    lat: Decimal
    lng: Decimal
    summary_text: str
