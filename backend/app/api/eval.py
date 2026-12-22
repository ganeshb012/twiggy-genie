"""Evaluation token endpoint following the exact competition contract."""

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.auth.security import create_access_token, hash_password
from backend.app.constants import get_city_center
from backend.app.database.session import get_db
from backend.app.models.user import User, UserProfile
from backend.app.schemas.auth import EvalTokenRequest, EvalTokenResponse

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@router.post("/token", response_model=EvalTokenResponse)
def create_eval_token(
    payload: EvalTokenRequest,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Create a fresh isolated evaluation user and return a Bearer JWT.

    Contract:
      Request:  {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}
      Response: {"token": "..."}
    """
    try:
        lat, lng = get_city_center(payload.city)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    eval_uuid = uuid.uuid4().hex
    city_clean = payload.city.strip().title()
    email = f"eval-{eval_uuid}@eval.twiggygenie.local"
    random_secret = secrets.token_urlsafe(32)

    user = User(
        email=email,
        password_hash=hash_password(random_secret),
        is_active=True,
        is_eval=True,
    )
    user.profile = UserProfile(
        name=f"Eval User ({city_clean})",
        city=city_clean,
        address=f"{city_clean} City Center (Deterministic Eval Default)",
        latitude=lat,
        longitude=lng,
        diet=payload.diet,
        allergens=list(payload.allergens),
        default_budget=payload.budget,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        is_eval=True,
        diet=user.profile.diet,
        city=user.profile.city,
    )
    return EvalTokenResponse(token=token)
