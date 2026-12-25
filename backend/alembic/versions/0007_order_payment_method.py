"""Add additive payment_method column on orders (Phase 5C4).

Revision ID: 0007_order_payment_method
Revises: 0006_order_feedback
Create Date: 2026-12-25
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_order_payment_method"
down_revision = "0006_order_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(
            sa.Column(
                "payment_method",
                sa.String(length=32),
                nullable=False,
                server_default="cod",
            )
        )
        batch_op.create_check_constraint(
            "ck_orders_payment_method",
            "payment_method IN ('cod')",
        )


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_orders_payment_method", type_="check")
        batch_op.drop_column("payment_method")
