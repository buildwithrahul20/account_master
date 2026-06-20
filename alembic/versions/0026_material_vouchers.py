"""Add vendors, invoices, and invoice_items tables in shared schema.

Revision ID: 0026_material_vouchers
Revises: 0025_seed_full_coa
Create Date: 2026-06-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0026_material_vouchers"
down_revision: Union[str, None] = "0025_seed_full_coa"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "vendors",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("vendor_number", sa.String(10), nullable=False),
        sa.Column("vendor_name", sa.String(255), nullable=False),
        sa.Column("gst_number", sa.String(20), nullable=True),
        sa.Column("pan_number", sa.String(20), nullable=True),
        sa.Column("vendor_gl_code", sa.String(100), nullable=False),
        sa.Column(
            "parent_gl_code",
            sa.String(20),
            nullable=True,
            server_default=sa.text("'L2005'"),
        ),
        sa.Column(
            "sub_parent_gl_code",
            sa.String(20),
            nullable=True,
            server_default=sa.text("'L2005002'"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("vendor_number", name="uq_shared_vendors_vendor_number"),
        sa.UniqueConstraint("vendor_gl_code", name="uq_shared_vendors_vendor_gl_code"),
        schema="shared",
    )

    op.create_table(
        "invoices",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("invoice_number", sa.String(50), nullable=False),
        sa.Column("invoice_type", sa.String(30), nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("vendor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "subtotal",
            sa.Numeric(15, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "cgst_amount",
            sa.Numeric(15, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "sgst_amount",
            sa.Numeric(15, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "igst_amount",
            sa.Numeric(15, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "total_amount",
            sa.Numeric(15, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
        ),
        sa.Column(
            "payment_status",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("invoice_number", name="uq_shared_invoices_invoice_number"),
        schema="shared",
    )

    op.create_table(
        "invoice_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("item_code", sa.String(50), nullable=True),
        sa.Column("item_name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "quantity",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("unit", sa.String(20), nullable=True),
        sa.Column(
            "unit_price",
            sa.Numeric(15, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "tax_percent",
            sa.Numeric(5, 2),
            nullable=True,
            server_default=sa.text("0"),
        ),
        sa.Column("line_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(),
            server_default=sa.text("NOW()"),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["shared.invoices.id"],
            name="fk_invoice_items_invoice_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        schema="shared",
    )

    op.create_index(
        "ix_shared_vendors_vendor_number",
        "vendors",
        ["vendor_number"],
        schema="shared",
    )
    op.create_index(
        "ix_shared_vendors_vendor_gl_code",
        "vendors",
        ["vendor_gl_code"],
        schema="shared",
    )
    op.create_index(
        "ix_shared_invoices_vendor_id",
        "invoices",
        ["vendor_id"],
        schema="shared",
    )
    op.create_index(
        "ix_shared_invoices_invoice_type",
        "invoices",
        ["invoice_type"],
        schema="shared",
    )
    op.create_index(
        "ix_shared_invoices_status",
        "invoices",
        ["status"],
        schema="shared",
    )
    op.create_index(
        "ix_shared_invoice_items_invoice_id",
        "invoice_items",
        ["invoice_id"],
        schema="shared",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_shared_invoice_items_invoice_id",
        table_name="invoice_items",
        schema="shared",
    )
    op.drop_index(
        "ix_shared_invoices_status",
        table_name="invoices",
        schema="shared",
    )
    op.drop_index(
        "ix_shared_invoices_invoice_type",
        table_name="invoices",
        schema="shared",
    )
    op.drop_index(
        "ix_shared_invoices_vendor_id",
        table_name="invoices",
        schema="shared",
    )
    op.drop_index(
        "ix_shared_vendors_vendor_gl_code",
        table_name="vendors",
        schema="shared",
    )
    op.drop_index(
        "ix_shared_vendors_vendor_number",
        table_name="vendors",
        schema="shared",
    )
    op.drop_table("invoice_items", schema="shared")
    op.drop_table("invoices", schema="shared")
    op.drop_table("vendors", schema="shared")
