from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer,
    Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.shared.timezone import IST


class AssetCategory(Base):
    """Depreciation policy for a fixed-asset GL account.

    One row per leaf account (e.g. A1001 Computers → 40% WDV).
    Seeds are inserted by migration 0009_fixed_assets.
    """
    __tablename__ = "asset_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    depreciation_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    depreciation_method: Mapped[str] = mapped_column(String(10), nullable=False)
    useful_life_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True, default=lambda: datetime.now(IST)
    )

    __table_args__ = (
        CheckConstraint(
            "depreciation_method IN ('WDV', 'SLM')",
            name="ck_asset_categories_dep_method",
        ),
        Index("ix_acm_asset_categories_account_id", "account_id"),
        {"schema": "account_master"},
    )


class FixedAsset(Base):
    """Individual fixed-asset record linked to a journal entry and ledger entry.

    asset_status drives active/disposed/sold/scrapped lifecycle.
    accumulated_dep and net_book_value are updated by the depreciation run job.
    is_reversed=True marks entries cancelled by a reversal journal.
    """
    __tablename__ = "fixed_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, unique=True
    )
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    asset_category_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.asset_categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    journal_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ledger_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.ledger_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    asset_tag: Mapped[str | None] = mapped_column(String(50), nullable=True)
    asset_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="ACTIVE"
    )
    vendor_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    customer_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sub_ledgers.id", ondelete="SET NULL"),
        nullable=True,
    )
    site_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sites.id", ondelete="SET NULL"),
        nullable=True,
    )
    cost_center_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.cost_centers.id", ondelete="SET NULL"),
        nullable=True,
    )
    state: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Detail-view metadata. Populated by the posting side; null until then.
    serial_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    warranty: Mapped[str | None] = mapped_column(String(100), nullable=True)
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    custodian: Mapped[str | None] = mapped_column(String(100), nullable=True)
    insurance: Mapped[str | None] = mapped_column(String(200), nullable=True)
    amc_status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    salvage_value: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    purchase_value: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0")
    )
    accumulated_dep: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0")
    )
    net_book_value: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0")
    )
    data_completeness: Mapped[str] = mapped_column(
        String(10), nullable=False, default="PARTIAL"
    )
    is_reversed: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True, default=False
    )
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True, default=lambda: datetime.now(IST)
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        nullable=True,
        default=lambda: datetime.now(IST),
        onupdate=lambda: datetime.now(IST),
    )

    __table_args__ = (
        CheckConstraint(
            "asset_status IN ('ACTIVE', 'DISPOSED', 'SOLD', 'SCRAPPED')",
            name="ck_fixed_assets_status",
        ),
        CheckConstraint(
            "data_completeness IN ('PARTIAL', 'FULL')",
            name="ck_fixed_assets_data_completeness",
        ),
        UniqueConstraint("entry_uuid", name="uq_fixed_assets_entry_uuid"),
        Index("ix_acm_fixed_assets_account_id", "account_id"),
        Index("ix_acm_fixed_assets_category_id", "asset_category_id"),
        Index("ix_acm_fixed_assets_asset_status", "asset_status"),
        {"schema": "account_master"},
    )


class PrepaidExpense(Base):
    """Domain record for a prepaid expense purchase invoice.

    Links to the purchase JE. Amortization JVs reference back via
    source_module='PREPAID_AMORTIZATION' and source_ref_no=invoice_no.

    status lifecycle:
      ACTIVE  — amortization in progress (total credits < prepaid_amount)
      RETIRED — fully amortized; retired by the cron job when remaining balance hits 0
    """

    __tablename__ = "prepaid_expenses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_uuid: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, unique=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    journal_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    ledger_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.ledger_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    vendor_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sub_ledgers.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Cached vendor name — survives vendor sub-ledger deletion (EC-2 resilience)
    vendor_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    invoice_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Null when the file is lost; frontend renders dead text node, not a 404 (EC-2)
    invoice_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    prepaid_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    months: Mapped[int] = mapped_column(Integer, nullable=False)
    monthly_amort: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    site_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sites.id", ondelete="SET NULL"),
        nullable=True,
    )
    cost_center_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.cost_centers.id", ondelete="SET NULL"),
        nullable=True,
    )
    state: Mapped[str | None] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    is_reversed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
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
            "status IN ('ACTIVE', 'RETIRED')",
            name="ck_prepaid_expenses_status",
        ),
        CheckConstraint("months > 0", name="ck_prepaid_expenses_months"),
        CheckConstraint("prepaid_amount > 0", name="ck_prepaid_expenses_prepaid_amount"),
        CheckConstraint("monthly_amort > 0", name="ck_prepaid_expenses_monthly_amort"),
        CheckConstraint("period_end > period_start", name="ck_prepaid_expenses_period"),
        UniqueConstraint("entry_uuid", name="uq_prepaid_expenses_entry_uuid"),
        UniqueConstraint("journal_entry_id", name="uq_prepaid_expenses_journal_entry_id"),
        Index("ix_acm_prepaid_expenses_account_id", "account_id"),
        Index("ix_acm_prepaid_expenses_vendor_id", "vendor_id"),
        Index("ix_acm_prepaid_expenses_invoice_no", "invoice_no"),
        Index("ix_acm_prepaid_expenses_status", "status"),
        {"schema": "account_master"},
    )


