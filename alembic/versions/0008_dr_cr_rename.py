"""Rename DEBIT/CREDIT to DR/CR in entry_type and balance_type columns.

Affects:
  account_master.journal_entry_lines.entry_type
  account_master.ledger_entries.entry_type
  account_master.account_opening_balances.balance_type

Revision ID: 0008_dr_cr_rename
Revises: 0007_accounts_master_schema
Create Date: 2026-05-24
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0008_dr_cr_rename"
down_revision: Union[str, None] = "0007_accounts_master_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # journal_entry_lines.entry_type                                       #
    # ------------------------------------------------------------------ #
    op.drop_constraint(
        "ck_acm_journal_entry_lines_type",
        table_name="journal_entry_lines",
        schema="account_master",
    )
    op.execute(
        sa.text(
            "UPDATE account_master.journal_entry_lines "
            "SET entry_type = CASE entry_type "
            "  WHEN 'DEBIT'  THEN 'DR' "
            "  WHEN 'CREDIT' THEN 'CR' "
            "END "
            "WHERE entry_type IN ('DEBIT', 'CREDIT')"
        )
    )
    op.create_check_constraint(
        "ck_acm_journal_entry_lines_type",
        table_name="journal_entry_lines",
        condition="entry_type IN ('DR','CR')",
        schema="account_master",
    )

    # ------------------------------------------------------------------ #
    # ledger_entries.entry_type                                            #
    # ------------------------------------------------------------------ #
    op.drop_constraint(
        "ck_acm_ledger_entries_type",
        table_name="ledger_entries",
        schema="account_master",
    )
    op.execute(
        sa.text(
            "UPDATE account_master.ledger_entries "
            "SET entry_type = CASE entry_type "
            "  WHEN 'DEBIT'  THEN 'DR' "
            "  WHEN 'CREDIT' THEN 'CR' "
            "END "
            "WHERE entry_type IN ('DEBIT', 'CREDIT')"
        )
    )
    op.create_check_constraint(
        "ck_acm_ledger_entries_type",
        table_name="ledger_entries",
        condition="entry_type IN ('DR','CR')",
        schema="account_master",
    )

    # ------------------------------------------------------------------ #
    # account_opening_balances.balance_type                                #
    # ------------------------------------------------------------------ #
    op.drop_constraint(
        "ck_acm_opening_balances_type",
        table_name="account_opening_balances",
        schema="account_master",
    )
    op.execute(
        sa.text(
            "UPDATE account_master.account_opening_balances "
            "SET balance_type = CASE balance_type "
            "  WHEN 'DEBIT'  THEN 'DR' "
            "  WHEN 'CREDIT' THEN 'CR' "
            "END "
            "WHERE balance_type IN ('DEBIT', 'CREDIT')"
        )
    )
    op.create_check_constraint(
        "ck_acm_opening_balances_type",
        table_name="account_opening_balances",
        condition="balance_type IN ('DR','CR')",
        schema="account_master",
    )


def downgrade() -> None:
    # ------------------------------------------------------------------ #
    # account_opening_balances.balance_type                                #
    # ------------------------------------------------------------------ #
    op.drop_constraint(
        "ck_acm_opening_balances_type",
        table_name="account_opening_balances",
        schema="account_master",
    )
    op.execute(
        sa.text(
            "UPDATE account_master.account_opening_balances "
            "SET balance_type = CASE balance_type "
            "  WHEN 'DR' THEN 'DEBIT' "
            "  WHEN 'CR' THEN 'CREDIT' "
            "END "
            "WHERE balance_type IN ('DR', 'CR')"
        )
    )
    op.create_check_constraint(
        "ck_acm_opening_balances_type",
        table_name="account_opening_balances",
        condition="balance_type IN ('DEBIT','CREDIT')",
        schema="account_master",
    )

    # ------------------------------------------------------------------ #
    # ledger_entries.entry_type                                            #
    # ------------------------------------------------------------------ #
    op.drop_constraint(
        "ck_acm_ledger_entries_type",
        table_name="ledger_entries",
        schema="account_master",
    )
    op.execute(
        sa.text(
            "UPDATE account_master.ledger_entries "
            "SET entry_type = CASE entry_type "
            "  WHEN 'DR' THEN 'DEBIT' "
            "  WHEN 'CR' THEN 'CREDIT' "
            "END "
            "WHERE entry_type IN ('DR', 'CR')"
        )
    )
    op.create_check_constraint(
        "ck_acm_ledger_entries_type",
        table_name="ledger_entries",
        condition="entry_type IN ('DEBIT','CREDIT')",
        schema="account_master",
    )

    # ------------------------------------------------------------------ #
    # journal_entry_lines.entry_type                                       #
    # ------------------------------------------------------------------ #
    op.drop_constraint(
        "ck_acm_journal_entry_lines_type",
        table_name="journal_entry_lines",
        schema="account_master",
    )
    op.execute(
        sa.text(
            "UPDATE account_master.journal_entry_lines "
            "SET entry_type = CASE entry_type "
            "  WHEN 'DR' THEN 'DEBIT' "
            "  WHEN 'CR' THEN 'CREDIT' "
            "END "
            "WHERE entry_type IN ('DR', 'CR')"
        )
    )
    op.create_check_constraint(
        "ck_acm_journal_entry_lines_type",
        table_name="journal_entry_lines",
        condition="entry_type IN ('DEBIT','CREDIT')",
        schema="account_master",
    )
