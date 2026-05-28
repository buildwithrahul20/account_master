"""Update to 5-level approval hierarchy.

Level 1 — Requesters:  Operation Executive | Operation Manager | Supervisor
                        (East / West / North / South)
Level 2 — Regional Head (South | North | East | West)
Level 3 — AVP Operations (West & South | North & East)
Level 4 — VP Operations
Level 5 — Account Executive (Final Approval + Payment)

Schema changes:
  shared.employee_hierarchy
    - Remove manager_id
    - Add regional_head_id  (Level 2 approver)
    - Add avp_id            (Level 3 approver)
    - vp_id unchanged       (Level 4 approver)

  shared.roles — new org roles:
    operation_executive, operation_manager, supervisor, regional_head, avp_ops

  New users: OM0000001, AVP0000001, AVP0000002
  Existing EMP* users: grant org:operation_executive
  Existing MGR* users: grant org:regional_head

Revision ID: 0006_five_level_hierarchy
Revises: 0005_hierarchy_advance_requests
Create Date: 2026-05-21
"""
from typing import Sequence, Union
from datetime import datetime, timezone, timedelta

import bcrypt
import sqlalchemy as sa
from alembic import op


revision: str = "0006_five_level_hierarchy"
down_revision: Union[str, None] = "0005_employee_hierarchy"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NOW = datetime(2026, 5, 21, 9, 0, 0, tzinfo=timezone.utc)
_D30 = _NOW - timedelta(days=30)


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Clear existing hierarchy rows seeded in migration 0005
    # ------------------------------------------------------------------
    op.execute(sa.text("DELETE FROM shared.employee_hierarchy"))

    # ------------------------------------------------------------------
    # 2. Alter shared.employee_hierarchy
    #    Remove manager_id, add regional_head_id + avp_id
    # ------------------------------------------------------------------
    op.drop_index("ix_employee_hierarchy_manager", table_name="employee_hierarchy", schema="shared")
    op.drop_column("employee_hierarchy", "manager_id", schema="shared")

    op.add_column(
        "employee_hierarchy",
        sa.Column("regional_head_id", sa.String(20), nullable=True),
        schema="shared",
    )
    op.add_column(
        "employee_hierarchy",
        sa.Column("avp_id", sa.String(20), nullable=True),
        schema="shared",
    )
    op.create_foreign_key(
        "fk_emp_hierarchy_regional_head",
        "employee_hierarchy", "users",
        ["regional_head_id"], ["user_id"],
        source_schema="shared", referent_schema="shared",
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_emp_hierarchy_avp",
        "employee_hierarchy", "users",
        ["avp_id"], ["user_id"],
        source_schema="shared", referent_schema="shared",
        ondelete="SET NULL",
    )
    op.create_index("ix_employee_hierarchy_regional_head", "employee_hierarchy", ["regional_head_id"], schema="shared")
    op.create_index("ix_employee_hierarchy_avp", "employee_hierarchy", ["avp_id"], schema="shared")

    # ------------------------------------------------------------------
    # 3. New org roles
    # ------------------------------------------------------------------
    op.bulk_insert(
        sa.table(
            "roles",
            sa.column("module", sa.String),
            sa.column("role", sa.String),
            sa.column("description", sa.String),
            schema="shared",
        ),
        [
            {"module": "org", "role": "operation_executive", "description": "Level 1 requester — Operation Executive (East/West/North/South)"},
            {"module": "org", "role": "operation_manager",   "description": "Level 1 requester — Operation Manager (East/West/North/South)"},
            {"module": "org", "role": "supervisor",          "description": "Level 1 requester — Supervisor (East/West/North/South)"},
            {"module": "org", "role": "regional_head",       "description": "Level 2 approver — Regional Head (South/North/East/West)"},
            {"module": "org", "role": "avp_ops",             "description": "Level 3 approver — AVP Operations (West & South | North & East)"},
        ],
    )

    # ------------------------------------------------------------------
    # 4. New test users: 1 Operation Manager + 2 AVP users
    # ------------------------------------------------------------------
    _pwd = lambda p: bcrypt.hashpw(p.encode(), bcrypt.gensalt()).decode()

    new_users = [
        ("OM0000001",  "om_north@smart.com", _pwd("om1"),  "operation_manager"),
        ("AVP0000001", "avp_ws@smart.com",   _pwd("avp1"), "avp_ops"),
        ("AVP0000002", "avp_ne@smart.com",   _pwd("avp2"), "avp_ops"),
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
            {"user_id": uid, "email": email, "password_hash": phash, "is_active": True,
             "created_at": _NOW, "updated_at": _NOW}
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

    # Grant new role names to existing EMP & MGR users (keep old grants for backward compat)
    existing_grants = [
        ("EMP0000001", "org", "operation_executive"),
        ("EMP0000002", "org", "operation_executive"),
        ("EMP0000003", "org", "supervisor"),
        ("MGR0000001", "org", "regional_head"),
        ("MGR0000002", "org", "regional_head"),
    ]
    for uid, module, role in existing_grants:
        op.execute(
            sa.text(
                "INSERT INTO shared.user_roles (user_id, module, role) "
                "VALUES (:uid, :module, :role) "
                "ON CONFLICT (user_id, module, role) DO NOTHING"
            ).bindparams(uid=uid, module=module, role=role)
        )

    # ------------------------------------------------------------------
    # 5. Re-seed employee hierarchy (5-level structure)
    #
    #   VP0000001 (VP Operations — Level 4)
    #   ├── AVP0000002 (AVP North & East — Level 3)
    #   │   ├── MGR0000001 (Regional Head East/North — Level 2)
    #   │   │   ├── EMP0000001 (Op Executive, East)
    #   │   │   └── OM0000001  (Op Manager, North)
    #   └── AVP0000001 (AVP West & South — Level 3)
    #       └── MGR0000002 (Regional Head West/South — Level 2)
    #           ├── EMP0000002 (Op Executive, West)
    #           └── EMP0000003 (Supervisor, South)
    #
    #   AE0000001 sits outside the line hierarchy (org-wide finance role)
    # ------------------------------------------------------------------
    op.bulk_insert(
        sa.table(
            "employee_hierarchy",
            sa.column("employee_id", sa.String),
            sa.column("regional_head_id", sa.String),
            sa.column("avp_id", sa.String),
            sa.column("vp_id", sa.String),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
            schema="shared",
        ),
        [
            {"employee_id": "EMP0000001", "regional_head_id": "MGR0000001", "avp_id": "AVP0000002", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "EMP0000002", "regional_head_id": "MGR0000002", "avp_id": "AVP0000001", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "EMP0000003", "regional_head_id": "MGR0000002", "avp_id": "AVP0000001", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "OM0000001",  "regional_head_id": "MGR0000001", "avp_id": "AVP0000002", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "MGR0000001", "regional_head_id": None,         "avp_id": "AVP0000002", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "MGR0000002", "regional_head_id": None,         "avp_id": "AVP0000001", "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "AVP0000001", "regional_head_id": None,         "avp_id": None,          "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
            {"employee_id": "AVP0000002", "regional_head_id": None,         "avp_id": None,          "vp_id": "VP0000001", "created_at": _D30, "updated_at": _D30},
        ],
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM shared.employee_hierarchy"))

    # Remove new users (cascade kills user_roles)
    op.execute(
        sa.text("DELETE FROM shared.users WHERE user_id IN ('OM0000001','AVP0000001','AVP0000002')")
    )

    # Remove new role grants from existing users
    op.execute(
        sa.text(
            "DELETE FROM shared.user_roles WHERE (user_id,module,role) IN ("
            " ('EMP0000001','org','operation_executive'),"
            " ('EMP0000002','org','operation_executive'),"
            " ('EMP0000003','org','supervisor'),"
            " ('MGR0000001','org','regional_head'),"
            " ('MGR0000002','org','regional_head')"
            ")"
        )
    )

    # Remove new roles
    op.execute(
        sa.text(
            "DELETE FROM shared.roles WHERE module='org' AND role IN "
            "('operation_executive','operation_manager','supervisor','regional_head','avp_ops')"
        )
    )

    # Revert employee_hierarchy columns
    op.drop_index("ix_employee_hierarchy_avp",           table_name="employee_hierarchy", schema="shared")
    op.drop_index("ix_employee_hierarchy_regional_head", table_name="employee_hierarchy", schema="shared")
    op.drop_constraint("fk_emp_hierarchy_avp",           "employee_hierarchy", schema="shared", type_="foreignkey")
    op.drop_constraint("fk_emp_hierarchy_regional_head", "employee_hierarchy", schema="shared", type_="foreignkey")

    op.drop_column("employee_hierarchy", "avp_id",           schema="shared")
    op.drop_column("employee_hierarchy", "regional_head_id", schema="shared")

    op.add_column(
        "employee_hierarchy",
        sa.Column("manager_id", sa.String(20), sa.ForeignKey("shared.users.user_id", ondelete="SET NULL"), nullable=True),
        schema="shared",
    )
    op.create_index("ix_employee_hierarchy_manager", "employee_hierarchy", ["manager_id"], schema="shared")
