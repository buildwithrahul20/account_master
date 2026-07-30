"""Allow FIXED_ASSET as a sub_ledgers.entity_type.

erp-accounts now creates a sub-ledger per capitalised fixed asset
(entity_type='FIXED_ASSET') when an AM approves a FIXED_ASSET invoice.

Revision ID: 0028_sub_ledger_fixed_asset
Revises: 0027_merge_heads
Create Date: 2026-07-17
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0028_sub_ledger_fixed_asset"
down_revision: Union[str, None] = "0027_merge_heads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_acm_sub_ledgers_entity_type", "sub_ledgers",
        schema="account_master", type_="check",
    )
    op.create_check_constraint(
        "ck_acm_sub_ledgers_entity_type",
        "sub_ledgers",
        "entity_type IN ('EMPLOYEE','CLIENT','VENDOR','FIXED_ASSET')",
        schema="account_master",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_acm_sub_ledgers_entity_type", "sub_ledgers",
        schema="account_master", type_="check",
    )
    op.create_check_constraint(
        "ck_acm_sub_ledgers_entity_type",
        "sub_ledgers",
        "entity_type IN ('EMPLOYEE','CLIENT','VENDOR')",
        schema="account_master",
    )
