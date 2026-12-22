"""Centralized deterministic dietary, allergen, and availability guardrail engine.

Zero LLM dependency. Authoritative source of truth is structured catalogue data.
Shared across:
- Restaurant & menu search services
- Future cart management, order preview, and order placement
- Future remote MCP tools and LangGraph Genie agent

NOTE: Allergen validation is strictly based on the supplied catalogue metadata
and cannot guarantee real-world kitchen cross-contact safety.
"""

from collections.abc import Iterable

from sqlalchemy.orm import Session

from backend.app.guardrails.allergens import (
    AllergenNormalizationError,
    extract_dish_allergens_conservatively,
    normalize_allergen_list,
)
from backend.app.guardrails.schemas import ValidationResult
from backend.app.models.catalogue import Dish, Restaurant
from backend.app.models.user import UserProfile

# Restrictiveness rank: higher number = stricter dietary rule.
DIET_STRICTNESS: dict[str, int] = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}

VALID_DISH_VEG_TYPES: frozenset[str] = frozenset({"veg", "egg", "nonveg"})


def resolve_effective_diet(profile_diet: str, requested_diet: str | None) -> str:
    """Return the strictest diet between profile and request.

    Query or tool arguments may make restrictions stricter, never less restrictive.
    """
    p_diet = (profile_diet or "veg").strip().lower()
    if p_diet not in DIET_STRICTNESS:
        # Fail conservatively if profile diet is unrecognized.
        p_diet = "jain"
    if not requested_diet:
        return p_diet
    r_diet = requested_diet.strip().lower()
    if r_diet not in DIET_STRICTNESS:
        return p_diet
    return p_diet if DIET_STRICTNESS[p_diet] >= DIET_STRICTNESS[r_diet] else r_diet


def resolve_effective_allergens(
    profile_allergens: Iterable[str] | None,
    requested_allergens: Iterable[str] | None = None,
) -> list[str]:
    """Merge and strictly normalize profile and request allergen exclusions."""
    merged: set[str] = set()
    merged.update(normalize_allergen_list(profile_allergens))
    merged.update(normalize_allergen_list(requested_allergens))
    return sorted(merged)


def validate_diet_compatibility(
    dish: Dish,
    effective_diet: str,
    *,
    jain_friendly_required: bool | None = None,
) -> ValidationResult:
    """Validate a dish against exact diet compatibility rules."""
    veg_type = getattr(dish, "veg_type", None)
    jain_friendly = getattr(dish, "jain_friendly", None)

    if veg_type not in VALID_DISH_VEG_TYPES:
        return ValidationResult.fail(
            "DIET_VIOLATION",
            "Dish dietary metadata is missing or invalid; cannot verify compatibility.",
            {
                "dish_id": getattr(dish, "id", None),
                "effective_diet": effective_diet,
                "dish_veg_type": veg_type,
            },
        )

    if not isinstance(jain_friendly, bool):
        if effective_diet == "jain" or jain_friendly_required is not None:
            return ValidationResult.fail(
                "DIET_VIOLATION",
                "Dish Jain-friendly metadata is missing or invalid; cannot verify compatibility.",
                {
                    "dish_id": getattr(dish, "id", None),
                    "effective_diet": effective_diet,
                    "jain_friendly": jain_friendly,
                },
            )

    if effective_diet == "jain":
        if veg_type != "veg" or jain_friendly is not True:
            return ValidationResult.fail(
                "DIET_VIOLATION",
                f"Dish '{dish.name}' is not Jain-friendly vegetarian food.",
                {
                    "dish_id": dish.id,
                    "effective_diet": effective_diet,
                    "dish_veg_type": veg_type,
                    "jain_friendly": jain_friendly,
                },
            )
    elif effective_diet == "veg":
        if veg_type != "veg":
            return ValidationResult.fail(
                "DIET_VIOLATION",
                f"Dish '{dish.name}' is '{veg_type}', which violates vegetarian diet.",
                {
                    "dish_id": dish.id,
                    "effective_diet": effective_diet,
                    "dish_veg_type": veg_type,
                },
            )
    elif effective_diet == "eggetarian":
        if veg_type not in ("veg", "egg"):
            return ValidationResult.fail(
                "DIET_VIOLATION",
                f"Dish '{dish.name}' is '{veg_type}', which violates eggetarian diet.",
                {
                    "dish_id": dish.id,
                    "effective_diet": effective_diet,
                    "dish_veg_type": veg_type,
                },
            )

    if jain_friendly_required is True and jain_friendly is not True:
        return ValidationResult.fail(
            "DIET_VIOLATION",
            f"Dish '{dish.name}' is not marked Jain-friendly.",
            {
                "dish_id": dish.id,
                "jain_friendly_required": True,
                "jain_friendly": jain_friendly,
            },
        )
    if jain_friendly_required is False and jain_friendly is True:
        return ValidationResult.fail(
            "DIET_VIOLATION",
            f"Dish '{dish.name}' is marked Jain-friendly, excluded by filter.",
            {
                "dish_id": dish.id,
                "jain_friendly_required": False,
                "jain_friendly": jain_friendly,
            },
        )

    return ValidationResult.ok(
        "Dietary restrictions satisfied.",
        {"dish_id": dish.id, "effective_diet": effective_diet},
    )


