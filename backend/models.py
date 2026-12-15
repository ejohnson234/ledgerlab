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
    lines: Mapped[list["Line"]] = relationship(
        cascade="all, delete-orphan", order_by="Line.id", lazy="selectin"
    )
    __table_args__ = (
        UniqueConstraint("org", "id"),
        ForeignKeyConstraint(["org", "period_id"], ["periods.org", "periods.id"]),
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
