"""Deterministic constraint extraction and enforcement for Phase 4B1 agent tool calls.

Ensures explicit natural-language budget constraints are always carried into MCP
tool arguments in code — never relying solely on the LLM prompt.
"""

import re
from typing import Any

# Phase 4B1 strictly allows catalogue & cart tools only (kept for backward compatibility).
ALLOWED_PHASE_4B1_TOOLS: frozenset[str] = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "update_cart_item",
        "remove_from_cart",
        "clear_cart",
    }
)

# Phase 4B2 LLM-callable tools.
# SECURITY: ``place_order`` is intentionally EXCLUDED from LLM-callable tools!
# Only the deterministic server-side confirmation controller calls ``place_order``.
ALLOWED_PHASE_4B2_LLM_TOOLS: frozenset[str] = ALLOWED_PHASE_4B1_TOOLS | frozenset(
    {"preview_order", "track_order", "cancel_order"}
)

MUTATING_CART_TOOLS: frozenset[str] = frozenset(
    {"add_to_cart", "update_cart_item", "remove_from_cart", "clear_cart"}
)

# Multilingual explicit budget patterns (English, Hindi, Hinglish, Marathi).
_BUDGET_PATTERNS: tuple[re.Pattern[str], ...] = (
    # English: under 300 / below rs 500 / max 400 / budget is ₹500 / budget: 350 / limit is 500 / <= 400 / within 300 / less than 300
    re.compile(
        r"\b(?:under|below|max(?:imum)?|budget|limit|cap|within|upto|up\s+to|less\s+than|at\s+most|not\s+more\s+than|not\s+exceed)\s*(?:(?:is|of|at|to)\s+|[:=]\s*)?(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    ),
    re.compile(r"<=\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d{1,2})?)", re.IGNORECASE),
    # Hindi / Hinglish / Marathi noun-before-amount with optional connector: "बजट ₹500 है", "budget 500 hai"
    re.compile(
        r"(?:बजट|मर्यादा)\s*(?:[:=]|है|आहे)?\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    ),
    # Hinglish / Hindi: 300 ke andar / 300 ke neeche / 300 tak / 300 रुपये के अंदर / 300 से कम
    re.compile(
        r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d{1,2})?)\s*(?:rs\.?|rupees|rupaye|रुपये)?\s*(?:ke\s+andar|ke\s+neeche|ke\s+niche|tak|se\s+kam|के\s*अंदर|के\s*नीचे|तक|से\s*कम)",
        re.IGNORECASE,
    ),
    # Marathi: 300 chya aat / 300 च्या आत / 300 पर्यंत / 300 पेक्षा कमी
    re.compile(
        r"(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d{1,2})?)\s*(?:rs\.?|rupees|रुपये)?\s*(?:chya\s+aat|chya\s+khali|paryant|peksha\s+kami|च्या\s*आत|च्या\s*खाली|पर्यंत|पेक्षा\s*कमी)",
        re.IGNORECASE,
    ),
)


def extract_explicit_budget(text: str | None) -> float | None:
    """Extract the strictest explicit positive budget amount mentioned in user text."""
    if not text:
        return None
    matches: list[float] = []
    for pattern in _BUDGET_PATTERNS:
        for raw in pattern.findall(text):
            try:
                val = float(raw)
                if val > 0:
                    matches.append(val)
            except ValueError:
                continue
    return min(matches) if matches else None


def enforce_budget_on_tool_args(
    tool_name: str,
    args: dict[str, Any],
    explicit_budget: float | None,
) -> dict[str, Any]:
    """Clamp search ``max_price`` and cart ``max_budget`` to the user's explicit cap.

    Prevents the LLM from dropping or loosening an explicit budget constraint.
    """
    updated = dict(args or {})
    if explicit_budget is None:
        return updated

    if tool_name in ("search_restaurants", "get_menu"):
        current = updated.get("max_price")
        if current is None:
            updated["max_price"] = explicit_budget
        else:
            try:
                updated["max_price"] = min(float(current), explicit_budget)
            except (TypeError, ValueError):
                updated["max_price"] = explicit_budget
    elif tool_name in ("add_to_cart", "update_cart_item"):
        current = updated.get("max_budget")
        if current is None:
            updated["max_budget"] = explicit_budget
        else:
            try:
                updated["max_budget"] = min(float(current), explicit_budget)
            except (TypeError, ValueError):
                updated["max_budget"] = explicit_budget

    return updated
