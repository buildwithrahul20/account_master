"""Create asset_categories and fixed_assets tables in account_master schema.

Revision ID: 0009_fixed_assets_and_asset_categories
Revises: 0008_dr_cr_rename
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0009_fixed_assets"
down_revision: Union[str, None] = "0008_dr_cr_rename"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # asset_categories                                                      #
    # ------------------------------------------------------------------ #
    op.create_table(
        "asset_categories",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("depreciation_rate", sa.Numeric(5, 2), nullable=False),
        sa.Column("depreciation_method", sa.String(10), nullable=False),
        sa.Column("useful_life_years", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["account_master.accounts.id"],
            name="fk_asset_categories_account_id",
        ),
        sa.CheckConstraint(
            "depreciation_method IN ('WDV', 'SLM')",
            name="ck_asset_categories_dep_method",
        ),
        sa.PrimaryKeyConstraint("id"),
        schema="account_master",
    )

    # ------------------------------------------------------------------ #
    # fixed_assets                                                          #
    # ------------------------------------------------------------------ #
    op.create_table(
        "fixed_assets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "entry_uuid",
            sa.UUID(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("asset_category_id", sa.Integer(), nullable=False),
        sa.Column("journal_entry_id", sa.Integer(), nullable=False),
        sa.Column("ledger_entry_id", sa.Integer(), nullable=False),
        sa.Column("asset_tag", sa.String(50), nullable=True),
        sa.Column("asset_status", sa.String(20), server_default="ACTIVE", nullable=False),
        sa.Column("vendor_name", sa.String(150), nullable=True),
        sa.Column("customer_id", sa.Integer(), nullable=True),
        sa.Column("site_id", sa.Integer(), nullable=True),
        sa.Column("cost_center_id", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(50), nullable=True),
        sa.Column(
            "purchase_value",
            sa.Numeric(15, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "accumulated_dep",
            sa.Numeric(15, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "net_book_value",
            sa.Numeric(15, 2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "data_completeness",
            sa.String(10),
            server_default="PARTIAL",
            nullable=False,
        ),
        sa.Column("is_reversed", sa.Boolean(), server_default=sa.text("FALSE"), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["account_master.accounts.id"],
            name="fk_fixed_assets_account_id",
        ),
        sa.ForeignKeyConstraint(
            ["asset_category_id"],
            ["account_master.asset_categories.id"],
            name="fk_fixed_assets_asset_category_id",
        ),
        sa.ForeignKeyConstraint(
            ["journal_entry_id"],
            ["account_master.journal_entries.id"],
            name="fk_fixed_assets_journal_entry_id",
        ),
        sa.ForeignKeyConstraint(
            ["ledger_entry_id"],
            ["account_master.ledger_entries.id"],
            name="fk_fixed_assets_ledger_entry_id",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["account_master.sub_ledgers.id"],
            name="fk_fixed_assets_customer_id",
        ),
        sa.ForeignKeyConstraint(
            ["site_id"],
            ["account_master.sites.id"],
            name="fk_fixed_assets_site_id",
        ),
        sa.ForeignKeyConstraint(
            ["cost_center_id"],
            ["account_master.cost_centers.id"],
            name="fk_fixed_assets_cost_center_id",
        ),
        sa.CheckConstraint(
            "asset_status IN ('ACTIVE', 'DISPOSED', 'SOLD', 'SCRAPPED')",
            name="ck_fixed_assets_status",
        ),
        sa.CheckConstraint(
            "data_completeness IN ('PARTIAL', 'FULL')",
            name="ck_fixed_assets_data_completeness",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("entry_uuid", name="uq_fixed_assets_entry_uuid"),
        schema="account_master",
    )

    # ------------------------------------------------------------------ #
    # Seed asset_categories                                                 #
    # ------------------------------------------------------------------ #
    op.execute(
        sa.text(
            """
            INSERT INTO account_master.asset_categories
                (id, account_id, depreciation_rate, depreciation_method, useful_life_years)
            VALUES
                (1,  8,  40.00, 'WDV', NULL),
                (2,  9,  10.00, 'SLM', 10),
                (3,  10, 15.00, 'WDV', NULL),
                (4,  11, 60.00, 'WDV', NULL),
                (5,  12, 15.00, 'WDV', NULL)
            ON CONFLICT (id) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.drop_table("fixed_assets", schema="account_master")
    op.drop_table("asset_categories", schema="account_master")
