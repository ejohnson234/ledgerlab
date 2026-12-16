"""Statement ingestion, cash clearing and immutable reconciliation evidence."""

import csv
import io
import re
from datetime import date
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select

from models import (
    Account,
    Bank,
    Clearing,
    Entry,
    Line,
    Movement,
    Payment,
    Review,
    Statement,
)

ZERO = Decimal("0.00")
Text = Annotated[str, Field(min_length=1, max_length=120)]
Balance = Annotated[str, Field(pattern=r"^-?[0-9]{1,16}(\.[0-9]{1,2})?$")]


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*", mode="after")
    @classmethod
    def safe_text(cls, value):
        if isinstance(value, (str, dict)) and "\x00" in (
            value
            if isinstance(value, str)
            else "".join(value) + "".join(value.values())
        ):
            raise ValueError("NUL characters are invalid")
        return value


class NewBank(Form):
    name: Text
    institution: Text
    last4: str = Field(pattern=r"^[0-9]{4}$")
    currency: Literal["USD"] = "USD"
    cash: int
    start: date
    opening: Balance


class Upload(Form):
    # Preserve original CSV whitespace for hashing and validation.
    model_config = ConfigDict(str_strip_whitespace=False)
    start: date
    end: date
    opening: Balance
    closing: Balance
    filename: Text
    content: str = Field(max_length=1000000)
    mapping: dict[str, Text] = Field(default_factory=dict, max_length=6)


class Action(Form):
    action: Literal[
        "match",
        "cancel",
        "adjust",
        "correct",
        "start",
        "complete",
        "approve",
        "reopen",
        "void",
    ]
    movement: int | None = None
    lines: list[int] = Field(default_factory=list, max_length=100)
    category: Literal["Fee", "Interest", "Other"] | None = None
    account: int | None = None
    notes: str = Field(default="", max_length=500)


def require(ok, message):
    if not ok:
        raise HTTPException(409, message)


def lock(db, org):
    # Shared serialization point with all cash postings, after period locks.
    db.execute(select(func.pg_advisory_xact_lock(4704, org)))


def guard_post(db, org, entry):
    # The original Alder provisioning routine also runs on pre-banking schemas.
    if db.scalar(select(func.to_regclass("bank_statements"))) is None:
        return
    lock(db, org)
    locked = db.scalar(
        select(Statement.id)
        .join(Bank, Bank.id == Statement.bank)
        .where(
            Statement.org == org,
            Statement.status.in_(["Approved", "Completed"]),
            Bank.cash.in_([line.account_id for line in entry.lines]),
            Statement.end >= entry.day,
        )
    )
    require(not locked, "Reopen the locked bank reconciliation before posting")


def owned(db, org, model, key):
    row = db.scalar(select(model).filter_by(org=org, id=key))
    if not row:
        raise HTTPException(404, "Record unavailable")
    return row


def latest(db, org, bank):
    return db.scalar(
        select(Statement)
        .where(
            Statement.org == org,
            Statement.bank == bank,
            Statement.status.notin_(["Rejected", "Voided"]),
        )
        .order_by(Statement.id.desc())
    )


def amount(value):
    if not value:
        return ZERO
    if not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,2})?", value):
        raise ValueError("invalid amount")
    return Decimal(value).quantize(ZERO)


