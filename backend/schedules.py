"""Pure schedule calculations and journal generation via the ledger engine."""

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from banking import ZERO, lock, owned, require
from models import (
    Account,
    Bank,
    Classification,
    Closing,
    Decision,
    Entry,
    Line,
    Occurrence,
    Period,
    Plan,
)

Money = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2)]
Text = Annotated[str, Field(min_length=1, max_length=100)]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Terms(Form):
    kind: Literal["Recurring", "Accrual", "Prepaid", "Asset"]
    reference: Text
    description: Text
    start: date
    end: date | None = None
    frequency: Literal[1, 3, 12] = 1
    amount: Money = ZERO
    expense: int | None = None
    liability: int | None = None
    reverse: bool = False
    acquisition: int | None = None
    asset: int | None = None
    contra: int | None = None
    category: str = Field(default="", max_length=100)
    life: int = Field(default=12, ge=1, le=1200)
    residual: Money = ZERO
    method: Literal["Straight", "Declining"] = "Straight"
    lines: list[dict] = Field(default_factory=list, max_length=500)


class Disposal(Form):
    day: date
    proceeds: Money
    cash: int
    gain: int
    loss: int


def month(day, n=0, last=False):
    y, m = divmod(day.year * 12 + day.month - 1 + n, 12)
    require(1 <= y <= 9999, "Schedule outside supported dates")
    limit = calendar.monthrange(y, m + 1)[1]
    return date(y, m + 1, limit if last else min(day.day, limit))


def schedule(t):
    if t.kind == "Accrual":
        yield t.start, t.amount, "Recognize"
        if t.reverse:
            yield month(t.start, 1).replace(day=1), t.amount, "Reverse"
        return
    if t.kind == "Asset":
        count = t.life
    else:
        require(t.end and t.end >= t.start, "Choose a valid end date")
        count = (
            (t.end.year - t.start.year) * 12 + t.end.month - t.start.month
        ) // t.frequency + 1
    require(count <= 1200, "Maximum 1200 occurrences")
    remaining = t.amount - (t.residual if t.kind == "Asset" else ZERO)
    straight = (remaining / count).quantize(ZERO, ROUND_HALF_UP)
    for i in range(count):
        if t.kind == "Recurring":
            day = month(t.start, i * t.frequency)
            if day <= t.end:
                yield day, t.amount, "Recurring"
            continue
        if t.kind == "Asset":
            day = month(t.start, i, True)
            charge = (
                straight
                if t.method == "Straight"
                else ((remaining + t.residual) * 2 / count).quantize(
                    ZERO, ROUND_HALF_UP
                )
            )
        else:
            day = min(t.end, month(t.start, (i + 1) * t.frequency - 1, True))
            charge = straight
        value = remaining if i == count - 1 else min(remaining, charge)
        if value:
            yield day, value, "Depreciate" if t.kind == "Asset" else "Amortize"
        remaining -= value


def serialize(db, org):
    # Take period locks before the advisory lock, as in ordinary posting.
    db.execute(
        select(Period.id).filter_by(org=org).order_by(Period.id).with_for_update()
    ).all()
    lock(db, org)


def guard_day(db, org, day):
    if not db.scalar(select(func.to_regclass("closings"))):
        return
    require(
        not db.scalar(
            select(Closing.id).where(
                Closing.org == org,
                Closing.status.in_(["Closed", "Pending review"]),
                Closing.end >= day,
            )
        ),
        "Financial close locks this date",
    )


def guard_entry(db, org, key):
    require(
        not db.scalar(select(Occurrence.id).filter_by(org=org, entry=key))
        and not db.scalar(select(Decision.id).filter_by(org=org, entry=key)),
        "Use the originating financial workflow",
    )
    require(
        not db.scalar(
            select(Plan.id)
            .join(Line, Plan.acquisition == Line.id)
            .where(Plan.org == org, Line.entry_id == key)
        ),
        "Acquisition linked to a register",
    )


def account(db, org, key, kind):
    a = owned(db, org, Account, key)
    require(a.kind == kind, f"Choose a {kind} account")
    return a


def cash_ids(db, org):
    return (
        set(db.scalars(select(Bank.cash).filter_by(org=org)))
        | set(db.scalars(select(Account.id).filter_by(org=org, code="1000")))
        | set(
            db.scalars(select(Classification.account).filter_by(org=org, role="Cash"))
        )
    )


def journal(db, org, day, memo, lines, publish=False, reversal=None):
    from main import Journal, audit, post, save

    entry = save(
        db,
        org,
        Journal(day=day, memo=memo, lines=lines),
        Entry(org=org, reversal_of=reversal),
    )
    if publish:
        post(db, org, entry)
    audit(db, org, "entry.posted" if publish else "entry.created", entry.id)
    return entry


def line(key, value):
    return {
        "account_id": key,
        ("debit" if value > 0 else "credit"): format(abs(value), ".2f"),
    }


