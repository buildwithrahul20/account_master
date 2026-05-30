"""Add prepaid_expenses table.

Revision ID: 0015_prepaid_expenses
Revises: 0014_bank_account_type
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision: str = "0015_prepaid_expenses"
down_revision: Union[str, None] = "0014_bank_account_type"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "prepaid_expenses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entry_uuid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("journal_entry_id", sa.Integer(), nullable=False),
        sa.Column("ledger_entry_id", sa.Integer(), nullable=False),
        sa.Column("vendor_id", sa.Integer(), nullable=True),
        sa.Column("vendor_name", sa.String(150), nullable=True),
        sa.Column("invoice_no", sa.String(100), nullable=True),
        sa.Column("invoice_url", sa.String(500), nullable=True),
        sa.Column("prepaid_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("months", sa.Integer(), nullable=False),
        sa.Column("monthly_amort", sa.Numeric(15, 2), nullable=False),
        sa.Column("site_id", sa.Integer(), nullable=True),
        sa.Column("cost_center_id", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(50), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("is_reversed", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entry_uuid", name="uq_prepaid_expenses_entry_uuid"),
        sa.UniqueConstraint("journal_entry_id", name="uq_prepaid_expenses_journal_entry_id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["account_master.accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["journal_entry_id"], ["account_master.journal_entries.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["ledger_entry_id"], ["account_master.ledger_entries.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["vendor_id"], ["account_master.sub_ledgers.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["account_master.sites.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["cost_center_id"], ["account_master.cost_centers.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'RETIRED')", name="ck_prepaid_expenses_status"
        ),
        sa.CheckConstraint("months > 0", name="ck_prepaid_expenses_months"),
        sa.CheckConstraint(
            "prepaid_amount > 0", name="ck_prepaid_expenses_prepaid_amount"
        ),
        sa.CheckConstraint(
            "monthly_amort > 0", name="ck_prepaid_expenses_monthly_amort"
        ),
        sa.CheckConstraint(
            "period_end > period_start", name="ck_prepaid_expenses_period"
        ),
        schema="account_master",
    )

    op.create_index(
        "ix_acm_prepaid_expenses_account_id",
        "prepaid_expenses",
        ["account_id"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_prepaid_expenses_vendor_id",
        "prepaid_expenses",
        ["vendor_id"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_prepaid_expenses_invoice_no",
        "prepaid_expenses",
        ["invoice_no"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_prepaid_expenses_status",
        "prepaid_expenses",
        ["status"],
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_acm_prepaid_expenses_status", "prepaid_expenses", schema="account_master"
    )
    op.drop_index(
        "ix_acm_prepaid_expenses_invoice_no", "prepaid_expenses", schema="account_master"
    )
    op.drop_index(
        "ix_acm_prepaid_expenses_vendor_id", "prepaid_expenses", schema="account_master"
    )
    op.drop_index(
        "ix_acm_prepaid_expenses_account_id", "prepaid_expenses", schema="account_master"
    )
    op.drop_table("prepaid_expenses", schema="account_master")
