"""Authentication endpoints: register and login."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from backend.app.api.serializers import serialize_profile
from backend.app.auth.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from backend.app.database.session import get_db
from backend.app.models.user import User, UserProfile
from backend.app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """Register a new user account and profile, returning a signed Bearer JWT."""
    normalized_email = payload.email.strip().lower()
    existing = db.query(User.id).filter(User.email == normalized_email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        is_active=True,
        is_eval=False,
    )
    user.profile = UserProfile(
        name=payload.name.strip(),
        city=payload.city.strip(),
        address=payload.address.strip() if payload.address else None,
        latitude=payload.latitude,
        longitude=payload.longitude,
        diet=payload.diet,
        allergens=list(payload.allergens),
        default_budget=payload.default_budget,
    )

    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    db.refresh(user)

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        is_eval=False,
        diet=user.profile.diet,
        city=user.profile.city,
    )
    return AuthResponse(access_token=token, profile=serialize_profile(user))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """Authenticate an existing user with email and password."""
    normalized_email = payload.email.strip().lower()
    user = (
        db.query(User)
        .options(joinedload(User.profile))
        .filter(User.email == normalized_email)
        .first()
    )
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        is_eval=user.is_eval,
        diet=user.profile.diet,
        city=user.profile.city,
    )
    return AuthResponse(access_token=token, profile=serialize_profile(user))
