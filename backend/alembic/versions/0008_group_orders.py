"""Add additive shared group ordering tables (Phase 5D3).

Revision ID: 0008_group_orders
Revises: 0007_order_payment_method
Create Date: 2026-12-25
"""

from alembic import op
import sqlalchemy as sa

revision = "0008_group_orders"
down_revision = "0007_order_payment_method"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "group_orders",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("host_user_id", sa.String(length=36), nullable=False),
        sa.Column("restaurant_id", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("invite_token_hash", sa.String(length=64), nullable=False),
        sa.Column("invite_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("invite_revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cart_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("placed_order_id", sa.String(length=36), nullable=True),
        sa.Column("pending_preview_hash", sa.String(length=64), nullable=True),
        sa.Column("pending_preview_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pending_preview_stage", sa.String(length=32), nullable=True),
        sa.Column(
            "pending_preview_budget_approved",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "pending_preview_high_value_approved",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("pending_delivery_address", sa.Text(), nullable=True),
        sa.Column("pending_delivery_city", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('open', 'closed', 'ordered', 'expired')",
            name="ck_group_orders_status",
        ),
        sa.CheckConstraint("cart_version >= 1", name="ck_group_orders_cart_version_pos"),
        sa.ForeignKeyConstraint(["host_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["placed_order_id"], ["orders.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("invite_token_hash"),
        sa.UniqueConstraint("placed_order_id"),
    )
    op.create_index("ix_group_orders_host_user_id", "group_orders", ["host_user_id"])
    op.create_index("ix_group_orders_restaurant_id", "group_orders", ["restaurant_id"])
    op.create_index(
        "ix_group_orders_host_status", "group_orders", ["host_user_id", "status"]
    )

    op.create_table(
        "group_order_members",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("group_order_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False, server_default="member"),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('host', 'member')", name="ck_group_order_member_role"),
        sa.ForeignKeyConstraint(["group_order_id"], ["group_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("group_order_id", "user_id", name="uq_group_order_member_unique"),
    )
    op.create_index(
        "ix_group_order_members_group_order_id", "group_order_members", ["group_order_id"]
    )
    op.create_index("ix_group_order_members_user_id", "group_order_members", ["user_id"])

    op.create_table(
        "group_order_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("group_order_id", sa.String(length=36), nullable=False),
        sa.Column("member_user_id", sa.String(length=36), nullable=False),
        sa.Column("dish_id", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity >= 1 AND quantity <= 20", name="ck_group_order_item_qty"),
        sa.CheckConstraint("unit_price > 0", name="ck_group_order_item_price_pos"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["group_order_id"], ["group_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["member_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "group_order_id",
            "member_user_id",
            "dish_id",
            name="uq_group_order_member_dish",
        ),
    )
    op.create_index(
        "ix_group_order_items_group_order_id", "group_order_items", ["group_order_id"]
    )
    op.create_index(
        "ix_group_order_items_member_user_id", "group_order_items", ["member_user_id"]
    )
    op.create_index("ix_group_order_items_dish_id", "group_order_items", ["dish_id"])


def downgrade() -> None:
    op.drop_index("ix_group_order_items_dish_id", table_name="group_order_items")
    op.drop_index("ix_group_order_items_member_user_id", table_name="group_order_items")
    op.drop_index("ix_group_order_items_group_order_id", table_name="group_order_items")
    op.drop_table("group_order_items")

    op.drop_index("ix_group_order_members_user_id", table_name="group_order_members")
    op.drop_index(
        "ix_group_order_members_group_order_id", table_name="group_order_members"
    )
    op.drop_table("group_order_members")

    op.drop_index("ix_group_orders_host_status", table_name="group_orders")
    op.drop_index("ix_group_orders_restaurant_id", table_name="group_orders")
    op.drop_index("ix_group_orders_host_user_id", table_name="group_orders")
    op.drop_table("group_orders")
