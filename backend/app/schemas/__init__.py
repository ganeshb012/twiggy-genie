"""Pydantic schema exports."""

from backend.app.schemas.auth import (
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    RegisterRequest,
)

from backend.app.schemas.catalogue import (
    DishResponse,
    MenuResponse,
    RestaurantDetail,
    RestaurantListResponse,
    RestaurantSummary,
)

__all__ = [
    "AuthResponse",
    "DishResponse",
    "EvalTokenRequest",
    "EvalTokenResponse",
    "LoginRequest",
    "MenuResponse",
    "ProfileResponse",
    "ProfileUpdateRequest",
    "RegisterRequest",
    "RestaurantDetail",
    "RestaurantListResponse",
    "RestaurantSummary",
]
