from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.shared.timezone import IST


class Account(Base):
    """Chart of Accounts node.

    Hierarchy: ROOT → FOLDER → SUBFOLDER → SUB_SUBFOLDER → ACCOUNT
    Only ACCOUNT nodes (is_leaf=True) accept journal postings.
    """
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gl_code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    nature: Mapped[str] = mapped_column(String(20), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("account_master.accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    is_leaf: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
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
        CheckConstraint(
            "account_type IN ('ROOT','FOLDER','SUBFOLDER','SUB_SUBFOLDER','ACCOUNT')",
            name="ck_acm_accounts_type",
        ),
        CheckConstraint(
            "nature IN ('ASSET','LIABILITY','EQUITY','REVENUE','EXPENSE')",
            name="ck_acm_accounts_nature",
        ),
        CheckConstraint(
            "(account_type = 'ROOT' AND parent_id IS NULL) OR "
            "(account_type != 'ROOT' AND parent_id IS NOT NULL)",
            name="ck_acm_accounts_root_no_parent",
        ),
        Index("ix_acm_accounts_gl_code", "gl_code"),
        Index("ix_acm_accounts_parent_id", "parent_id"),
        Index("ix_acm_accounts_nature", "nature"),
        {"schema": "account_master"},
    )
