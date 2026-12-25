"""Deterministic server-side confirmation state machine for Phase 4B2.

Security design:
- Confirmation tokens (``confirmation_id``) are kept strictly server-side and are
  NEVER exposed to the LLM, logged in tool traces, or echoed to users.
- Pending confirmations are bound to ``(user_id, conversation_id)``, exact
  ``cart_id``, ``cart_version``, ``stage``, and ``expires_at``.
- Explicit human approval/rejection is classified deterministically across
  English, Hindi, Hinglish, and Marathi — never delegated to the LLM.
- Concurrent confirmation attempts are serialized via ``asyncio.Lock`` and
  atomic ``claim()`` pop semantics so one confirmation cannot be reused.
- NOTE: This in-memory store is temporary for Phase 4B2; durable database
  persistence belongs to Phase 4C.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Literal

ApprovalDecision = Literal["approve", "reject", "ambiguous"]


@dataclass(frozen=True)
class PendingConfirmation:
    user_id: str
    conversation_id: str
    confirmation_id: str  # server-side only; NEVER send to LLM or user
    stage: str  # "initial" | "budget_approval" | "high_value"
    cart_id: str | None
    cart_version: int | None
    total: str
    expires_at: datetime
    requires_budget_approval: bool
    requires_additional_confirmation: bool
    preview_summary: dict[str, Any]


# Exact normalized approval phrases (English, Hindi, Hinglish, Marathi).
_EXACT_APPROVALS: frozenset[str] = frozenset(
    {
        # English
        "yes",
        "y",
        "confirm",
        "confirmed",
        "confirm order",
        "confirm the order",
        "yes confirm",
        "yes confirm order",
        "yes confirm the order",
        "yes place order",
        "yes place the order",
        "place order",
        "place the order",
        "approve",
        "approved",
        "yes approve",
        "yes approve it",
        "approve it",
        "ok approve",
        "okay approve",
        "approve extra",
        "approve the extra",
        "approve the increase",
        "yes increase budget",
        "yes i approve",
        "i approve",
        "i confirm",
        "yes i confirm",
        "proceed",
        "yes proceed",
        "go ahead",
        "yes go ahead",
        "yes please",
        "ok confirm",
        "okay confirm",
        "ok proceed",
        "confirm again",
        "yes confirm again",
        # Hinglish
        "haan",
        "ha",
        "han",
        "haan confirm",
        "ha confirm",
        "haan confirm karo",
        "ha confirm karo",
        "confirm karo",
        "confirm kar do",
        "order karo",
        "order kar do",
        "order place karo",
        "haan order karo",
        "haan order place karo",
        "haan proceed",
        "haan approve",
        "haan approve kar do",
        "approve kar do",
        "haan kar do",
        "ha kar do",
        "haan bhai kar do",
        "ha bhai kar do",
        "bhai kar do",
        "kar do",
        "haan badha do",
        "budget badha do",
        "theek hai confirm",
        "thik hai confirm",
        "theek hai kar do",
        "thik hai kar do",
        # Hindi
        "हां",
        "हाँ",
        "जी हां",
        "जी हाँ",
        "पुष्टि करें",
        "हां पुष्टि करें",
        "हाँ पुष्टि करें",
        "ऑर्डर करें",
        "हां ऑर्डर करें",
        "हाँ ऑर्डर करें",
        "मंजूर है",
        "स्वीकार है",
        # Marathi
        "हो",
        "होय",
        "ho kara",
        "hoy kara",
        "ho karun taka",
        "hoy karun taka",
        "हो करा",
        "होय करा",
        "बजेट वाढवा",
        "हो बजेट वाढवा",
        "पुष्टी करा",
        "हो पुष्टी करा",
        "होय पुष्टी करा",
        "ऑर्डर करा",
        "हो ऑर्डर करा",
        "होय ऑर्डर करा",
        "मंजूर आहे",
        "पुढे जा",
    }
)

# Exact or strong rejection phrases (English, Hindi, Hinglish, Marathi).
_EXACT_REJECTIONS: frozenset[str] = frozenset(
    {
        "no",
        "n",
        "nope",
        "cancel",
        "cancel order",
        "cancel checkout",
        "abort",
        "stop",
        "dont",
        "do not",
        "dont order",
        "do not order",
        "do not place",
        "dont place",
        "reject",
        "decline",
        "nahi",
        "nahin",
        "na",
        "mat karo",
        "cancel karo",
        "order mat karo",
        "order cancel karo",
        "नहीं",
        "रद्द करें",
        "ऑर्डर रद्द करें",
        "मत करो",
        "नाही",
        "नको",
        "nako",
        "naahi",
        "radda kara",
        "रद्द करा",
        "ऑर्डर रद्द करा",
        "थांबा",
    }
)

_NEGATION_WORDS = re.compile(
    r"\b(no|not|don't|dont|cancel|stop|never|reject|nahi|nahin|mat|wait|hold|but|change|instead|actually|maybe|later)\b|"
    r"(नहीं|रद्द|मत|नाही|नको|थांबा|पण|बदला|किंवा|लेकिन|मगर|बदल)",
    re.IGNORECASE,
)


def _normalize_reply(text: str) -> str:
    cleaned = text.strip().lower()
    # Strip trailing/leading punctuation except question mark (which makes replies ambiguous)
    cleaned = re.sub(r"[.!।,]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def classify_confirmation_reply(user_text: str | None) -> ApprovalDecision:
    """Deterministically classify a user's reply to a pending confirmation prompt.

    Returns ``"approve"`` ONLY for explicit, unambiguous approval phrases without
    questions, negations, or modification clauses.
    """
    if not user_text or not user_text.strip():
        return "ambiguous"
    raw = user_text.strip()
    if "?" in raw:
        return "ambiguous"

    norm = _normalize_reply(raw)
    if norm in _EXACT_REJECTIONS:
        return "reject"
    if norm in _EXACT_APPROVALS:
        return "approve"

    # Explicit rejection keywords anywhere -> reject
    if _NEGATION_WORDS.search(raw):
        return "reject" if any(
            k in norm for k in ("cancel", "stop", "reject", "nahi", "nahin", "mat", "नहीं", "नाही", "नको", "रद्द")
        ) else "ambiguous"

    return "ambiguous"


def _parse_iso_utc(raw: str | datetime | None) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str) and raw.strip():
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


class PendingConfirmationStore:
    """Thread/async-safe temporary confirmation store scoped by ``(user_id, conversation_id)``."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._items: dict[tuple[str, str], PendingConfirmation] = {}
        self._in_flight: set[tuple[str, str]] = set()

    async def set(self, pending: PendingConfirmation) -> None:
        key = (pending.user_id, pending.conversation_id)
        async with self._lock:
            self._items[key] = pending

    async def get(self, user_id: str, conversation_id: str) -> PendingConfirmation | None:
        async with self._lock:
            return self._items.get((user_id, conversation_id))

    async def clear(self, user_id: str, conversation_id: str) -> PendingConfirmation | None:
        async with self._lock:
            return self._items.pop((user_id, conversation_id), None)

    async def is_in_flight(self, user_id: str, conversation_id: str) -> bool:
        async with self._lock:
            return (user_id, conversation_id) in self._in_flight

    async def release_in_flight(self, user_id: str, conversation_id: str) -> None:
        async with self._lock:
            self._in_flight.discard((user_id, conversation_id))

    async def claim(
        self,
        user_id: str,
        conversation_id: str,
        *,
        now: datetime | None = None,
    ) -> tuple[PendingConfirmation | None, str | None]:
        """Atomically pop and check expiry for a pending confirmation.

        Marks ``(user_id, conversation_id)`` as in-flight when a valid
        confirmation is claimed so concurrent duplicate confirmations are
        rejected deterministically until ``release_in_flight()`` is called.

        Returns ``(pending, None)`` if valid, or ``(None, reason)`` where reason is
        ``"missing"`` or ``"expired"``.
        """
        ref_now = now or datetime.now(timezone.utc)
        key = (user_id, conversation_id)
        async with self._lock:
            item = self._items.pop(key, None)
            if item is None:
                return None, "missing"
            exp = _parse_iso_utc(item.expires_at)
            if exp <= ref_now:
                return None, "expired"
            self._in_flight.add(key)
            return item, None


