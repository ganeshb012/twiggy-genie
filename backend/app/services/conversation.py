"""Reusable service for PostgreSQL-backed conversations and bounded message history."""

from datetime import datetime, timezone
import math
import re
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.conversation import Conversation, Message

_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_SECRET_KEYS = frozenset(
    {
        "confirmation_id",
        "encrypted_token",
        "token_hash",
        "authorization",
        "bearer_token",
        "access_token",
        "refresh_token",
        "jwt",
        "token",
        "api_key",
        "secret",
        "password",
        "password_hash",
    }
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def redact_secrets_from_text(text: str) -> str:
    """Redact any accidental JWT tokens from persisted message text."""
    return _JWT_PATTERN.sub("[REDACTED_JWT]", text or "")


def sanitize_metadata(value: Any) -> Any:
    """Recursively strip sensitive keys and redact JWT-like strings."""
    if isinstance(value, dict):
        return {
            str(k): sanitize_metadata(v)
            for k, v in value.items()
            if str(k).lower() not in _SECRET_KEYS
        }
    if isinstance(value, list):
        return [sanitize_metadata(v) for v in value]
    if isinstance(value, str):
        return redact_secrets_from_text(value)
    return value


class ConversationNotFoundError(LookupError):
    """Raised when a conversation does not exist or does not belong to the user."""


def create_conversation(
    db: Session,
    user_id: str,
    title: str | None = None,
) -> Conversation:
    clean_title = title.strip()[:200] if title and title.strip() else None
    now = _utcnow()
    conv = Conversation(
        user_id=user_id,
        title=clean_title,
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def get_owned_conversation(
    db: Session,
    user_id: str,
    conversation_id: str,
) -> Conversation:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    if conv is None:
        raise ConversationNotFoundError("Conversation not found.")
    return conv


def list_conversations(
    db: Session,
    user_id: str,
    *,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[tuple[Conversation, int]], int]:
    """Return ``(items, total)`` where each item is ``(conversation, message_count)``."""
    safe_page = max(1, page)
    safe_size = max(1, min(page_size, 100))

    total = int(
        db.scalar(
            select(func.count(Conversation.id)).where(Conversation.user_id == user_id)
        )
        or 0
    )

    msg_count_subq = (
        select(
            Message.conversation_id,
            func.count(Message.id).label("msg_count"),
        )
        .where(Message.role != "system")
        .group_by(Message.conversation_id)
        .subquery()
    )

    rows = db.execute(
        select(
            Conversation,
            func.coalesce(msg_count_subq.c.msg_count, 0),
        )
        .outerjoin(msg_count_subq, msg_count_subq.c.conversation_id == Conversation.id)
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .offset((safe_page - 1) * safe_size)
        .limit(safe_size)
    ).all()

    return [(row[0], int(row[1])) for row in rows], total


def get_conversation_with_messages(
    db: Session,
    user_id: str,
    conversation_id: str,
    *,
    page: int = 1,
    page_size: int = 50,
) -> tuple[Conversation, list[Message], int]:
    """Return ``(conversation, messages, total_messages)`` ordered chronologically."""
    conv = get_owned_conversation(db, user_id, conversation_id)
    safe_page = max(1, page)
    safe_size = max(1, min(page_size, 200))

    total = int(
        db.scalar(
            select(func.count(Message.id)).where(
                Message.conversation_id == conv.id,
                Message.role != "system",
            )
        )
        or 0
    )
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conv.id, Message.role != "system")
            .order_by(Message.sequence_num.asc(), Message.created_at.asc(), Message.id.asc())
            .offset((safe_page - 1) * safe_size)
            .limit(safe_size)
        ).all()
    )
    return conv, messages, total


def append_message(
    db: Session,
    user_id: str,
    conversation_id: str,
    role: str,
    content: str,
    *,
    metadata: dict[str, Any] | None = None,
) -> Message:
    """Persist a sanitized message with deterministic monotonic ``sequence_num``."""
    if role not in ("user", "assistant", "system", "tool"):
        raise ValueError(f"Unsupported message role: {role}")

    clean_content = redact_secrets_from_text(content or "")
    clean_meta = sanitize_metadata(metadata) if metadata is not None else None

    for _attempt in range(5):
        conv = get_owned_conversation(db, user_id, conversation_id)
        current_max = int(
            db.scalar(
                select(func.coalesce(func.max(Message.sequence_num), 0)).where(
                    Message.conversation_id == conv.id
                )
            )
            or 0
        )
        now = _utcnow()
        msg = Message(
            conversation_id=conv.id,
            sequence_num=current_max + 1,
            role=role,
            content=clean_content,
            metadata_json=clean_meta,
            created_at=now,
        )
        conv.updated_at = now
        db.add(msg)
        try:
            db.commit()
            db.refresh(msg)
            return msg
        except IntegrityError:
            db.rollback()
            continue

    raise RuntimeError("Failed to allocate a unique message sequence number after retries.")


def load_bounded_history(
    db: Session,
    user_id: str,
    conversation_id: str,
    *,
    max_messages: int = 20,
    max_chars: int = 8000,
) -> list[BaseMessage]:
    """Load recent chronological user/assistant messages bounded by count and chars."""
    get_owned_conversation(db, user_id, conversation_id)
    limit = max(1, min(max_messages, 100))
    rows = list(
        db.scalars(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.role.in_(("user", "assistant")),
            )
            .order_by(Message.sequence_num.desc())
            .limit(limit)
        ).all()
    )

    selected: list[Message] = []
    used_chars = 0
    for row in rows:
        length = len(row.content or "")
        if selected and used_chars + length > max_chars:
            break
        selected.append(row)
        used_chars += length

    selected.reverse()
    out: list[BaseMessage] = []
    for row in selected:
        if row.role == "user":
            out.append(HumanMessage(content=row.content))
        else:
            out.append(AIMessage(content=row.content))
    return out


def total_pages(total: int, page_size: int) -> int:
    if total <= 0 or page_size <= 0:
        return 0
    return int(math.ceil(total / page_size))
