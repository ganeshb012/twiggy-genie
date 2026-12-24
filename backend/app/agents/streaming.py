"""Concurrency & idempotency coordination for Phase 4D1 streaming chat turns."""

import asyncio

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.conversation import Message


class TurnCoordinator:
    """Serializes active turns per ``(user_id, conversation_id)`` and tracks request IDs."""

    def __init__(self) -> None:
        self._guard = asyncio.Lock()
        self._active: set[tuple[str, str]] = set()
        self._recent_requests: set[tuple[str, str, str]] = set()

    async def try_acquire(
        self,
        user_id: str,
        conversation_id: str,
        client_request_id: str,
    ) -> tuple[bool, str | None]:
        """Acquire a turn slot if neither active nor duplicate.

        Returns ``(True, None)`` when acquired, or ``(False, error_code)`` with
        ``CONCURRENT_TURN_IN_PROGRESS`` or ``DUPLICATE_REQUEST``.
        """
        conv_key = (user_id, conversation_id)
        req_key = (user_id, conversation_id, client_request_id)
        async with self._guard:
            if req_key in self._recent_requests:
                return False, "DUPLICATE_REQUEST"
            if conv_key in self._active:
                return False, "CONCURRENT_TURN_IN_PROGRESS"
            self._active.add(conv_key)
            self._recent_requests.add(req_key)
            return True, None

    async def release(self, user_id: str, conversation_id: str) -> None:
        async with self._guard:
            self._active.discard((user_id, conversation_id))


def request_id_exists_in_db(
    db: Session,
    conversation_id: str,
    client_request_id: str,
) -> bool:
    """Check persisted user messages for a duplicate ``client_request_id`` across restarts."""
    rows = db.scalars(
        select(Message.metadata_json)
        .where(
            Message.conversation_id == conversation_id,
            Message.role == "user",
        )
        .order_by(Message.sequence_num.desc())
        .limit(100)
    ).all()
    for meta in rows:
        if isinstance(meta, dict) and meta.get("client_request_id") == client_request_id:
            return True
    return False


_default_coordinator = TurnCoordinator()


def get_turn_coordinator() -> TurnCoordinator:
    return _default_coordinator
