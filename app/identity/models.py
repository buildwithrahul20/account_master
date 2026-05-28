"""Shared identity tables — `users`, `roles`, `user_roles`, `employee_hierarchy`.

Owned by Account Master's alembic migrations. Other apps re-declare these
models read-only (same column definitions) for ORM access.
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, ForeignKeyConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.shared.timezone import IST


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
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
        Index("ix_users_email", "email"),
        {"schema": "shared"},
    )


class Role(Base):
    __tablename__ = "roles"

    module: Mapped[str] = mapped_column(String(30), primary_key=True)
    role: Mapped[str] = mapped_column(String(50), primary_key=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = ({"schema": "shared"},)


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("shared.users.user_id", ondelete="CASCADE"),
        primary_key=True,
    )
    module: Mapped[str] = mapped_column(String(30), primary_key=True)
    role: Mapped[str] = mapped_column(String(50), primary_key=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["module", "role"],
            ["shared.roles.module", "shared.roles.role"],
            ondelete="RESTRICT",
        ),
        Index("ix_user_roles_module_role", "module", "role"),
        {"schema": "shared"},
    )


class EmployeeHierarchy(Base):
    """Maps each employee to their approval chain (5-level hierarchy).

    Populated by HR admin. Read at advance-request submission time to
    auto-assign the request to the correct approvers at each level.

    Level 1 (requesters): operation_executive, operation_manager, supervisor
    Level 2: regional_head_id
    Level 3: avp_id
    Level 4: vp_id
    Level 5: AE is org-wide, not stored per employee
    """
    __tablename__ = "employee_hierarchy"

    employee_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("shared.users.user_id", ondelete="CASCADE"),
        primary_key=True,
    )
    regional_head_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("shared.users.user_id", ondelete="SET NULL"),
        nullable=True,
    )
    avp_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("shared.users.user_id", ondelete="SET NULL"),
        nullable=True,
    )
    vp_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("shared.users.user_id", ondelete="SET NULL"),
        nullable=True,
    )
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
        Index("ix_employee_hierarchy_regional_head", "regional_head_id"),
        Index("ix_employee_hierarchy_avp", "avp_id"),
        Index("ix_employee_hierarchy_vp", "vp_id"),
        {"schema": "shared"},
    )
