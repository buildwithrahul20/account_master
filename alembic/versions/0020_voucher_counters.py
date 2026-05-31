"""Add voucher_counters table.

Revision ID: 0020_voucher_counters
Revises: 0019_reliever_expense_entries
Create Date: 2026-05-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0020_voucher_counters"
down_revision: Union[str, None] = "0019_reliever_expense_entries"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "voucher_counters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("voucher_type", sa.String(50), nullable=False),
        sa.Column("date_key", sa.String(100), nullable=False),
        sa.Column("counter", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("voucher_type", "date_key", name="uq_acm_voucher_counter"),
        schema="account_master",
    )
    op.create_index(
        "ix_acm_voucher_counters_voucher_type",
        "voucher_counters",
        ["voucher_type"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_voucher_counters_date_key",
        "voucher_counters",
        ["date_key"],
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_acm_voucher_counters_date_key",
        "voucher_counters",
        schema="account_master",
    )
    op.drop_index(
        "ix_acm_voucher_counters_voucher_type",
        "voucher_counters",
        schema="account_master",
    )
    op.drop_table("voucher_counters", schema="account_master")