def parse(data, s, known):
    errors, rows = [], []
    required = ["date", "description", "debit", "credit"]
    fields = required + ["reference", "id"]
    mapping = {key: data.mapping.get(key, key) for key in fields}
    if len(data.content.encode()) > 1000000:
        return [], ["Maximum CSV size is 1 MB"]
    if not data.filename.lower().endswith(".csv") or "\x00" in data.content:
        return [], ["Expected UTF-8 CSV"]
    reader = csv.reader(
        io.StringIO(data.content.removeprefix("\ufeff"), newline=""), strict=True
    )
    seen = set()
    try:
        header = next(reader, [])
        if (
            len(set(header)) != len(header)
            or len(set(mapping.values())) != len(fields)
            or not set(data.mapping) <= set(fields)
            or any(mapping[k] not in header for k in required + list(data.mapping))
        ):
            return [], [
                "Missing or ambiguous columns. Map date, description, debit and credit and check optional headers."
            ]
        for index, row in enumerate(reader, 1):
            if index > 5000:
                return [], ["Maximum 5000 rows per file"]
            try:
                if len(row) != len(header):
                    raise ValueError("wrong column count")
                record = dict(zip(header, row))
                day, desc, debit, credit, ref, ext = [
                    record.get(mapping[k], "").strip() for k in fields
                ]
                if not desc or max(map(len, [desc, ref, ext])) > 500:
                    raise ValueError(
                        "missing description or field exceeds 500 characters"
                    )
                when = date.fromisoformat(day)
                if day != when.isoformat() or not s.start <= when <= s.end:
                    raise ValueError("invalid or out-of-period date")
                debit, credit = amount(debit), amount(credit)
                if bool(debit) == bool(credit):
                    raise ValueError("expected one positive debit or credit")
                key = (day, desc.casefold(), credit - debit, ref.casefold())
                if (ext and ext in known) or (
                    key in seen and (not ext or (key, None) in seen)
                ):
                    raise ValueError("duplicate transaction")
                seen.add(key)
                if not ext:
                    seen.add((key, None))
                known.add(ext)
                rows.append(
                    Movement(
                        org=s.org,
                        bank=s.bank,
                        day=when,
                        description=desc,
                        reference=ref,
                        external=ext or None,
                        amount=credit - debit,
                    )
                )
            except ValueError as exc:
                errors.append(f"Record {index}: {str(exc)[:100]}")
    except csv.Error:
        errors.append(f"Malformed CSV at line {reader.line_num}")
    if s.opening + sum((r.amount for r in rows), ZERO) != s.closing:
        errors.append("Control total does not equal closing balance")
    return rows, errors


def ledger(db, b, end):
    return db.execute(
        select(Line, Entry.day, Entry.memo, Payment.reference, Payment.id)
        .join(Entry, Entry.id == Line.entry_id)
        .outerjoin(Payment, Payment.entry_id == Entry.id)
        .where(
            Line.org == b.org, Line.account_id == b.cash, Entry.posted, Entry.day <= end
        )
        .order_by(Entry.day, Line.id)
    ).all()


def suggestion(m, item):
    delta = abs((m.day - date.fromisoformat(item["day"])).days)
    reference = m.reference.casefold()
    hit = bool(
        reference
        and reference
        in {
            str(item[k]).casefold()
            for k in ("reference", "payment", "entry")
            if item[k]
        }
    )
    words = set(re.findall(r"\w+", m.description.casefold())) & set(
        re.findall(r"\w+", item["memo"].casefold())
    )
    reasons = ["amount", f"{delta} days apart"]
    if hit:
        reasons.append("reference")
    if words:
        reasons.append("similar description")
    return {
        "line": item["id"],
        "score": 50 * hit + 10 * bool(words) + max(0, 8 - delta),
        "reason": ", ".join(reasons),
        "exact": delta == 0
        and (hit or m.description.casefold() == item["memo"].casefold()),
    }


