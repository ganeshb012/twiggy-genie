"""Deterministic delivery ETA calculations using Haversine distance."""

from dataclasses import dataclass
from decimal import Decimal
import math

from backend.app.config import get_settings
from backend.app.constants import get_city_center
from backend.app.models.user import UserProfile

EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True)
class DeliveryEstimate:
    """Deterministic ETA breakdown for a restaurant/dish relative to a user."""

    distance_km: float
    travel_minutes: int
    prep_minutes: int
    eta_minutes: int


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in kilometers between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def estimate_travel_minutes(
    distance_km: float,
    *,
    speed_kmh: float | None = None,
    road_factor: float | None = None,
    min_travel_minutes: int | None = None,
) -> int:
    """Convert straight-line distance (km) into integer road travel minutes.

    Formula:
        road_km = distance_km * road_factor
        travel_minutes = max(min_travel_minutes, ceil((road_km / speed_kmh) * 60))
    """
    settings = get_settings()
    speed = settings.delivery_speed_kmh if speed_kmh is None else speed_kmh
    factor = settings.delivery_road_factor if road_factor is None else road_factor
    min_mins = (
        settings.delivery_min_travel_minutes
        if min_travel_minutes is None
        else min_travel_minutes
    )

    if speed <= 0:
        raise ValueError("Delivery speed must be greater than 0 km/h.")
    if factor < 1.0:
        raise ValueError("Road factor must be >= 1.0.")

    road_km = max(0.0, distance_km) * factor
    raw_minutes = (road_km / speed) * 60.0
    return max(min_mins, math.ceil(raw_minutes))


def calculate_delivery_eta(
    *,
    prep_minutes: int,
    restaurant_lat: Decimal | float,
    restaurant_lng: Decimal | float,
    user_lat: Decimal | float,
    user_lng: Decimal | float,
    speed_kmh: float | None = None,
    road_factor: float | None = None,
    min_travel_minutes: int | None = None,
) -> DeliveryEstimate:
    """Compute deterministic delivery ETA = prep_minutes + travel_minutes."""
    dist = haversine_km(
        float(restaurant_lat),
        float(restaurant_lng),
        float(user_lat),
        float(user_lng),
    )
    travel = estimate_travel_minutes(
        dist,
        speed_kmh=speed_kmh,
        road_factor=road_factor,
        min_travel_minutes=min_travel_minutes,
    )
    return DeliveryEstimate(
        distance_km=round(dist, 2),
        travel_minutes=travel,
        prep_minutes=prep_minutes,
        eta_minutes=prep_minutes + travel,
    )


def resolve_user_coordinates(profile: UserProfile) -> tuple[Decimal, Decimal]:
    """Return user delivery coordinates, falling back to deterministic city center."""
    if profile.latitude is not None and profile.longitude is not None:
        return profile.latitude, profile.longitude
    return get_city_center(profile.city)
