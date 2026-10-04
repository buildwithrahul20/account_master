"""Seed GL accounts that erp-accounts posts to but the COA seed never created.

erp-accounts (src/core/ledger/gl_codes.py) posts PROCUREMENT_PREPAID invoices to
A3005001 and monthly depreciation to X1008001 / A1008. Without these rows the
posting fails with "Unknown GL code". Inserts are idempotent (WHERE NOT EXISTS).

A2001 (ADVANCE_RECOVERY_RECEIVABLE) is intentionally not seeded: salary posts
advance recovery to A3001001 instead (see erp-accounts salary/constants.py).

Revision ID: 0029_seed_accounts_gl_codes
Revises: 0028_sub_ledger_fixed_asset
Create Date: 2026-10-04
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0029_seed_accounts_gl_codes"
down_revision: Union[str, None] = "0028_sub_ledger_fixed_asset"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (gl_code, name, account_type, nature, parent_gl, is_leaf) — parents before children
_ACCOUNTS = [
    ("A3005", "Prepaid expenses", "SUBFOLDER", "ASSET", "A3", False),
    ("A3005001", "Uniform prepaid", "ACCOUNT", "ASSET", "A3005", True),
    ("A1008", "Accumulated depreciation", "ACCOUNT", "ASSET", "A1", True),
    ("X1008", "Depreciation", "SUBFOLDER", "EXPENSE", "X1", False),
    ("X1008001", "Depreciation expense", "ACCOUNT", "EXPENSE", "X1008", True),
]


def _ins(gl_code: str, name: str, account_type: str, nature: str,
         parent_gl: str, is_leaf: bool) -> str:
    """Return an INSERT … SELECT that resolves parent_id by gl_code (same as 0025)."""
    leaf = "TRUE" if is_leaf else "FALSE"
    return (
        f"INSERT INTO account_master.accounts "
        f"(gl_code, name, account_type, nature, parent_id, is_leaf, is_active, created_at, updated_at) "
        f"SELECT '{gl_code}', '{name}', '{account_type}', '{nature}', "
        f"  (SELECT id FROM account_master.accounts WHERE gl_code = '{parent_gl}'), "
        f"  {leaf}, TRUE, NOW(), NOW() "
        f"WHERE NOT EXISTS (SELECT 1 FROM account_master.accounts WHERE gl_code = '{gl_code}')"
    )


def upgrade() -> None:
    for row in _ACCOUNTS:
        op.execute(_ins(*row))


def downgrade() -> None:
    # children first; leave any account that already has postings
    for gl_code, *_ in reversed(_ACCOUNTS):
        op.execute(
            "DELETE FROM account_master.accounts a "
            f"WHERE a.gl_code = '{gl_code}' "
            "AND NOT EXISTS (SELECT 1 FROM account_master.ledger_entries le WHERE le.account_id = a.id) "
            "AND NOT EXISTS (SELECT 1 FROM account_master.accounts c WHERE c.parent_id = a.id)"
        )
