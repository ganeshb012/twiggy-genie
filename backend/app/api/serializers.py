"""Shared serializer helpers for API responses."""

from backend.app.models.user import User
from backend.app.schemas.auth import ProfileResponse


def serialize_profile(user: User) -> ProfileResponse:
    """Convert a User + UserProfile ORM pair into a ProfileResponse."""
    profile = user.profile
    return ProfileResponse(
        user_id=user.id,
        name=profile.name,
        email=user.email,
        city=profile.city,
        address=profile.address,
        latitude=profile.latitude,
        longitude=profile.longitude,
        diet=profile.diet,  # type: ignore[arg-type]
        allergens=list(profile.allergens or []),  # type: ignore[arg-type]
        default_budget=profile.default_budget,
        is_eval=user.is_eval,
    )
