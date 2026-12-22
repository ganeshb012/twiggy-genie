"""Extend order confirmations for snapshot-bound multi-stage approval.

Revision ID: 0003_order_confirmation
Revises: 0002_cart_constraints
Create Date: 2026-12-23
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_order_confirmation"
down_revision: Union[str, None] = "0002_cart_constraints"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Allow 'PLACED' status on orders while preserving prior values.
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_orders_status", type_="check")
        batch_op.create_check_constraint(
            "ck_orders_status",
            "status IN ('PLACED', 'pending_confirmation', 'confirmed', 'preparing', "
            "'out_for_delivery', 'delivered', 'cancelled')",
        )

    # Extend order_confirmations with snapshot binding, stage tracking, and consumption.
    op.add_column(
        "order_confirmations",
        sa.Column("cart_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("cart_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "order_confirmations",
        sa.Column(
            "snapshot_hash", sa.String(length=64), nullable=False, server_default=""
        ),
    )
    op.add_column(
        "order_confirmations",
        sa.Column(
            "stage", sa.String(length=32), nullable=False, server_default="initial"
        ),
    )
    op.add_column(
        "order_confirmations",
        sa.Column(
            "budget_approved",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "order_confirmations",
        sa.Column(
            "high_value_approved",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
    )

    with op.batch_alter_table("order_confirmations") as batch_op:
        batch_op.create_foreign_key(
            "fk_order_confirmations_cart_id_carts",
            "carts",
            ["cart_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_check_constraint(
            "ck_order_confirmations_stage",
            "stage IN ('initial', 'budget_approval', 'high_value')",
        )
        batch_op.create_check_constraint(
            "ck_order_confirmations_cart_version_pos",
            "cart_version >= 1",
        )

    op.create_index(
        "ix_order_confirmations_cart_id", "order_confirmations", ["cart_id"]
    )
    op.create_index(
        "ix_order_confirmations_cart_status",
        "order_confirmations",
        ["cart_id", "status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_order_confirmations_cart_status", table_name="order_confirmations"
    )
    op.drop_index("ix_order_confirmations_cart_id", table_name="order_confirmations")

    with op.batch_alter_table("order_confirmations") as batch_op:
        batch_op.drop_constraint(
            "ck_order_confirmations_cart_version_pos", type_="check"
        )
        batch_op.drop_constraint("ck_order_confirmations_stage", type_="check")
        batch_op.drop_constraint(
            "fk_order_confirmations_cart_id_carts", type_="foreignkey"
        )

    op.drop_column("order_confirmations", "consumed_at")
    op.drop_column("order_confirmations", "high_value_approved")
    op.drop_column("order_confirmations", "budget_approved")
    op.drop_column("order_confirmations", "stage")
    op.drop_column("order_confirmations", "snapshot_hash")
    op.drop_column("order_confirmations", "cart_version")
    op.drop_column("order_confirmations", "cart_id")

    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_orders_status", type_="check")
        batch_op.create_check_constraint(
            "ck_orders_status",
            "status IN ('pending_confirmation', 'confirmed', 'preparing', "
            "'out_for_delivery', 'delivered', 'cancelled')",
        )
