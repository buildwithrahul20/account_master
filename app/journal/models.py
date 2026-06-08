from datetime import date, datetime
from decimal import Decimal

import uuid

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey,
    Index, Integer, Numeric, String, Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.shared.timezone import IST


class JournalEntry(Base):
    """Transaction header — replaces account_master.vouchers.

    Lifecycle: DRAFT → SUBMITTED → APPROVED → POSTED
    source_module / source_ref_no links back to originating service record.
    """
    __tablename__ = "journal_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    voucher_number: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    voucher_type: Mapped[str] = mapped_column(String(30), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    narration: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    financial_year_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.financial_years.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cost_center_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.cost_centers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    site_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sites.id", ondelete="SET NULL"),
        nullable=True,
    )
    customer_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sub_ledgers.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_module: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_ref_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ref_no: Mapped[str | None] = mapped_column(String(100), nullable=True)  # bank UTR / NEFT ref
    is_reversal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reversed_entry_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.users.id", ondelete="SET NULL"),
        nullable=True,
    )
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(IST)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(IST),
        onupdate=lambda: datetime.now(IST),
    )

    __table_args__ = (
        CheckConstraint(
            "voucher_type IN ('JOURNAL_VOUCHER','PAYMENT_VOUCHER','PURCHASE_VOUCHER','SALES_VOUCHER','RECEIPT_VOUCHER')",
            name="ck_acm_journal_entries_type",
        ),
        CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','APPROVED','POSTED')",
            name="ck_acm_journal_entries_status",
        ),
        Index("ix_acm_journal_entries_status", "status"),
        Index("ix_acm_journal_entries_date", "date"),
        Index("ix_acm_journal_entries_fy_cc", "financial_year_id", "cost_center_id"),
        Index("ix_acm_journal_entries_source", "source_module", "source_ref_no"),
        Index("ix_acm_journal_entries_ref_no", "ref_no"),
        {"schema": "account_master"},
    )


class JournalEntryLine(Base):
    """Debit or credit line for a journal entry.

    Each line hits exactly one account (and optionally one sub-ledger).
    Exactly one of debit_amount / credit_amount must be > 0 (XOR constraint).
    """
    __tablename__ = "journal_entry_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    journal_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sub_ledger_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sub_ledgers.id", ondelete="SET NULL"),
        nullable=True,
    )
    entry_type: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    narration: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(IST)
    )

    __table_args__ = (
        CheckConstraint(
            "entry_type IN ('DR','CR')",
            name="ck_acm_journal_entry_lines_type",
        ),
        CheckConstraint("amount > 0", name="ck_acm_journal_entry_lines_amount"),
        Index("ix_acm_journal_entry_lines_entry", "journal_entry_id"),
        Index("ix_acm_journal_entry_lines_account", "account_id"),
        {"schema": "account_master"},
    )


class LedgerEntry(Base):
    """Per-account running ledger — one row per journal line per account.

    running_balance is computed at post time and stored for fast balance lookups.
    counterparty_account_id is the other side of the transaction (informational).
    """
    __tablename__ = "ledger_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sub_ledger_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sub_ledgers.id", ondelete="SET NULL"),
        nullable=True,
    )
    journal_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    journal_line_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entry_lines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    counterparty_account_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    entry_type: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    running_balance: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="POSTED")  # POSTED | RECONCILED
    state: Mapped[str | None] = mapped_column(String(50), nullable=True)              # e.g. MH, DL, KA
    financial_year_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.financial_years.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(IST)
    )

    __table_args__ = (
        CheckConstraint(
            "entry_type IN ('DR','CR')",
            name="ck_acm_ledger_entries_type",
        ),
        CheckConstraint(
            "status IN ('POSTED','RECONCILED')",
            name="ck_acm_ledger_entries_status",
        ),
        Index("ix_acm_ledger_entries_account_date", "account_id", "date"),
        Index("ix_acm_ledger_entries_sub_ledger", "sub_ledger_id"),
        Index("ix_acm_ledger_entries_journal", "journal_entry_id"),
        Index("ix_acm_ledger_entries_fy", "financial_year_id"),
        Index("ix_acm_ledger_entries_status", "status"),
        {"schema": "account_master"},
    )


class JournalAttachment(Base):
    """Supporting document attached to a journal entry."""
    __tablename__ = "journal_attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    journal_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_url: Mapped[str] = mapped_column(String(500), nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(IST)
    )

    __table_args__ = (
        Index("ix_acm_journal_attachments_entry", "journal_entry_id"),
        {"schema": "account_master"},
    )
