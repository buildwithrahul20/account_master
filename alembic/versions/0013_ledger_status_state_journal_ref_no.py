"""Add status/state to ledger_entries; add ref_no to journal_entries.

ledger_entries:
  - status  VARCHAR(20) NOT NULL DEFAULT 'POSTED'  (POSTED | RECONCILED)
  - state   VARCHAR(50) NULL                        (e.g. MH, DL, KA)

journal_entries:
  - ref_no  VARCHAR(100) NULL                       (bank UTR / NEFT ref, separate from source_ref_no)

Revision ID: 0013_ledger_status_state_journal_ref_no
Revises: 0012_fix_sub_ledger_id1
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013_ledger_status_ref_no"
down_revision: Union[str, None] = "0012_fix_sub_ledger_id1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── ledger_entries ────────────────────────────────────────────────────────
    op.add_column(
        "ledger_entries",
        sa.Column("status", sa.String(20), nullable=False, server_default="POSTED"),
        schema="account_master",
    )
    op.add_column(
        "ledger_entries",
        sa.Column("state", sa.String(50), nullable=True),
        schema="account_master",
    )
    op.create_check_constraint(
        "ck_acm_ledger_entries_status",
        "ledger_entries",
        "status IN ('POSTED','RECONCILED')",
        schema="account_master",
    )
    op.create_index(
        "ix_acm_ledger_entries_status",
        "ledger_entries",
        ["status"],
        schema="account_master",
    )

    # ── journal_entries ───────────────────────────────────────────────────────
    op.add_column(
        "journal_entries",
        sa.Column("ref_no", sa.String(100), nullable=True),
        schema="account_master",
    )
    op.create_index(
        "ix_acm_journal_entries_ref_no",
        "journal_entries",
        ["ref_no"],
        schema="account_master",
    )


def downgrade() -> None:
    # ── journal_entries ───────────────────────────────────────────────────────
    op.drop_index("ix_acm_journal_entries_ref_no", table_name="journal_entries", schema="account_master")
    op.drop_column("journal_entries", "ref_no", schema="account_master")

    # ── ledger_entries ────────────────────────────────────────────────────────
    op.drop_index("ix_acm_ledger_entries_status", table_name="ledger_entries", schema="account_master")
    op.drop_constraint("ck_acm_ledger_entries_status", "ledger_entries", schema="account_master", type_="check")
    op.drop_column("ledger_entries", "state", schema="account_master")
    op.drop_column("ledger_entries", "status", schema="account_master")
