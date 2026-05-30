"""Create clients table for Sundry Debtors (AR) client master data.

Merges the two parallel 0015 branches (prepaid_expenses and tds_receivable)
and creates account_master.clients linked 1:1 to a CLIENT sub-ledger.

Revision ID: 0016_clients
Revises: 0015_prepaid_expenses, 0015_tds_receivable
Create Date: 2026-05-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0016_clients"
down_revision: Union[tuple, None] = ("0015_prepaid_expenses", "0015_tds_receivable")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sub_ledger_id", sa.Integer(), nullable=False),
        sa.Column("gstin", sa.String(20), nullable=True),
        sa.Column("pan", sa.String(10), nullable=True),
        sa.Column("payment_terms", sa.String(100), nullable=True),
        sa.Column("credit_limit", sa.Numeric(15, 2), nullable=True),
        sa.Column("contact_person", sa.String(150), nullable=True),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("email", sa.String(150), nullable=True),
        sa.Column("address_location", sa.Text(), nullable=True),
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
            name="fk_clients_sub_ledger_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("sub_ledger_id", name="uq_clients_sub_ledger_id"),
        sa.PrimaryKeyConstraint("id"),
        schema="account_master",
    )

    op.create_index(
        "ix_acm_clients_sub_ledger_id",
        "clients",
        ["sub_ledger_id"],
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_acm_clients_sub_ledger_id",
        table_name="clients",
        schema="account_master",
    )
    op.drop_table("clients", schema="account_master")
