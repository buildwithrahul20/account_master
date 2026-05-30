"""Add account_type to account_master.banks.

Revision ID: 0014_bank_account_type
Revises: 0013_ledger_status_ref_no
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0014_bank_account_type"
down_revision: Union[str, None] = "0013_ledger_status_ref_no"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "banks",
        sa.Column("account_type", sa.String(50), nullable=True),
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_column("banks", "account_type", schema="account_master")
