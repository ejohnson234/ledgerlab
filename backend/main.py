import hashlib
import os
import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from models import Account, Entry, Line, Organization, Period
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import create_engine, func, select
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


def authorize(
    db: DB, credentials: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]
):
    org = db.scalar(
        select(Organization.id).where(
            Organization.token_hash == digest(credentials.credentials)
        )
    )
    if org is None:
        raise HTTPException(401, "Invalid access key")
    return org


Org = Annotated[int, Depends(authorize)]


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
    if entry.posted:
        raise HTTPException(409, "Posted entries are immutable")
    return entry


def post(db, org, entry):
    if open_period(db, org, entry.day) != entry.period_id:
        raise HTTPException(409, "Period changed")
    validate(entry.lines)
    entry.posted = True
    db.flush()


class LineView(BaseModel):
    account_id: int
    debit: Decimal
    credit: Decimal


class EntryView(Journal):
    lines: list[LineView]
    id: int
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
    db.commit()
    return entry


@app.put("/api/entries/{entry_id}", response_model=EntryView)
def update(entry_id: int, data: Journal, db: DB, org: Org):
    entry = save(db, org, data, draft(db, org, entry_id))
    db.commit()
    return entry


@app.post("/api/entries/{entry_id}/post", response_model=EntryView)
def publish(entry_id: int, db: DB, org: Org):
    entry = draft(db, org, entry_id)
    post(db, org, entry)
    db.commit()
    return entry


@app.get("/api/trial-balance")
def balance(db: DB, org: Org):
    sums = (
        select(Line.account_id, func.sum(Line.debit - Line.credit).label("net"))
        .join(Entry, Entry.id == Line.entry_id)
        .where(Entry.org == org, Entry.posted)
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
