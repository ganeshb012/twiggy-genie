"""Add additive order_feedback table for post-delivery customer ratings.

Revision ID: 0006_order_feedback
Revises: 0005_conv_confirm
Create Date: 2026-12-25
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_order_feedback"
down_revision = "0005_conv_confirm"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "order_feedback",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_order_feedback_rating"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id"),
    )
    op.create_index("ix_order_feedback_user_id", "order_feedback", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_order_feedback_user_id", table_name="order_feedback")
    op.drop_table("order_feedback")
