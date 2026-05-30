"""Restore sub_ledgers id=1 for Rahul Keshri (EMPLOYEE, entity_id=1).

Migration 0011 deleted the original id=1 row and re-inserted it without
an explicit id, so the row landed as id=7. Any FK referencing sub_ledger_id=1
now fails. This migration deletes the id=7 duplicate and re-inserts with id=1.

Revision ID: 0012_fix_sub_ledger_id1
Revises: 0011_fix_sub_ledger_entity_id
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012_fix_sub_ledger_id1"
down_revision: Union[str, None] = "0011_fix_sub_ledger_entity_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Remove the duplicate row that landed at id=7 due to missing explicit id
    op.execute(sa.text(
        "DELETE FROM account_master.sub_ledgers "
        "WHERE entity_type = 'EMPLOYEE' AND entity_id = 1 AND id != 1"
    ))

    # Insert with the correct id=1
    op.execute(sa.text(
        """
        INSERT INTO account_master.sub_ledgers
            (id, account_id, entity_type, entity_id, gl_code, name, is_active, created_at)
        VALUES
            (1, 15, 'EMPLOYEE', 1, 'A3001001001-EMP-001', 'Rahul Keshri', TRUE, NOW())
        ON CONFLICT (id) DO NOTHING
        """
    ))


def downgrade() -> None:
    op.execute(sa.text(
        "DELETE FROM account_master.sub_ledgers WHERE id = 1"
    ))
