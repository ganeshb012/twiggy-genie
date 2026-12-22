"""Centralized guardrails package for Twiggy Genie."""

from backend.app.guardrails.allergens import (
    ALLERGEN_ALIASES,
    AMBIGUOUS_ALLERGENS,
    AllergenNormalizationError,
    extract_dish_allergens_conservatively,
    normalize_allergen,
    normalize_allergen_list,
)
from backend.app.guardrails.engine import (
    DIET_STRICTNESS,
    resolve_effective_allergens,
    resolve_effective_diet,
    validate_allergen_compatibility,
    validate_diet_compatibility,
    validate_dish_for_user,
    validate_dish_selection_from_db,
    validate_restaurant_availability,
)
from backend.app.guardrails.schemas import (
    GuardrailErrorCode,
    SafeRestaurantSummary,
    ValidationResult,
)
from backend.app.guardrails.text_safety import (
    build_safe_restaurant_summary,
    sanitize_untrusted_description,
)

__all__ = [
    "ALLERGEN_ALIASES",
    "AMBIGUOUS_ALLERGENS",
    "AllergenNormalizationError",
    "DIET_STRICTNESS",
    "GuardrailErrorCode",
    "SafeRestaurantSummary",
    "ValidationResult",
    "build_safe_restaurant_summary",
    "extract_dish_allergens_conservatively",
    "normalize_allergen",
    "normalize_allergen_list",
    "resolve_effective_allergens",
    "resolve_effective_diet",
    "sanitize_untrusted_description",
    "validate_allergen_compatibility",
    "validate_diet_compatibility",
    "validate_dish_for_user",
    "validate_dish_selection_from_db",
    "validate_restaurant_availability",
]
