"""Standardise branch salary heads and add the missing ones from the salary head sheet.

0032 seeded 20 heads per branch; heads 022-028 were later created directly in the
database. This migration makes the full head list reproducible and applies one
naming standard to every head, in all branch folders (X1001{bbb} / L2002{bbb}):

    Earnings             {BRANCH} - {Head} Expense            / {BRANCH} - {Head} Liability
    Employee deductions  {BRANCH} - Employee {Head} Expense   / {BRANCH} - Employee {Head} Payable
                         (credit-only heads: {Head} Payable / Clearing, no expense ledger)
    Employer             {BRANCH} - Employer {Head} Expense   / {BRANCH} - Employer {Head} Payable
    NAPS (Apprentice)    {BRANCH} - NAPS {Head} Expense       / {BRANCH} - NAPS {Head} Payable

GL codes never change (payroll in erp_accounts builds X1001{bbb}{nnn} / L2002{bbb}{nnn}),
so existing ledgers are only renamed. New heads are numbered by section with room to grow:
earnings 030-049, employer 050-067, NAPS 070-077.

The liability subfolder L2002 now holds only the branch salary folders, so it is renamed
"iSmart Salary Branches". X1001 (Direct production cost) also holds non-salary folders
(X1001001-X1001004) and keeps its name.

Downgrade restores the old names and removes heads 030-077 (aborting if any is referenced).
Heads 022-028 are left in place, since they existed before this migration.

Runs before 0033 (chain 0032 -> 0034 -> 0033): it only renames and adds branch
ledgers, so it must not wait on 0033, which aborts while old vouchers still post
to the legacy L2002 accounts.

Revision ID: 0034_standardise_salary_heads
Revises: 0032_seed_branch_salary_ledgers
Create Date: 2026-11-21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0034_standardise_salary_heads"
down_revision: Union[str, None] = "0032_seed_branch_salary_ledgers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


EXPENSE_ROOT, LIABILITY_ROOT = "X1001", "L2002"
MAIN_FOLDER_NAME, OLD_MAIN_FOLDER_NAME = "iSmart Salary Branches", "Salary liabilities"
SDC = "Salary Deduction Clearing"


def _earning(no, head):
    return (no, f"{head} Expense", f"{head} Liability")


def _pair(no, prefix, head):
    return (no, f"{prefix} {head} Expense", f"{prefix} {head} Payable")


# (head no, expense ledger (Dr) or None, liability ledger (Cr) or None)
HEADS = [
    # Earnings
    _earning(1, "Basic Salary"), _earning(2, "DA"), _earning(3, "HRA"), _earning(4, "CCA"),
    _earning(5, "Overtime"), _earning(6, "Special OT"), _earning(7, "Salary Adjustment"),
    _earning(8, "LWW Monthly"), _earning(9, "LWW Yearly"), _earning(10, "Bonus Monthly"),
    _earning(11, "Bonus Yearly"), _earning(22, "Other Allowance"), _earning(23, "Stipend"),
    _earning(24, "Other Earnings"),
    _earning(30, "Other Salary"), _earning(31, "Salary Add Back"), _earning(32, "Bonus 8.33%"),
    _earning(33, "Retention Allowance"), _earning(34, "Fixed Conveyance"), _earning(35, "LWW"),
    _earning(36, "LTA"), _earning(37, "Conveyance Allowance"), _earning(38, "MCA"),
    _earning(39, "Medical Allowance"), _earning(40, "Mobile Allowance"),
    _earning(41, "Performance Allowance"), _earning(42, "Site Allowance"),
    _earning(43, "Experience Allowance"), _earning(44, "Skill Allowance"),
    _earning(45, "Special Allowance"), _earning(46, "Conveyance"), _earning(47, "Food Allowance"),
    _earning(48, "Washing Allowance"), _earning(49, "Travelling Allowance"),
    # Employee deductions (debited to Salary Deduction Clearing, 025)
    _pair(12, "Employee", "PF"), _pair(13, "Employee", "ESIC"),
    (14, "Professional Tax Expense", "Professional Tax Payable"),
    _pair(15, "Employee", "LWF"),
    (17, None, "Other Deductions Payable"),
    (25, None, SDC),
    (26, None, "TDS on Salary Payable"),
    (27, None, "Benevolent Fund Payable"),
    (28, None, "Salary Advance Recovery"),
    # Employer contributions
    _pair(18, "Employer", "PF"), _pair(19, "Employer", "ESIC"), _pair(20, "Employer", "LWF"),
    _pair(21, "Employer", "Statutory Charges"),
    _pair(50, "Employer", "Medical"), _pair(51, "Employer", "Uniform"),
    _pair(52, "Employer", "Bonus Yearly"), _pair(53, "Employer", "LWW Yearly"),
    _pair(54, "Employer", "Gratuity"), _pair(55, "Employer", "LWW"),
    _pair(56, "Employer", "Bonus 8.33%"), _pair(57, "Employer", "Relieving CTC"),
    _pair(58, "Employer", "Holiday Wages"), _pair(59, "Employer", "KAM"),
    _pair(60, "Employer", "Background Verification"), _pair(61, "Employer", "Technology Charges"),
    _pair(62, "Employer", "Training & Compliance"), _pair(63, "Employer", "KYC Verification"),
    _pair(64, "Employer", "Site Mobilisation"), _pair(65, "Employer", "Employee Overhead"),
    _pair(66, "Employer", "WC Policy"), _pair(67, "Employer", "BVG & Medical"),
    # NAPS (Apprentice)
    _pair(70, "NAPS", "Stipend"), _pair(71, "NAPS", "Training Charges"),
    _pair(72, "NAPS", "Exam Charges"), _pair(73, "NAPS", "Documentation Charges"),
    _pair(74, "NAPS", "Uniform Charges"), _pair(75, "NAPS", "WC Policy"),
    _pair(76, "NAPS", "In CTC Relieving"), _pair(77, "NAPS", "Relieving Mode"),
]

# Names before this migration, for heads it renames (restored on downgrade).
OLD_EXPENSE_NAMES = {
    12: "PF Expense (Part of CTC)", 13: "ESIC Expense (Part of CTC)",
    14: "PT Expense (Part of CTC)", 15: "LWF Expense (Part of CTC)",
}
OLD_LIABILITY_NAMES = {
    12: "PF Employee Payable Liability", 13: "ESIC Employee Payable Liability",
    15: "LWF Employee Payable", 18: "Employer PF Payable Liability",
    19: "Employer ESIC Payable Liability", 20: "Employer LWF Payable Liability",
    21: "Statutory Admin Charges Payable",
}
NEW_HEAD_NOS = [no for no, _, _ in HEADS if no >= 30]


def _sides(heads):
    """-> [(root, nature, nos, names)] with nos as 3-digit strings, skipping None ledgers."""
    out = []
    for root, nature, col in ((EXPENSE_ROOT, "EXPENSE", 1), (LIABILITY_ROOT, "LIABILITY", 2)):
        rows = [(f"{h[0]:03d}", h[col]) for h in heads if h[col] is not None]
        out.append((root, nature, [r[0] for r in rows], [r[1] for r in rows]))
    return out


# Every branch folder x every head: {folder name} - {ledger name}, gl = folder gl + head no.
_HEADS_CTE = "unnest(CAST(:nos AS text[]), CAST(:names AS text[])) AS h(no, name)"
_FOLDER_COND = "f.gl_code ~ :folder_re AND f.is_leaf = FALSE"

_INSERT_SQL = f"""
INSERT INTO account_master.accounts
    (gl_code, name, account_type, nature, parent_id, is_leaf, is_active, created_at, updated_at)
