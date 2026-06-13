"""Seed full standard chart of accounts (excluding Equity).

Migration 0007 seeded 49 accounts covering a partial tree.
This migration inserts the remaining nodes from the standard COA HTML tree,
leaving the Equity branch (E / E1 / E1001 / E1001001-E1001003) untouched.

IDs are left to autoincrement — parent_id resolved by gl_code subquery so
this migration is immune to gaps or extra rows added after 0007.

Revision ID: 0025_seed_full_coa
Revises: 0024_journal_user_fk_to_uuid
Create Date: 2026-06-12
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0025_seed_full_coa"
down_revision: Union[str, None] = "0024_journal_user_fk_to_uuid"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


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


def upgrade() -> None:
    stmts = [
        # ------------------------------------------------------------------ #
        # Level 2 — FOLDER                                                     #
        # ------------------------------------------------------------------ #
        _ins("R2", "Indirect income", "FOLDER", "REVENUE",  "R", False),
        _ins("X1", "Direct expenses", "FOLDER", "EXPENSE",  "X", False),

        # ------------------------------------------------------------------ #
        # Level 3 — SUBFOLDER                                                  #
        # ------------------------------------------------------------------ #
        # Assets — remaining FA groups under A1
        _ins("A1002", "FA furniture and fixtures", "SUBFOLDER", "ASSET",     "A1", False),
        _ins("A1003", "FA motor cars",             "SUBFOLDER", "ASSET",     "A1", False),
        _ins("A1004", "FA softwares",              "SUBFOLDER", "ASSET",     "A1", False),
        _ins("A1005", "FA office equipments",      "SUBFOLDER", "ASSET",     "A1", False),
        _ins("A1006", "FA building and premises",  "SUBFOLDER", "ASSET",     "A1", False),
        _ins("A1007", "FA machineries",            "SUBFOLDER", "ASSET",     "A1", False),
        # Liabilities
        _ins("L2001", "Other current liabilities", "SUBFOLDER", "LIABILITY", "L2", False),
        # Revenue
        _ins("R2001", "Other income",              "SUBFOLDER", "REVENUE",   "R2", False),
        # Expenses
        _ins("X1001", "Direct production cost",    "SUBFOLDER", "EXPENSE",   "X1", False),
        _ins("X2002", "Corporate expenses",        "SUBFOLDER", "EXPENSE",   "X2", False),

        # ------------------------------------------------------------------ #
        # Level 4 — SUB_SUBFOLDER                                              #
        # ------------------------------------------------------------------ #
        _ins("X1001001", "Total wage cost",          "SUB_SUBFOLDER", "EXPENSE", "X1001", False),
        _ins("X1001002", "Other production cost",    "SUB_SUBFOLDER", "EXPENSE", "X1001", False),
        _ins("X1001003", "Food cost",                "SUB_SUBFOLDER", "EXPENSE", "X1001", False),
        _ins("X1001004", "Materials for production", "SUB_SUBFOLDER", "EXPENSE", "X1001", False),
        _ins("X2001002", "Other branch expenses",    "SUB_SUBFOLDER", "EXPENSE", "X2001", False),
        _ins("X2002002", "Corporate other cost",     "SUB_SUBFOLDER", "EXPENSE", "X2002", False),

        # ------------------------------------------------------------------ #
        # Level 5 — ACCOUNT (leaf nodes)                                       #
        # ------------------------------------------------------------------ #

        # Assets — A1 family
        _ins("A1001002", "Desktop systems",       "ACCOUNT", "ASSET",  "A1001", True),
        _ins("A1002001", "Office chairs",         "ACCOUNT", "ASSET",  "A1002", True),
        _ins("A1002002", "Workstations",          "ACCOUNT", "ASSET",  "A1002", True),
        _ins("A1003001", "Company vehicles",      "ACCOUNT", "ASSET",  "A1003", True),
        _ins("A1004001", "ERP licence",           "ACCOUNT", "ASSET",  "A1004", True),
        _ins("A1005001", "Printers and scanners", "ACCOUNT", "ASSET",  "A1005", True),
        _ins("A1006001", "Office building",       "ACCOUNT", "ASSET",  "A1006", True),
        _ins("A1007001", "CNC machine",           "ACCOUNT", "ASSET",  "A1007", True),

        # Liabilities — other current
        _ins("L2001001", "Conveyance payable",        "ACCOUNT", "LIABILITY", "L2001", True),
        _ins("L2001002", "Employee reliever account", "ACCOUNT", "LIABILITY", "L2001", True),

        # Liabilities — salary (remaining under L2002)
        _ins("L2002003", "Employer ESIC payable",     "ACCOUNT", "LIABILITY", "L2002", True),
        _ins("L2002004", "Employer LWF payable",      "ACCOUNT", "LIABILITY", "L2002", True),
        _ins("L2002005", "Leave encashment provision","ACCOUNT", "LIABILITY", "L2002", True),
        _ins("L2002006", "Employee PF payable",       "ACCOUNT", "LIABILITY", "L2002", True),
        _ins("L2002007", "Employee ESIC payable",     "ACCOUNT", "LIABILITY", "L2002", True),
        _ins("L2002008", "Employee LWF payable",      "ACCOUNT", "LIABILITY", "L2002", True),
        _ins("L2002012", "Other deductions payable",  "ACCOUNT", "LIABILITY", "L2002", True),

        # Liabilities — GST (remaining under L3)
        _ins("L3003", "IGST payable output",  "ACCOUNT", "LIABILITY", "L3", True),
        _ins("L3004", "Service tax payable",  "ACCOUNT", "LIABILITY", "L3", True),
        _ins("L3005", "TDS payable 194C",     "ACCOUNT", "LIABILITY", "L3", True),

        # Revenue — R1001 extensions
        _ins("R1001002", "Housekeeping exempt",    "ACCOUNT", "REVENUE", "R1001", True),
        _ins("R1001004", "Overseas consultancy",   "ACCOUNT", "REVENUE", "R1001", True),
        _ins("R1001005", "Deep cleaning charges",  "ACCOUNT", "REVENUE", "R1001", True),
        _ins("R1001006", "HK materials supply",    "ACCOUNT", "REVENUE", "R1001", True),
        _ins("R1001007", "Pest control services",  "ACCOUNT", "REVENUE", "R1001", True),
        _ins("R1001008", "Rent on machinery",      "ACCOUNT", "REVENUE", "R1001", True),
        _ins("R1001009", "Manpower services",      "ACCOUNT", "REVENUE", "R1001", True),

        # Revenue — R2 leaf
        _ins("R2001001", "Round off income", "ACCOUNT", "REVENUE", "R2001", True),

        # Expenses — X1 family
        _ins("X1001001002", "Sub contractors",    "ACCOUNT", "EXPENSE", "X1001001", True),
        _ins("X1001001003", "Reliever payments",  "ACCOUNT", "EXPENSE", "X1001001", True),
        _ins("X1001002001", "Travel",             "ACCOUNT", "EXPENSE", "X1001002", True),
        _ins("X1001002002", "Hotel accommodation","ACCOUNT", "EXPENSE", "X1001002", True),
        _ins("X1001002003", "Parking charges",    "ACCOUNT", "EXPENSE", "X1001002", True),
        _ins("X1001003001", "Food and refreshment","ACCOUNT","EXPENSE", "X1001003", True),
        _ins("X1001004001", "HK materials",       "ACCOUNT", "EXPENSE", "X1001004", True),

        # Expenses — X2001001 remaining members
        _ins("X2001001003", "ESIC employer contribution", "ACCOUNT", "EXPENSE", "X2001001", True),
        _ins("X2001001004", "Employer LWF contribution",  "ACCOUNT", "EXPENSE", "X2001001", True),
        _ins("X2001001005", "Leave provision expense",    "ACCOUNT", "EXPENSE", "X2001001", True),
        _ins("X2001001006", "Other deductions",           "ACCOUNT", "EXPENSE", "X2001001", True),
        _ins("X2001001007", "Bonus",                      "ACCOUNT", "EXPENSE", "X2001001", True),

        # Expenses — X2001002 + direct X2001 leaves
        _ins("X2001002001", "Office supplies",          "ACCOUNT", "EXPENSE", "X2001002", True),
        _ins("X2001002002", "Branch office rent",       "ACCOUNT", "EXPENSE", "X2001002", True),
        _ins("X2001003",    "Branch conveyance expense","ACCOUNT", "EXPENSE", "X2001",    True),
        _ins("X2001004",    "Uniform expense",          "ACCOUNT", "EXPENSE", "X2001",    True),

        # Expenses — X2002 family
        _ins("X2002001",    "Corporate salary cost", "ACCOUNT", "EXPENSE", "X2002",    True),
        _ins("X2002002001", "Reliever payments",     "ACCOUNT", "EXPENSE", "X2002002", True),
        _ins("X2002002002", "Professional fees",     "ACCOUNT", "EXPENSE", "X2002002", True),
        _ins("X2002002003", "Other fees",            "ACCOUNT", "EXPENSE", "X2002002", True),
    ]

    for stmt in stmts:
        op.execute(sa.text(stmt))


def downgrade() -> None:
    gl_codes = [
        "R2", "X1",
        "A1002", "A1003", "A1004", "A1005", "A1006", "A1007",
        "L2001", "R2001", "X1001", "X2002",
        "X1001001", "X1001002", "X1001003", "X1001004", "X2001002", "X2002002",
        "A1001002", "A1002001", "A1002002", "A1003001", "A1004001",
        "A1005001", "A1006001", "A1007001",
        "L2001001", "L2001002",
        "L2002003", "L2002004", "L2002005", "L2002006", "L2002007", "L2002008", "L2002012",
        "L3003", "L3004", "L3005",
        "R1001002", "R1001004", "R1001005", "R1001006", "R1001007", "R1001008", "R1001009",
        "R2001001",
        "X1001001002", "X1001001003",
        "X1001002001", "X1001002002", "X1001002003",
        "X1001003001", "X1001004001",
        "X2001001003", "X2001001004", "X2001001005", "X2001001006", "X2001001007",
        "X2001002001", "X2001002002", "X2001003", "X2001004",
        "X2002001", "X2002002001", "X2002002002", "X2002002003",
    ]
    placeholders = ", ".join(f"'{c}'" for c in gl_codes)
    op.execute(sa.text(
        f"DELETE FROM account_master.accounts WHERE gl_code IN ({placeholders})"
    ))
