"""Read-only views of erp_accounts' Non-PO claim tables (schema `accounts`), used to enrich the
Non-PO ledgers (X2003001 expense / L2001003 liability) with claim metadata.

erp_accounts owns these tables and their migrations. They are declared on their own MetaData,
not on app.database.Base, so this app's alembic autogenerate never sees them, and only the
columns the ledgers read are listed.

Links from the ledger side:
  journal_entries.source_ref_no = non_po_expense_claims.claim_no   (EV, and later payment vouchers)
  journal_entries.id            = non_po_expense_vouchers.journal_entry_id   (the EV the AM posted)
"""
from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table
from sqlalchemy.dialects.postgresql import UUID

_metadata = MetaData(schema="accounts")

non_po_claims = Table(
    "non_po_expense_claims",
    _metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("claim_no", String(20)),
    Column("expense_type_id", UUID(as_uuid=True)),
    Column("site_name", String(255)),
    Column("site_state", String(100)),
    Column("cost_center_id", Integer),
    Column("billable", Boolean),
    Column("client_id", String(50)),
    Column("client_name", String(255)),
    Column("account_holder_name", String(150)),
    Column("is_deleted", Boolean),
)

non_po_expense_types = Table(
    "non_po_expense_types",
    _metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("name", String(150)),
)

non_po_vouchers = Table(
    "non_po_expense_vouchers",
    _metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("claim_id", UUID(as_uuid=True)),
    Column("journal_entry_id", Integer),
    Column("posted_by_name", String(255)),
    Column("is_deleted", Boolean),
)

non_po_attachments = Table(
    "non_po_expense_attachments",
    _metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("claim_id", UUID(as_uuid=True)),
    Column("is_deleted", Boolean),
)

# erp_accounts users: journal_entries.approved_by points here (FK added in migration 0024).
erp_users = Table(
    "users",
    _metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("full_name", String(255)),
    Column("role", String(50)),
)