SELECT f.gl_code || h.no, f.name || ' - ' || h.name, 'ACCOUNT', :nature, f.id, TRUE, TRUE, NOW(), NOW()
  FROM account_master.accounts f CROSS JOIN {_HEADS_CTE}
 WHERE {_FOLDER_COND}
   AND NOT EXISTS (SELECT 1 FROM account_master.accounts a WHERE a.gl_code = f.gl_code || h.no)
"""

_RENAME_SQL = f"""
UPDATE account_master.accounts a
   SET name = f.name || ' - ' || h.name, updated_at = NOW()
  FROM account_master.accounts f CROSS JOIN {_HEADS_CTE}
 WHERE {_FOLDER_COND}
   AND a.parent_id = f.id AND a.gl_code = f.gl_code || h.no
   AND a.name IS DISTINCT FROM f.name || ' - ' || h.name
"""

# Every FK into account_master.accounts, as (schema, table, column, referenced column)
_ACCOUNT_REFS_SQL = """
SELECT cl.relnamespace::regnamespace::text, cl.relname, a.attname, ra.attname
  FROM pg_constraint c
  JOIN pg_class cl ON cl.oid = c.conrelid
  JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
  JOIN pg_attribute ra ON ra.attrelid = c.confrelid AND ra.attnum = c.confkey[1]
 WHERE c.contype = 'f' AND c.confrelid = 'account_master.accounts'::regclass