def format_preview_prompt(preview: dict[str, Any]) -> str:
    """Format a deterministic, grounded order preview prompt (no confirmation token)."""
    lines = ["Here is your order preview:"]
    rest_name = preview.get("restaurant_name") or preview.get("restaurant_id") or "Restaurant"
    rest_id = preview.get("restaurant_id") or ""
    lines.append(f"- Restaurant: {rest_name} ({rest_id})")
    for item in preview.get("items") or []:
        lines.append(
            f"- {item.get('quantity')}x {item.get('dish_name')} ({item.get('dish_id')}) "
            f"— Rs {item.get('line_total')}"
        )
    lines.append(f"- Subtotal: Rs {preview.get('subtotal')}")
    lines.append(f"- Delivery Fee: Rs {preview.get('delivery_fee')}")
    lines.append(f"- Tax: Rs {preview.get('tax')}")
    lines.append(f"- Final Total: Rs {preview.get('total')}")
    addr = preview.get("delivery_address") or {}
    if isinstance(addr, dict) and (addr.get("address") or addr.get("city")):
        lines.append(f"- Delivery Address: {addr.get('address', '')}, {addr.get('city', '')}".strip(", "))
    if preview.get("estimated_eta_minutes") is not None:
        lines.append(f"- Estimated Delivery ETA: {preview.get('estimated_eta_minutes')} minutes")
    if preview.get("requires_budget_approval"):
        lines.append(
            "- Note: This total exceeds your default profile budget and will require separate budget approval."
        )
    if preview.get("requires_additional_confirmation"):
        lines.append(
            "- Note: This order is above Rs 2000 and will require a separate second confirmation."
        )
    lines.append(
        "\nReply **Confirm** to proceed or **Cancel** to stop. (No order has been placed yet.)"
    )
    return "\n".join(lines)


