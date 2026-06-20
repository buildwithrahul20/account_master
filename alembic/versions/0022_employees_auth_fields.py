"""Add username, password, region to shared.employees and seed auth users.

Revision ID: 0022_employees_auth_fields
Revises: 0021_sub_ledger_entity_id
Create Date: 2026-06-04
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022_employees_auth_fields"
down_revision: Union[str, None] = "0021_sub_ledger_entity_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# bcrypt hash of "Test@123"  (rounds=12)
_PWD = "$2b$12$Kuar52lxuVwHRkWorSuJKOyoOYJhaeV7bZfQGhsPQm9yB.A/XI26G"


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # New columns                                                          #
    # ------------------------------------------------------------------ #
    op.add_column(
        "employees",
        sa.Column("username", sa.String(255), nullable=True),
        schema="shared",
    )
    op.add_column(
        "employees",
        sa.Column("password", sa.String(255), nullable=True),
        schema="shared",
    )
    op.add_column(
        "employees",
        sa.Column("region", sa.String(50), nullable=True),
        schema="shared",
    )

    op.create_unique_constraint(
        "uq_employees_username", "employees", ["username"], schema="shared"
    )
    op.create_index(
        "ix_employees_username", "employees", ["username"], schema="shared"
    )

    # Sync the sequence — original seed used explicit IDs so the sequence
    # was never advanced; without this the auto-increment collides on id=1.
    op.execute(
        sa.text(
            "SELECT setval("
            "pg_get_serial_sequence('shared.employees', 'id'),"
            "(SELECT MAX(id) FROM shared.employees)"
            ")"
        )
    )

    # ------------------------------------------------------------------ #
    # Seed auth users                                                      #
    # ------------------------------------------------------------------ #
    # Approval hierarchy:
    #   L1 — Requesters      : Operation Executive / Manager / Supervisor
    #   L2 — Regional Head
    #   L3 — AVP Operations
    #   L4 — VP Operations
    #   L5 — Account Executive  (final approval + payment)
    op.execute(
        sa.text(
            f"""
            INSERT INTO shared.employees (
                employee_code, first_name, last_name,
                email, phone,
                department, designation, employment_type,
                joining_date,
                basic_salary,
                is_active,
                username, password, region
            ) VALUES
                -- Level 1 — Operation Executives
                ('EMP0000006', 'Arjun',   'Singh',     'arjun.singh@company.com',    '9810001001', 'Operations', 'Operation Executive', 'FULL_TIME', '2024-01-15', 32000.00, TRUE,  'oe.north@erp.local',  '{_PWD}', 'North'),
                ('EMP0000007', 'Kavya',   'Reddy',     'kavya.reddy@company.com',    '9810001002', 'Operations', 'Operation Executive', 'FULL_TIME', '2024-01-15', 32000.00, TRUE,  'oe.south@erp.local',  '{_PWD}', 'South'),

                -- Level 2 — Regional Heads
                ('EMP0000008', 'Suresh',  'Nair',      'suresh.nair@company.com',    '9810001003', 'Operations', 'Regional Head',       'FULL_TIME', '2023-04-01', 55000.00, TRUE,  'rh.north@erp.local',  '{_PWD}', 'North'),
                ('EMP0000009', 'Deepa',   'Krishnan',  'deepa.krishnan@company.com', '9810001004', 'Operations', 'Regional Head',       'FULL_TIME', '2023-04-01', 55000.00, TRUE,  'rh.south@erp.local',  '{_PWD}', 'South'),

                -- Level 3 — AVP Operations
                ('EMP0000010', 'Vikram',  'Joshi',     'vikram.joshi@company.com',   '9810001005', 'Operations', 'AVP Operations',      'FULL_TIME', '2022-07-01', 85000.00, TRUE,  'avp.ne@erp.local',    '{_PWD}', 'North & East'),
                ('EMP0000011', 'Meena',   'Pillai',    'meena.pillai@company.com',   '9810001006', 'Operations', 'AVP Operations',      'FULL_TIME', '2022-07-01', 85000.00, TRUE,  'avp.ws@erp.local',    '{_PWD}', 'West & South'),

                -- Level 4 — VP Operations
                ('EMP0000012', 'Anil',    'Gupta',     'anil.gupta@company.com',     '9810001007', 'Operations', 'VP Operations',       'FULL_TIME', '2021-01-01', 120000.00, TRUE, 'vp.ops@erp.local',    '{_PWD}', 'All'),

                -- Level 5 — Account Executive (final approval + payment)
                ('EMP0000013', 'Neha',    'Saxena',    'neha.saxena@company.com',    '9810001008', 'Accounts',   'Account Executive',   'FULL_TIME', '2021-06-01', 95000.00, TRUE,  'ae@erp.local',        '{_PWD}', 'All'),

                -- Supporting roles
                ('EMP0000014', 'Rohit',   'Desai',     'rohit.desai@company.com',    '9810001009', 'Operations', 'Branch Manager',      'FULL_TIME', '2023-01-01', 60000.00, TRUE,  'bm@erp.local',        '{_PWD}', 'West'),
                ('EMP0000015', 'Sunita',  'Iyer',      'sunita.iyer@company.com',    '9810001010', 'Finance',    'Finance Head',        'FULL_TIME', '2020-04-01', 110000.00, TRUE, 'fh@erp.local',        '{_PWD}', 'All')

            ON CONFLICT (employee_code) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            DELETE FROM shared.employees
            WHERE employee_code IN (
                'EMP0000006','EMP0000007','EMP0000008','EMP0000009','EMP0000010',
                'EMP0000011','EMP0000012','EMP0000013','EMP0000014','EMP0000015'
            )
            """
        )
    )

    op.drop_index("ix_employees_username", table_name="employees", schema="shared")
    op.drop_constraint("uq_employees_username", "employees", schema="shared")
    op.drop_column("employees", "region", schema="shared")
    op.drop_column("employees", "password", schema="shared")
    op.drop_column("employees", "username", schema="shared")
