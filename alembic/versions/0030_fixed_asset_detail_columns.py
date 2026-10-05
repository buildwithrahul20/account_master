"""Add nullable detail-view columns to account_master.fixed_assets.

These back the fixed-asset entry details response (serialNumber, location,
warranty, department, custodian, insurance, amcStatus, salvageValue, remarks).
Columns are nullable and unpopulated until the posting side writes them.

Revision ID: 0030_fixed_asset_detail_columns
Revises: 0029_seed_accounts_gl_codes
Create Date: 2026-10-05
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0030_fixed_asset_detail_columns"
down_revision: Union[str, None] = "0029_seed_accounts_gl_codes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = [
    sa.Column("serial_number", sa.String(100), nullable=True),
    sa.Column("location", sa.String(200), nullable=True),
    sa.Column("warranty", sa.String(100), nullable=True),
    sa.Column("department", sa.String(100), nullable=True),
    sa.Column("custodian", sa.String(100), nullable=True),
    sa.Column("insurance", sa.String(200), nullable=True),
    sa.Column("amc_status", sa.String(50), nullable=True),
    sa.Column("salvage_value", sa.Numeric(15, 2), nullable=True),
    sa.Column("remarks", sa.Text(), nullable=True),
]


def upgrade() -> None:
    for column in _COLUMNS:
        op.add_column("fixed_assets", column.copy(), schema="account_master")


def downgrade() -> None:
    for column in reversed(_COLUMNS):
        op.drop_column("fixed_assets", column.name, schema="account_master")
