import schedules
import closing
import cashflow
import banking
import business
import csv
import io
import secrets
from identity import password_hash
import hashlib
import os
import re
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from models import (
    Account,
    Entry,
    Line,
    Organization,
    Period,
    User,
    Membership,
    Login,
    Audit,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator, SecretStr
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
app = FastAPI(title="LedgerLab")


def session():
    with Session(engine, expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(session)]


def digest(token: str):
    return hashlib.sha256(token.encode()).hexdigest()


class Credentials(BaseModel):
    org: int = Field(gt=0, le=2147483647)
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(max_length=256)


@app.post("/api/login")
def login(data: Credentials, db: DB, response: Response):
    response.headers["Cache-Control"] = "no-store"
    row = db.execute(
        select(User, Membership)
        .join(Membership)
        .where(User.username == data.username, Membership.org == data.org)
    ).first()
    stored = row[0].password_hash if row else "00" * 16 + "$" + "00" * 32
    if not secrets.compare_digest(
        stored, password_hash(data.password.get_secret_value(), stored.split("$")[0])
    ):
        raise HTTPException(401, "Invalid credentials")
    db.execute(
        delete(Login).where(
            Login.membership_id == row[1].id, Login.expires <= func.now()
        )
    )
    token = secrets.token_urlsafe(32)
    db.add(
        Login(
            token_hash=digest(token),
            membership_id=row[1].id,
            expires=datetime.now(timezone.utc) + timedelta(hours=8),
        )
    )
    db.commit()
    return {"token": token}


def authorize(
    request: Request,
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())],
):
    hashed = digest(credentials.credentials)
    row = db.execute(
        select(Membership, User.username)
        .join(User)
        .join(Login, Login.membership_id == Membership.id)
        .where(Login.token_hash == hashed, Login.expires > func.now())
    ).first()
    if row:
        member, username = row
        org, role, actor = member.org, member.role, f"{member.user_id} · {username}"
    else:
        org = db.scalar(
            select(Organization.id).where(
                Organization.token_hash == hashed, Organization.legacy_enabled
            )
        )
        if org is None:
            raise HTTPException(401, "Invalid or expired credentials")
        role, actor = "legacy", "Organization key"
    if (
        role == "read-only"
        and request.method != "GET"
        and request.url.path != "/api/logout"
    ):
        raise HTTPException(403, "Read-only membership")
    db.info.update(actor=actor, role=role, token_hash=hashed)
    return org


Org = Annotated[int, Depends(authorize)]


@app.get("/api/me")
def me(db: DB, org: Org):
    return dict(org=org, actor=db.info["actor"], role=db.info["role"])


@app.post("/api/logout")
def logout(db: DB, org: Org):
    db.execute(delete(Login).where(Login.token_hash == db.info["token_hash"]))
    db.commit()
    return {"ok": True}


def audit(db, org, action, subject):
    db.add(Audit(org=org, action=action, subject_id=subject, actor=db.info["actor"]))


@app.get("/api/audit")
def history(db: DB, org: Org):
    return db.scalars(select(Audit).filter_by(org=org).order_by(Audit.id.desc())).all()


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AccountInput(Input):
    code: str = Field(pattern=r"^[0-9]{3,10}$")
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["Asset", "Liability", "Equity", "Revenue", "Expense"]


Money = Annotated[
    Decimal, Field(ge=0, max_digits=18, decimal_places=2, allow_inf_nan=False)
]


class Amount(Input):
    account_id: int = Field(gt=0, le=2147483647)
    debit: Money = Decimal(0)
    credit: Money = Decimal(0)

    @field_validator("debit", "credit", mode="before")
    @classmethod
    def decimal_string(cls, value):
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{1,16}(?:[.][0-9]{1,2})?", value
        ):
            raise ValueError("Send amounts as decimal strings")
        return value


class Journal(Input):
    day: date
    memo: str = Field(min_length=1, max_length=200)
    lines: list[Amount] = Field(min_length=2, max_length=500)


