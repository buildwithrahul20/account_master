"""Fix Account Executive (EMP0000013) username seeded incorrectly as am@erp.local.

Migration 0022 had a copy-paste typo: the Account Executive row was seeded
with the Account Manager's login (am@erp.local) instead of ae@erp.local,
which left ae@erp.local unable to log in and made am@erp.local resolve to
the wrong employee.

Revision ID: 0026_fix_ae_username
Revises: 0025_seed_full_coa
Create Date: 2026-06-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0026_fix_ae_username"
down_revision: Union[str, None] = "0025_seed_full_coa"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            UPDATE shared.employees
            SET username = 'ae@erp.local'
            WHERE employee_code = 'EMP0000013' AND username = 'am@erp.local'
            """
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            UPDATE shared.employees
            SET username = 'am@erp.local'
            WHERE employee_code = 'EMP0000013' AND username = 'ae@erp.local'
            """
        )
    )
