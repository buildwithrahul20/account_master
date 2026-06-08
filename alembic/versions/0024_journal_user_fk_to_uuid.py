"""Retype journal_attachments.uploaded_by varchar → UUID; add public.users FKs on all three user columns.

journal_entries.created_by and approved_by are already UUID in the DB (no FKs).
journal_attachments.uploaded_by is still varchar(20) and also has no FK.

Revision ID: 0024_journal_user_fk_to_uuid
Revises: 0023_bank_current_balance
Create Date: 2026-06-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024_journal_user_fk_to_uuid"
down_revision: Union[str, None] = "0023_bank_current_balance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── journal_attachments: retype uploaded_by varchar→uuid ─────────────────
    op.alter_column(
        "journal_attachments",
        "uploaded_by",
        type_=postgresql.UUID(as_uuid=True),
        postgresql_using="uploaded_by::uuid",
        schema="account_master",
    )

    # ── add FKs to public.users for all three user columns ───────────────────
    # NOT VALID skips scanning existing rows — enforces constraint on new writes only.
    # Run VALIDATE CONSTRAINT after reconciling any orphan UUIDs in dev/prod data.
    op.create_foreign_key(
        "journal_entries_created_by_fkey",
        "journal_entries",
        "users",
        ["created_by"],
        ["id"],
        source_schema="account_master",
        referent_schema="accounts",
        ondelete="RESTRICT",
        postgresql_not_valid=True,
    )
    op.create_foreign_key(
        "journal_entries_approved_by_fkey",
        "journal_entries",
        "users",
        ["approved_by"],
        ["id"],
        source_schema="account_master",
        referent_schema="accounts",
        ondelete="SET NULL",
        postgresql_not_valid=True,
    )
    op.create_foreign_key(
        "journal_attachments_uploaded_by_fkey",
        "journal_attachments",
        "users",
        ["uploaded_by"],
        ["id"],
        source_schema="account_master",
        referent_schema="accounts",
        ondelete="RESTRICT",
        postgresql_not_valid=True,
    )


def downgrade() -> None:
    op.drop_constraint(
        "journal_attachments_uploaded_by_fkey",
        "journal_attachments",
        schema="account_master",
        type_="foreignkey",
    )
    op.drop_constraint(
        "journal_entries_approved_by_fkey",
        "journal_entries",
        schema="account_master",
        type_="foreignkey",
    )
    op.drop_constraint(
        "journal_entries_created_by_fkey",
        "journal_entries",
        schema="account_master",
        type_="foreignkey",
    )

    op.alter_column(
        "journal_attachments",
        "uploaded_by",
        type_=sa.String(20),
        postgresql_using="uploaded_by::text",
        schema="account_master",
    )
