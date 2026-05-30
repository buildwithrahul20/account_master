"""Fix sub_ledgers.entity_id: convert varchar to integer, repair bad rows.

The column was created as INTEGER in migration 0007 but ended up as
varchar(50) in the database, causing type-mismatch errors when the service
compares Employee.id (integer) against sub_ledger.entity_id (varchar).

Steps:
  1. Drop the composite unique constraint and index that reference entity_id.
  2. Delete the bad row that stored an employee_code string ('EMP0000002')
     instead of an integer PK — it also carried a wrong gl_code.
  3. Re-insert that row with the correct integer entity_id and gl_code.
  4. Cast the remaining rows and ALTER the column to INTEGER.
  5. Recreate the constraint and index.

Revision ID: 0011_fix_sub_ledger_entity_id
Revises: 0010_shared_employees
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011_fix_sub_ledger_entity_id"
down_revision: Union[str, None] = "0010_shared_employees"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Drop index and unique constraint that depend on entity_id type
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

    # 2. Remove rows where entity_id is not a plain integer string.
    #    These were inserted by a buggy code path that stored employee_code
    #    (e.g. 'EMP0000002') instead of the integer PK.
    op.execute(sa.text(
        "DELETE FROM account_master.sub_ledgers "
        "WHERE entity_id !~ '^[0-9]+$'"
    ))

    # 3. Re-insert the correct row for employee id=1 (Rahul Keshri)
    #    that was previously corrupted / blocked by ON CONFLICT DO NOTHING.
    op.execute(sa.text(
        """
        INSERT INTO account_master.sub_ledgers
            (account_id, entity_type, entity_id, gl_code, name, is_active, created_at)
        VALUES
            (15, 'EMPLOYEE', '1', 'A3001001001-EMP-001', 'Rahul Keshri', TRUE, NOW())
        ON CONFLICT DO NOTHING
        """
    ))

    # 4. Fix gl_code for the existing employee row (SL-EMP-002 → correct format)
    op.execute(sa.text(
        """
        UPDATE account_master.sub_ledgers
        SET gl_code = 'A3001001001-EMP-002'
        WHERE entity_type = 'EMPLOYEE'
          AND entity_id = '2'
          AND gl_code != 'A3001001001-EMP-002'
        """
    ))

    # 5. ALTER column from varchar to integer
    op.execute(sa.text(
        "ALTER TABLE account_master.sub_ledgers "
        "ALTER COLUMN entity_id TYPE INTEGER USING entity_id::INTEGER"
    ))

    # 6. Recreate the constraint and index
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
