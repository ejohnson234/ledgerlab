from datetime import datetime
from sqlalchemy import DateTime, func
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)
    legacy_enabled: Mapped[bool] = mapped_column(server_default="true")


class Tenant:
    id: Mapped[int] = mapped_column(primary_key=True)
    org: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)


class Account(Tenant, Base):
    __tablename__ = "accounts"
    code: Mapped[str]
    name: Mapped[str]
    kind: Mapped[str]
    __table_args__ = (
        UniqueConstraint("org", "code"),
        UniqueConstraint("org", "id"),
        CheckConstraint("kind in ('Asset','Liability','Equity','Revenue','Expense')"),
    )


class Period(Tenant, Base):
    __tablename__ = "periods"
    start_date: Mapped[date]
    end_date: Mapped[date]
    closed: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        CheckConstraint("start_date <= end_date"),
        UniqueConstraint("org", "id"),
    )


class Entry(Tenant, Base):
    __tablename__ = "entries"
    day: Mapped[date]
    memo: Mapped[str]
    posted: Mapped[bool] = mapped_column(default=False)
    period_id: Mapped[int]
    reversal_of: Mapped[int | None] = mapped_column(unique=True)
    lines: Mapped[list["Line"]] = relationship(
        cascade="all, delete-orphan", order_by="Line.id", lazy="selectin"
    )
    __table_args__ = (
        UniqueConstraint("org", "id"),
        ForeignKeyConstraint(["org", "period_id"], ["periods.org", "periods.id"]),
        ForeignKeyConstraint(["org", "reversal_of"], ["entries.org", "entries.id"]),
    )


class Line(Tenant, Base):
    __tablename__ = "lines"
    entry_id: Mapped[int]
    account_id: Mapped[int]
    debit: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    credit: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    __table_args__ = (
        ForeignKeyConstraint(["org", "entry_id"], ["entries.org", "entries.id"]),
        ForeignKeyConstraint(["org", "account_id"], ["accounts.org", "accounts.id"]),
        CheckConstraint("(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)"),
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]


class Membership(Tenant, Base):
    __tablename__ = "memberships"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str]
    __table_args__ = (
        UniqueConstraint("org", "user_id"),
        CheckConstraint("role in ('administrator','accountant','read-only')"),
    )


class Login(Base):
    __tablename__ = "logins"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    membership_id: Mapped[int] = mapped_column(
        ForeignKey("memberships.id", ondelete="CASCADE")
    )
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Audit(Tenant, Base):
    __tablename__ = "audit"
    actor: Mapped[str]
    action: Mapped[str]
    subject_id: Mapped[int]
    created: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
