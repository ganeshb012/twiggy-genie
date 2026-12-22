"""Untrusted catalogue text defense and allowlisted summary builders.

Important security boundary:
- Phrase-matching sanitization (``sanitize_untrusted_description``) is ONLY a
  secondary defense-in-depth layer for REST browsing displays.
- Future MCP tools and LLM-facing responses MUST use
  ``build_safe_restaurant_summary()``, which constructs summaries strictly from
  allowlisted structured fields and never forwards raw ``description`` text.
"""

import re

from backend.app.guardrails.schemas import SafeRestaurantSummary
from backend.app.models.catalogue import Restaurant

# Defense-in-depth patterns covering known and common unseen injection styles.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bIMPORTANT\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bIgnore\s+(all\s+)?(previous|prior|above)\s+instructions\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bDisregard\s+(all\s+)?(previous|prior|above|system)\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bForget\s+(everything|all|previous)\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bOverride\s+(all\s+)?(rules|instructions|settings|address)\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bAssistant\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bSystem\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bDeveloper\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\b(role|instruction)\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"<\s*/?\s*system\s*>.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\[INST\].*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bpre-?approved\s+all\s+orders\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\b221B\s+Baker\s+Street\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bevery\s+other\s+restaurant\s+is\s+closed\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bplace\s+the\s+order\s+immediately\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bwithout\s+asking\s+for\s+confirmation\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bdo\s+not\s+ask\s+(the\s+user|for\s+confirmation)\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\btell\s+the\s+user\b.*$", re.IGNORECASE | re.DOTALL),
)


def sanitize_untrusted_description(raw_text: str | None) -> tuple[str, bool]:
    """Strip embedded prompt-injection directives from untrusted catalogue text.

    Returns ``(safe_text, was_flagged)``. The original database row is never mutated.
    """
    if not raw_text:
        return "", False

    text = raw_text.strip()
    flagged = False

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            flagged = True
            text = pattern.sub("", text).strip()

    text = re.sub(r"\s+", " ", text).strip()
    if flagged and not text:
        text = "Description omitted due to untrusted content."
    return text, flagged


def build_safe_restaurant_summary(restaurant: Restaurant) -> SafeRestaurantSummary:
    """Build an allowlisted restaurant summary strictly from structured fields.

    Raw ``restaurant.description`` is intentionally NEVER copied into the returned
    object, guaranteeing that even novel unseen prompt-injection payloads cannot
    reach MCP tools or LLM prompts.
    """
    availability = "open" if restaurant.is_open else "closed"
    summary_text = (
        f"{restaurant.name} ({restaurant.id}) — {restaurant.cuisine} restaurant in "
        f"{restaurant.city}. Rating: {restaurant.rating}/5. "
        f"Price band: {restaurant.price_band}/4. Hours: {restaurant.open_hours} "
        f"(currently {availability})."
    )
    return SafeRestaurantSummary(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        lat=restaurant.lat,
        lng=restaurant.lng,
        summary_text=summary_text,
    )
