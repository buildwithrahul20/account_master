from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer,
    Numeric, String, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.shared.timezone import IST


class SubLedger(Base):
    """Entity-linked sub-ledger under a parent account node.

    entity_type determines the domain: EMPLOYEE | CLIENT | VENDOR | FIXED_ASSET
    entity_id is the PK of the entity in its own service/table.
    gl_code is a unique human-readable code for this sub-ledger.
    """
    __tablename__ = "sub_ledgers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(50), nullable=False)
    gl_code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(IST)
    )

    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('EMPLOYEE','CLIENT','VENDOR','FIXED_ASSET')",
            name="ck_acm_sub_ledgers_entity_type",
        ),
        UniqueConstraint("entity_type", "entity_id", name="uq_acm_sub_ledgers_entity"),
        Index("ix_acm_sub_ledgers_account_id", "account_id"),
        Index("ix_acm_sub_ledgers_entity", "entity_type", "entity_id"),
        {"schema": "account_master"},
    )


class AccountOpeningBalance(Base):
    """Opening balance for an account (or sub-ledger) for a financial year.

    Either account-level (sub_ledger_id NULL) or sub-ledger-level.
    The unique constraint prevents duplicate opening balances per combination.
    """
    __tablename__ = "account_opening_balances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sub_ledger_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.sub_ledgers.id", ondelete="RESTRICT"),
        nullable=True,
    )
    financial_year_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("account_master.financial_years.id", ondelete="RESTRICT"),
        nullable=False,
    )
    opening_balance: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=0
    )
    balance_type: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(IST)
    )

    __table_args__ = (
        CheckConstraint(
            "balance_type IN ('DEBIT','CREDIT')",
            name="ck_acm_opening_balances_type",
        ),
        UniqueConstraint(
            "account_id", "sub_ledger_id", "financial_year_id",
            name="uq_acm_opening_balance",
        ),
        Index("ix_acm_opening_balances_account", "account_id"),
        Index("ix_acm_opening_balances_fy", "financial_year_id"),
        {"schema": "account_master"},
    )