def report(db, b, s):
    cleared = dict(
        db.execute(
            select(Clearing.line, Clearing.movement).where(Clearing.org == b.org)
        ).all()
    )
    gl = prior = transit = outstanding = corrections = fees = interest = adjustments = (
        ZERO
    )
    corrections = -(
        db.scalar(
            select(func.sum(Movement.amount))
            .join(Statement, Statement.id == Movement.statement)
            .where(
                Movement.org == b.org,
                Movement.bank == b.id,
                Statement.status == "Approved",
                Statement.end < s.start,
                Movement.correction.is_not(None),
            )
        )
        or ZERO
    )
    by_movement = {}
    for line, movement in cleared.items():
        by_movement.setdefault(movement, []).append(line)
    books = []
    candidates = {}
    monthly = {}
    for line, day, memo, ref, payment in ledger(db, b, s.end):
        value = line.debit - line.credit
        gl += value
        if day < b.start:
            prior += value
            continue
        item = {
            "id": line.id,
            "entry": line.entry_id,
            "day": str(day),
            "memo": memo,
            "reference": ref,
            "payment": payment,
            "amount": str(value),
            "cleared": cleared.get(line.id),
        }
        books.append(item)
        if not item["cleared"]:
            if value > 0:
                transit += value
            else:
                outstanding -= value
            candidates.setdefault(value, []).append(item)
    movements = []
    unmatched = 0
    for m in db.scalars(
        select(Movement)
        .filter_by(org=b.org, statement=s.id)
        .order_by(Movement.day, Movement.id)
    ):
        lines = sorted(by_movement.get(m.id, []))
        options = []
        if m.correction:
            corrections -= m.amount
        elif not lines:
            unmatched += 1
            options = sorted(
                (suggestion(m, i) for i in candidates.get(m.amount, [])),
                key=lambda x: -x["score"],
            )
            if len(options) > 1 and options[0]["score"] == options[1]["score"]:
                for o in options:
                    o["exact"] = False
        if m.adjustment:
            adjustments += m.amount
        if m.category == "Fee":
            fees -= m.amount
        if m.category == "Interest":
            interest += m.amount
        month = monthly.setdefault(
            str(m.day)[:7], {"deposits": ZERO, "withdrawals": ZERO}
        )
        month["deposits" if m.amount > 0 else "withdrawals"] += abs(m.amount)
        movements.append(
            {
                "id": m.id,
                "day": str(m.day),
                "description": m.description,
                "reference": m.reference,
                "external": m.external,
                "amount": str(m.amount),
                "lines": lines,
                "suggestions": options[:5],
                "adjustment": m.adjustment,
                "category": m.category,
                "correction": m.correction,
            }
        )
    adjusted = s.closing + transit - outstanding + corrections
    totals = {
        "statement": s.closing,
        "transit": transit,
        "outstanding": outstanding,
        "corrections": corrections,
        "adjusted_bank": adjusted,
        "base_books": gl - adjustments,
        "adjustments": adjustments,
        "adjusted_books": gl,
        "difference": adjusted - gl,
        "fees": fees,
        "interest": interest,
        "opening_gap": prior - b.opening,
    }
    return {
        "statement_id": s.id,
        "bank_id": b.id,
        "start": str(s.start),
        "end": str(s.end),
        "opening": str(s.opening),
        "source_hash": s.source["sha256"],
        "books": books,
        "movements": movements,
        "unmatched": unmatched,
        "monthly": {k: {a: str(v) for a, v in r.items()} for k, r in monthly.items()},
        "totals": {k: str(v) for k, v in totals.items()},
    }


def export(result):
    out = io.StringIO()
    writer = csv.writer(out)
    for key in ("statement_id", "bank_id", "start", "end", "opening", "source_hash"):
        writer.writerow([key, result[key]])
    for key, value in result["totals"].items():
        writer.writerow([key, value])
    writer.writerow(["unmatched", result["unmatched"]])
    writer.writerow(["month", "deposits", "withdrawals"])
    for month, data in result["monthly"].items():
        writer.writerow([month, *[data[k] for k in ("deposits", "withdrawals")]])
    for key in ["books", "movements"]:
        writer.writerow([key])
        for index, row in enumerate(result[key]):
            if not index:
                writer.writerow(row.keys())
            writer.writerow(
                [
                    "'" + str(v)
                    if k
                    in ("memo", "description", "reference", "external", "correction")
                    and v
                    else v
                    for k, v in row.items()
                ]
            )
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=bank.csv"},
    )


