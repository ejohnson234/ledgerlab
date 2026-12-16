from datetime import datetime
from sqlalchemy import DateTime, func
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    JSON,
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
        UniqueConstraint("org", "id"),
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


class Party(Tenant, Base):
    __tablename__ = "parties"
    side: Mapped[str]
    code: Mapped[str]
    name: Mapped[str]
    address: Mapped[str]
    contact: Mapped[str]
    terms: Mapped[int]
    active: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (
        UniqueConstraint("org", "id"),
        UniqueConstraint("org", "side", "code"),
        CheckConstraint(
            "side in ('AR','AP') and terms between 0 and 365 and trim(name) <> '' and trim(code) <> ''"
        ),
    )


class Document(Tenant, Base):
    __tablename__ = "documents"
    party_id: Mapped[int]
    number: Mapped[str]
    reference: Mapped[str | None]
    attachment: Mapped[str]
    day: Mapped[date]
    due: Mapped[date]
    items: Mapped[list] = mapped_column(JSON)
    discount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    entry_id: Mapped[int | None] = mapped_column(unique=True)
    __table_args__ = (
        UniqueConstraint("org", "id"),
        UniqueConstraint("org", "number"),
        UniqueConstraint("org", "party_id", "reference"),
        ForeignKeyConstraint(["org", "party_id"], ["parties.org", "parties.id"]),
        ForeignKeyConstraint(["org", "entry_id"], ["entries.org", "entries.id"]),
        CheckConstraint(
            "total > 0 and discount >= 0 and due >= day and trim(number) <> ''"
        ),
    )


class Payment(Tenant, Base):
    __tablename__ = "payments"
    document_id: Mapped[int]
    entry_id: Mapped[int] = mapped_column(unique=True)
    reference: Mapped[str]
    method: Mapped[str]
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    __table_args__ = (
        UniqueConstraint("org", "reference"),
        ForeignKeyConstraint(["org", "document_id"], ["documents.org", "documents.id"]),
        ForeignKeyConstraint(["org", "entry_id"], ["entries.org", "entries.id"]),
        CheckConstraint("amount > 0 and trim(reference) <> ''"),
    )


def scoped(column, table):
    return ForeignKeyConstraint(["org", column], [table + ".org", table + ".id"])


class Bank(Tenant, Base):
    __tablename__ = "banks"
    name: Mapped[str]
    institution: Mapped[str]
    last4: Mapped[str]
    cash: Mapped[int]
    currency: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    start: Mapped[date]
    opening: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    __table_args__ = (
        UniqueConstraint("org", "id"),
        UniqueConstraint("org", "cash"),
        scoped("cash", "accounts"),
        CheckConstraint("currency = 'USD' and length(last4)=4"),
    )


class Statement(Tenant, Base):
    __tablename__ = "bank_statements"
    bank: Mapped[int]
    start: Mapped[date]
    end: Mapped[date]
    opening: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    closing: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    source: Mapped[dict] = mapped_column(JSON)
    errors: Mapped[list] = mapped_column(JSON)
    status: Mapped[str]
    snapshot: Mapped[dict | None] = mapped_column(JSON)
    preparer: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("org", "id"),
        UniqueConstraint("org", "bank", "id"),
        scoped("bank", "banks"),
        CheckConstraint(
            "status in ('Rejected','Draft','In progress','Completed','Approved','Voided')"
        ),
    )


class Movement(Tenant, Base):
    __tablename__ = "bank_movements"
    bank: Mapped[int]
    statement: Mapped[int]
    day: Mapped[date]
    description: Mapped[str]
    reference: Mapped[str]
    external: Mapped[str | None]
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    adjustment: Mapped[int | None] = mapped_column(unique=True)
    category: Mapped[str | None]
    correction: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("org", "id"),
        UniqueConstraint("bank", "external"),
        ForeignKeyConstraint(
            ["org", "bank", "statement"],
            ["bank_statements.org", "bank_statements.bank", "bank_statements.id"],
        ),
        scoped("adjustment", "entries"),
        CheckConstraint("amount <> 0"),
    )


class Clearing(Tenant, Base):
    __tablename__ = "bank_clearings"
    movement: Mapped[int]
    line: Mapped[int] = mapped_column(unique=True)
    __table_args__ = (scoped("movement", "bank_movements"), scoped("line", "lines"))


class Review(Tenant, Base):
    __tablename__ = "bank_reviews"
    statement: Mapped[int]
    actor: Mapped[str]
    action: Mapped[str]
    notes: Mapped[str]
    evidence: Mapped[dict] = mapped_column(JSON)
    created: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    __table_args__ = (scoped("statement", "bank_statements"),)


class Plan(Tenant, Base):
    __tablename__ = "plans"
    kind: Mapped[str]
    reference: Mapped[str]
    description: Mapped[str]
    start: Mapped[date]
    end: Mapped[date]
    active: Mapped[bool] = mapped_column(default=True)
    acquisition: Mapped[int | None] = mapped_column(unique=True)
    terms: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        UniqueConstraint("org", "id"),
        UniqueConstraint("org", "reference"),
        scoped("acquisition", "lines"),
        CheckConstraint('start<="end"'),
    )


class Occurrence(Tenant, Base):
    __tablename__ = "occurrences"
    plan: Mapped[int]
    day: Mapped[date]
    action: Mapped[str]
    entry: Mapped[int] = mapped_column(unique=True)
    __table_args__ = (
        scoped("plan", "plans"),
        scoped("entry", "entries"),
        UniqueConstraint("plan", "day", "action"),
    )


class Classification(Tenant, Base):
    __tablename__ = "classifications"
    account: Mapped[int] = mapped_column(unique=True)
    role: Mapped[str]
    __table_args__ = (scoped("account", "accounts"),)


class Closing(Tenant, Base):
    __tablename__ = "closings"
    start: Mapped[date]
    end: Mapped[date]
    annual: Mapped[bool]
    retained: Mapped[int | None]
    status: Mapped[str]
    tasks: Mapped[list] = mapped_column(JSON)
    preparer: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("org", "id"),
        UniqueConstraint("org", "end", "annual"),
        scoped("retained", "accounts"),
    )


class Decision(Tenant, Base):
    __tablename__ = "decisions"
    closing: Mapped[int]
    actor: Mapped[str]
    action: Mapped[str]
    notes: Mapped[str]
    snapshot: Mapped[dict] = mapped_column(JSON)
    entry: Mapped[int | None] = mapped_column(unique=True)
    created: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    __table_args__ = (scoped("closing", "closings"), scoped("entry", "entries"))