class RelieverExpenseEntry(Base):
    """Supporting metadata for reliever payment ledger rows.

    One row per ledger entry on X2002002001 carrying reliever staffing expense details.
    """

    __tablename__ = "reliever_expense_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ledger_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.ledger_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    journal_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reliever_name: Mapped[str] = mapped_column(String(150), nullable=False)
    replaced_employee: Mapped[str | None] = mapped_column(String(150), nullable=True)
    days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=lambda: datetime.now(IST)
    )

    __table_args__ = (
        UniqueConstraint("ledger_entry_id", name="uq_reliever_expense_ledger_entry_id"),
        Index("ix_acm_reliever_expense_account_id", "account_id"),
        Index("ix_acm_reliever_expense_reliever_name", "reliever_name"),
        {"schema": "account_master"},
    )


# ──────────────────────────────────────────────────────────────────────────────
# TDS Receivable (A3006XXX)
# ──────────────────────────────────────────────────────────────────────────────

class TdsReceivableEntry(Base):
    """Domain record bridging the Commercial module's TDS deduction metadata
    to a ledger entry on the A3006001 TDS Receivable asset account.

    One row per debit (TDS withheld by client) or credit (ITR adjustment).
    client_name / client_tan / client_pan are NULL on credit adjustment rows
    since they are not sourced from a client transaction.
    gross_amount holds the pre-TDS billing value; 0.00 for credit entries.
    """

    __tablename__ = "tds_receivable_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ledger_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.ledger_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    journal_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    client_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    client_tan: Mapped[str | None] = mapped_column(String(10), nullable=True)
    client_pan: Mapped[str | None] = mapped_column(String(10), nullable=True)
    section: Mapped[str | None] = mapped_column(String(10), nullable=True)
    gross_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0")
    )
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True, default=lambda: datetime.now(IST)
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        nullable=True,
        default=lambda: datetime.now(IST),
        onupdate=lambda: datetime.now(IST),
    )

    __table_args__ = (
        UniqueConstraint("ledger_entry_id", name="uq_tds_receivable_ledger_entry_id"),
        Index("ix_acm_tds_receivable_account_id", "account_id"),
        Index("ix_acm_tds_receivable_journal_entry_id", "journal_entry_id"),
        {"schema": "account_master"},
    )


class TdsPayableEntry(Base):
    """Domain record storing vendor-specific TDS metadata for a payable (L2003XXX) entry.

    One row per ledger entry — either:
    - CR: Vendor invoice booked, TDS deducted from vendor (tdsCredit in grid, green)
    - DR: TDS challan paid to government (tdsDebit in grid, red)

    All vendor fields are cached at posting time so they survive vendor record changes.
    gross_amount / taxable_amount / net_payable are 0 on DR (challan) rows by convention.
    """

    __tablename__ = "tds_payable_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ledger_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.ledger_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    journal_entry_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.journal_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    vendor_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    vendor_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    vendor_pan: Mapped[str | None] = mapped_column(String(10), nullable=True)
    invoice_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    po_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tds_section: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nature_of_payment: Mapped[str | None] = mapped_column(String(150), nullable=True)
    gross_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0")
    )
    taxable_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0")
    )
    tds_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0")
    )
    net_payable: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=Decimal("0")
    )
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True, default=lambda: datetime.now(IST)
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        nullable=True,
        default=lambda: datetime.now(IST),
        onupdate=lambda: datetime.now(IST),
    )

    __table_args__ = (
        UniqueConstraint("ledger_entry_id", name="uq_tds_payable_ledger_entry_id"),
        Index("ix_acm_tds_payable_account_id", "account_id"),
        Index("ix_acm_tds_payable_journal_entry_id", "journal_entry_id"),
        Index("ix_acm_tds_payable_tds_section", "tds_section"),
        {"schema": "account_master"},
    )


class Vendor(Base):
    """Vendor master record for Sundry Creditors (L2005) tracking.

    Linked 1:1 to a SubLedger of entity_type='VENDOR'.
    All fields are optional so a sub-ledger can exist before the vendor profile is filled in.
    """
    __tablename__ = "vendors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sub_ledger_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.sub_ledgers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pan: Mapped[str | None] = mapped_column(String(10), nullable=True)
    tds_section: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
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
        UniqueConstraint("sub_ledger_id", name="uq_vendors_sub_ledger_id"),
        Index("ix_acm_vendors_sub_ledger_id", "sub_ledger_id"),
        {"schema": "account_master"},
    )


class Client(Base):
    """Client master record for Sundry Debtors (AR) tracking.

    Linked 1:1 to a SubLedger of entity_type='CLIENT'.
    All contact and financial fields are optional so a sub-ledger can exist
    before the client profile is filled in.
    """
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sub_ledger_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.sub_ledgers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pan: Mapped[str | None] = mapped_column(String(10), nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(String(100), nullable=True)
    credit_limit: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    contact_person: Mapped[str | None] = mapped_column(String(150), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(150), nullable=True)
    address_location: Mapped[str | None] = mapped_column(Text, nullable=True)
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
        UniqueConstraint("sub_ledger_id", name="uq_clients_sub_ledger_id"),
        Index("ix_acm_clients_sub_ledger_id", "sub_ledger_id"),
        {"schema": "account_master"},
    )
