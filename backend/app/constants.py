"""Shared domain constants for Twiggy Genie."""

from decimal import Decimal
from typing import Literal

SUPPORTED_DIETS: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")
DietType = Literal["veg", "jain", "eggetarian", "nonveg"]

SUPPORTED_ALLERGENS: tuple[str, ...] = (
    "peanut",
    "tree_nut",
    "dairy",
    "gluten",
    "soy",
    "egg",
    "shellfish",
)
AllergenType = Literal[
    "peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"
]

DISH_VEG_TYPES: tuple[str, ...] = ("veg", "egg", "nonveg")

# Deterministic city-center coordinates derived from the mean lat/lng
# of the 20 official restaurants per city in twiggy_genie_v1/restaurants.json.
CITY_CENTER_COORDINATES: dict[str, tuple[Decimal, Decimal]] = {
    "bengaluru": (Decimal("12.968010"), Decimal("77.587100")),
    "chennai": (Decimal("13.068930"), Decimal("80.274670")),
    "delhi": (Decimal("28.622480"), Decimal("77.214570")),
    "hyderabad": (Decimal("17.389230"), Decimal("78.480360")),
    "mumbai": (Decimal("19.058970"), Decimal("72.878220")),
    "pune": (Decimal("18.511590"), Decimal("73.874470")),
}


def get_city_center(city: str) -> tuple[Decimal, Decimal]:
    """Return deterministic (lat, lng) for a supported city name."""
    key = city.strip().lower()
    if key not in CITY_CENTER_COORDINATES:
        supported = ", ".join(sorted(c.title() for c in CITY_CENTER_COORDINATES))
        raise ValueError(f"Unsupported city '{city}'. Supported cities: {supported}")
    return CITY_CENTER_COORDINATES[key]
