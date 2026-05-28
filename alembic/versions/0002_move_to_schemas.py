"""No-op: tables are already created directly in `shared` / `account_master`
schemas by 0001_account_master_initial. This revision is retained only so
that the migration chain matches the upstream revision IDs.

Revision ID: 0002_move_to_schemas
Revises: 0001_account_master_initial
Create Date: 2026-04-19
"""
from typing import Sequence, Union


revision: str = "0002_move_to_schemas"
down_revision: Union[str, None] = "0001_account_master_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
