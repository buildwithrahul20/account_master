"""Create vendors table for Sundry Creditors (L2005) vendor master data.

Revision ID: 0018_vendor_master
Revises: 0017_tds_payable
Create Date: 2026-05-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018_vendor_master"
down_revision: Union[str, None] = "0017_tds_payable"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "vendors",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sub_ledger_id", sa.Integer(), nullable=False),
        sa.Column("gstin", sa.String(20), nullable=True),
        sa.Column("pan", sa.String(10), nullable=True),
        sa.Column("tds_section", sa.String(20), nullable=True),
        sa.Column("payment_terms", sa.String(100), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["sub_ledger_id"],
            ["account_master.sub_ledgers.id"],
            name="fk_vendors_sub_ledger_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("sub_ledger_id", name="uq_vendors_sub_ledger_id"),
        sa.PrimaryKeyConstraint("id"),
        schema="account_master",
    )

    op.create_index(
        "ix_acm_vendors_sub_ledger_id",
        "vendors",
        ["sub_ledger_id"],
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_acm_vendors_sub_ledger_id",
        table_name="vendors",
        schema="account_master",
    )
    op.drop_table("vendors", schema="account_master")
