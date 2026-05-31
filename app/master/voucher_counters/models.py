from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.shared.timezone import IST


class VoucherCounter(Base):
    __tablename__ = "voucher_counters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    voucher_type: Mapped[str] = mapped_column(String(50), nullable=False)
    date_key: Mapped[str] = mapped_column(String(100), nullable=False)
    counter: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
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
        UniqueConstraint("voucher_type", "date_key", name="uq_acm_voucher_counter"),
        Index("ix_acm_voucher_counters_voucher_type", "voucher_type"),
        Index("ix_acm_voucher_counters_date_key", "date_key"),
        {"schema": "account_master"},
    )
