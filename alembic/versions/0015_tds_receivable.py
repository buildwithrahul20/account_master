"""Create tds_receivable_entries table.

Accounts A3006 (id=13, SUBFOLDER) and A3006001 (id=20, ACCOUNT leaf)
were already seeded in migration 0007_accounts_master_schema.

Revision ID: 0015_tds_receivable
Revises: 0014_bank_account_type
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015_tds_receivable"
down_revision: Union[str, None] = "0014_bank_account_type"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tds_receivable_entries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("ledger_entry_id", sa.Integer(), nullable=False),
        sa.Column("journal_entry_id", sa.Integer(), nullable=False),
        sa.Column("client_name", sa.String(200), nullable=True),
        sa.Column("client_tan", sa.String(10), nullable=True),
        sa.Column("client_pan", sa.String(10), nullable=True),
        sa.Column("section", sa.String(10), nullable=True),
        sa.Column(
            "gross_amount",
            sa.Numeric(15, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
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
            name="fk_tds_receivable_account_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ledger_entry_id"],
            ["account_master.ledger_entries.id"],
            name="fk_tds_receivable_ledger_entry_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journal_entry_id"],
            ["account_master.journal_entries.id"],
            name="fk_tds_receivable_journal_entry_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("ledger_entry_id", name="uq_tds_receivable_ledger_entry_id"),
        sa.PrimaryKeyConstraint("id"),
        schema="account_master",
    )

    op.create_index(
        "ix_acm_tds_receivable_account_id",
        "tds_receivable_entries",
        ["account_id"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_tds_receivable_journal_entry_id",
        "tds_receivable_entries",
        ["journal_entry_id"],
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_acm_tds_receivable_journal_entry_id",
        table_name="tds_receivable_entries",
        schema="account_master",
    )
    op.drop_index(
        "ix_acm_tds_receivable_account_id",
        table_name="tds_receivable_entries",
        schema="account_master",
    )
    op.drop_table("tds_receivable_entries", schema="account_master")
