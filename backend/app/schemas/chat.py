"""Pydantic schemas and SSE formatting helpers for Phase 4D1 streaming chat."""

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.services.conversation import sanitize_metadata

SSEEventType = Literal[
    "turn_started",
    "tool_started",
    "tool_completed",
    "catalogue_results",
    "order_tracking",
    "text_delta",
    "cart_updated",
    "budget_approval_required",
    "confirmation_required",
    "order_placed",
    "error",
    "done",
]


class ChatStreamRequest(BaseModel):
    """Request body for ``POST /api/chat/stream`` (user identity comes strictly from JWT)."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=4000)
    client_request_id: str = Field(min_length=8, max_length=128)


def format_sse_event(event_type: SSEEventType, payload: dict[str, Any]) -> str:
    """Serialize a sanitized SSE frame (never exposes tokens, JWTs, or secrets)."""
    safe_payload = sanitize_metadata(payload)
    body = json.dumps(safe_payload, ensure_ascii=False, default=str)
    return f"event: {event_type}\ndata: {body}\n\n"
