"""Add reliever_expense_entries table.

Revision ID: 0019_reliever_expense_entries
Revises: 0018_vendor_master
Create Date: 2026-05-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0019_reliever_expense_entries"
down_revision: Union[str, None] = "0018_vendor_master"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reliever_expense_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("ledger_entry_id", sa.Integer(), nullable=False),
        sa.Column("journal_entry_id", sa.Integer(), nullable=False),
        sa.Column("reliever_name", sa.String(150), nullable=False),
        sa.Column("replaced_employee", sa.String(150), nullable=True),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["account_master.accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["ledger_entry_id"], ["account_master.ledger_entries.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["journal_entry_id"], ["account_master.journal_entries.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("ledger_entry_id", name="uq_reliever_expense_ledger_entry_id"),
        schema="account_master",
    )

    op.create_index(
        "ix_acm_reliever_expense_account_id",
        "reliever_expense_entries",
        ["account_id"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_reliever_expense_reliever_name",
        "reliever_expense_entries",
        ["reliever_name"],
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_acm_reliever_expense_reliever_name",
        "reliever_expense_entries",
        schema="account_master",
    )
    op.drop_index(
        "ix_acm_reliever_expense_account_id",
        "reliever_expense_entries",
        schema="account_master",
    )
    op.drop_table("reliever_expense_entries", schema="account_master")