def register(app):
    from main import DB, Journal, Org, audit, open_period, post, require_admin, save

    @app.middleware("http")
    async def limit_upload(request: Request, call_next):
        if (
            request.method == "POST"
            and request.url.path.startswith("/api/banks/")
            and request.url.path.rstrip("/").endswith("/statements")
        ):
            size = request.headers.get("content-length", "")
            if not size.isdecimal() or len(size) > 8 or int(size) > 2200000:
                return Response(
                    '{"detail":"Provide Content-Length and limit encoded upload to 2.2 MB"}',
                    status_code=413,
                    media_type="application/json",
                )
        return await call_next(request)

    @app.get("/api/banks")
    def banks(db: DB, org: Org):
        result = []
        for b in db.scalars(select(Bank).filter_by(org=org).order_by(Bank.id)):
            balance = db.scalar(
                select(func.sum(Line.debit - Line.credit))
                .join(Entry, Entry.id == Line.entry_id)
                .where(Line.org == org, Line.account_id == b.cash, Entry.posted)
            )
            result.append(
                {
                    "id": b.id,
                    "name": b.name,
                    "institution": b.institution,
                    "last4": b.last4,
                    "cash": b.cash,
                    "currency": b.currency,
                    "start": b.start,
                    "opening": str(b.opening),
                    "active": b.active,
                    "balance": str(balance or ZERO),
                }
            )
        return result

    @app.post("/api/banks")
    def create(data: NewBank, db: DB, org: Org):
        lock(db, org)
        from cashflow import mappings

        require(
            mappings(db, org).get(data.cash, "Cash") == "Cash",
            "Account classified for other activity",
        )
        account = owned(db, org, Account, data.cash)
        require(
            account.kind == "Asset" and account.code != "1100",
            "Select a cash asset account",
        )
        require(
            not db.scalar(select(Bank.id).filter_by(org=org, cash=data.cash)),
            "Cash account already linked",
        )
        b = Bank(org=org, **data.model_dump())
        db.add(b)
        db.flush()
        audit(db, org, "bank.created", b.id)
        db.commit()
        return {"id": b.id}

    @app.post("/api/banks/{bank}/status")
    def status(bank: int, active: bool, db: DB, org: Org):
        require_admin(db)
        lock(db, org)
        b = owned(db, org, Bank, bank)
        b.active = active
        audit(db, org, "bank.activated" if active else "bank.deactivated", bank)
        db.commit()
        return {"active": active}

    @app.get("/api/banks/{bank}/statements")
    def history(bank: int, db: DB, org: Org):
        owned(db, org, Bank, bank)
        return [
            {
                "id": s.id,
                "start": s.start,
                "end": s.end,
                "opening": str(s.opening),
                "closing": str(s.closing),
                "status": s.status,
                "errors": s.errors,
                "source": s.source,
                "preparer": s.preparer,
            }
            for s in db.scalars(
                select(Statement)
                .filter_by(org=org, bank=bank)
                .order_by(Statement.id.desc())
            )
        ]

    @app.post("/api/banks/{bank}/statements")
    def upload(bank: int, data: Upload, db: DB, org: Org):
        lock(db, org)
        b = owned(db, org, Bank, bank)
        require(b.active, "Inactive bank")
        previous = latest(db, org, bank)
        s = Statement(
            org=org,
            bank=bank,
            start=data.start,
            end=data.end,
            opening=Decimal(data.opening),
            closing=Decimal(data.closing),
            source={
                "filename": data.filename,
                "sha256": sha256(data.content.encode()).hexdigest(),
                "mapping": data.mapping,
                "actor": db.info["actor"],
            },
        )
        rows, errors = parse(
            data,
            s,
            set(db.scalars(select(Movement.external).filter_by(org=org, bank=bank))),
        )
        if previous and previous.status != "Approved":
            errors.append("Approve or void the current statement first")
        if s.start > s.end or (
            s.start.toordinal() != previous.end.toordinal() + 1
            if previous
            else s.start != b.start
        ):
            errors.append("Invalid, overlapping or discontinuous dates")
        if s.opening != (previous.closing if previous else b.opening):
            errors.append("Opening balance does not agree")
        s.errors = errors
        s.status = "Rejected" if errors else "Draft"
        db.add(s)
        db.flush()
        if not errors:
            for row in rows:
                row.statement = s.id
            db.add_all(rows)
        audit(db, org, "statement." + s.status.lower(), s.id)
        db.commit()
        return {"id": s.id, "errors": errors, "status": s.status}

    @app.get("/api/reconciliations/{key}")
    def view(key: int, db: DB, org: Org, csv: bool = False):
        lock(db, org)
        s = owned(db, org, Statement, key)
        require(s.status not in ("Rejected", "Voided"), "Statement unavailable")
        result = s.snapshot or report(db, owned(db, org, Bank, s.bank), s)
        if csv:
            return export(result)
        reviews = db.scalars(
            select(Review).filter_by(org=org, statement=key).order_by(Review.id)
        ).all()
        return dict(**result, status=s.status, reviews=reviews)

    @app.post("/api/reconciliations/{key}")
    def change(key: int, data: Action, db: DB, org: Org):
        action = data.action
        actor = db.info["actor"]
        if action in ("approve", "reopen", "correct"):
            require_admin(db)
        if action == "adjust":
            movement = owned(db, org, Movement, data.movement)
            open_period(db, org, movement.day)
            db.expire(movement)
        lock(db, org)
        s = owned(db, org, Statement, key)
        b = owned(db, org, Bank, s.bank)
        require(
            b.active and latest(db, org, b.id) == s,
            "Only the latest active statement can change",
        )
        evidence = data.model_dump()
        if action == "reopen":
            from schedules import guard_day

            guard_day(db, org, s.end)
            require(
                s.status in ("Approved", "Completed") and data.notes,
                "Provide a reason to reopen a locked statement",
            )
            s.snapshot = None
            s.status = "In progress"
        elif action == "approve":
            require(
                s.status == "Completed" and actor != s.preparer and data.notes,
                "A different reviewer must approve with notes",
            )
            s.status = "Approved"
            evidence = s.snapshot
        else:
            require(s.status in ("Draft", "In progress"), "Locked statement")
            s.status = "In progress"
            if action == "complete":
                result = report(db, b, s)
                require(
                    not result["unmatched"]
                    and not Decimal(result["totals"]["difference"])
                    and not Decimal(result["totals"]["opening_gap"]),
                    "Resolve unmatched items and balance differences first",
                )
                s.snapshot = evidence = result
                s.status = "Completed"
                s.preparer = actor
            elif action == "void":
                require(data.notes, "Provide a reason")
                for row in db.scalars(
                    select(Movement).filter_by(org=org, statement=s.id)
                ):
                    require(
                        not row.adjustment
                        and not db.scalar(
                            select(Clearing.id).filter_by(movement=row.id)
                        ),
                        "Cancel matches first. Posted adjustments cannot be voided.",
                    )
                    row.external = None
                s.status = "Voided"
            elif action != "start":
                m = owned(db, org, Movement, data.movement)
                require(m.statement == key, "Wrong statement")
                existing = db.scalars(
                    select(Clearing).filter_by(org=org, movement=m.id)
                ).all()
                if action == "cancel":
                    if m.correction:
                        require_admin(db)
                    require(
                        (existing or m.correction) and not m.adjustment and data.notes,
                        "Provide a reason. Posted adjustments cannot be detached.",
                    )
                    evidence.update(
                        lines=[c.line for c in existing], correction=m.correction
                    )
                    for c in existing:
                        db.delete(c)
                    m.correction = None
                else:
                    require(not existing and not m.correction, "Already resolved")
                    if action == "correct":
                        require(data.notes, "Document verified bank error")
                        m.correction = data.notes
                    elif action == "adjust":
                        account = owned(db, org, Account, data.account)
                        incoming = m.amount > 0
                        require(
                            data.category
                            and account.kind == ("Revenue" if incoming else "Expense")
                            and data.category != ("Fee" if incoming else "Interest"),
                            "Check direction and income or expense account",
                        )
                        dr, cr = (
                            (b.cash, account.id) if incoming else (account.id, b.cash)
                        )
                        value = str(abs(m.amount))
                        journal = Journal(
                            day=m.day,
                            memo=f"Bank #{m.id} · {data.category} · {m.description[:120]}",
                            lines=[
                                {"account_id": dr, "debit": value},
                                {"account_id": cr, "credit": value},
                            ],
                        )
                        entry = save(db, org, journal, Entry(org=org))
                        post(db, org, entry)
                        audit(db, org, "entry.posted", entry.id)
                        m.adjustment = entry.id
                        m.category = data.category
                        evidence["entry"] = entry.id
                        db.add(
                            Clearing(
                                org=org,
                                movement=m.id,
                                line=next(
                                    l.id for l in entry.lines if l.account_id == b.cash
                                ),
                            )
                        )
                    else:
                        ids = set(data.lines)
                        available = [
                            l
                            for l, d, *_ in ledger(db, b, s.end)
                            if l.id in ids and d >= b.start
                        ]
                        require(
                            len(available) == len(data.lines)
                            and not db.scalar(
                                select(Clearing.id).where(Clearing.line.in_(ids))
                            )
                            and all((l.debit > 0) == (m.amount > 0) for l in available)
                            and sum(l.debit - l.credit for l in available) == m.amount,
                            "Select unused, same-direction cash lines totaling the exact amount",
                        )
                        for line in ids:
                            db.add(Clearing(org=org, movement=m.id, line=line))
        db.add(
            Review(
                org=org,
                statement=key,
                actor=actor,
                action=action,
                notes=data.notes,
                evidence=evidence,
            )
        )
        audit(db, org, "bank." + action, key)
        db.commit()
        return {"status": s.status}