def validate_allergen_compatibility(
    dish: Dish,
    excluded_allergens: Iterable[str],
) -> ValidationResult:
    """Reject any dish containing an excluded allergen (or malformed metadata)."""
    try:
        excluded_set = set(normalize_allergen_list(excluded_allergens))
    except AllergenNormalizationError as exc:
        return ValidationResult.fail("INVALID_ALLERGEN", str(exc), exc.to_details())

    dish_allergens, meta_error = extract_dish_allergens_conservatively(
        getattr(dish, "allergens", None)
    )
    if meta_error is not None or dish_allergens is None:
        return ValidationResult.fail(
            "ALLERGEN_VIOLATION",
            f"Cannot verify allergen safety for dish '{dish.name}': {meta_error}",
            {
                "dish_id": getattr(dish, "id", None),
                "metadata_error": meta_error,
                "excluded_allergens": sorted(excluded_set),
                "catalogue_only_notice": True,
            },
        )

    conflicts = sorted(dish_allergens & excluded_set)
    if conflicts:
        return ValidationResult.fail(
            "ALLERGEN_VIOLATION",
            f"Dish '{dish.name}' contains excluded allergen(s): {', '.join(conflicts)}.",
            {
                "dish_id": dish.id,
                "conflicting_allergens": conflicts,
                "dish_allergens": sorted(dish_allergens),
                "excluded_allergens": sorted(excluded_set),
                "catalogue_only_notice": True,
            },
        )

    return ValidationResult.ok(
        "Allergen restrictions satisfied based on supplied catalogue metadata.",
        {
            "dish_id": dish.id,
            "excluded_allergens": sorted(excluded_set),
            "catalogue_only_notice": True,
        },
    )


def validate_restaurant_availability(
    restaurant: Restaurant,
    user_city: str,
) -> ValidationResult:
    """Validate that a restaurant is open and located in the user's delivery city."""
    if not restaurant.is_open:
        return ValidationResult.fail(
            "RESTAURANT_CLOSED",
            f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed.",
            {
                "restaurant_id": restaurant.id,
                "is_open": False,
                "open_hours": restaurant.open_hours,
            },
        )

    same_city = restaurant.city.strip().lower() == user_city.strip().lower()
    if not same_city:
        return ValidationResult.fail(
            "OUTSIDE_DELIVERY_CITY",
            (
                f"Restaurant '{restaurant.name}' is in {restaurant.city}, which is "
                f"outside your delivery city ({user_city})."
            ),
            {
                "restaurant_id": restaurant.id,
                "restaurant_city": restaurant.city,
                "user_city": user_city,
            },
        )

    return ValidationResult.ok(
        "Restaurant is open and deliverable.",
        {"restaurant_id": restaurant.id, "city": restaurant.city},
    )


def validate_dish_for_user(
    dish: Dish | None,
    restaurant: Restaurant | None,
    user_profile: UserProfile,
    *,
    requested_diet: str | None = None,
    requested_allergens: Iterable[str] | None = None,
    jain_friendly_required: bool | None = None,
) -> ValidationResult:
    """Run the full deterministic validation pipeline for an orderable dish."""
    if restaurant is None:
        return ValidationResult.fail(
            "RESTAURANT_NOT_FOUND",
            "Restaurant was not found.",
        )
    if dish is None or dish.restaurant_id != restaurant.id:
        return ValidationResult.fail(
            "DISH_NOT_FOUND",
            f"Dish was not found for restaurant '{restaurant.id}'.",
            {"restaurant_id": restaurant.id, "dish_id": getattr(dish, "id", None)},
        )

    avail = validate_restaurant_availability(restaurant, user_profile.city)
    if not avail.allowed:
        return avail

    try:
        excluded_allergens = resolve_effective_allergens(
            user_profile.allergens, requested_allergens
        )
    except AllergenNormalizationError as exc:
        return ValidationResult.fail("INVALID_ALLERGEN", str(exc), exc.to_details())

    effective_diet = resolve_effective_diet(user_profile.diet, requested_diet)
    diet_result = validate_diet_compatibility(
        dish, effective_diet, jain_friendly_required=jain_friendly_required
    )
    if not diet_result.allowed:
        return diet_result

    allergen_result = validate_allergen_compatibility(dish, excluded_allergens)
    if not allergen_result.allowed:
        return allergen_result

    return ValidationResult.ok(
        "Dish is available and satisfies dietary and allergen restrictions.",
        {
            "restaurant_id": restaurant.id,
            "dish_id": dish.id,
            "effective_diet": effective_diet,
            "excluded_allergens": excluded_allergens,
            "catalogue_only_notice": True,
        },
    )


def validate_dish_selection_from_db(
    db: Session,
    restaurant_id: str,
    dish_id: str,
    user_profile: UserProfile,
    *,
    requested_diet: str | None = None,
    requested_allergens: Iterable[str] | None = None,
    jain_friendly_required: bool | None = None,
) -> ValidationResult:
    """Lookup restaurant and dish by exact IDs and run full guardrail validation."""
    restaurant = db.get(Restaurant, restaurant_id.strip())
    if restaurant is None:
        return ValidationResult.fail(
            "RESTAURANT_NOT_FOUND",
            f"Restaurant '{restaurant_id}' not found.",
            {"restaurant_id": restaurant_id},
        )
    dish = db.get(Dish, dish_id.strip())
    if dish is None or dish.restaurant_id != restaurant.id:
        return ValidationResult.fail(
            "DISH_NOT_FOUND",
            f"Dish '{dish_id}' not found for restaurant '{restaurant.id}'.",
            {"restaurant_id": restaurant.id, "dish_id": dish_id},
        )
    return validate_dish_for_user(
        dish,
        restaurant,
        user_profile,
        requested_diet=requested_diet,
        requested_allergens=requested_allergens,
        jain_friendly_required=jain_friendly_required,
    )