"""


def _folder_re(root: str) -> str:
    return f"^{root}[1-9][0-9]{{2}}$"


def _rename_folder(name: str) -> None:
    op.get_bind().execute(
        sa.text("UPDATE account_master.accounts SET name = :name, updated_at = NOW() WHERE gl_code = :gl"),
        {"name": name, "gl": LIABILITY_ROOT},
    )


def upgrade() -> None:
    conn = op.get_bind()
    _rename_folder(MAIN_FOLDER_NAME)
    for root, nature, nos, names in _sides(HEADS):
        params = {"nos": nos, "names": names, "folder_re": _folder_re(root)}
        conn.execute(sa.text(_RENAME_SQL), params)
        conn.execute(sa.text(_INSERT_SQL), {**params, "nature": nature})


def downgrade() -> None:
    conn = op.get_bind()
    pattern = f"^({EXPENSE_ROOT}|{LIABILITY_ROOT})[1-9][0-9]{{2}}({'|'.join(f'{n:03d}' for n in NEW_HEAD_NOS)})$"
    rows = conn.execute(
        sa.text("SELECT id, gl_code FROM account_master.accounts WHERE gl_code ~ :p"), {"p": pattern},
    ).all()
    keys = {"id": [r.id for r in rows], "gl_code": [r.gl_code for r in rows]}
    if rows:
        for schema, table, col, refcol in conn.execute(sa.text(_ACCOUNT_REFS_SQL)).all():
            if (schema, table, col) == ("account_master", "accounts", "parent_id"):
                continue
            n = conn.execute(
                sa.text(f'SELECT count(*) FROM "{schema}"."{table}" WHERE "{col}" = ANY(:k)'),
                {"k": keys[refcol]},
            ).scalar()
            if n:
                raise RuntimeError(
                    f"Salary heads 030-077 are referenced by {n} row(s) in {schema}.{table}.{col} - "
                    "resolve them before downgrading"
                )
        conn.execute(sa.text("DELETE FROM account_master.accounts WHERE id = ANY(:ids)"), {"ids": keys["id"]})

    old = [
        (no, OLD_EXPENSE_NAMES.get(no), OLD_LIABILITY_NAMES.get(no))
        for no in sorted(OLD_EXPENSE_NAMES.keys() | OLD_LIABILITY_NAMES.keys())
    ]
    for root, _nature, nos, names in _sides(old):
        conn.execute(sa.text(_RENAME_SQL), {"nos": nos, "names": names, "folder_re": _folder_re(root)})
    _rename_folder(OLD_MAIN_FOLDER_NAME)
