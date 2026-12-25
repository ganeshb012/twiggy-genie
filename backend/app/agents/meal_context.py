"""Deterministic time-based meal context in Asia/Kolkata (IST) for Phase 5D2.

Zero database tables, zero external APIs, zero GPS or weather requirements.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _get_ist_tz():
    try:
        return ZoneInfo("Asia/Kolkata")
    except (ZoneInfoNotFoundError, KeyError):
        # Windows Python without tzdata package: IST is fixed UTC+05:30 (no DST).
        return timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")


IST_TZ = _get_ist_tz()


@dataclass(frozen=True)
class MealContext:
    key: str  # "breakfast" | "lunch" | "evening_snacks" | "dinner" | "late_night"
    label: str
    local_time: str  # "HH:MM" in Asia/Kolkata
    hour: int
    recommended_cuisines: tuple[str, ...]
    guidance: str


def get_meal_context(now: datetime | None = None) -> MealContext:
    """Classify the current (or supplied) instant into one of 5 IST meal periods.

    Boundaries (Asia/Kolkata, inclusive):
      - 06:00-10:59: Breakfast
      - 11:00-15:59: Lunch
      - 16:00-18:59: Evening snacks
      - 19:00-22:59: Dinner
      - 23:00-05:59: Late-night meals
    """
    ref = now if now is not None else datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    ist_dt = ref.astimezone(IST_TZ)
    hour = ist_dt.hour
    local_time = ist_dt.strftime("%H:%M")

    if 6 <= hour <= 10:
        return MealContext(
            key="breakfast",
            label="Breakfast",
            local_time=local_time,
            hour=hour,
            recommended_cuisines=("South Indian", "Healthy", "North Indian"),
            guidance="Suggest light, energizing breakfast dishes (e.g. dosa, idli, upma, paratha) from open restaurants.",
        )
    if 11 <= hour <= 15:
        return MealContext(
            key="lunch",
            label="Lunch",
            local_time=local_time,
            hour=hour,
            recommended_cuisines=("North Indian", "South Indian", "Biryani", "Healthy"),
            guidance="Suggest satisfying midday meals (e.g. thali, biryani, dal, paneer, bowls) from open restaurants.",
        )
    if 16 <= hour <= 18:
        return MealContext(
            key="evening_snacks",
            label="Evening snacks",
            local_time=local_time,
            hour=hour,
            recommended_cuisines=("Street Food", "Chinese", "Desserts", "South Indian"),
            guidance="Suggest crisp snacks, chaat, light bites, or sweet treats from open restaurants.",
        )
    if 19 <= hour <= 22:
        return MealContext(
            key="dinner",
            label="Dinner",
            local_time=local_time,
            hour=hour,
            recommended_cuisines=("North Indian", "Biryani", "Chinese", "South Indian", "Seafood"),
            guidance="Suggest hearty, comforting dinner options from open restaurants matching user diet and budget.",
        )
    return MealContext(
        key="late_night",
        label="Late-night meals",
        local_time=local_time,
        hour=hour,
        recommended_cuisines=("Biryani", "Chinese", "Street Food", "Desserts", "North Indian"),
        guidance="Suggest easy, comforting late-night options that are currently open and quick to deliver.",
    )


def format_meal_context_block(ctx: MealContext) -> str:
    """Format a compact read-only system context block for the Gemini agent."""
    cuisines = ", ".join(ctx.recommended_cuisines)
    return (
        "[SERVER MEAL CONTEXT — TIME IN ASIA/KOLKATA]\n"
        f"- Current meal period: {ctx.label} ({ctx.local_time} IST)\n"
        f"- Naturally fitting cuisines: {cuisines}\n"
        f"- Default guidance: {ctx.guidance}\n"
        "- Priority rule: Explicit user requests (cuisine, dish, budget, diet, allergens, spice, ETA) "
        "ALWAYS override time-based defaults. Always ground every recommendation in real MCP tool outputs."
    )