def validate(lines):
    if any((line.debit > 0) == (line.credit > 0) for line in lines):
        raise HTTPException(422, "Enter one positive debit or credit per line")
    if len({line.account_id for line in lines}) < 2:
        raise HTTPException(422, "Choose at least two accounts")
    if sum(l.debit for l in lines) != sum(l.credit for l in lines):
        raise HTTPException(422, "Debits and credits must match")


def open_period(db, org, day):
    periods = db.scalars(
        select(Period)
        .where(Period.org == org, Period.start_date <= day, Period.end_date >= day)
        .with_for_update()
    ).all()
    if len(periods) != 1 or periods[0].closed:
        raise HTTPException(409, "Date must belong to exactly one open period")
    if not db.info.get("fiscal"):
        schedules.guard_day(db, org, day)
    return periods[0].id


def save(db, org, data, entry):
    validate(data.lines)
    ids = {l.account_id for l in data.lines}
    if (
        set(
            db.scalars(
                select(Account.id).where(Account.org == org, Account.id.in_(ids))
            )
        )
        != ids
    ):
        raise HTTPException(422, "Unknown account")
    entry.period_id = open_period(db, org, data.day)
    entry.memo = data.memo
    entry.day = data.day
    entry.lines = [Line(org=org, **l.model_dump()) for l in data.lines]
    db.add(entry)
    db.flush()
    return entry


def draft(db, org, entry_id):
    entry = db.scalar(
        select(Entry).where(Entry.org == org, Entry.id == entry_id).with_for_update()
    )
    if not entry:
        raise HTTPException(404, "Entry unavailable")
    schedules.guard_entry(db, org, entry_id)
    if entry.posted:
        raise HTTPException(409, "Posted entries are immutable")
    return entry


def post(db, org, entry):
    if open_period(db, org, entry.day) != entry.period_id:
        raise HTTPException(409, "Period changed")
    validate(entry.lines)
    banking.guard_post(db, org, entry)
    entry.posted = True
    db.flush()


class LineView(BaseModel):
    account_id: int
    debit: Decimal
    credit: Decimal


class EntryView(Journal):
    lines: list[LineView]
    id: int
    reversal_of: int | None
    posted: bool


@app.get("/health")
def health(db: DB):
    db.execute(select(1))
    return {"status": "ok"}


@app.get("/api/accounts")
def accounts(db: DB, org: Org):
    return db.scalars(
        select(Account).where(Account.org == org).order_by(Account.code)
    ).all()


@app.post("/api/accounts", status_code=201)
def create_account(data: AccountInput, db: DB, org: Org):
    account = Account(org=org, **data.model_dump())
    db.add(account)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Account code already exists")
    return account


@app.get("/api/entries", response_model=list[EntryView])
def entries(db: DB, org: Org):
    return db.scalars(
        select(Entry)
        .where(Entry.org == org)
        .order_by(Entry.day.desc(), Entry.id.desc())
    ).all()


@app.post("/api/entries", status_code=201, response_model=EntryView)
def create(data: Journal, db: DB, org: Org):
    entry = save(db, org, data, Entry(org=org))
    audit(db, org, "entry.created", entry.id)
    db.commit()
    return entry


@app.put("/api/entries/{entry_id}", response_model=EntryView)
def update(entry_id: int, data: Journal, db: DB, org: Org):
    entry = save(db, org, data, draft(db, org, entry_id))
    audit(db, org, "entry.edited", entry.id)
    db.commit()
    return entry


@app.post("/api/entries/{entry_id}/post", response_model=EntryView)
def publish(entry_id: int, db: DB, org: Org):
    entry = draft(db, org, entry_id)
    post(db, org, entry)
    audit(db, org, "entry.posted", entry.id)
    db.commit()
    return entry


