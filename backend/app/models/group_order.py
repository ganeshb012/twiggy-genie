"""SQLAlchemy models for Phase 5D3 shared group ordering."""

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import (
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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class GroupOrder(Base):
    """Shared group ordering session anchored to one restaurant and one host."""

    __tablename__ = "group_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'closed', 'ordered', 'expired')",
            name="ck_group_orders_status",
        ),
        CheckConstraint("cart_version >= 1", name="ck_group_orders_cart_version_pos"),
        Index("ix_group_orders_host_status", "host_user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    host_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    invite_token_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True
    )
    invite_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    invite_revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cart_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    placed_order_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    pending_preview_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pending_preview_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pending_preview_stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pending_preview_budget_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    pending_preview_high_value_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    pending_delivery_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    pending_delivery_city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    members: Mapped[list["GroupOrderMember"]] = relationship(
        back_populates="group_order",
        cascade="all, delete-orphan",
    )
    items: Mapped[list["GroupOrderItem"]] = relationship(
        back_populates="group_order",
        cascade="all, delete-orphan",
    )


class GroupOrderMember(Base):
    """Authenticated participant in a group ordering session."""

    __tablename__ = "group_order_members"
    __table_args__ = (
        UniqueConstraint(
            "group_order_id", "user_id", name="uq_group_order_member_unique"
        ),
        CheckConstraint("role IN ('host', 'member')", name="ck_group_order_member_role"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    group_order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("group_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="member")
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    group_order: Mapped["GroupOrder"] = relationship(back_populates="members")


class GroupOrderItem(Base):
    """Dish contribution owned by a single group member."""

    __tablename__ = "group_order_items"
    __table_args__ = (
        UniqueConstraint(
            "group_order_id",
            "member_user_id",
            "dish_id",
            name="uq_group_order_member_dish",
        ),
        CheckConstraint("quantity >= 1 AND quantity <= 20", name="ck_group_order_item_qty"),
        CheckConstraint("unit_price > 0", name="ck_group_order_item_price_pos"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    group_order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("group_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    member_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dish_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("dishes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    group_order: Mapped["GroupOrder"] = relationship(back_populates="items")
