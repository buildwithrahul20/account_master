"""Change sub_ledgers.entity_id from INTEGER to VARCHAR(50).

erp_accounts sends employee IDs as strings (e.g. "EMP001"); the INTEGER
column caused a type mismatch. This reverses the cast applied in 0011.

Revision ID: 0021_sub_ledger_entity_id
Revises: 0020_voucher_counters
Create Date: 2026-05-31
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0021_sub_ledger_entity_id"
down_revision: Union[str, None] = "0020_voucher_counters"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index(
        "ix_acm_sub_ledgers_entity",
        table_name="sub_ledgers",
        schema="account_master",
    )
    op.drop_constraint(
        "uq_acm_sub_ledgers_entity",
        table_name="sub_ledgers",
        schema="account_master",
    )
    op.execute(sa.text(
        "ALTER TABLE account_master.sub_ledgers "
        "ALTER COLUMN entity_id TYPE VARCHAR(50) USING entity_id::VARCHAR"
    ))
    op.create_unique_constraint(
        "uq_acm_sub_ledgers_entity",
        "sub_ledgers",
        ["entity_type", "entity_id"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_sub_ledgers_entity",
        "sub_ledgers",
        ["entity_type", "entity_id"],
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_acm_sub_ledgers_entity",
        table_name="sub_ledgers",
        schema="account_master",
    )
    op.drop_constraint(
        "uq_acm_sub_ledgers_entity",
        table_name="sub_ledgers",
        schema="account_master",
    )
    op.execute(sa.text(
        "ALTER TABLE account_master.sub_ledgers "
        "ALTER COLUMN entity_id TYPE INTEGER USING entity_id::INTEGER"
    ))
    op.create_unique_constraint(
        "uq_acm_sub_ledgers_entity",
        "sub_ledgers",
        ["entity_type", "entity_id"],
        schema="account_master",
    )
    op.create_index(
        "ix_acm_sub_ledgers_entity",
        "sub_ledgers",
        ["entity_type", "entity_id"],
        schema="account_master",
    )
