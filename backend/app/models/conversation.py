"""SQLAlchemy models for conversational AI threads and messages."""

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database.base import Base

if TYPE_CHECKING:
    from backend.app.models.user import User

JSONType = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class Conversation(Base):
    """A single Genie chat session owned by a user."""

    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
    )


class Message(Base):
    """Individual message inside a conversation thread."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant', 'system', 'tool')",
            name="ck_messages_role",
        ),
        UniqueConstraint(
            "conversation_id",
            "sequence_num",
            name="uq_messages_conversation_seq",
        ),
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
        Index("ix_messages_conversation_seq", "conversation_id", "sequence_num"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence_num: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONType, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")


class PendingAgentConfirmation(Base):
    """Durable, encrypted pending order confirmation bound to a user and conversation.

    Security invariants:
    - Raw ``confirmation_id`` tokens are NEVER stored in plaintext; only Fernet
      ciphertext (``encrypted_token``) encrypted with a separate server-side key
      and a SHA-256 ``token_hash`` for replay detection.
    - Never store JWTs or secrets in ``preview_summary``.
    - Transitions from ``pending`` -> ``in_flight`` are performed atomically so
      concurrent approval requests cannot place duplicate orders.
    - Interrupted ``in_flight`` rows become ``uncertain`` and are never auto-retried.
    """

    __tablename__ = "pending_agent_confirmations"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('initial', 'budget_approval', 'high_value')",
            name="ck_pending_agent_conf_stage",
        ),
        CheckConstraint(
            "status IN ('pending', 'in_flight', 'consumed', 'uncertain', 'cancelled', 'expired')",
            name="ck_pending_agent_conf_status",
        ),
        UniqueConstraint("conversation_id", name="uq_pending_agent_conf_conversation"),
        Index("ix_pending_agent_conf_user_status", "user_id", "status"),
        Index("ix_pending_agent_conf_expires", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    encrypted_token: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="initial")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    cart_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    cart_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    requires_budget_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_additional_confirmation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    preview_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_order_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
