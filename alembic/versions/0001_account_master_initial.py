"""account master initial — shared.users, shared.api_logs, account_master.*

Creates schemas `shared` and `account_master`, then creates:
  - shared.users                 (auth table; seeded with admin)
  - shared.api_logs              (request log; written by all backend apps)
  - account_master.accounts      (chart of accounts; seeded with 4 ROOT nodes)
  - account_master.code_sequences (atomic GL-code counter)
  - account_master.banks         (bank master)
  - account_master.vouchers      (transaction headers)
  - account_master.voucher_lines (transaction lines)

Tables are created directly in their final schemas — there is no transient
`public` step. This avoids colliding with any pre-existing `public.users` or
`public.api_logs` owned by sibling apps (e.g. commercial-backend).

Revision ID: 0001_account_master_initial
Revises:
Create Date: 2026-04-19
"""
from typing import Sequence, Union
from datetime import datetime, timezone

import bcrypt
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "0001_account_master_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Schemas
    op.execute("CREATE SCHEMA IF NOT EXISTS shared")
    op.execute("CREATE SCHEMA IF NOT EXISTS account_master")

    # -------------------------------------------------------------------
    # shared.users — auth table
    # -------------------------------------------------------------------
    op.create_table(
        "users",
        sa.Column("user_id", sa.String(20), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(30), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="shared",
    )
    op.create_index("ix_users_email", "users", ["email"], schema="shared")
    op.create_index("ix_users_role", "users", ["role"], schema="shared")

    # -------------------------------------------------------------------
    # shared.api_logs — request log
    # -------------------------------------------------------------------
    op.create_table(
        "api_logs",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("module", sa.String(30), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("path", sa.String(2048), nullable=False),
        sa.Column("status_code", sa.Integer, nullable=False),
        sa.Column("duration_ms", sa.Integer, nullable=False),
        sa.Column("user_id", sa.String(20), nullable=True),
        sa.Column("user_role", sa.String(50), nullable=True),
        sa.Column("ip_address", sa.String(50), nullable=True),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Column("request_body", postgresql.JSONB, nullable=True),
        sa.Column("response_body", postgresql.JSONB, nullable=True),
        sa.Column("error", sa.Text, nullable=True),
        schema="shared",
    )
    op.create_index("ix_api_logs_module_timestamp", "api_logs", ["module", "timestamp"], schema="shared")
    op.create_index("ix_api_logs_user_timestamp", "api_logs", ["user_id", "timestamp"], schema="shared")
    op.create_index("ix_api_logs_path_status", "api_logs", ["path", "status_code"], schema="shared")

    # -------------------------------------------------------------------
    # account_master.accounts — chart of accounts (self-referencing tree)
    # -------------------------------------------------------------------
    op.create_table(
        "accounts",
        sa.Column("code", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column(
            "parent_code",
            sa.String(50),
            sa.ForeignKey("account_master.accounts.code", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("normal_balance", sa.String(2), nullable=False),
        sa.Column("entity_type", sa.String(20), nullable=True),
        sa.Column("entity_id", sa.String(50), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("type IN ('ROOT', 'GROUP', 'LEDGER')", name="ck_acm_accounts_type"),
        sa.CheckConstraint("normal_balance IN ('DR', 'CR')", name="ck_acm_accounts_normal_balance"),
        sa.CheckConstraint(
            "(type = 'ROOT' AND parent_code IS NULL) OR "
            "(type IN ('GROUP', 'LEDGER') AND parent_code IS NOT NULL)",
            name="ck_acm_accounts_parent_required",
        ),
        sa.CheckConstraint(
            "(entity_type IS NULL AND entity_id IS NULL) OR "
            "(entity_type IS NOT NULL AND entity_id IS NOT NULL)",
            name="ck_acm_accounts_entity_paired",
        ),
        sa.CheckConstraint(
            "entity_type IS NULL OR entity_type IN ('EMPLOYEE', 'VENDOR', 'CLIENT')",
            name="ck_acm_accounts_entity_type",
        ),
        schema="account_master",
    )
    op.create_index("ix_acm_accounts_parent_code", "accounts", ["parent_code"], schema="account_master")
    op.create_index("ix_acm_accounts_type", "accounts", ["type"], schema="account_master")
    op.create_index("ix_acm_accounts_entity", "accounts", ["entity_type", "entity_id"], schema="account_master")
    op.execute(
        "CREATE UNIQUE INDEX uq_acm_accounts_entity "
        "ON account_master.accounts (entity_type, entity_id) "
        "WHERE entity_type IS NOT NULL AND entity_id IS NOT NULL"
    )

    # -------------------------------------------------------------------
    # account_master.code_sequences — atomic GL-code counter
    # -------------------------------------------------------------------
    op.create_table(
        "code_sequences",
        sa.Column(
            "parent_code",
            sa.String(50),
            sa.ForeignKey("account_master.accounts.code", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("suffix_len", sa.Integer, primary_key=True),
        sa.Column("last_seq", sa.Integer, nullable=False, server_default="0"),
        sa.CheckConstraint("suffix_len IN (2, 4)", name="ck_acm_code_sequences_suffix_len"),
        schema="account_master",
    )

    # -------------------------------------------------------------------
    # account_master.banks — bank master
    # -------------------------------------------------------------------
    op.create_table(
        "banks",
        sa.Column("bank_code", sa.String(50), primary_key=True),
        sa.Column(
            "gl_code",
            sa.String(50),
            sa.ForeignKey("account_master.accounts.code", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column("bank_name", sa.String(255), nullable=False),
        sa.Column("account_number", sa.String(50), nullable=False),
        sa.Column("ifsc_code", sa.String(20), nullable=False),
        sa.Column("branch", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="account_master",
    )
    op.create_index("ix_acm_banks_gl_code", "banks", ["gl_code"], schema="account_master")

    # -------------------------------------------------------------------
    # account_master.vouchers — transaction headers
    # -------------------------------------------------------------------
    op.create_table(
        "vouchers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("voucher_no", sa.String(50), nullable=False, unique=True),
        sa.Column("voucher_type", sa.String(30), nullable=False),
        sa.Column("transaction_date", sa.Date, nullable=False),
        sa.Column("narration", sa.Text, nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="DRAFT"),
        sa.Column("total_debit", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("total_credit", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("source_module", sa.String(50), nullable=True),
        sa.Column("source_ref_id", sa.String(100), nullable=True),
        sa.Column(
            "created_by",
            sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "approved_by",
            sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "voucher_type IN ('JOURNAL_VOUCHER', 'PAYMENT_VOUCHER', 'PURCHASE_VOUCHER', 'SALES_VOUCHER', 'RECEIPT_VOUCHER')",
            name="ck_acm_vouchers_type",
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'SUBMITTED', 'POSTED')",
            name="ck_acm_vouchers_status",
        ),
        sa.CheckConstraint(
            "(status = 'POSTED' AND approved_by IS NOT NULL AND approved_at IS NOT NULL) OR "
            "(status IN ('DRAFT', 'SUBMITTED') AND approved_by IS NULL AND approved_at IS NULL)",
            name="ck_acm_vouchers_posted_requires_approval",
        ),
        sa.CheckConstraint("total_debit = total_credit", name="ck_acm_vouchers_balanced"),
        sa.CheckConstraint(
            "transaction_date <= CURRENT_DATE",
            name="ck_acm_vouchers_transaction_date_not_future",
        ),
        schema="account_master",
    )
    op.create_index("ix_acm_vouchers_status", "vouchers", ["status"], schema="account_master")
    op.create_index("ix_acm_vouchers_transaction_date", "vouchers", ["transaction_date"], schema="account_master")
    op.create_index("ix_acm_vouchers_source", "vouchers", ["source_module", "source_ref_id"], schema="account_master")
    op.create_index("ix_acm_vouchers_voucher_type", "vouchers", ["voucher_type"], schema="account_master")

    # -------------------------------------------------------------------
    # account_master.voucher_lines — transaction lines
    # -------------------------------------------------------------------
    op.create_table(
        "voucher_lines",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "voucher_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("account_master.vouchers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "gl_code",
            sa.String(50),
            sa.ForeignKey("account_master.accounts.code", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("debit_amount", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("credit_amount", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("narration", sa.Text, nullable=True),
        sa.Column("cost_center", sa.String(100), nullable=True),
        sa.Column("site", sa.String(100), nullable=True),
        sa.Column("state", sa.String(50), nullable=True),
        sa.CheckConstraint(
            "(debit_amount > 0 AND credit_amount = 0) OR (debit_amount = 0 AND credit_amount > 0)",
            name="ck_acm_voucher_lines_debit_xor_credit",
        ),
        schema="account_master",
    )
    op.create_index("ix_acm_voucher_lines_voucher_id", "voucher_lines", ["voucher_id"], schema="account_master")
    op.create_index("ix_acm_voucher_lines_gl_code", "voucher_lines", ["gl_code"], schema="account_master")

    # -------------------------------------------------------------------
    # Seed: 4 ROOT accounts
    # -------------------------------------------------------------------
    now = datetime.now(timezone.utc)
    op.bulk_insert(
        sa.table(
            "accounts",
            sa.column("code", sa.String),
            sa.column("name", sa.String),
            sa.column("type", sa.String),
            sa.column("parent_code", sa.String),
            sa.column("normal_balance", sa.String),
            sa.column("entity_type", sa.String),
            sa.column("entity_id", sa.String),
            sa.column("is_active", sa.Boolean),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
            schema="account_master",
        ),
        [
            {"code": "A", "name": "Assets", "type": "ROOT", "parent_code": None,
             "normal_balance": "DR", "entity_type": None, "entity_id": None,
             "is_active": True, "created_at": now, "updated_at": now},
            {"code": "L", "name": "Liabilities", "type": "ROOT", "parent_code": None,
             "normal_balance": "CR", "entity_type": None, "entity_id": None,
             "is_active": True, "created_at": now, "updated_at": now},
            {"code": "R", "name": "Revenue", "type": "ROOT", "parent_code": None,
             "normal_balance": "CR", "entity_type": None, "entity_id": None,
             "is_active": True, "created_at": now, "updated_at": now},
            {"code": "X", "name": "Expenses", "type": "ROOT", "parent_code": None,
             "normal_balance": "DR", "entity_type": None, "entity_id": None,
             "is_active": True, "created_at": now, "updated_at": now},
        ],
    )

    # -------------------------------------------------------------------
    # Seed: admin user (ADM0000001 / admin@smart.com / admin)
    # -------------------------------------------------------------------
    admin_hash = bcrypt.hashpw(b"admin", bcrypt.gensalt()).decode("utf-8")
    op.bulk_insert(
        sa.table(
            "users",
            sa.column("user_id", sa.String),
            sa.column("email", sa.String),
            sa.column("password_hash", sa.String),
            sa.column("role", sa.String),
            sa.column("is_active", sa.Boolean),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
            schema="shared",
        ),
        [
            {
                "user_id": "ADM0000001",
                "email": "admin@smart.com",
                "password_hash": admin_hash,
                "role": "ADMIN",
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            },
        ],
    )


def downgrade() -> None:
    op.drop_index("ix_acm_voucher_lines_gl_code", table_name="voucher_lines", schema="account_master")
    op.drop_index("ix_acm_voucher_lines_voucher_id", table_name="voucher_lines", schema="account_master")
    op.drop_table("voucher_lines", schema="account_master")

    op.drop_index("ix_acm_vouchers_voucher_type", table_name="vouchers", schema="account_master")
    op.drop_index("ix_acm_vouchers_source", table_name="vouchers", schema="account_master")
    op.drop_index("ix_acm_vouchers_transaction_date", table_name="vouchers", schema="account_master")
    op.drop_index("ix_acm_vouchers_status", table_name="vouchers", schema="account_master")
    op.drop_table("vouchers", schema="account_master")

    op.drop_index("ix_acm_banks_gl_code", table_name="banks", schema="account_master")
    op.drop_table("banks", schema="account_master")

    op.drop_table("code_sequences", schema="account_master")

    op.execute("DROP INDEX IF EXISTS account_master.uq_acm_accounts_entity")
    op.drop_index("ix_acm_accounts_entity", table_name="accounts", schema="account_master")
    op.drop_index("ix_acm_accounts_type", table_name="accounts", schema="account_master")
    op.drop_index("ix_acm_accounts_parent_code", table_name="accounts", schema="account_master")
    op.drop_table("accounts", schema="account_master")

    op.drop_index("ix_api_logs_path_status", table_name="api_logs", schema="shared")
    op.drop_index("ix_api_logs_user_timestamp", table_name="api_logs", schema="shared")
    op.drop_index("ix_api_logs_module_timestamp", table_name="api_logs", schema="shared")
    op.drop_table("api_logs", schema="shared")

    op.drop_index("ix_users_role", table_name="users", schema="shared")
    op.drop_index("ix_users_email", table_name="users", schema="shared")
    op.drop_table("users", schema="shared")

    op.execute("DROP SCHEMA IF EXISTS account_master")
    op.execute("DROP SCHEMA IF EXISTS shared")
