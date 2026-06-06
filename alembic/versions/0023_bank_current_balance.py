"""Add current_balance column to account_master.banks.

Revision ID: 0023_bank_current_balance
Revises: 0022_employees_auth_fields
Create Date: 2026-06-06
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0023_bank_current_balance"
down_revision: Union[str, None] = "0022_employees_auth_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "banks",
        sa.Column("current_balance", sa.Numeric(15, 2), nullable=False, server_default="0"),
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_column("banks", "current_balance", schema="account_master")
