"""Seed branch-wise salary ledgers (Salary Accounting Automation PRD §5).

Every salary head gets its own ledger per branch instead of one generic
"Salary" head. Each branch gets a folder on both sides of the tree:

    L2002  Salary liabilities                    (SUBFOLDER, LIABILITY)
    └─ L2002120  MUMBAI                          (SUB_SUBFOLDER)
       ├─ L2002120001  MUMBAI - Basic Salary Liability      Cr
       └─ ...

    X1001  Direct production cost                (SUBFOLDER, EXPENSE)
    └─ X1001120  MUMBAI                          (SUB_SUBFOLDER)
       ├─ X1001120001  MUMBAI - Basic Salary Expense        Dr
       └─ ...

Branch folders are numbered 101.. (BRANCHES order) because L2002001-L2002012
and X1001001-X1001004 are existing accounts/folders still in use. The last
three digits of each ledger are the PRD S.No, so the Dr and Cr ledgers of a
component share a suffix.

Not seeded per branch:
  - S.No 16 Advance Recovery: credits the Employee Advance asset (A3001001),
    no branch liability ledger.
  - S.No 16/17 expense side: PRD maps both to a generic "Branch - Salary
    Expense" head that is not one of the component ledgers.

Revision ID: 0032_seed_branch_salary_ledgers
Revises: 0031_flatten_fixed_asset_ledgers
Create Date: 2026-10-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0032_seed_branch_salary_ledgers"
down_revision: Union[str, None] = "0031_flatten_fixed_asset_ledgers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


LIABILITY_PARENT = "L2002"
EXPENSE_PARENT = "X1001"
FIRST_BRANCH_NO = 101

BRANCHES = [
    "ANDHRA PRADESH",
    "ASSAM",
    "BANGALORE",
    "BIHAR",
    "CHANDIGARH",
    "CHENNAI",
    "CHHATTISGARH",
    "DAMAN AND DIU",
    "DELHI",
    "GOA",
    "GUJARAT",
    "HARYANA",
    "HIMACHAL PRADESH",
    "HYDERABAD",
    "INDORE",
    "JAIPUR",
    "JAMMU AND KASHMIR",
    "JHARKHAND",
    "KERALA",
    "MUMBAI",
    "ODISHA",
    "PUNE",
    "PUNJAB",
    "TRIPURA",
    "UTTAR PRADESH",
    "UTTARAKHAND",
    "WEST BENGAL",
]

# (S.No, expense ledger (Dr) or None, liability ledger (Cr) or None)
COMPONENTS = [
    # 5.1 Earnings
    (1,  "Basic Salary Expense",              "Basic Salary Liability"),
    (2,  "DA Expense",                        "DA Liability"),
    (3,  "HRA Expense",                       "HRA Liability"),
    (4,  "CCA Expense",                       "CCA Liability"),
    (5,  "Overtime Expense",                  "Overtime Liability"),
    (6,  "Special OT Expense",                "Special OT Liability"),
    (7,  "Salary Adjustment Expense",         "Salary Adjustment Liability"),
    (8,  "LWW Monthly Expense",               "LWW Monthly Liability"),
    (9,  "LWW Yearly Expense",                "LWW Yearly Liability"),
    (10, "Bonus Monthly Expense",             "Bonus Monthly Liability"),
    (11, "Bonus Yearly Expense",              "Bonus Yearly Liability"),
    # 5.2 Deductions
    (12, "PF Expense (Part of CTC)",          "PF Employee Payable Liability"),
    (13, "ESIC Expense (Part of CTC)",        "ESIC Employee Payable Liability"),
    (14, "PT Expense (Part of CTC)",          "Professional Tax Payable"),
    (15, "LWF Expense (Part of CTC)",         "LWF Employee Payable"),
    (17, None,                                "Other Deductions Payable"),
    # 5.3 Employer contributions
    (18, "Employer PF Expense",               "Employer PF Payable Liability"),
    (19, "Employer ESIC Expense",             "Employer ESIC Payable Liability"),
    (20, "Employer LWF Expense",              "Employer LWF Payable Liability"),
    (21, "Employer Statutory Charges Expense", "Statutory Admin Charges Payable"),
]


def _ins(gl_code: str, name: str, account_type: str, nature: str,
         parent_gl: str, is_leaf: bool) -> str:
    """Return an INSERT … SELECT that resolves parent_id by gl_code."""
    leaf = "TRUE" if is_leaf else "FALSE"
    return (
        f"INSERT INTO account_master.accounts "
        f"(gl_code, name, account_type, nature, parent_id, is_leaf, is_active, created_at, updated_at) "
        f"SELECT '{gl_code}', '{name}', '{account_type}', '{nature}', "
        f"  (SELECT id FROM account_master.accounts WHERE gl_code = '{parent_gl}'), "
        f"  {leaf}, TRUE, NOW(), NOW() "
        f"WHERE NOT EXISTS (SELECT 1 FROM account_master.accounts WHERE gl_code = '{gl_code}')"
    )


def _tree() -> tuple[list[tuple], list[tuple]]:
    """Return (folders, ledgers) as _ins argument tuples."""
    folders, ledgers = [], []
    for i, branch in enumerate(BRANCHES):
        branch_no = f"{FIRST_BRANCH_NO + i:03d}"
        for parent, nature, col in (
            (LIABILITY_PARENT, "LIABILITY", 2),
            (EXPENSE_PARENT, "EXPENSE", 1),
        ):
            folder_gl = f"{parent}{branch_no}"
            folders.append((folder_gl, branch, "SUB_SUBFOLDER", nature, parent, False))
            for component in COMPONENTS:
                ledger_name = component[col]
                if ledger_name is None:
                    continue
                ledgers.append((
                    f"{folder_gl}{component[0]:03d}", f"{branch} - {ledger_name}",
                    "ACCOUNT", nature, folder_gl, True,
                ))
    return folders, ledgers


def upgrade() -> None:
    folders, ledgers = _tree()
    for args in folders + ledgers:
        op.execute(sa.text(_ins(*args)))


def downgrade() -> None:
    folders, ledgers = _tree()
    # Ledgers before folders: parent_id is ON DELETE RESTRICT.
    for rows in (ledgers, folders):
        placeholders = ", ".join(f"'{r[0]}'" for r in rows)
        op.execute(sa.text(
            f"DELETE FROM account_master.accounts WHERE gl_code IN ({placeholders})"
        ))