@app.get("/api/trial-balance")
def balance(db: DB, org: Org, start: date = date.min, end: date = date.max):
    check_dates(start, end)
    sums = (
        select(Line.account_id, func.sum(Line.debit - Line.credit).label("net"))
        .join(Entry, Entry.id == Line.entry_id)
        .where(Entry.org == org, Entry.posted, Entry.day.between(start, end))
        .group_by(Line.account_id)
        .subquery()
    )
    rows = []
    debit = credit = Decimal("0.00")
    for account, net in db.execute(
        select(Account, sums.c.net)
        .outerjoin(sums, Account.id == sums.c.account_id)
        .where(Account.org == org)
        .order_by(Account.code)
    ):
        net = net or Decimal("0.00")
        dr = max(net, Decimal("0.00"))
        cr = max(-net, Decimal("0.00"))
        debit += dr
        credit += cr
        rows.append(
            {
                "code": account.code,
                "name": account.name,
                "kind": account.kind,
                "debit": str(dr),
                "credit": str(cr),
            }
        )
    return {
        "organization": db.get(Organization, org).name,
        "rows": rows,
        "debit": str(debit),
        "credit": str(credit),
    }


class PeriodDates(Input):
    start_date: date
    end_date: date


class PeriodStatus(Input):
    closed: bool


def require_admin(db):
    if db.info["role"] != "administrator":
        raise HTTPException(403, "Administrator required")


@app.get("/api/periods")
def periods(db: DB, org: Org):
    return db.scalars(
        select(Period).filter_by(org=org).order_by(Period.start_date)
    ).all()


@app.post("/api/periods", status_code=201)
def create_period(data: PeriodDates, db: DB, org: Org):
    require_admin(db)
    if data.start_date > data.end_date:
        raise HTTPException(422, "Invalid date range")
    # Serialize overlap checks even when there are no periods to lock.
    db.get(Organization, org, with_for_update=True)
    if db.scalar(
        select(Period.id).where(
            Period.org == org,
            Period.start_date <= data.end_date,
            Period.end_date >= data.start_date,
        )
    ):
        raise HTTPException(409, "Periods cannot overlap")
    period = Period(org=org, **data.model_dump())
    db.add(period)
    db.flush()
    audit(db, org, "period.created", period.id)
    db.commit()
    return period


@app.post("/api/periods/{period_id}")
def change_period(period_id: int, data: PeriodStatus, db: DB, org: Org):
    require_admin(db)
    period = db.scalar(
        select(Period).filter_by(org=org, id=period_id).with_for_update()
    )
    if not period:
        raise HTTPException(404, "Unknown period")
    if data.closed == period.closed:
        raise HTTPException(409, "Period already in requested state")
    period.closed = data.closed
    audit(db, org, "period.closed" if data.closed else "period.reopened", period.id)
    db.commit()
    return period


class Reversal(Input):
    day: date


@app.post("/api/entries/{entry_id}/reverse", response_model=EntryView, status_code=201)
def reverse(entry_id: int, data: Reversal, db: DB, org: Org):
    if db.info["role"] == "legacy":
        raise HTTPException(403, "Individual sign-in required")
    original = db.scalar(
        select(Entry).filter_by(org=org, id=entry_id).with_for_update()
    )
    if not original:
        raise HTTPException(404, "Entry unavailable")
    if (
        not original.posted
        or original.reversal_of
        or original.day > data.day
        or db.scalar(select(Entry.id).filter_by(org=org, reversal_of=entry_id))
    ):
        raise HTTPException(
            409, "Choose an unreversed posted entry and a date on or after posting"
        )
    open_period(db, org, data.day)
    schedules.guard_entry(db, org, entry_id)
    business.guard_reversal(db, org, entry_id, data.day)
    journal = Journal(
        day=data.day,
        memo=f"Reversal of #{entry_id}",
        lines=[
            Amount(account_id=l.account_id, debit=str(l.credit), credit=str(l.debit))
            for l in original.lines
        ],
    )
    entry = save(db, org, journal, Entry(org=org, reversal_of=entry_id))
    post(db, org, entry)
    audit(db, org, "entry.reversed", entry_id)
    audit(db, org, "entry.posted", entry.id)
    db.commit()
    return entry


def check_dates(start, end):
    if start > end:
        raise HTTPException(422, "Start must precede or equal end")


ZERO = Decimal("0.00")


