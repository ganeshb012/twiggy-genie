"""Add cart versioning, persisted constraints, and single active cart index.

Revision ID: 0002_cart_constraints
Revises: 0001_initial_schema
Create Date: 2026-12-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_cart_constraints"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "carts",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "carts",
        sa.Column("explicit_diet", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "carts",
        sa.Column(
            "extra_allergens",
            JSONType,
            nullable=False,
            server_default="[]",
        ),
    )
    op.add_column(
        "carts",
        sa.Column("explicit_max_budget", sa.Numeric(10, 2), nullable=True),
    )
    op.add_column(
        "carts",
        sa.Column(
            "budget_override_approved",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    with op.batch_alter_table("carts") as batch_op:
        batch_op.create_check_constraint(
            "ck_carts_version_positive", "version >= 1"
        )
        batch_op.create_check_constraint(
            "ck_carts_explicit_diet",
            "explicit_diet IS NULL OR explicit_diet IN "
            "('veg', 'jain', 'eggetarian', 'nonveg')",
        )
        batch_op.create_check_constraint(
            "ck_carts_explicit_max_budget_nonneg",
            "explicit_max_budget IS NULL OR explicit_max_budget >= 0",
        )

    op.create_index(
        "uq_carts_one_active_per_user",
        "carts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("uq_carts_one_active_per_user", table_name="carts")
    with op.batch_alter_table("carts") as batch_op:
        batch_op.drop_constraint("ck_carts_explicit_max_budget_nonneg", type_="check")
        batch_op.drop_constraint("ck_carts_explicit_diet", type_="check")
        batch_op.drop_constraint("ck_carts_version_positive", type_="check")
    op.drop_column("carts", "budget_override_approved")
    op.drop_column("carts", "explicit_max_budget")
    op.drop_column("carts", "extra_allergens")
    op.drop_column("carts", "explicit_diet")
    op.drop_column("carts", "version")
