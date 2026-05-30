"""Create tds_payable_entries table for TDS Payable (L2003XXX) domain records.

Accounts L2003 (id=32, SUBFOLDER) and L2003001 (id=38, ACCOUNT leaf) were
already seeded in migration 0007_accounts_master_schema — no account seeding needed here.

Each row maps one LedgerEntry on the L2003 TDS Payable liability account to its
vendor-specific TDS metadata (invoice, PAN, TDS section, rates, etc.).

Revision ID: 0017_tds_payable
Revises: 0016_clients
Create Date: 2026-05-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0017_tds_payable"
down_revision: Union[str, None] = "0016_clients"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tds_payable_entries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("ledger_entry_id", sa.Integer(), nullable=False),
        sa.Column("journal_entry_id", sa.Integer(), nullable=False),
        sa.Column("vendor_code", sa.String(50), nullable=True),
        sa.Column("vendor_name", sa.String(200), nullable=True),
        sa.Column("vendor_pan", sa.String(10), nullable=True),
        sa.Column("invoice_no", sa.String(100), nullable=True),
        sa.Column("invoice_date", sa.Date(), nullable=True),
        sa.Column("po_no", sa.String(100), nullable=True),
        sa.Column("tds_section", sa.String(20), nullable=True),
        sa.Column("nature_of_payment", sa.String(150), nullable=True),
        sa.Column(
            "gross_amount",
            sa.Numeric(15, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "taxable_amount",
            sa.Numeric(15, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "tds_rate",
            sa.Numeric(5, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "net_payable",
            sa.Numeric(15, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["account_master.accounts.id"],
            name="fk_tds_payable_entries_account_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ledger_entry_id"],
            ["account_master.ledger_entries.id"],
            name="fk_tds_payable_entries_ledger_entry_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journal_entry_id"],
            ["account_master.journal_entries.id"],
            name="fk_tds_payable_entries_journal_entry_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("ledger_entry_id", name="uq_tds_payable_ledger_entry_id"),
        sa.PrimaryKeyConstraint("id"),
        schema="account_master",
    )

    op.create_index(
        "ix_acm_tds_payable_account_id",
        "tds_payable_entries",
        ["account_id"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_tds_payable_journal_entry_id",
        "tds_payable_entries",
        ["journal_entry_id"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_tds_payable_tds_section",
        "tds_payable_entries",
        ["tds_section"],
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_acm_tds_payable_tds_section",
        table_name="tds_payable_entries",
        schema="account_master",
    )
    op.drop_index(
        "ix_acm_tds_payable_journal_entry_id",
        table_name="tds_payable_entries",
        schema="account_master",
    )
    op.drop_index(
        "ix_acm_tds_payable_account_id",
        table_name="tds_payable_entries",
        schema="account_master",
    )
    op.drop_table("tds_payable_entries", schema="account_master")
