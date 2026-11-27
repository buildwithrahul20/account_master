"""Drop the legacy flat salary liability accounts under L2002.

0032 moved salary liabilities to per-branch ledgers (L2002101.. / L2002127..),
so the old flat accounts are removed:

    L2002001  Salary payable              L2002007  Employee ESIC payable
    L2002002  Employer PF payable         L2002008  Employee LWF payable
    L2002003  Employer ESIC payable       L2002009  Professional tax payable
    L2002004  Employer LWF payable        L2002011  TDS deducted from salary
    L2002005  Leave encashment provision  L2002012  Other deductions payable
    L2002006  Employee PF payable

Postings are never deleted here: if any journal line, ledger entry, opening
balance or other row still references one of these accounts, the migration
aborts and names the vouchers so they can be dealt with first.

Runs after 0034 so the salary head standardisation is not blocked by it. It is
safe to re-run: with the legacy accounts already gone it does nothing.

Revision ID: 0033_drop_legacy_salary_accts
Revises: 0034_standardise_salary_heads
Create Date: 2026-10-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0033_drop_legacy_salary_accts"
down_revision: Union[str, None] = "0034_standardise_salary_heads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


LEGACY_ACCOUNTS = {
    "L2002001": "Salary payable",
    "L2002002": "Employer PF payable",
    "L2002003": "Employer ESIC payable",
    "L2002004": "Employer LWF payable",
    "L2002005": "Leave encashment provision",
    "L2002006": "Employee PF payable",
    "L2002007": "Employee ESIC payable",
    "L2002008": "Employee LWF payable",
    "L2002009": "Professional tax payable",
    "L2002011": "TDS deducted from salary",
    "L2002012": "Other deductions payable",
}

# Every FK into account_master.accounts, as (schema, table, column, referenced column)
_ACCOUNT_REFS_SQL = """
SELECT cl.relnamespace::regnamespace::text, cl.relname, a.attname, ra.attname
  FROM pg_constraint c
  JOIN pg_class cl ON cl.oid = c.conrelid
  JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
  JOIN pg_attribute ra ON ra.attrelid = c.confrelid AND ra.attnum = c.confkey[1]
 WHERE c.contype = 'f' AND c.confrelid = 'account_master.accounts'::regclass
"""


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(
        sa.text("SELECT id, gl_code FROM account_master.accounts WHERE gl_code = ANY(:codes)"),
        {"codes": list(LEGACY_ACCOUNTS)},
    ).all()
    if not rows:
        return
    keys = {"id": [r.id for r in rows], "gl_code": [r.gl_code for r in rows]}

    vouchers = conn.execute(sa.text("""
        SELECT DISTINCT je.voucher_number
          FROM account_master.journal_entry_lines l
          JOIN account_master.journal_entries je ON je.id = l.journal_entry_id
         WHERE l.account_id = ANY(:ids)
         ORDER BY 1
    """), {"ids": keys["id"]}).scalars().all()
    if vouchers:
        raise RuntimeError(
            "Legacy L2002 salary accounts still have postings in vouchers "
            f"{', '.join(vouchers)} - delete or re-post them before running this migration"
        )

    for schema, table, col, refcol in conn.execute(sa.text(_ACCOUNT_REFS_SQL)).all():
        if (schema, table, col) == ("account_master", "accounts", "parent_id"):
            continue
        n = conn.execute(
            sa.text(f'SELECT count(*) FROM "{schema}"."{table}" WHERE "{col}" = ANY(:k)'),
            {"k": keys[refcol]},
        ).scalar()
        if n:
            raise RuntimeError(
                f"Legacy L2002 salary accounts are referenced by {n} row(s) in "
                f"{schema}.{table}.{col} - resolve manually before running this migration"
            )

    conn.execute(sa.text("DELETE FROM account_master.accounts WHERE id = ANY(:ids)"), {"ids": keys["id"]})


def downgrade() -> None:
    for gl_code, name in LEGACY_ACCOUNTS.items():
        op.execute(sa.text(
            "INSERT INTO account_master.accounts "
            "(gl_code, name, account_type, nature, parent_id, is_leaf, is_active, created_at, updated_at) "
            "SELECT :gl, :name, 'ACCOUNT', 'LIABILITY', "
            "  (SELECT id FROM account_master.accounts WHERE gl_code = 'L2002'), TRUE, TRUE, NOW(), NOW() "
            "WHERE NOT EXISTS (SELECT 1 FROM account_master.accounts WHERE gl_code = :gl)"
        ).bindparams(gl=gl_code, name=name))
