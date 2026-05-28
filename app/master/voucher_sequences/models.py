from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class VoucherSequence(Base):
    """Tracks last-used sequence number per (financial year, cost center, voucher type).

    Voucher format: {PREFIX}/{COST_CENTER_CODE}/{YEAR_SHORT}/{SEQUENCE:04d}
    e.g.  PAY/MH01/2425/0010
    """
    __tablename__ = "voucher_sequences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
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
    voucher_type: Mapped[str] = mapped_column(String(30), nullable=False)
    last_sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prefix: Mapped[str] = mapped_column(String(10), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "voucher_type IN ('JOURNAL_VOUCHER','PAYMENT_VOUCHER','PURCHASE_VOUCHER','SALES_VOUCHER','RECEIPT_VOUCHER')",
            name="ck_acm_voucher_sequences_type",
        ),
        UniqueConstraint("financial_year_id", "cost_center_id", "voucher_type",
                         name="uq_acm_voucher_sequences"),
        Index("ix_acm_voucher_sequences_fy_cc", "financial_year_id", "cost_center_id"),
        {"schema": "account_master"},
    )