def events(db, p):
    return db.execute(
        select(Occurrence, Entry)
        .join(Entry, Entry.id == Occurrence.entry)
        .filter(Occurrence.plan == p.id, Occurrence.org == p.org)
        .order_by(Occurrence.day, Occurrence.id)
    ).all()


def details(db, p):
    t = Terms(**p.terms)
    history = events(db, p)
    generated = {(o.day, o.action): e for o, e in history}
    disposed = next((o.day for o, e in history if o.action == "Dispose"), None)
    rows = []
    recognized = ZERO
    for day, value, action in schedule(t):
        if disposed and day >= disposed:
            break
        e = generated.get((day, action))
        if e and e.posted:
            recognized += -value if action == "Reverse" else value
        rows.append(
            {
                "day": str(day),
                "amount": f"{value:.2f}",
                "action": action,
                "entry": e.id if e else None,
                "status": ("Posted" if e.posted else "Draft") if e else "Due",
            }
        )
    if disposed:
        rows.append(
            {
                "day": str(disposed),
                "amount": "0.00",
                "action": "Dispose",
                "entry": generated[disposed, "Dispose"].id,
                "status": "Posted",
            }
        )
    source = owned(db, p.org, Line, p.acquisition) if p.acquisition else None
    return dict(
        acquisition_entry=source.entry_id if source else None,
        acquisition_day=owned(db, p.org, Entry, source.entry_id).day
        if source
        else None,
        id=p.id,
        **p.terms,
        active=p.active,
        disposed=disposed,
        next=next((r["day"] for r in rows if not r["entry"]), None)
        if p.active
        else None,
        recognized=str(recognized),
        remaining=str(ZERO if disposed else t.amount - recognized),
        schedule=rows,
    )


def process(db, org, p, through):
    require(p.active, "Inactive schedule")
    t = Terms(**p.terms)
    existing = events(db, p)
    history = {o.action: e for o, e in existing}
    done = {o.day for o, e in existing}
    ids = []
    for day, value, action in schedule(t):
        if day > through or day in done:
            continue
        reverse = action == "Reverse"
        if reverse and (
            not history.get("Recognize") or not history["Recognize"].posted
        ):
            break
        dr, cr = (
            t.expense,
            {"Asset": t.contra, "Accrual": t.liability, "Prepaid": t.asset}.get(t.kind),
        )
        if reverse:
            dr, cr = cr, dr
        lines = (
            t.lines if t.kind == "Recurring" else [line(dr, value), line(cr, -value)]
        )
        e = journal(
            db,
            org,
            day,
            f"{action} · {p.reference} · {p.description}"[:200],
            lines,
            reversal=history["Recognize"].id if reverse else None,
        )
        db.add(Occurrence(org=org, plan=p.id, day=day, action=action, entry=e.id))
        ids.append(e.id)
    return ids


