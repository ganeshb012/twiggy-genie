"""Authenticated user profile endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.serializers import serialize_profile
from backend.app.auth.dependencies import get_current_user
from backend.app.database.session import get_db
from backend.app.models.user import User
from backend.app.schemas.auth import ProfileResponse, ProfileUpdateRequest

router = APIRouter(prefix="/api", tags=["profile"])


@router.get("/profile", response_model=ProfileResponse)
def get_profile(current_user: User = Depends(get_current_user)) -> ProfileResponse:
    """Return the authenticated user's profile."""
    return serialize_profile(current_user)


@router.patch("/profile", response_model=ProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    """Partially update the authenticated user's own profile."""
    profile = current_user.profile
    updates = payload.model_dump(exclude_unset=True)

    for field, value in updates.items():
        if field in ("name", "city", "address") and isinstance(value, str):
            value = value.strip()
        setattr(profile, field, value)

    db.add(profile)
    db.commit()
    db.refresh(profile)
    db.refresh(current_user)
    return serialize_profile(current_user)
