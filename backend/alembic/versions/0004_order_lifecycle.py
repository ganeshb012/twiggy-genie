"""Add order lifecycle states, status_updated_at, cancellation fields, and unique history.

Revision ID: 0004_order_lifecycle
Revises: 0003_order_confirmation
Create Date: 2026-12-23
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_order_lifecycle"
down_revision: Union[str, None] = "0003_order_confirmation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column(
            "status_updated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    # Backfill existing rows from created_at so restart recovery has a valid anchor.
    op.execute("UPDATE orders SET status_updated_at = created_at WHERE status_updated_at IS NULL")
    with op.batch_alter_table("orders") as batch_op:
        batch_op.alter_column("status_updated_at", nullable=False)
        batch_op.drop_constraint("ck_orders_status", type_="check")
        batch_op.create_check_constraint(
            "ck_orders_status",
            "status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', "
            "'DELIVERED', 'CANCELLED', 'pending_confirmation', 'confirmed', "
            "'preparing', 'out_for_delivery', 'delivered', 'cancelled')",
        )

    op.add_column(
        "orders",
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
    )

    # Deduplicate safety check is unnecessary on clean history; enforce unique (order_id, to_status).
    with op.batch_alter_table("order_status_history") as batch_op:
        batch_op.create_unique_constraint(
            "uq_order_status_history_order_to_status",
            ["order_id", "to_status"],
        )


def downgrade() -> None:
    with op.batch_alter_table("order_status_history") as batch_op:
        batch_op.drop_constraint(
            "uq_order_status_history_order_to_status", type_="unique"
        )

    op.drop_column("orders", "cancellation_reason")
    op.drop_column("orders", "cancelled_at")

    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_orders_status", type_="check")
        batch_op.create_check_constraint(
            "ck_orders_status",
            "status IN ('PLACED', 'pending_confirmation', 'confirmed', 'preparing', "
            "'out_for_delivery', 'delivered', 'cancelled')",
        )
        batch_op.drop_column("status_updated_at")
