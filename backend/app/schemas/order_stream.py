"""Typed SSE schemas and formatting for Phase 4D2 real-time order tracking."""

import json
from typing import Any, Literal

OrderStreamEventType = Literal[
    "order_snapshot",
    "order_status_changed",
    "order_cancelled",
    "order_delivered",
    "heartbeat",
    "stream_error",
    "stream_completed",
]


def format_order_sse_event(
    event_type: OrderStreamEventType,
    payload: dict[str, Any],
    *,
    event_id: str | None = None,
) -> str:
    """Format a valid SSE frame with optional stable ``id:`` for reconnect recovery."""
    lines: list[str] = []
    if event_id:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event_type}")
    lines.append(f"data: {json.dumps(payload, ensure_ascii=False, default=str)}")
    return "\n".join(lines) + "\n\n"


def make_history_event_id(order_id: str, history_id: str) -> str:
    """Return a stable, order-scoped SSE event ID for a persisted status transition."""
    return f"{order_id}:{history_id}"


def parse_last_event_id(order_id: str, raw_last_event_id: str | None) -> str | None:
    """Validate ``Last-Event-ID`` belongs strictly to ``order_id``; return history_id or None."""
    if not raw_last_event_id:
        return None
    raw = raw_last_event_id.strip()
    prefix = f"{order_id}:"
    if not raw.startswith(prefix):
        return None
    history_id = raw[len(prefix) :].strip()
    return history_id if history_id else None
