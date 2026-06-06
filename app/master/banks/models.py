from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.shared.timezone import IST


class AcmBank(Base):
    """Bank master. gl_code references accounts.gl_code (a leaf under A3004001)."""
    __tablename__ = "banks"

    bank_code: Mapped[str] = mapped_column(String(50), primary_key=True)
    gl_code: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("account_master.accounts.gl_code", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    bank_name: Mapped[str] = mapped_column(String(255), nullable=False)
    account_number: Mapped[str] = mapped_column(String(50), nullable=False)
    ifsc_code: Mapped[str] = mapped_column(String(20), nullable=False)
    branch: Mapped[str] = mapped_column(String(255), nullable=False)
    account_type: Mapped[str | None] = mapped_column(String(50), nullable=True)  # e.g. Current Account
    current_balance: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0.00"))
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
        Index("ix_acm_banks_gl_code", "gl_code"),
        {"schema": "account_master"},
    )