def register(app):
    from fastapi import HTTPException
    from pydantic import ValidationError

    from main import DB, Journal, Org, audit, post, require_admin, validate

    @app.get("/api/plans")
    def plans(db: DB, org: Org):
        return [
            details(db, p)
            for p in db.scalars(select(Plan).filter_by(org=org).order_by(Plan.id))
        ]

    @app.get("/api/acquisitions")
    def acquisitions(db: DB, org: Org):
        return [
            {
                "id": l.id,
                "account": l.account_id,
                "entry": e.id,
                "day": e.day,
                "memo": e.memo,
                "amount": str(l.debit),
            }
            for l, e in db.execute(
                select(Line, Entry)
                .join(Entry, Entry.id == Line.entry_id)
                .join(Account, Account.id == Line.account_id)
                .where(
                    Line.org == org,
                    Entry.posted,
                    Line.debit > 0,
                    Account.kind == "Asset",
                    Entry.reversal_of.is_(None),
                    ~Entry.id.in_(
                        select(Entry.reversal_of).where(
                            Entry.org == org, Entry.reversal_of.is_not(None)
                        )
                    ),
                    ~Line.id.in_(
                        select(Plan.acquisition).where(
                            Plan.org == org, Plan.acquisition.is_not(None)
                        )
                    ),
                    ~Line.account_id.in_(cash_ids(db, org)),
                    Account.code != "1100",
                )
            )
        ]

    @app.post("/api/plans")
    def create(t: Terms, db: DB, org: Org):
        serialize(db, org)
        guard_day(db, org, t.start)
        require(
            not db.scalar(select(Plan.id).filter_by(org=org, reference=t.reference)),
            "Duplicate reference",
        )
        if t.kind == "Recurring":
            try:
                j = Journal(day=t.start, memo=t.description, lines=t.lines)
            except ValidationError:
                raise HTTPException(422, "Check recurring journal lines")
            validate(j.lines)
            for l in j.lines:
                owned(db, org, Account, l.account_id)
            t.amount = sum(l.debit for l in j.lines)
        else:
            account(db, org, t.expense, "Expense")
            if t.kind == "Accrual":
                account(db, org, t.liability, "Liability")
            else:
                source = next(
                    (a for a in acquisitions(db, org) if a["id"] == t.acquisition), None
                )
                require(
                    source and source["day"] <= t.start,
                    "Choose an unused posted acquisition before service",
                )
                t.asset = source["account"]
                t.amount = Decimal(source["amount"])
                if t.kind == "Asset":
                    a = account(db, org, t.contra, "Asset")
                    require(
                        t.category
                        and a.code != "1100"
                        and t.contra != t.asset
                        and t.contra not in cash_ids(db, org)
                        and t.residual < t.amount,
                        "Check category, accumulated depreciation and residual",
                    )
        from cashflow import mappings

        roles = mappings(db, org)
        allowed = {
            "Asset": [(t.asset, "Investing"), (t.contra, "Depreciation")],
            "Prepaid": [(t.asset, "Prepaids")],
            "Accrual": [(t.liability, "Accruals")],
        }
        for key, role in allowed.get(t.kind, []):
            require(
                roles.get(key, role) == role,
                "Use dedicated accounts with consistent cash flow classifications",
            )
        require(t.amount > 0, "Positive amount required")
        t.amount = t.amount.quantize(ZERO)
        t.residual = t.residual.quantize(ZERO)
        if t.kind not in ("Asset", "Prepaid"):
            t.acquisition = None
        rows = list(schedule(t))
        require(rows, "No scheduled dates")
        if t.kind in ("Asset", "Accrual"):
            t.end = (
                month(t.start, t.life - 1, True) if t.kind == "Asset" else rows[-1][0]
            )
        p = Plan(
            org=org,
            kind=t.kind,
            start=t.start,
            end=t.end,
            description=t.description,
            reference=t.reference,
            acquisition=t.acquisition,
            terms=t.model_dump(mode="json"),
        )
        db.add(p)
        db.flush()
        audit(db, org, "plan.created", p.id)
        db.commit()
        return details(db, p)

    @app.post("/api/plans/{key}/process")
    def generate(key: int, through: date, db: DB, org: Org):
        serialize(db, org)
        ids = process(db, org, owned(db, org, Plan, key), through)
        db.commit()
        return ids

    @app.post("/api/plans/{key}/toggle")
    def toggle(key: int, db: DB, org: Org):
        serialize(db, org)
        p = owned(db, org, Plan, key)
        require(p.kind == "Recurring", "Only recurring templates can pause")
        p.active = not p.active
        if p.active:
            due = details(db, p)["next"]
            if due:
                guard_day(db, org, date.fromisoformat(due))
        audit(db, org, "plan.toggled", key)
        db.commit()
        return p.active

    @app.post("/api/generated/{key}/post")
    def approve(key: int, db: DB, org: Org):
        serialize(db, org)
        o = db.scalar(select(Occurrence).filter_by(org=org, entry=key))
        require(o, "Unknown occurrence")
        p = owned(db, org, Plan, o.plan)
        if p.kind == "Accrual":
            require_admin(db)
        e = owned(db, org, Entry, key)
        require(
            not e.posted
            and not any(
                not entry.posted and event.day < o.day for event, entry in events(db, p)
            ),
            "Post drafts once in date order",
        )
        post(db, org, e)
        audit(db, org, "entry.posted", key)
        db.commit()
        return key

    @app.post("/api/plans/{key}/dispose")
    def dispose(key: int, data: Disposal, db: DB, org: Org):
        require_admin(db)
        serialize(db, org)
        p = owned(db, org, Plan, key)
        t = Terms(**p.terms)
        require(
            p.active and p.kind == "Asset" and data.day >= t.start,
            "Choose an active asset",
        )
        require(data.cash in cash_ids(db, org), "Select cash")
        account(db, org, data.gain, "Revenue")
        account(db, org, data.loss, "Expense")
        rows = details(db, p)["schedule"]
        require(
            all(
                (
                    r["status"] == "Posted"
                    if r["day"] < str(data.day)
                    else not r["entry"]
                )
                for r in rows
            ),
            "Post depreciation through the preceding month only",
        )
        dep = sum((Decimal(r["amount"]) for r in rows if r["entry"]), ZERO)
        delta = t.amount - dep - data.proceeds
        lines = [
            line(k, v)
            for k, v in [
                (t.asset, -t.amount),
                (t.contra, dep),
                (data.cash, data.proceeds),
                (data.loss if delta > 0 else data.gain, delta),
            ]
            if v
        ]
        e = journal(db, org, data.day, "Dispose · " + t.reference, lines, True)
        db.add(Occurrence(org=org, plan=p.id, day=e.day, action="Dispose", entry=e.id))
        p.active = False
        audit(db, org, "asset.disposed", key)
        db.commit()
        return {"entry": e.id, "gain": str(-delta)}
