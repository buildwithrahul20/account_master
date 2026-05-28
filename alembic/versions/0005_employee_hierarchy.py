"""Create shared.employee_hierarchy and seed dummy org data.

shared.employee_hierarchy maps each employee to their direct manager and VP.

Seeded in this migration:
  - 3 new users: EMP0000002, EMP0000003, MGR0000002
  - Base org users (ON CONFLICT DO NOTHING, idempotent with seed_users.py)
  - 5 hierarchy rows mapping employees to managers/VPs

Revision ID: 0005_employee_hierarchy
Revises: 0004_shared_communications
Create Date: 2026-05-20
"""
from typing import Sequence, Union
from datetime import datetime, timezone, timedelta

import sqlalchemy as sa
from alembic import op

import bcrypt


revision: str = "0005_employee_hierarchy"
down_revision: Union[str, None] = "0004_shared_communications"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NOW = datetime(2026, 5, 20, 12, 0, 0, tzinfo=timezone.utc)
_D30 = _NOW - timedelta(days=30)


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. shared.employee_hierarchy
    # ------------------------------------------------------------------
    op.create_table(
        "employee_hierarchy",
        sa.Column(
            "employee_id",
            sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "manager_id",
            sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "vp_id",
            sa.String(20),
            sa.ForeignKey("shared.users.user_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        schema="shared",
    )
    op.create_index(
        "ix_employee_hierarchy_manager",
        "employee_hierarchy",
        ["manager_id"],
        schema="shared",
    )
    op.create_index(
        "ix_employee_hierarchy_vp",
        "employee_hierarchy",
        ["vp_id"],
        schema="shared",
    )

    # ------------------------------------------------------------------
    # 2. Ensure base org users exist (idempotent — ON CONFLICT DO NOTHING)
    # ------------------------------------------------------------------
    pwd_map = {
        "emp":  bcrypt.hashpw(b"emp",  bcrypt.gensalt()).decode(),
        "mgr":  bcrypt.hashpw(b"mgr",  bcrypt.gensalt()).decode(),
        "vp":   bcrypt.hashpw(b"vp",   bcrypt.gensalt()).decode(),
        "ae":   bcrypt.hashpw(b"ae",   bcrypt.gensalt()).decode(),
        "emp2": bcrypt.hashpw(b"emp2", bcrypt.gensalt()).decode(),
        "emp3": bcrypt.hashpw(b"emp3", bcrypt.gensalt()).decode(),
        "mgr2": bcrypt.hashpw(b"mgr2", bcrypt.gensalt()).decode(),
    }

    base_users = [
        ("EMP0000001", "emp@smart.com", pwd_map["emp"],  True),
        ("MGR0000001", "mgr@smart.com", pwd_map["mgr"],  True),
        ("VP0000001",  "vp@smart.com",  pwd_map["vp"],   True),
        ("AE0000001",  "ae@smart.com",  pwd_map["ae"],   True),
    ]
    for uid, email, phash, active in base_users:
        op.execute(
            sa.text(
                "INSERT INTO shared.users (user_id, email, password_hash, is_active, created_at, updated_at) "
                "VALUES (:uid, :email, :phash, :active, :now, :now) "
                "ON CONFLICT (user_id) DO NOTHING"
            ).bindparams(uid=uid, email=email, phash=phash, active=active, now=_NOW)
        )

    base_grants = [
        ("EMP0000001", "org", "employee"),
        ("MGR0000001", "org", "manager"),
        ("VP0000001",  "org", "vp_ops"),
        ("AE0000001",  "org", "ae"),
    ]
    for uid, module, role in base_grants:
        op.execute(
            sa.text(
                "INSERT INTO shared.user_roles (user_id, module, role) "
                "VALUES (:uid, :module, :role) "
                "ON CONFLICT (user_id, module, role) DO NOTHING"
            ).bindparams(uid=uid, module=module, role=role)
        )

    # ------------------------------------------------------------------
    # 3. New users: a second manager and two more employees
    # ------------------------------------------------------------------
    new_users = [
        ("EMP0000002", "emp2@smart.com", pwd_map["emp2"], "employee"),
        ("EMP0000003", "emp3@smart.com", pwd_map["emp3"], "employee"),
        ("MGR0000002", "mgr2@smart.com", pwd_map["mgr2"], "manager"),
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
                "user_id": uid,
                "email": email,
                "password_hash": phash,
                "is_active": True,
                "created_at": _NOW,
                "updated_at": _NOW,
            }
            for uid, email, phash, _ in new_users
        ],
    )
    op.bulk_insert(
        sa.table(
            "user_roles",
            sa.column("user_id", sa.String),
            sa.column("module", sa.String),
            sa.column("role", sa.String),
            schema="shared",
        ),
        [{"user_id": uid, "module": "org", "role": role} for uid, _, _, role in new_users],
    )

    # ------------------------------------------------------------------
    # 4. Employee hierarchy (who reports to whom)
    #
    #   VP0000001 (VP of Operations)
    #   ├── MGR0000001 (Manager 1)
    #   │   ├── EMP0000001
    #   │   └── EMP0000002
    #   └── MGR0000002 (Manager 2)
    #       └── EMP0000003
    # ------------------------------------------------------------------
    op.bulk_insert(
        sa.table(
            "employee_hierarchy",
            sa.column("employee_id", sa.String),
            sa.column("manager_id", sa.String),
            sa.column("vp_id", sa.String),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
            schema="shared",
        ),
        [
            {"employee_id": "EMP0000001", "manager_id": "MGR0000001", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "EMP0000002", "manager_id": "MGR0000001", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "EMP0000003", "manager_id": "MGR0000002", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "MGR0000001", "manager_id": "VP0000001",  "vp_id": None,        "created_at": _D30, "updated_at": _D30},
            {"employee_id": "MGR0000002", "manager_id": "VP0000001",  "vp_id": None,        "created_at": _D30, "updated_at": _D30},
        ],
    )


def downgrade() -> None:
    # Remove hierarchy rows seeded here
    op.execute(
        sa.text(
            "DELETE FROM shared.employee_hierarchy WHERE employee_id IN "
            "('EMP0000001','EMP0000002','EMP0000003','MGR0000001','MGR0000002')"
        )
    )

    # Remove new users (cascade deletes user_roles)
    op.execute(
        sa.text(
            "DELETE FROM shared.users WHERE user_id IN "
            "('EMP0000002','EMP0000003','MGR0000002')"
        )
    )

    op.drop_index("ix_employee_hierarchy_vp",      table_name="employee_hierarchy", schema="shared")
    op.drop_index("ix_employee_hierarchy_manager",  table_name="employee_hierarchy", schema="shared")
    op.drop_table("employee_hierarchy", schema="shared")
