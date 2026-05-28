"""rbac: shared.roles + shared.user_roles, drop users.role, seed procurement roles + test users

Adds two new tables to the `shared` schema:
  - shared.roles      — lookup table (module, role, description)
  - shared.user_roles — assignments (user_id, module, role)

Drops the obsolete `shared.users.role` column.

Seeds:
  - 6 procurement roles: ph, vendor, requestor, rm, sm, admin
  - 5 procurement test users (one per business role)
  - Existing ADM0000001 admin user gets `procurement:admin` (wildcard within procurement)

Revision ID: 0003_rbac_roles_user_roles
Revises: 0002_move_to_schemas
Create Date: 2026-05-02
"""
from typing import Sequence, Union
from datetime import datetime, timezone

import bcrypt
import sqlalchemy as sa
from alembic import op


revision: str = "0003_rbac_roles_user_roles"
down_revision: Union[str, None] = "0002_move_to_schemas"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # -------------------------------------------------------------------
    # shared.roles — lookup
    # -------------------------------------------------------------------
    op.create_table(
        "roles",
        sa.Column("module", sa.String(30), primary_key=True),
        sa.Column("role", sa.String(50), primary_key=True),
        sa.Column("description", sa.String(255), nullable=True),
        schema="shared",
    )

    # -------------------------------------------------------------------
    # shared.user_roles — assignments
    # -------------------------------------------------------------------
    op.create_table(
        "user_roles",
        sa.Column(
            "user_id",
            sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("module", sa.String(30), primary_key=True),
        sa.Column("role", sa.String(50), primary_key=True),
        sa.ForeignKeyConstraint(
            ["module", "role"],
            ["shared.roles.module", "shared.roles.role"],
            ondelete="RESTRICT",
        ),
        schema="shared",
    )
    op.create_index(
        "ix_user_roles_module_role",
        "user_roles",
        ["module", "role"],
        schema="shared",
    )

    # -------------------------------------------------------------------
    # Drop obsolete users.role column (and its index)
    # -------------------------------------------------------------------
    op.drop_index("ix_users_role", table_name="users", schema="shared")
    op.drop_column("users", "role", schema="shared")

    # -------------------------------------------------------------------
    # Seed roles
    # -------------------------------------------------------------------
    op.bulk_insert(
        sa.table(
            "roles",
            sa.column("module", sa.String),
            sa.column("role", sa.String),
            sa.column("description", sa.String),
            schema="shared",
        ),
        [
            # Organization-wide roles (cross-module)
            {"module": "org", "role": "admin", "description": "System administrator — bypasses all role checks across modules"},
            {"module": "org", "role": "ae", "description": "Accounts Executive"},
            {"module": "org", "role": "manager", "description": "Manager"},
            {"module": "org", "role": "vp_ops", "description": "VP of Operations"},
            {"module": "org", "role": "employee", "description": "Generic employee"},
            # Procurement-specific roles
            {"module": "procurement", "role": "procurement_head", "description": "Approves vendors, products, indents, invoices"},
            {"module": "procurement", "role": "vendor", "description": "External vendor — manages own products, POs, invoices"},
            {"module": "procurement", "role": "requestor", "description": "Site requestor — creates indents, submits GRNs, raises cash purchases"},
            {"module": "procurement", "role": "regional_manager", "description": "First-level approver for Extra Material requests/indents"},
            {"module": "procurement", "role": "site_manager", "description": "Submits machinery requisitions, uniform requests, machinery transfers"},
            {"module": "procurement", "role": "admin", "description": "Procurement super-user — wildcard role bypassing all procurement role checks"},
        ],
    )

    # -------------------------------------------------------------------
    # Seed test users for each procurement role
    # -------------------------------------------------------------------
    pwd_hash = bcrypt.hashpw(b"test123", bcrypt.gensalt()).decode("utf-8")
    now = datetime.now(timezone.utc)

    test_users = [
        {"user_id": "USR0000001", "email": "procurement_head@smart.com", "role": "procurement_head"},
        {"user_id": "USR0000002", "email": "vendor1@smart.com",          "role": "vendor"},
        {"user_id": "USR0000003", "email": "requestor1@smart.com",       "role": "requestor"},
        {"user_id": "USR0000004", "email": "regional_manager@smart.com", "role": "regional_manager"},
        {"user_id": "USR0000005", "email": "site_manager@smart.com",     "role": "site_manager"},
    ]

    op.bulk_insert(
        sa.table(
            "users",
            sa.column("user_id", sa.String),
            sa.column("email", sa.String),
            sa.column("password_hash", sa.String),
            sa.column("is_active", sa.Boolean),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
            schema="shared",
        ),
        [
            {
                "user_id": u["user_id"],
                "email": u["email"],
                "password_hash": pwd_hash,
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            }
            for u in test_users
        ],
    )

    # -------------------------------------------------------------------
    # Grant roles
    # -------------------------------------------------------------------
    grants = [
        # Existing admin (ADM0000001) gets org:admin (cross-module wildcard)
        # plus procurement:admin (procurement-scoped wildcard, used by procurement's require_role)
        {"user_id": "ADM0000001", "module": "org", "role": "admin"},
        {"user_id": "ADM0000001", "module": "procurement", "role": "admin"},
        # Test users get their respective procurement roles
        *[
            {"user_id": u["user_id"], "module": "procurement", "role": u["role"]}
            for u in test_users
        ],
    ]
    op.bulk_insert(
        sa.table(
            "user_roles",
            sa.column("user_id", sa.String),
            sa.column("module", sa.String),
            sa.column("role", sa.String),
            schema="shared",
        ),
        grants,
    )


def downgrade() -> None:
    # Remove seeded test users (cascade kills their user_roles)
    op.execute(
        "DELETE FROM shared.users WHERE user_id IN "
        "('USR0000001','USR0000002','USR0000003','USR0000004','USR0000005')"
    )
    # Remove admin's procurement grant
    op.execute("DELETE FROM shared.user_roles WHERE user_id = 'ADM0000001'")

    # Drop new tables
    op.drop_index("ix_user_roles_module_role", table_name="user_roles", schema="shared")
    op.drop_table("user_roles", schema="shared")
    op.drop_table("roles", schema="shared")

    # Restore users.role column
    op.add_column(
        "users",
        sa.Column("role", sa.String(30), nullable=False, server_default="ADMIN"),
        schema="shared",
    )
    op.create_index("ix_users_role", "users", ["role"], schema="shared")
    op.alter_column("users", "role", server_default=None, schema="shared")
