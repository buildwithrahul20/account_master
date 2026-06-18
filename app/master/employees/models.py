from datetime import date, datetime
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.shared.timezone import IST


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)

    # Basic Info
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    profile_photo_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # HR Info
    department: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    designation: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    employment_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="FULL_TIME"
    )  # FULL_TIME | PART_TIME | CONTRACT | INTERN

    # Joining & Exit
    joining_date: Mapped[date] = mapped_column(Date, nullable=False)
    exit_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    # Salary
    basic_salary: Mapped[float] = mapped_column(
        Numeric(15, 2), nullable=False, default=0
    )
    bank_account_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    bank_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ifsc_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # Location
    cost_center_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("account_master.cost_centers.id", ondelete="RESTRICT"),
        nullable=True,
    )
    site_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("account_master.sites.id", ondelete="RESTRICT"),
        nullable=True,
    )
    branch_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Auth / Region
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, unique=True)
    password: Mapped[str] = mapped_column(String(255), nullable=False)
    region: Mapped[str] = mapped_column(String(50), nullable=False)

    # Status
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
        Index("ix_employees_employee_code", "employee_code"),
        Index("ix_employees_email", "email"),
        Index("ix_employees_cost_center", "cost_center_id"),
        Index("ix_employees_is_active", "is_active"),
        {"schema": "shared"},
    )
