"""Add deterministic message sequence_num and durable pending_agent_confirmations.

Revision ID: 0005_conv_confirm
Revises: 0004_order_lifecycle
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_conv_confirm"
down_revision: Union[str, None] = "0004_order_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column("messages", sa.Column("sequence_num", sa.Integer(), nullable=True))

    # Backfill existing rows deterministically per conversation ordered by (created_at, id).
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT id, conversation_id FROM messages ORDER BY conversation_id, created_at, id")
    ).fetchall()
    counters: dict[str, int] = {}
    for msg_id, conv_id in rows:
        next_seq = counters.get(conv_id, 0) + 1
        counters[conv_id] = next_seq
        bind.execute(
            sa.text("UPDATE messages SET sequence_num = :seq WHERE id = :id"),
            {"seq": next_seq, "id": msg_id},
        )

    with op.batch_alter_table("messages") as batch_op:
        batch_op.alter_column("sequence_num", nullable=False)
        batch_op.create_unique_constraint(
            "uq_messages_conversation_seq",
            ["conversation_id", "sequence_num"],
        )
        batch_op.create_index(
            "ix_messages_conversation_seq",
            ["conversation_id", "sequence_num"],
        )

    op.create_table(
        "pending_agent_confirmations",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.String(length=36),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("encrypted_token", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False, server_default="initial"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("cart_id", sa.String(length=36), nullable=True),
        sa.Column("cart_version", sa.Integer(), nullable=True),
        sa.Column("total", sa.Numeric(10, 2), nullable=True),
        sa.Column(
            "requires_budget_approval",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "requires_additional_confirmation",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("preview_summary", JSONType, nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_order_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stage IN ('initial', 'budget_approval', 'high_value')",
            name="ck_pending_agent_conf_stage",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'in_flight', 'consumed', 'uncertain', 'cancelled', 'expired')",
            name="ck_pending_agent_conf_status",
        ),
        sa.UniqueConstraint("conversation_id", name="uq_pending_agent_conf_conversation"),
    )
    op.create_index("ix_pending_agent_conf_user_id", "pending_agent_confirmations", ["user_id"])
    op.create_index(
        "ix_pending_agent_conf_conversation_id",
        "pending_agent_confirmations",
        ["conversation_id"],
    )
    op.create_index(
        "ix_pending_agent_conf_token_hash", "pending_agent_confirmations", ["token_hash"]
    )
    op.create_index(
        "ix_pending_agent_conf_user_status",
        "pending_agent_confirmations",
        ["user_id", "status"],
    )
    op.create_index(
        "ix_pending_agent_conf_expires", "pending_agent_confirmations", ["expires_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_pending_agent_conf_expires", table_name="pending_agent_confirmations")
    op.drop_index("ix_pending_agent_conf_user_status", table_name="pending_agent_confirmations")
    op.drop_index("ix_pending_agent_conf_token_hash", table_name="pending_agent_confirmations")
    op.drop_index(
        "ix_pending_agent_conf_conversation_id", table_name="pending_agent_confirmations"
    )
    op.drop_index("ix_pending_agent_conf_user_id", table_name="pending_agent_confirmations")
    op.drop_table("pending_agent_confirmations")

    with op.batch_alter_table("messages") as batch_op:
        batch_op.drop_index("ix_messages_conversation_seq")
        batch_op.drop_constraint("uq_messages_conversation_seq", type_="unique")
        batch_op.drop_column("sequence_num")
