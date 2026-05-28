"""Replace vouchers/accounts schema with full accounting structure.

Drops (in dependency order):
  account_master.voucher_lines
  account_master.vouchers
  account_master.code_sequences
  account_master.banks
  account_master.accounts  (old: code PK, ROOT/GROUP/LEDGER types)

Creates:
  account_master.accounts         (new: id PK, gl_code unique, 5-level type tree)
  account_master.financial_years
  account_master.cost_centers
  account_master.sites
  account_master.sub_ledgers
  account_master.voucher_sequences
  account_master.account_opening_balances
  account_master.journal_entries
  account_master.journal_entry_lines
  account_master.ledger_entries
  account_master.journal_attachments
  account_master.banks            (recreated with FK → accounts.gl_code)

Master data seeded:
  - financial_years  : FY2024-25
  - cost_centers     : MH01, DL01, KA01
  - sites            : 4 sites
  - accounts         : full chart of accounts (49 nodes, 5 levels)
  - voucher_sequences: all 3 cost centres × 5 voucher types (sequence starts at 0)

Revision ID: 0007_accounts_master_schema
Revises: 0006_five_level_hierarchy
Create Date: 2026-05-24
"""
from typing import Sequence, Union
from datetime import datetime, timezone, date

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID


revision: str = "0007_accounts_master_schema"
down_revision: Union[str, None] = "0006_five_level_hierarchy"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NOW = datetime(2026, 5, 24, 9, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _drop_old_tables() -> None:
    """Drop 0001-era tables that are superseded by this migration."""
    # voucher_lines first (depends on vouchers + accounts)
    op.drop_index("ix_acm_voucher_lines_gl_code",    table_name="voucher_lines", schema="account_master")
    op.drop_index("ix_acm_voucher_lines_voucher_id", table_name="voucher_lines", schema="account_master")
    op.drop_table("voucher_lines", schema="account_master")

    # vouchers
    op.drop_index("ix_acm_vouchers_voucher_type",    table_name="vouchers", schema="account_master")
    op.drop_index("ix_acm_vouchers_source",          table_name="vouchers", schema="account_master")
    op.drop_index("ix_acm_vouchers_transaction_date",table_name="vouchers", schema="account_master")
    op.drop_index("ix_acm_vouchers_status",          table_name="vouchers", schema="account_master")
    op.drop_table("vouchers", schema="account_master")

    # code_sequences (depends on accounts.code)
    op.drop_table("code_sequences", schema="account_master")

    # banks (depends on accounts.code)
    op.drop_index("ix_acm_banks_gl_code", table_name="banks", schema="account_master")
    op.drop_table("banks", schema="account_master")

    # accounts (old schema: code PK, ROOT/GROUP/LEDGER)
    op.execute("DROP INDEX IF EXISTS account_master.uq_acm_accounts_entity")
    op.drop_index("ix_acm_accounts_entity",      table_name="accounts", schema="account_master")
    op.drop_index("ix_acm_accounts_type",        table_name="accounts", schema="account_master")
    op.drop_index("ix_acm_accounts_parent_code", table_name="accounts", schema="account_master")
    op.drop_table("accounts", schema="account_master")


def _create_accounts_table() -> None:
    op.create_table(
        "accounts",
        sa.Column("id",           sa.Integer,    primary_key=True, autoincrement=True),
        sa.Column("gl_code",      sa.String(50), nullable=False, unique=True),
        sa.Column("name",         sa.String(150),nullable=False),
        sa.Column("account_type", sa.String(20), nullable=False),
        sa.Column("nature",       sa.String(20), nullable=False),
        sa.Column(
            "parent_id", sa.Integer,
            sa.ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("is_leaf",   sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "account_type IN ('ROOT','FOLDER','SUBFOLDER','SUB_SUBFOLDER','ACCOUNT')",
            name="ck_acm_accounts_type",
        ),
        sa.CheckConstraint(
            "nature IN ('ASSET','LIABILITY','EQUITY','REVENUE','EXPENSE')",
            name="ck_acm_accounts_nature",
        ),
        sa.CheckConstraint(
            "(account_type = 'ROOT' AND parent_id IS NULL) OR "
            "(account_type != 'ROOT' AND parent_id IS NOT NULL)",
            name="ck_acm_accounts_root_no_parent",
        ),
        schema="account_master",
    )
    op.create_index("ix_acm_accounts_gl_code",   "accounts", ["gl_code"],   schema="account_master")
    op.create_index("ix_acm_accounts_parent_id", "accounts", ["parent_id"], schema="account_master")
    op.create_index("ix_acm_accounts_nature",    "accounts", ["nature"],    schema="account_master")


def _create_financial_years_table() -> None:
    op.create_table(
        "financial_years",
        sa.Column("id",         sa.Integer,    primary_key=True, autoincrement=True),
        sa.Column("name",       sa.String(20), nullable=False),
        sa.Column("start_date", sa.Date,       nullable=False),
        sa.Column("end_date",   sa.Date,       nullable=False),
        sa.Column("is_active",  sa.Boolean,    nullable=False, server_default=sa.false()),
        sa.Column("is_closed",  sa.Boolean,    nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="account_master",
    )


def _create_cost_centers_table() -> None:
    op.create_table(
        "cost_centers",
        sa.Column("id",        sa.Integer,     primary_key=True, autoincrement=True),
        sa.Column("code",      sa.String(10),  nullable=False, unique=True),
        sa.Column("name",      sa.String(150), nullable=False),
        sa.Column("branch_id", sa.Integer,     nullable=False),
        sa.Column("is_active", sa.Boolean,     nullable=False, server_default=sa.true()),
        sa.Column("created_at",sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="account_master",
    )
    op.create_index("ix_acm_cost_centers_code", "cost_centers", ["code"], schema="account_master")


def _create_sites_table() -> None:
    op.create_table(
        "sites",
        sa.Column("id",   sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column(
            "cost_center_id", sa.Integer,
            sa.ForeignKey("account_master.cost_centers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_active",  sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="account_master",
    )
    op.create_index("ix_acm_sites_cost_center", "sites", ["cost_center_id"], schema="account_master")


def _create_sub_ledgers_table() -> None:
    op.create_table(
        "sub_ledgers",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "account_id", sa.Integer,
            sa.ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(20),  nullable=False),
        sa.Column("entity_id",   sa.Integer,     nullable=False),
        sa.Column("gl_code",     sa.String(50),  nullable=False, unique=True),
        sa.Column("name",        sa.String(150), nullable=False),
        sa.Column("is_active",   sa.Boolean,     nullable=False, server_default=sa.true()),
        sa.Column("created_at",  sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "entity_type IN ('EMPLOYEE','CLIENT','VENDOR')",
            name="ck_acm_sub_ledgers_entity_type",
        ),
        sa.UniqueConstraint("entity_type", "entity_id", name="uq_acm_sub_ledgers_entity"),
        schema="account_master",
    )
    op.create_index("ix_acm_sub_ledgers_account_id", "sub_ledgers", ["account_id"],               schema="account_master")
    op.create_index("ix_acm_sub_ledgers_entity",     "sub_ledgers", ["entity_type", "entity_id"], schema="account_master")


def _create_voucher_sequences_table() -> None:
    op.create_table(
        "voucher_sequences",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "financial_year_id", sa.Integer,
            sa.ForeignKey("account_master.financial_years.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "cost_center_id", sa.Integer,
            sa.ForeignKey("account_master.cost_centers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("voucher_type",   sa.String(30), nullable=False),
        sa.Column("last_sequence",  sa.Integer,    nullable=False, server_default="0"),
        sa.Column("prefix",         sa.String(10), nullable=False),
        sa.CheckConstraint(
            "voucher_type IN ('JOURNAL_VOUCHER','PAYMENT_VOUCHER','PURCHASE_VOUCHER','SALES_VOUCHER','RECEIPT_VOUCHER')",
            name="ck_acm_voucher_sequences_type",
        ),
        sa.UniqueConstraint(
            "financial_year_id", "cost_center_id", "voucher_type",
            name="uq_acm_voucher_sequences",
        ),
        schema="account_master",
    )
    op.create_index(
        "ix_acm_voucher_sequences_fy_cc",
        "voucher_sequences",
        ["financial_year_id", "cost_center_id"],
        schema="account_master",
    )


def _create_account_opening_balances_table() -> None:
    op.create_table(
        "account_opening_balances",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "account_id", sa.Integer,
            sa.ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "sub_ledger_id", sa.Integer,
            sa.ForeignKey("account_master.sub_ledgers.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "financial_year_id", sa.Integer,
            sa.ForeignKey("account_master.financial_years.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("opening_balance", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("balance_type",    sa.String(10),     nullable=False),
        sa.Column("created_at",      sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("balance_type IN ('DEBIT','CREDIT')", name="ck_acm_opening_balances_type"),
        sa.UniqueConstraint(
            "account_id", "sub_ledger_id", "financial_year_id",
            name="uq_acm_opening_balance",
        ),
        schema="account_master",
    )
    op.create_index("ix_acm_opening_balances_account", "account_opening_balances", ["account_id"],         schema="account_master")
    op.create_index("ix_acm_opening_balances_fy",      "account_opening_balances", ["financial_year_id"],  schema="account_master")


def _create_journal_entries_table() -> None:
    op.create_table(
        "journal_entries",
        sa.Column("id",             sa.Integer,    primary_key=True, autoincrement=True),
        sa.Column("voucher_number", sa.String(50), nullable=False, unique=True),
        sa.Column("voucher_type",   sa.String(30), nullable=False),
        sa.Column("date",           sa.Date,       nullable=False),
        sa.Column("narration",      sa.Text,       nullable=True),
        sa.Column("status",         sa.String(20), nullable=False, server_default="DRAFT"),
        sa.Column(
            "financial_year_id", sa.Integer,
            sa.ForeignKey("account_master.financial_years.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "cost_center_id", sa.Integer,
            sa.ForeignKey("account_master.cost_centers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "site_id", sa.Integer,
            sa.ForeignKey("account_master.sites.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "customer_id", sa.Integer,
            sa.ForeignKey("account_master.sub_ledgers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_module",  sa.String(50),  nullable=True),
        sa.Column("source_ref_no",  sa.String(100), nullable=True),
        sa.Column("is_reversal",    sa.Boolean,     nullable=False, server_default=sa.false()),
        sa.Column(
            "reversed_entry_id", sa.Integer,
            sa.ForeignKey("account_master.journal_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by", sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "approved_by", sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("posted_at",   sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at",  sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at",  sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "voucher_type IN ('JOURNAL_VOUCHER','PAYMENT_VOUCHER','PURCHASE_VOUCHER','SALES_VOUCHER','RECEIPT_VOUCHER')",
            name="ck_acm_journal_entries_type",
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','APPROVED','POSTED')",
            name="ck_acm_journal_entries_status",
        ),
        schema="account_master",
    )
    op.create_index("ix_acm_journal_entries_status", "journal_entries", ["status"],                                schema="account_master")
    op.create_index("ix_acm_journal_entries_date",   "journal_entries", ["date"],                                  schema="account_master")
    op.create_index("ix_acm_journal_entries_fy_cc",  "journal_entries", ["financial_year_id", "cost_center_id"],   schema="account_master")
    op.create_index("ix_acm_journal_entries_source", "journal_entries", ["source_module", "source_ref_no"],        schema="account_master")


def _create_journal_entry_lines_table() -> None:
    op.create_table(
        "journal_entry_lines",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "journal_entry_id", sa.Integer,
            sa.ForeignKey("account_master.journal_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id", sa.Integer,
            sa.ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "sub_ledger_id", sa.Integer,
            sa.ForeignKey("account_master.sub_ledgers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("entry_type", sa.String(10),     nullable=False),
        sa.Column("amount",     sa.Numeric(15, 2), nullable=False),
        sa.Column("narration",  sa.Text,           nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("entry_type IN ('DEBIT','CREDIT')",  name="ck_acm_journal_entry_lines_type"),
        sa.CheckConstraint("amount > 0",                        name="ck_acm_journal_entry_lines_amount"),
        schema="account_master",
    )
    op.create_index("ix_acm_journal_entry_lines_entry",   "journal_entry_lines", ["journal_entry_id"], schema="account_master")
    op.create_index("ix_acm_journal_entry_lines_account", "journal_entry_lines", ["account_id"],       schema="account_master")


def _create_ledger_entries_table() -> None:
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "account_id", sa.Integer,
            sa.ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "sub_ledger_id", sa.Integer,
            sa.ForeignKey("account_master.sub_ledgers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "journal_entry_id", sa.Integer,
            sa.ForeignKey("account_master.journal_entries.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "journal_line_id", sa.Integer,
            sa.ForeignKey("account_master.journal_entry_lines.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "counterparty_account_id", sa.Integer,
            sa.ForeignKey("account_master.accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("entry_type",       sa.String(10),     nullable=False),
        sa.Column("amount",           sa.Numeric(15, 2), nullable=False),
        sa.Column("date",             sa.Date,           nullable=False),
        sa.Column("running_balance",  sa.Numeric(15, 2), nullable=False),
        sa.Column(
            "financial_year_id", sa.Integer,
            sa.ForeignKey("account_master.financial_years.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("entry_type IN ('DEBIT','CREDIT')", name="ck_acm_ledger_entries_type"),
        schema="account_master",
    )
    op.create_index("ix_acm_ledger_entries_account_date", "ledger_entries", ["account_id", "date"],   schema="account_master")
    op.create_index("ix_acm_ledger_entries_sub_ledger",   "ledger_entries", ["sub_ledger_id"],        schema="account_master")
    op.create_index("ix_acm_ledger_entries_journal",      "ledger_entries", ["journal_entry_id"],     schema="account_master")
    op.create_index("ix_acm_ledger_entries_fy",           "ledger_entries", ["financial_year_id"],    schema="account_master")


def _create_journal_attachments_table() -> None:
    op.create_table(
        "journal_attachments",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "journal_entry_id", sa.Integer,
            sa.ForeignKey("account_master.journal_entries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("file_name",   sa.String(255), nullable=False),
        sa.Column("file_url",    sa.String(500), nullable=False),
        sa.Column(
            "uploaded_by", sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="account_master",
    )
    op.create_index("ix_acm_journal_attachments_entry", "journal_attachments", ["journal_entry_id"], schema="account_master")


def _create_banks_table() -> None:
    """Recreate banks with FK pointing to accounts.gl_code (UNIQUE)."""
    op.create_table(
        "banks",
        sa.Column("bank_code",      sa.String(50),  primary_key=True),
        sa.Column(
            "gl_code", sa.String(50),
            sa.ForeignKey("account_master.accounts.gl_code", ondelete="RESTRICT"),
            nullable=False, unique=True,
        ),
        sa.Column("bank_name",       sa.String(255), nullable=False),
        sa.Column("account_number",  sa.String(50),  nullable=False),
        sa.Column("ifsc_code",       sa.String(20),  nullable=False),
        sa.Column("branch",          sa.String(255), nullable=False),
        sa.Column("is_active",       sa.Boolean,     nullable=False, server_default=sa.true()),
        sa.Column("created_at",      sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at",      sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="account_master",
    )
    op.create_index("ix_acm_banks_gl_code", "banks", ["gl_code"], schema="account_master")


# ---------------------------------------------------------------------------
# Seed helpers
# ---------------------------------------------------------------------------

def _seed_accounts() -> None:
    tbl = sa.table(
        "accounts",
        sa.column("id",           sa.Integer),
        sa.column("gl_code",      sa.String),
        sa.column("name",         sa.String),
        sa.column("account_type", sa.String),
        sa.column("nature",       sa.String),
        sa.column("parent_id",    sa.Integer),
        sa.column("is_leaf",      sa.Boolean),
        sa.column("is_active",    sa.Boolean),
        sa.column("created_at",   sa.DateTime(timezone=True)),
        sa.column("updated_at",   sa.DateTime(timezone=True)),
        schema="account_master",
    )

    # Level 1 — ROOT (no parent, must be first)
    op.bulk_insert(tbl, [
        {"id": 1, "gl_code": "A", "name": "Assets",      "account_type": "ROOT", "nature": "ASSET",     "parent_id": None, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 2, "gl_code": "E", "name": "Equity",       "account_type": "ROOT", "nature": "EQUITY",    "parent_id": None, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 3, "gl_code": "L", "name": "Liabilities",  "account_type": "ROOT", "nature": "LIABILITY", "parent_id": None, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 4, "gl_code": "R", "name": "Income",       "account_type": "ROOT", "nature": "REVENUE",   "parent_id": None, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 5, "gl_code": "X", "name": "Expenses",     "account_type": "ROOT", "nature": "EXPENSE",   "parent_id": None, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
    ])

    # Level 2 — FOLDER
    op.bulk_insert(tbl, [
        {"id": 6,  "gl_code": "A1", "name": "Fixed assets",              "account_type": "FOLDER", "nature": "ASSET",     "parent_id": 1, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 7,  "gl_code": "A3", "name": "Current assets",            "account_type": "FOLDER", "nature": "ASSET",     "parent_id": 1, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 25, "gl_code": "E1", "name": "Owner equity",              "account_type": "FOLDER", "nature": "EQUITY",    "parent_id": 2, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 29, "gl_code": "L2", "name": "Current liabilities",       "account_type": "FOLDER", "nature": "LIABILITY", "parent_id": 3, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 30, "gl_code": "L3", "name": "Statutory liabilities GST", "account_type": "FOLDER", "nature": "LIABILITY", "parent_id": 3, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 41, "gl_code": "R1", "name": "Direct income",             "account_type": "FOLDER", "nature": "REVENUE",   "parent_id": 4, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 45, "gl_code": "X2", "name": "Indirect expenses",         "account_type": "FOLDER", "nature": "EXPENSE",   "parent_id": 5, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
    ])

    # Level 3 — SUBFOLDER
    op.bulk_insert(tbl, [
        {"id": 8,  "gl_code": "A1001",  "name": "FA computers",              "account_type": "SUBFOLDER", "nature": "ASSET",     "parent_id": 6,  "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 10, "gl_code": "A3001",  "name": "Loans and advances",        "account_type": "SUBFOLDER", "nature": "ASSET",     "parent_id": 7,  "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 11, "gl_code": "A3003",  "name": "Sundry debtors",            "account_type": "SUBFOLDER", "nature": "ASSET",     "parent_id": 7,  "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 12, "gl_code": "A3004",  "name": "Cash and bank balances",    "account_type": "SUBFOLDER", "nature": "ASSET",     "parent_id": 7,  "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 13, "gl_code": "A3006",  "name": "TDS receivable",            "account_type": "SUBFOLDER", "nature": "ASSET",     "parent_id": 7,  "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 14, "gl_code": "A3007",  "name": "GST input duties",          "account_type": "SUBFOLDER", "nature": "ASSET",     "parent_id": 7,  "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 26, "gl_code": "E1001",  "name": "Owner capital",             "account_type": "SUBFOLDER", "nature": "EQUITY",    "parent_id": 25, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 31, "gl_code": "L2002",  "name": "Salary liabilities",        "account_type": "SUBFOLDER", "nature": "LIABILITY", "parent_id": 29, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 32, "gl_code": "L2003",  "name": "Statutory liabilities TDS", "account_type": "SUBFOLDER", "nature": "LIABILITY", "parent_id": 29, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 33, "gl_code": "L2005",  "name": "Sundry creditors vendors",  "account_type": "SUBFOLDER", "nature": "LIABILITY", "parent_id": 29, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 42, "gl_code": "R1001",  "name": "Revenue from operations",   "account_type": "SUBFOLDER", "nature": "REVENUE",   "parent_id": 41, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 46, "gl_code": "X2001",  "name": "Branch management",         "account_type": "SUBFOLDER", "nature": "EXPENSE",   "parent_id": 45, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
    ])

    # Level 4 — SUB_SUBFOLDER
    op.bulk_insert(tbl, [
        {"id": 15, "gl_code": "A3001001", "name": "Employee advance",      "account_type": "SUB_SUBFOLDER", "nature": "ASSET",   "parent_id": 10, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 16, "gl_code": "A3003001", "name": "Client ledger parent",  "account_type": "SUB_SUBFOLDER", "nature": "ASSET",   "parent_id": 11, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 17, "gl_code": "A3004001", "name": "Bank accounts",         "account_type": "SUB_SUBFOLDER", "nature": "ASSET",   "parent_id": 12, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 21, "gl_code": "A3007001", "name": "GST input accounts",    "account_type": "SUB_SUBFOLDER", "nature": "ASSET",   "parent_id": 14, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 47, "gl_code": "X2001001", "name": "Branch salary cost",    "account_type": "SUB_SUBFOLDER", "nature": "EXPENSE", "parent_id": 46, "is_leaf": False, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
    ])

    # Level 5 — ACCOUNT (leaf nodes, accept postings)
    op.bulk_insert(tbl, [
        {"id": 9,  "gl_code": "A1001001",    "name": "Dell laptops",               "account_type": "ACCOUNT", "nature": "ASSET",     "parent_id": 8,  "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 18, "gl_code": "A3004001001", "name": "HDFC bank",                  "account_type": "ACCOUNT", "nature": "ASSET",     "parent_id": 17, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 19, "gl_code": "A3004001002", "name": "Punjab bank",                "account_type": "ACCOUNT", "nature": "ASSET",     "parent_id": 17, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 20, "gl_code": "A3006001",    "name": "TDS receivable asset",       "account_type": "ACCOUNT", "nature": "ASSET",     "parent_id": 13, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 22, "gl_code": "A3007001001", "name": "CGST input",                 "account_type": "ACCOUNT", "nature": "ASSET",     "parent_id": 21, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 23, "gl_code": "A3007001002", "name": "SGST input",                 "account_type": "ACCOUNT", "nature": "ASSET",     "parent_id": 21, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 24, "gl_code": "A3007001003", "name": "IGST input",                 "account_type": "ACCOUNT", "nature": "ASSET",     "parent_id": 21, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 27, "gl_code": "E1001001",    "name": "Share capital",              "account_type": "ACCOUNT", "nature": "EQUITY",    "parent_id": 26, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 28, "gl_code": "E1001002",    "name": "Retained earnings",          "account_type": "ACCOUNT", "nature": "EQUITY",    "parent_id": 26, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 34, "gl_code": "L2002001",    "name": "Salary payable",             "account_type": "ACCOUNT", "nature": "LIABILITY", "parent_id": 31, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 35, "gl_code": "L2002002",    "name": "Employer PF payable",        "account_type": "ACCOUNT", "nature": "LIABILITY", "parent_id": 31, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 36, "gl_code": "L2002011",    "name": "TDS deducted from salary",   "account_type": "ACCOUNT", "nature": "LIABILITY", "parent_id": 31, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 37, "gl_code": "L2002009",    "name": "Professional tax payable",   "account_type": "ACCOUNT", "nature": "LIABILITY", "parent_id": 31, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 38, "gl_code": "L2003001",    "name": "TDS payable vendor",         "account_type": "ACCOUNT", "nature": "LIABILITY", "parent_id": 32, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 39, "gl_code": "L3001",       "name": "CGST payable output",        "account_type": "ACCOUNT", "nature": "LIABILITY", "parent_id": 30, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 40, "gl_code": "L3002",       "name": "SGST payable output",        "account_type": "ACCOUNT", "nature": "LIABILITY", "parent_id": 30, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 43, "gl_code": "R1001001",    "name": "Housekeeping charges",       "account_type": "ACCOUNT", "nature": "REVENUE",   "parent_id": 42, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 44, "gl_code": "R1001003",    "name": "Service charges",            "account_type": "ACCOUNT", "nature": "REVENUE",   "parent_id": 42, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 48, "gl_code": "X2001001001", "name": "Salary and wages",           "account_type": "ACCOUNT", "nature": "EXPENSE",   "parent_id": 47, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
        {"id": 49, "gl_code": "X2001001002", "name": "Employer PF contribution",   "account_type": "ACCOUNT", "nature": "EXPENSE",   "parent_id": 47, "is_leaf": True, "is_active": True, "created_at": _NOW, "updated_at": _NOW},
    ])

    # Advance the SERIAL sequence past the explicitly inserted IDs
    op.execute(sa.text(
        "SELECT setval(pg_get_serial_sequence('account_master.accounts', 'id'), "
        "(SELECT MAX(id) FROM account_master.accounts))"
    ))


def _seed_master_tables() -> None:
    # financial_years
    op.bulk_insert(
        sa.table(
            "financial_years",
            sa.column("id",         sa.Integer),
            sa.column("name",       sa.String),
            sa.column("start_date", sa.Date),
            sa.column("end_date",   sa.Date),
            sa.column("is_active",  sa.Boolean),
            sa.column("is_closed",  sa.Boolean),
            sa.column("created_at", sa.DateTime(timezone=True)),
            schema="account_master",
        ),
        [{"id": 1, "name": "FY2024-25", "start_date": date(2024, 4, 1), "end_date": date(2025, 3, 31),
          "is_active": True, "is_closed": False, "created_at": _NOW}],
    )
    op.execute(sa.text(
        "SELECT setval(pg_get_serial_sequence('account_master.financial_years', 'id'), "
        "(SELECT MAX(id) FROM account_master.financial_years))"
    ))

    # cost_centers
    op.bulk_insert(
        sa.table(
            "cost_centers",
            sa.column("id",        sa.Integer),
            sa.column("code",      sa.String),
            sa.column("name",      sa.String),
            sa.column("branch_id", sa.Integer),
            sa.column("is_active", sa.Boolean),
            sa.column("created_at",sa.DateTime(timezone=True)),
            schema="account_master",
        ),
        [
            {"id": 1, "code": "MH01", "name": "Maharashtra Branch 01", "branch_id": 1, "is_active": True, "created_at": _NOW},
            {"id": 2, "code": "DL01", "name": "Delhi Branch 01",       "branch_id": 2, "is_active": True, "created_at": _NOW},
            {"id": 3, "code": "KA01", "name": "Karnataka Branch 01",   "branch_id": 3, "is_active": True, "created_at": _NOW},
        ],
    )
    op.execute(sa.text(
        "SELECT setval(pg_get_serial_sequence('account_master.cost_centers', 'id'), "
        "(SELECT MAX(id) FROM account_master.cost_centers))"
    ))

    # sites
    op.bulk_insert(
        sa.table(
            "sites",
            sa.column("id",             sa.Integer),
            sa.column("name",           sa.String),
            sa.column("cost_center_id", sa.Integer),
            sa.column("is_active",      sa.Boolean),
            sa.column("created_at",     sa.DateTime(timezone=True)),
            schema="account_master",
        ),
        [
            {"id": 1, "name": "Store 1",     "cost_center_id": 1, "is_active": True, "created_at": _NOW},
            {"id": 2, "name": "Store 2",     "cost_center_id": 1, "is_active": True, "created_at": _NOW},
            {"id": 3, "name": "Head Office", "cost_center_id": 1, "is_active": True, "created_at": _NOW},
            {"id": 4, "name": "Delhi Store", "cost_center_id": 2, "is_active": True, "created_at": _NOW},
        ],
    )
    op.execute(sa.text(
        "SELECT setval(pg_get_serial_sequence('account_master.sites', 'id'), "
        "(SELECT MAX(id) FROM account_master.sites))"
    ))


def _seed_voucher_sequences() -> None:
    """Seed empty sequences for all 3 cost centres × 5 voucher types."""
    _TYPES = [
        ("JOURNAL_VOUCHER",  "JV"),
        ("PAYMENT_VOUCHER",  "PAY"),
        ("PURCHASE_VOUCHER", "PUR"),
        ("SALES_VOUCHER",    "SAL"),
        ("RECEIPT_VOUCHER",  "RCV"),
    ]
    rows = [
        {
            "financial_year_id": 1,
            "cost_center_id": cc_id,
            "voucher_type": vtype,
            "last_sequence": 0,
            "prefix": prefix,
        }
        for cc_id in (1, 2, 3)
        for vtype, prefix in _TYPES
    ]
    op.bulk_insert(
        sa.table(
            "voucher_sequences",
            sa.column("financial_year_id", sa.Integer),
            sa.column("cost_center_id",    sa.Integer),
            sa.column("voucher_type",      sa.String),
            sa.column("last_sequence",     sa.Integer),
            sa.column("prefix",            sa.String),
            schema="account_master",
        ),
        rows,
    )


# ---------------------------------------------------------------------------
# upgrade / downgrade
# ---------------------------------------------------------------------------

def upgrade() -> None:
    _drop_old_tables()

    _create_accounts_table()
    _create_financial_years_table()
    _create_cost_centers_table()
    _create_sites_table()
    _create_sub_ledgers_table()
    _create_voucher_sequences_table()
    _create_account_opening_balances_table()
    _create_journal_entries_table()
    _create_journal_entry_lines_table()
    _create_ledger_entries_table()
    _create_journal_attachments_table()
    _create_banks_table()

    _seed_accounts()
    _seed_master_tables()
    _seed_voucher_sequences()


def downgrade() -> None:
    # Drop new tables (reverse create order)
    op.drop_index("ix_acm_banks_gl_code",               table_name="banks",                   schema="account_master")
    op.drop_table("banks",                               schema="account_master")
    op.drop_index("ix_acm_journal_attachments_entry",   table_name="journal_attachments",     schema="account_master")
    op.drop_table("journal_attachments",                 schema="account_master")
    op.drop_index("ix_acm_ledger_entries_fy",            table_name="ledger_entries",          schema="account_master")
    op.drop_index("ix_acm_ledger_entries_journal",       table_name="ledger_entries",          schema="account_master")
    op.drop_index("ix_acm_ledger_entries_sub_ledger",    table_name="ledger_entries",          schema="account_master")
    op.drop_index("ix_acm_ledger_entries_account_date",  table_name="ledger_entries",          schema="account_master")
    op.drop_table("ledger_entries",                      schema="account_master")
    op.drop_index("ix_acm_journal_entry_lines_account", table_name="journal_entry_lines",     schema="account_master")
    op.drop_index("ix_acm_journal_entry_lines_entry",   table_name="journal_entry_lines",     schema="account_master")
    op.drop_table("journal_entry_lines",                 schema="account_master")
    op.drop_index("ix_acm_journal_entries_source",      table_name="journal_entries",         schema="account_master")
    op.drop_index("ix_acm_journal_entries_fy_cc",       table_name="journal_entries",         schema="account_master")
    op.drop_index("ix_acm_journal_entries_date",        table_name="journal_entries",         schema="account_master")
    op.drop_index("ix_acm_journal_entries_status",      table_name="journal_entries",         schema="account_master")
    op.drop_table("journal_entries",                     schema="account_master")
    op.drop_index("ix_acm_opening_balances_fy",         table_name="account_opening_balances",schema="account_master")
    op.drop_index("ix_acm_opening_balances_account",    table_name="account_opening_balances",schema="account_master")
    op.drop_table("account_opening_balances",            schema="account_master")
    op.drop_index("ix_acm_voucher_sequences_fy_cc",     table_name="voucher_sequences",       schema="account_master")
    op.drop_table("voucher_sequences",                   schema="account_master")
    op.drop_index("ix_acm_sub_ledgers_entity",          table_name="sub_ledgers",             schema="account_master")
    op.drop_index("ix_acm_sub_ledgers_account_id",      table_name="sub_ledgers",             schema="account_master")
    op.drop_table("sub_ledgers",                         schema="account_master")
    op.drop_index("ix_acm_sites_cost_center",           table_name="sites",                   schema="account_master")
    op.drop_table("sites",                               schema="account_master")
    op.drop_index("ix_acm_cost_centers_code",           table_name="cost_centers",            schema="account_master")
    # CASCADE removes the FK on accounts.advance_requests without needing ownership of that table
    op.execute(sa.text("DROP TABLE account_master.cost_centers CASCADE"))
    op.drop_table("financial_years",                     schema="account_master")
    op.drop_index("ix_acm_accounts_nature",             table_name="accounts",                schema="account_master")
    op.drop_index("ix_acm_accounts_parent_id",          table_name="accounts",                schema="account_master")
    op.drop_index("ix_acm_accounts_gl_code",            table_name="accounts",                schema="account_master")
    op.drop_table("accounts",                            schema="account_master")

    # Recreate 0001-era tables
    from alembic.operations import ops as alembic_ops  # noqa: F401
    op.create_table(
        "accounts",
        sa.Column("code", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("parent_code", sa.String(50),
                  sa.ForeignKey("account_master.accounts.code", ondelete="RESTRICT"), nullable=True),
        sa.Column("normal_balance", sa.String(2), nullable=False),
        sa.Column("entity_type",    sa.String(20), nullable=True),
        sa.Column("entity_id",      sa.String(50), nullable=True),
        sa.Column("is_active",      sa.Boolean,    nullable=False, server_default=sa.true()),
        sa.Column("created_at",     sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at",     sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("type IN ('ROOT','GROUP','LEDGER')",          name="ck_acm_accounts_type"),
        sa.CheckConstraint("normal_balance IN ('DR','CR')",              name="ck_acm_accounts_normal_balance"),
        sa.CheckConstraint(
            "(type = 'ROOT' AND parent_code IS NULL) OR (type IN ('GROUP','LEDGER') AND parent_code IS NOT NULL)",
            name="ck_acm_accounts_parent_required",
        ),
        sa.CheckConstraint(
            "(entity_type IS NULL AND entity_id IS NULL) OR (entity_type IS NOT NULL AND entity_id IS NOT NULL)",
            name="ck_acm_accounts_entity_paired",
        ),
        sa.CheckConstraint(
            "entity_type IS NULL OR entity_type IN ('EMPLOYEE','VENDOR','CLIENT')",
            name="ck_acm_accounts_entity_type",
        ),
        schema="account_master",
    )
    op.create_index("ix_acm_accounts_parent_code", "accounts", ["parent_code"],              schema="account_master")
    op.create_index("ix_acm_accounts_type",         "accounts", ["type"],                     schema="account_master")
    op.create_index("ix_acm_accounts_entity",        "accounts", ["entity_type", "entity_id"], schema="account_master")
    op.execute(
        "CREATE UNIQUE INDEX uq_acm_accounts_entity ON account_master.accounts (entity_type, entity_id) "
        "WHERE entity_type IS NOT NULL AND entity_id IS NOT NULL"
    )

    op.create_table(
        "code_sequences",
        sa.Column("parent_code", sa.String(50),
                  sa.ForeignKey("account_master.accounts.code", ondelete="CASCADE"), primary_key=True),
        sa.Column("suffix_len", sa.Integer, primary_key=True),
        sa.Column("last_seq",   sa.Integer, nullable=False, server_default="0"),
        sa.CheckConstraint("suffix_len IN (2, 4)", name="ck_acm_code_sequences_suffix_len"),
        schema="account_master",
    )

    op.create_table(
        "banks",
        sa.Column("bank_code",      sa.String(50),  primary_key=True),
        sa.Column("gl_code",        sa.String(50),
                  sa.ForeignKey("account_master.accounts.code", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("bank_name",      sa.String(255), nullable=False),
        sa.Column("account_number", sa.String(50),  nullable=False),
        sa.Column("ifsc_code",      sa.String(20),  nullable=False),
        sa.Column("branch",         sa.String(255), nullable=False),
        sa.Column("is_active",      sa.Boolean,     nullable=False, server_default=sa.true()),
        sa.Column("created_at",     sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at",     sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="account_master",
    )
    op.create_index("ix_acm_banks_gl_code", "banks", ["gl_code"], schema="account_master")

    op.create_table(
        "vouchers",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("voucher_no",        sa.String(50),     nullable=False, unique=True),
        sa.Column("voucher_type",      sa.String(30),     nullable=False),
        sa.Column("transaction_date",  sa.Date,           nullable=False),
        sa.Column("narration",         sa.Text,           nullable=True),
        sa.Column("status",            sa.String(20),     nullable=False, server_default="DRAFT"),
        sa.Column("total_debit",       sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("total_credit",      sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("source_module",     sa.String(50),     nullable=True),
        sa.Column("source_ref_id",     sa.String(100),    nullable=True),
        sa.Column("created_by",        sa.String(20),
                  sa.ForeignKey("shared.users.user_id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by",       sa.String(20),
                  sa.ForeignKey("shared.users.user_id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at",        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("approved_at",       sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "voucher_type IN ('JOURNAL_VOUCHER','PAYMENT_VOUCHER','PURCHASE_VOUCHER','SALES_VOUCHER','RECEIPT_VOUCHER')",
            name="ck_acm_vouchers_type"),
        sa.CheckConstraint("status IN ('DRAFT','SUBMITTED','POSTED')", name="ck_acm_vouchers_status"),
        schema="account_master",
    )
    op.create_index("ix_acm_vouchers_status",           "vouchers", ["status"],                          schema="account_master")
    op.create_index("ix_acm_vouchers_transaction_date", "vouchers", ["transaction_date"],                schema="account_master")
    op.create_index("ix_acm_vouchers_source",           "vouchers", ["source_module", "source_ref_id"],  schema="account_master")
    op.create_index("ix_acm_vouchers_voucher_type",     "vouchers", ["voucher_type"],                    schema="account_master")

    op.create_table(
        "voucher_lines",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("voucher_id", UUID(as_uuid=True),
                  sa.ForeignKey("account_master.vouchers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("gl_code",    sa.String(50),
                  sa.ForeignKey("account_master.accounts.code", ondelete="RESTRICT"), nullable=False),
        sa.Column("debit_amount",  sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("credit_amount", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("narration",     sa.Text,           nullable=True),
        sa.Column("cost_center",   sa.String(100),    nullable=True),
        sa.Column("site",          sa.String(100),    nullable=True),
        sa.Column("state",         sa.String(50),     nullable=True),
        sa.CheckConstraint(
            "(debit_amount > 0 AND credit_amount = 0) OR (debit_amount = 0 AND credit_amount > 0)",
            name="ck_acm_voucher_lines_debit_xor_credit"),
        schema="account_master",
    )
    op.create_index("ix_acm_voucher_lines_voucher_id", "voucher_lines", ["voucher_id"], schema="account_master")
    op.create_index("ix_acm_voucher_lines_gl_code",    "voucher_lines", ["gl_code"],    schema="account_master")