@app.get("/api/statements")
def statements(db: DB, org: Org, start: date, end: date):
    check_dates(start, end)
    net = Line.debit - Line.credit
    query = (
        select(
            Account.code,
            Account.name,
            Account.kind,
            func.sum(net),
            func.sum(net).filter(Entry.day < start),
            func.sum(net).filter(
                Entry.day >= start, ~Entry.id.in_(cashflow.closing_ids(org))
            ),
        )
        .select_from(Line)
        .join(Entry, Entry.id == Line.entry_id)
        .join(Account, Account.id == Line.account_id)
        .where(Entry.org == org, Entry.posted, Entry.day <= end)
        .group_by(Account.id)
        .order_by(Account.code)
    )
    income = []
    sheet = []
    totals = {k: ZERO for k in ("Asset", "Liability", "Equity", "Revenue", "Expense")}
    prior = ZERO
    closed_earnings = ZERO
    for code, name, kind, cumulative, before, current in db.execute(query):
        nominal = kind in ("Revenue", "Expense")
        if nominal:
            prior -= before or ZERO
            closed_earnings += cumulative - (before or ZERO) - (current or ZERO)
            if current is None:
                continue
        value = current if nominal else cumulative
        if kind not in ("Asset", "Expense"):
            value = -value if value else ZERO
        totals[kind] += value
        (income if nominal else sheet).append(
            dict(code=code, name=name, kind=kind, amount=str(value))
        )
    earnings = totals["Revenue"] - totals["Expense"]
    equity = totals["Equity"] + prior + earnings - closed_earnings
    return dict(
        income=income,
        sheet=sheet,
        totals={k: str(v) for k, v in totals.items()},
        prior=str(prior),
        closed_earnings=str(closed_earnings),
        earnings=str(earnings),
        equity=str(equity),
        liabilities_and_equity=str(totals["Liability"] + equity),
    )


@app.get("/api/ledger")
def ledger(
    db: DB,
    org: Org,
    account_id: int,
    start: date = date.min,
    end: date = date.max,
    download: bool = False,
):
    check_dates(start, end)
    account = db.scalar(select(Account).filter_by(id=account_id, org=org))
    if not account:
        raise HTTPException(404, "Unknown account")
    order = (Entry.day, Entry.id, Line.id)
    running = func.sum(Line.debit - Line.credit).over(order_by=order)
    history = (
        select(
            Entry.day,
            Entry.id,
            Entry.memo,
            Line.id.label("line"),
            Line.debit,
            Line.credit,
            running.label("balance"),
        )
        .select_from(Line)
        .join(Entry, Entry.id == Line.entry_id)
        .where(
            Line.account_id == account_id,
            Entry.org == org,
            Entry.posted,
            Entry.day <= end,
        )
        .subquery()
    )
    # Keep only the final pre-range line for the opening balance.
    h = history.c
    keys = (h.day, h.id, h.line)
    previous = (
        select(h.line)
        .where(h.day < start)
        .order_by(*(k.desc() for k in keys))
        .limit(1)
        .correlate(None)
        .scalar_subquery()
    )
    opening = closing = ZERO
    rows = []
    for row in db.execute(
        select(history).where((h.day >= start) | (h.line == previous)).order_by(*keys)
    ):
        closing = row.balance
        if row.day < start:
            opening = closing
        else:
            rows.append(
                dict(
                    day=row.day,
                    entry=row.id,
                    memo=row.memo,
                    debit=str(row.debit),
                    credit=str(row.credit),
                    balance=str(closing),
                )
            )
    if download:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(
            ["Account", "Day", "Entry", "Memo", "Debit", "Credit", "Balance"]
        )
        writer.writerow([account.code, "", "", "Opening", "", "", opening])
        for r in rows:
            memo = r["memo"]
            if memo.lstrip().startswith(("=", "+", "-", "@")):
                memo = "'" + memo
            writer.writerow(
                [
                    account.code,
                    r["day"],
                    r["entry"],
                    memo,
                    r["debit"],
                    r["credit"],
                    r["balance"],
                ]
            )
        writer.writerow([account.code, "", "", "Closing", "", "", closing])
        return Response(
            out.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=ledger.csv"},
        )
    return dict(opening=str(opening), closing=str(closing), rows=rows)


business.register(app)
banking.register(app)

schedules.register(app)
cashflow.register(app)
closing.register(app)
