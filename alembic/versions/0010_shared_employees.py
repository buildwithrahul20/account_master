"""Create shared.employees table.

Revision ID: 0010_shared_employees
Revises: 0009_fixed_assets
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0010_shared_employees"
down_revision: Union[str, None] = "0009_fixed_assets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "employees",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("employee_code", sa.String(20), nullable=False),

        # Basic Info
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("profile_photo_url", sa.String(500), nullable=True),

        # HR Info
        sa.Column("department", sa.String(100), nullable=True),
        sa.Column("designation", sa.String(100), nullable=True),
        sa.Column(
            "employment_type",
            sa.String(20),
            server_default="FULL_TIME",
            nullable=False,
        ),

        # Joining & Exit
        sa.Column("joining_date", sa.Date(), nullable=False),
        sa.Column("exit_date", sa.Date(), nullable=True),

        # Salary
        sa.Column(
            "basic_salary",
            sa.Numeric(15, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("bank_account_no", sa.String(50), nullable=True),
        sa.Column("bank_name", sa.String(100), nullable=True),
        sa.Column("ifsc_code", sa.String(20), nullable=True),

        # Location
        sa.Column("cost_center_id", sa.Integer(), nullable=True),
        sa.Column("site_id", sa.Integer(), nullable=True),
        sa.Column("branch_id", sa.Integer(), nullable=True),

        # Status
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("TRUE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),

        # Constraints
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("employee_code", name="uq_employees_employee_code"),
        sa.UniqueConstraint("email", name="uq_employees_email"),
        sa.CheckConstraint(
            "employment_type IN ('FULL_TIME', 'PART_TIME', 'CONTRACT', 'INTERN')",
            name="ck_employees_employment_type",
        ),
        sa.ForeignKeyConstraint(
            ["cost_center_id"],
            ["account_master.cost_centers.id"],
            name="fk_employees_cost_center_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["site_id"],
            ["account_master.sites.id"],
            name="fk_employees_site_id",
            ondelete="RESTRICT",
        ),
        schema="shared",
    )

    op.create_index(
        "ix_employees_employee_code", "employees", ["employee_code"], schema="shared"
    )
    op.create_index(
        "ix_employees_email", "employees", ["email"], schema="shared"
    )
    op.create_index(
        "ix_employees_cost_center", "employees", ["cost_center_id"], schema="shared"
    )
    op.create_index(
        "ix_employees_is_active", "employees", ["is_active"], schema="shared"
    )

    # ------------------------------------------------------------------ #
    # Seed employees                                                        #
    # ------------------------------------------------------------------ #
    op.execute(
        sa.text(
            """
            INSERT INTO shared.employees (
                id, employee_code, first_name, last_name, email, phone,
                department, designation, employment_type,
                joining_date, exit_date,
                basic_salary, bank_account_no, bank_name, ifsc_code,
                cost_center_id, site_id, branch_id,
                is_active
            ) VALUES
                (1, 'EMP0000001', 'Rahul',  'Sharma', 'rahul@company.com',  '9876543210', 'Operations', 'Supervisor',   'FULL_TIME', '2022-04-01', NULL, 35000.00, '1234567890', 'HDFC Bank', 'HDFC0001234', 1, 1, 1, TRUE),
                (2, 'EMP0000002', 'Priya',  'Mehta',  'priya@company.com',  '9876543211', 'Operations', 'Executive',    'FULL_TIME', '2022-06-01', NULL, 28000.00, '1234567891', 'SBI',       'SBIN0001234', 1, 1, 1, TRUE),
                (3, 'EMP0000003', 'Rajesh', 'Kumar',  'rajesh@company.com', '9876543212', 'Operations', 'Team Lead',    'FULL_TIME', '2021-01-15', NULL, 42000.00, '1234567892', 'HDFC Bank', 'HDFC0001235', 1, 2, 1, TRUE),
                (4, 'EMP0000004', 'Sneha',  'Patil',  'sneha@company.com',  '9876543213', 'HR',         'HR Executive', 'FULL_TIME', '2023-03-01', NULL, 30000.00, '1234567893', 'ICICI',     'ICIC0001234', 2, 3, 2, TRUE),
                (5, 'EMP0000005', 'Amit',   'Verma',  'amit@company.com',   '9876543214', 'Finance',    'Accountant',   'FULL_TIME', '2020-07-01', NULL, 38000.00, '1234567894', 'SBI',       'SBIN0001235', 1, 1, 1, FALSE)
            ON CONFLICT (id) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.drop_index("ix_employees_is_active", table_name="employees", schema="shared")
    op.drop_index("ix_employees_cost_center", table_name="employees", schema="shared")
    op.drop_index("ix_employees_email", table_name="employees", schema="shared")
    op.drop_index("ix_employees_employee_code", table_name="employees", schema="shared")
    op.drop_table("employees", schema="shared")
