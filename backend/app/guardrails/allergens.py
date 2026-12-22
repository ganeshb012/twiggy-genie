"""Allergen normalization, alias mapping, and conservative metadata parsing."""

from collections.abc import Iterable

from backend.app.constants import SUPPORTED_ALLERGENS

# Unambiguous aliases mapped to the seven official dataset allergens.
ALLERGEN_ALIASES: dict[str, str] = {
    # peanut
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "peanut_butter": "peanut",
    # tree_nut
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "pecan": "tree_nut",
    "pecans": "tree_nut",
    "hazelnut": "tree_nut",
    "hazelnuts": "tree_nut",
    # dairy
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "paneer": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    # gluten
    "gluten": "gluten",
    "wheat": "gluten",
    "barley": "gluten",
    "rye": "gluten",
    "maida": "gluten",
    # soy
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tofu": "soy",
    # egg
    "egg": "egg",
    "eggs": "egg",
    # shellfish
    "shellfish": "shellfish",
    "shell_fish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "shrimps": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
}

# Terms that are genuinely ambiguous and require clarification instead of guessing.
AMBIGUOUS_ALLERGENS: dict[str, tuple[str, ...]] = {
    "nut": ("peanut", "tree_nut"),
    "nuts": ("peanut", "tree_nut"),
    "seafood": ("shellfish",),
}


class AllergenNormalizationError(ValueError):
    """Raised when an allergen value is unknown, empty, or ambiguous."""

    def __init__(
        self,
        message: str,
        *,
        raw_value: str,
        ambiguous: bool = False,
        candidates: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message)
        self.error_code = "INVALID_ALLERGEN"
        self.raw_value = raw_value
        self.ambiguous = ambiguous
        self.candidates = candidates

    def to_details(self) -> dict[str, object]:
        return {
            "raw_value": self.raw_value,
            "ambiguous": self.ambiguous,
            "candidates": list(self.candidates),
            "supported_allergens": list(SUPPORTED_ALLERGENS),
        }


def _clean_key(raw: str) -> str:
    return "_".join(raw.strip().lower().replace("-", " ").split())


def normalize_allergen(raw: str) -> str:
    """Normalize a single allergen or alias to one of the 7 official allergen keys.

    Raises ``AllergenNormalizationError`` for unknown or ambiguous terms — never
    silently discards values.
    """
    if not isinstance(raw, str):
        raise AllergenNormalizationError(
            f"Allergen must be a string, got {type(raw).__name__}.",
            raw_value=str(raw),
        )
    key = _clean_key(raw)
    if not key:
        raise AllergenNormalizationError(
            "Allergen value cannot be empty.",
            raw_value=raw,
        )
    if key in AMBIGUOUS_ALLERGENS:
        candidates = AMBIGUOUS_ALLERGENS[key]
        raise AllergenNormalizationError(
            f"Ambiguous allergen '{raw}'. Please clarify using one or more of: "
            f"{', '.join(candidates)}.",
            raw_value=raw,
            ambiguous=True,
            candidates=candidates,
        )
    if key in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[key]
    raise AllergenNormalizationError(
        f"Unknown allergen '{raw}'. Supported allergens: {', '.join(SUPPORTED_ALLERGENS)}.",
        raw_value=raw,
    )


def normalize_allergen_list(values: Iterable[str] | None) -> list[str]:
    """Normalize and deduplicate a list of allergens strictly."""
    if values is None:
        return []
    if isinstance(values, (str, bytes)):
        raise AllergenNormalizationError(
            "Allergen list must be a sequence of strings, not a bare string.",
            raw_value=str(values),
        )
    normalized: set[str] = set()
    for item in values:
        normalized.add(normalize_allergen(item))
    return sorted(normalized)


def extract_dish_allergens_conservatively(
    raw_allergens: object,
) -> tuple[set[str] | None, str | None]:
    """Parse dish allergen metadata conservatively (fail-closed on malformed data).

    Returns ``(normalized_set, None)`` when valid, or ``(None, error_reason)`` if
    metadata is missing (None), not a list, or contains invalid entries.
    """
    if raw_allergens is None:
        return None, "Dish allergen metadata is missing."
    if not isinstance(raw_allergens, list):
        return None, f"Dish allergen metadata is malformed (expected list, got {type(raw_allergens).__name__})."

    parsed: set[str] = set()
    for entry in raw_allergens:
        if not isinstance(entry, str):
            return None, f"Dish allergen entry is malformed (expected string, got {type(entry).__name__})."
        try:
            parsed.add(normalize_allergen(entry))
        except AllergenNormalizationError as exc:
            return None, f"Dish contains unrecognized allergen metadata: {exc}"
    return parsed, None
