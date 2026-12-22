"""Pydantic schemas for authentication, user profiles, and evaluation tokens."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from backend.app.constants import AllergenType, DietType, SUPPORTED_ALLERGENS


def _dedupe_allergens(values: list[str]) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in values:
        normalized = item.strip().lower()
        if normalized not in SUPPORTED_ALLERGENS:
            raise ValueError(
                f"Unsupported allergen '{item}'. "
                f"Supported: {', '.join(SUPPORTED_ALLERGENS)}"
            )
        if normalized not in seen:
            seen.add(normalized)
            cleaned.append(normalized)
    return cleaned


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    city: str = Field(..., min_length=1, max_length=80)
    address: str | None = Field(default=None, max_length=500)
    latitude: Decimal | None = Field(default=None, ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal | None = Field(
        default=None, ge=Decimal("-180"), le=Decimal("180")
    )
    diet: DietType = "veg"
    allergens: list[AllergenType] = Field(default_factory=list)
    default_budget: Decimal | None = Field(default=None, ge=Decimal("0"))

    @field_validator("allergens", mode="before")
    @classmethod
    def validate_allergens(cls, v: object) -> list[str]:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("allergens must be a list.")
        return _dedupe_allergens(v)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class ProfileResponse(BaseModel):
    user_id: str
    name: str
    email: str
    city: str
    address: str | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    diet: DietType
    allergens: list[AllergenType]
    default_budget: Decimal | None = None
    is_eval: bool = False


class ProfileUpdateRequest(BaseModel):
    """Partial update schema. Explicitly forbids user_id / email / privilege fields."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = Field(default=None, min_length=1, max_length=80)
    address: str | None = Field(default=None, max_length=500)
    latitude: Decimal | None = Field(default=None, ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal | None = Field(
        default=None, ge=Decimal("-180"), le=Decimal("180")
    )
    diet: DietType | None = None
    allergens: list[AllergenType] | None = None
    default_budget: Decimal | None = Field(default=None, ge=Decimal("0"))

    @field_validator("allergens", mode="before")
    @classmethod
    def validate_allergens(cls, v: object) -> list[str] | None:
        if v is None:
            return None
        if not isinstance(v, list):
            raise ValueError("allergens must be a list.")
        return _dedupe_allergens(v)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    profile: ProfileResponse


class EvalTokenRequest(BaseModel):
    """Exact contract for POST /api/eval/token."""

    model_config = ConfigDict(extra="forbid")

    diet: DietType
    allergens: list[AllergenType] = Field(default_factory=list)
    city: str = Field(..., min_length=1, max_length=80)
    budget: Decimal | None = Field(default=None, ge=Decimal("0"))

    @field_validator("allergens", mode="before")
    @classmethod
    def validate_allergens(cls, v: object) -> list[str]:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("allergens must be a list.")
        return _dedupe_allergens(v)


class EvalTokenResponse(BaseModel):
    token: str
