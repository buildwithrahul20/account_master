"""Flatten fixed asset ledgers — A1001..A1007 become direct postable accounts.

The fixed asset categories had unnecessary bifurcation below them: child accounts
(A1001001 Dell laptops from 0007, A1002001 Office chairs / A1002002 Workstations etc.
from 0025) and, from erp-accounts, one sub-ledger per capitalised asset. Each category
is now itself the ledger:

    A1  FIXED ASSETS
      A1001  FA COMPUTERS            A1005  FA OFFICE EQUIPMENTS
      A1002  FA FURNITURE & FIXTURES A1006  FA BUILDING & PREMISES
      A1003  FA MOTOR CARS           A1007  FA MACHINERIES
      A1004  FA SOFTWARES

For each category this:
  - re-points everything referencing a child account to the category, then deletes the children
  - folds per-asset sub-ledger postings into the category (sub_ledger_id -> NULL), deletes
    the sub-ledgers and recomputes the category's running balances
  - makes the category a leaf ACCOUNT with the standard name

Mirrors erp-accounts migration a3b4c5d6e7f8 for the account_master schema; both are
idempotent, so whichever runs second is a no-op. Journal entries and amounts are
untouched — only which ledger a line sits on changes. Aborts (rolling everything back)
on opening balances or vendor/client links that can't be merged automatically.
A1008 Accumulated depreciation is left as is.

Revision ID: 0031_flatten_fixed_asset_ledgers
Revises: 0030_fixed_asset_detail_columns
Create Date: 2026-10-05
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0031_flatten_fixed_asset_ledgers"
down_revision: Union[str, None] = "0030_fixed_asset_detail_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CATEGORIES = {
    "A1001": "FA COMPUTERS",
    "A1002": "FA FURNITURE & FIXTURES",
    "A1003": "FA MOTOR CARS",
    "A1004": "FA SOFTWARES",
    "A1005": "FA OFFICE EQUIPMENTS",
    "A1006": "FA BUILDING & PREMISES",
    "A1007": "FA MACHINERIES",
}

# (table, column) pairs in account_master holding an accounts id
_ACCOUNT_REFS = [
    ("journal_entry_lines", "account_id"),
    ("ledger_entries", "account_id"),
    ("ledger_entries", "counterparty_account_id"),
    ("tds_payable_entries", "account_id"),
    ("tds_receivable_entries", "account_id"),
    ("reliever_expense_entries", "account_id"),
    ("prepaid_expenses", "account_id"),
    ("fixed_assets", "account_id"),
    ("sub_ledgers", "account_id"),
]

# sub_ledgers id references that can simply be cleared
_NULLABLE_SUB_LEDGER_REFS = [
    ("account_master", "journal_entry_lines", "sub_ledger_id"),
    ("account_master", "ledger_entries", "sub_ledger_id"),
    ("account_master", "journal_entries", "customer_id"),
    ("account_master", "fixed_assets", "customer_id"),
    ("account_master", "prepaid_expenses", "vendor_id"),
]

# sub_ledgers id references meaning the sub-ledger belongs to another entity — never auto-cleared.
# accounts.advance_settlements is owned by erp-accounts and may not exist in this database.
_BLOCKING_SUB_LEDGER_REFS = [
    ("account_master", "vendors", "sub_ledger_id"),
    ("account_master", "clients", "sub_ledger_id"),
    ("account_master", "account_opening_balances", "sub_ledger_id"),
    ("accounts", "advance_settlements", "employee_gl_account_id"),
]


def _flatten(conn, code: str, name: str) -> None:
    cat_id = conn.execute(
        sa.text("SELECT id FROM account_master.accounts WHERE gl_code = :c"), {"c": code}
    ).scalar()
    if cat_id is None:
        raise RuntimeError(f"Fixed asset category {code} missing from account_master.accounts")

    child_ids = list(conn.execute(sa.text("""
        WITH RECURSIVE t AS (
            SELECT id FROM account_master.accounts WHERE parent_id = :cat
            UNION ALL
            SELECT a.id FROM account_master.accounts a JOIN t ON a.parent_id = t.id
        ) SELECT id FROM t
    """), {"cat": cat_id}).scalars())

    if child_ids:
        params = {"cat": cat_id, "ids": child_ids}
        opening = conn.execute(sa.text(
            "SELECT count(*) FROM account_master.account_opening_balances WHERE account_id = ANY(:ids)"
        ), params).scalar()
        if opening:
            raise RuntimeError(f"{code}: child accounts carry opening balances - merge them manually before flattening")

        for table, col in _ACCOUNT_REFS:
            conn.execute(sa.text(f"UPDATE account_master.{table} SET {col} = :cat WHERE {col} = ANY(:ids)"), params)

        # Depreciation config on a child: fold into the category's own config if it has one
        cat_category_id = conn.execute(sa.text(
            "SELECT id FROM account_master.asset_categories WHERE account_id = :cat ORDER BY id LIMIT 1"
        ), params).scalar()
        if cat_category_id is None:
            conn.execute(sa.text(
                "UPDATE account_master.asset_categories SET account_id = :cat WHERE account_id = ANY(:ids)"
            ), params)
        else:
            conn.execute(sa.text("""
                UPDATE account_master.fixed_assets SET asset_category_id = :keep
                 WHERE asset_category_id IN (SELECT id FROM account_master.asset_categories WHERE account_id = ANY(:ids))
            """), {**params, "keep": cat_category_id})
            conn.execute(sa.text("DELETE FROM account_master.asset_categories WHERE account_id = ANY(:ids)"), params)

        # Hang every descendant directly off the category so one delete clears them despite the RESTRICT FK
        conn.execute(sa.text("UPDATE account_master.accounts SET parent_id = :cat WHERE id = ANY(:ids)"), params)
        conn.execute(sa.text("DELETE FROM account_master.accounts WHERE id = ANY(:ids)"), params)

    sub_ids = list(conn.execute(sa.text(
        "SELECT id FROM account_master.sub_ledgers WHERE account_id = :cat"
    ), {"cat": cat_id}).scalars())

    if sub_ids:
        params = {"ids": sub_ids}
        for schema, table, col in _BLOCKING_SUB_LEDGER_REFS:
            if conn.execute(sa.text("SELECT to_regclass(:t)"), {"t": f"{schema}.{table}"}).scalar() is None:
                continue
            if conn.execute(sa.text(f"SELECT count(*) FROM {schema}.{table} WHERE {col} = ANY(:ids)"), params).scalar():
                raise RuntimeError(f"{code}: sub-ledgers are referenced by {schema}.{table}.{col} - resolve manually before flattening")
        for schema, table, col in _NULLABLE_SUB_LEDGER_REFS:
            conn.execute(sa.text(f"UPDATE {schema}.{table} SET {col} = NULL WHERE {col} = ANY(:ids)"), params)
        conn.execute(sa.text("DELETE FROM account_master.sub_ledgers WHERE id = ANY(:ids)"), params)

    # Category is debit-normal (ASSET); rebuild its single account-level running balance in posting order
    conn.execute(sa.text("""
        UPDATE account_master.ledger_entries le
           SET running_balance = x.rb
          FROM (
                SELECT id, SUM(CASE WHEN entry_type = 'DR' THEN amount ELSE -amount END) OVER (ORDER BY id) AS rb
                  FROM account_master.ledger_entries
                 WHERE account_id = :cat
          ) x
         WHERE le.id = x.id
    """), {"cat": cat_id})

    conn.execute(sa.text("""
        UPDATE account_master.accounts
           SET name = :name, account_type = 'ACCOUNT', is_leaf = TRUE, is_active = TRUE, updated_at = NOW()
         WHERE id = :cat
    """), {"cat": cat_id, "name": name})


def upgrade() -> None:
    conn = op.get_bind()
    for code, name in _CATEGORIES.items():
        _flatten(conn, code, name)


def downgrade() -> None:
    # No-op: the removed child accounts and per-asset sub-ledgers can't be reconstructed
    # once their postings have been folded into the category account.
    pass