def format_stage_prompt(stage_result: dict[str, Any]) -> str:
    """Format deterministic prompt for BUDGET_APPROVAL_REQUIRED or ADDITIONAL_CONFIRMATION_REQUIRED."""
    code = stage_result.get("error_code") or stage_result.get("status")
    total = stage_result.get("total")
    message = stage_result.get("message") or ""
    if code == "BUDGET_APPROVAL_REQUIRED":
        return (
            f"Budget approval required (Order total: Rs {total}).\n"
            f"{message}\n"
            "No order has been placed yet. Reply **Confirm** to approve exceeding your default budget, "
            "or **Cancel** to stop."
        )
    return (
        f"Additional confirmation required for high-value order (Order total: Rs {total}).\n"
        f"{message}\n"
        "No order has been placed yet. Reply **Confirm** to place this order, or **Cancel** to stop."
    )


def format_placed_order(order: dict[str, Any]) -> str:
    """Format deterministic confirmation message from actual MCP placed order response."""
    lines = [
        f"Order placed successfully! (Order ID: {order.get('order_id')})",
        f"- Status: {order.get('status')}",
        f"- Restaurant: {order.get('restaurant_id')}",
    ]
    for item in order.get("items") or []:
        lines.append(
            f"- {item.get('quantity')}x {item.get('dish_name')} ({item.get('dish_id')}) "
            f"— Rs {item.get('line_total')}"
        )
    lines.append(f"- Final Total: Rs {order.get('total')}")
    if order.get("estimated_eta_minutes") is not None:
        lines.append(f"- Estimated Delivery ETA: {order.get('estimated_eta_minutes')} minutes")
    return "\n".join(lines)
