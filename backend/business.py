"""Service invoices and vendor bills share one allocation and reversal policy."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from models import Account, Document, Entry, Line, Party, Payment

Side = Literal["AR", "AP"]
Label = Annotated[str, Field(min_length=1, max_length=80)]
Price = Annotated[str, Field(pattern=r"^[0-9]{1,16}([.][0-9]{1,2})?$")]
ZERO = Decimal("0.00")
CONTROL = {"AR": "1100", "AP": "2000"}


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Form):
    side: Side
    code: Label
    name: Label
    address: str = Field(default="", max_length=500)
    contact: str = Field(default="", max_length=200)
    terms: int = Field(default=30, ge=0, le=365)


class Status(Form):
    active: bool


class Item(Form):
    description: str = Field(min_length=1, max_length=200)
    quantity: Price = "1"
    price: Price
    account_id: int | None = None


class Draft(Form):
    party_id: int
    number: Label
    reference: Label | None = None
    attachment: str = Field(default="", max_length=300)
    day: date
    due: date
    items: list[Item] = Field(min_length=1, max_length=499)
    discount: Price = "0"


class Receipt(Form):
    reference: Label
    method: Label
    amount: Price
    day: date


def require(ok, message, status=422):
    if not ok:
        raise HTTPException(status, message)


def locked(db, org, model, key):
    row = db.scalar(select(model).filter_by(org=org, id=key).with_for_update())
    require(row, "Record unavailable", 404)
    return row


def allocations(db, org, doc_id=None):
    undo = aliased(Entry)
    return db.execute(
        select(Payment, Entry.day, undo.day)
        .join(Entry, Entry.id == Payment.entry_id)
        .outerjoin(undo, undo.reversal_of == Entry.id)
        .where(
            Payment.org == org,
            Payment.document_id == doc_id if doc_id is not None else True,
        )
        .order_by(Entry.day, Payment.id)
    ).all()


def guard_reversal(db, org, entry_id, day):
    doc = db.scalar(
        select(Document).filter_by(org=org, entry_id=entry_id).with_for_update()
    )
    payment = db.scalar(select(Payment).filter_by(org=org, entry_id=entry_id))
    if payment:
        doc = locked(db, org, Document, payment.document_id)
    if doc:
        for _, paid, undone in allocations(db, org, doc.id):
            require(
                (undone or paid) <= day, "Choose a date after the latest activity", 409
            )
            require(payment or undone, "Reverse all payments first", 409)


def accounts(db, org):
    return {a.code: a for a in db.scalars(select(Account).filter_by(org=org))}


def posting_lines(db, org, doc, side, amount=None):
    chart = accounts(db, org)

    def account(code, kind):
        require(
            code in chart and chart[code].kind == kind, f"Missing {kind} account {code}"
        )
        return chart[code].id

    sale = side == "AR"
    control = account(CONTROL[side], "Asset" if sale else "Liability")
    if amount is not None:
        cash = account("1000", "Asset")
        debit, credit = (cash, control) if sale else (control, cash)
        return [
            {"account_id": debit, "debit": str(amount)},
            {"account_id": credit, "credit": str(amount)},
        ]
    if sale:
        return [
            {"account_id": control, "debit": str(doc.total)},
            {"account_id": account("4000", "Revenue"), "credit": str(doc.total)},
        ]
    allowed = {
        a.id
        for a in chart.values()
        if a.kind in ("Expense", "Asset") and a.code not in ("1000", "1100")
    }
    require(
        all(i["account_id"] in allowed for i in doc.items),
        "Select an expense or non-control asset",
    )
    return [{"account_id": i["account_id"], "debit": i["total"]} for i in doc.items] + [
        {"account_id": control, "credit": str(doc.total)}
    ]


def register(app):
    from main import DB, Journal, Org, audit, post, save

    def finish(db, org, row, action):
        try:
            db.add(row)
            db.flush()
            audit(db, org, action, row.id)
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(409, "Duplicate identifier or reference") from error
        return {"id": row.id, "entry_id": getattr(row, "entry_id", None)}

    def journal(db, org, day, memo, lines):
        entry = save(db, org, Journal(day=day, memo=memo, lines=lines), Entry(org=org))
        post(db, org, entry)
        audit(db, org, "entry.posted", entry.id)
        return entry.id

    @app.post("/api/parties")
    def create_party(data: Profile, db: DB, org: Org):
        data.code = data.code.upper()
        return finish(db, org, Party(org=org, **data.model_dump()), "party.created")

    @app.post("/api/parties/{key}/status")
    def status(key: int, data: Status, db: DB, org: Org):
        party = locked(db, org, Party, key)
        party.active = data.active
        return finish(
            db, org, party, "party.activated" if data.active else "party.deactivated"
        )

    @app.post("/api/documents")
    def draft(data: Draft, db: DB, org: Org):
        party = locked(db, org, Party, data.party_id)
        require(
            party.active and data.day <= data.due, "Check active party and due date"
        )
        discount = Decimal(data.discount)
        if party.side == "AP":
            require(
                data.reference and not discount,
                "Bills require a vendor reference and net prices",
            )
        else:
            require(
                not data.reference and all(i.account_id is None for i in data.items),
                "Service invoices use account 4000",
            )
        items = []
        total = ZERO
        for item in data.items:
            require(Decimal(item.quantity) <= 999999, "Quantity too large")
            amount = (Decimal(item.price) * Decimal(item.quantity)).quantize(
                ZERO, rounding=ROUND_HALF_UP
            )
            require(0 < amount < 10**16, "Invalid line total")
            items.append(dict(**item.model_dump(), total=str(amount)))
            total += amount
        require(0 < total - discount < 10**16, "Invalid net total")
        doc = Document(
            org=org,
            party_id=party.id,
            day=data.day,
            due=data.due,
            number=data.number.upper(),
            reference=data.reference.upper() if data.reference else None,
            attachment=data.attachment,
            items=items,
            total=total - discount,
            discount=discount,
        )
        posting_lines(db, org, doc, party.side)
        return finish(db, org, doc, "document.created")

    @app.post("/api/documents/{key}/post")
    def issue(key: int, db: DB, org: Org):
        doc = locked(db, org, Document, key)
        if doc.entry_id:
            return {"id": key, "entry_id": doc.entry_id}
        party = locked(db, org, Party, doc.party_id)
        require(party.active, "Inactive party", 409)
        doc.entry_id = journal(
            db, org, doc.day, doc.number, posting_lines(db, org, doc, party.side)
        )
        return finish(db, org, doc, "document.posted")

    @app.post("/api/documents/{key}/payments")
    def pay(key: int, data: Receipt, db: DB, org: Org):
        doc = locked(db, org, Document, key)
        ref = data.reference.upper()
        amount = Decimal(data.amount)
        remaining = doc.total
        latest = doc.day
        for p, paid, undo in allocations(db, org, key):
            if p.reference == ref:
                require(
                    (paid, p.amount, p.method) == (data.day, amount, data.method),
                    "Reference already used",
                    409,
                )
                return {"id": p.id, "entry_id": p.entry_id}
            latest = max(latest, undo or paid)
            if not undo:
                remaining -= p.amount
        require(
            doc.entry_id
            and not db.scalar(
                select(Entry.id).filter_by(org=org, reversal_of=doc.entry_id)
            ),
            "Choose a posted, unreversed document",
            409,
        )
        require(
            latest <= data.day and 0 < amount <= remaining,
            "Check payment date and available balance",
            409,
        )
        side = db.get(Party, doc.party_id).side
        entry = journal(
            db,
            org,
            data.day,
            f"Payment {ref} · {doc.number}",
            posting_lines(db, org, doc, side, amount),
        )
        return finish(
            db,
            org,
            Payment(
                org=org,
                document_id=key,
                entry_id=entry,
                reference=ref,
                method=data.method,
                amount=amount,
            ),
            "payment.posted",
        )

    @app.get("/api/operations/{side}")
    def report(side: Side, db: DB, org: Org, as_of: date | None = None):
        # Keep journal and subledger reads on the same snapshot after authorization.
        db.rollback()
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        return snapshot(db, org, side, as_of or date.today())


def snapshot(db, org, side, end):
    buckets = ["Current", "1–30", "31–60", "61–90", "91+"]
    aging = dict.fromkeys(buckets, ZERO)
    parties = {
        p.id: {
            "id": p.id,
            "code": p.code,
            "name": p.name,
            "terms": p.terms,
            "address": p.address,
            "contact": p.contact,
            "active": p.active,
            "balance": ZERO,
        }
        for p in db.scalars(
            select(Party).filter_by(org=org, side=side).order_by(Party.name)
        )
    }
    reversals = dict(
        db.execute(
            select(Entry.reversal_of, Entry.day).where(
                Entry.org == org, Entry.reversal_of.is_not(None), Entry.day <= end
            )
        ).all()
    )
    documents = []
    linked = set()
    history = {}
    for row in allocations(db, org):
        history.setdefault(row[0].document_id, []).append(row)
    for d in db.scalars(
        select(Document)
        .where(Document.org == org, Document.party_id.in_(parties), Document.day <= end)
        .order_by(Document.day, Document.id)
    ):
        balance = d.total if d.entry_id else ZERO
        linked.add(d.entry_id)
        payments = []
        for p, day, undo in history.get(d.id, []):
            if day > end:
                continue
            linked.add(p.entry_id)
            if not undo or undo > end:
                balance -= p.amount
                undo = None
            payments.append(
                {
                    "entry_id": p.entry_id,
                    "reference": p.reference,
                    "method": p.method,
                    "amount": str(p.amount),
                    "day": day,
                    "reversed": undo,
                }
            )
        undo = reversals.get(d.entry_id)
        if undo:
            balance = ZERO
        status = (
            "Draft"
            if not d.entry_id
            else "Reversed"
            if undo
            else "Paid"
            if not balance
            else "Partial"
            if balance < d.total
            else "Unpaid"
        )
        days = (end - d.due).days
        bucket = buckets[sum(days > x for x in (0, 30, 60, 90))]
        aging[bucket] += balance
        parties[d.party_id]["balance"] += balance
        documents.append(
            {
                "id": d.id,
                "party_id": d.party_id,
                "entry_id": d.entry_id,
                "number": d.number,
                "reference": d.reference,
                "attachment": d.attachment,
                "day": d.day,
                "due": d.due,
                "items": d.items,
                "discount": str(d.discount),
                "subtotal": str(d.total + d.discount),
                "total": str(d.total),
                "balance": str(balance),
                "status": status,
                "reversed": undo,
                "bucket": bucket if balance else None,
                "payments": payments,
            }
        )
    control = ZERO
    manual = []
    query = (
        select(Entry, Line.debit - Line.credit)
        .select_from(Line)
        .join(Entry, Line.entry_id == Entry.id)
        .join(Account, Line.account_id == Account.id)
        .where(
            Entry.org == org,
            Entry.posted,
            Entry.day <= end,
            Account.code == CONTROL[side],
        )
    )
    for entry, value in db.execute(query):
        signed = value if side == "AR" else -value
        control += signed
        if (entry.reversal_of or entry.id) not in linked:
            manual.append(
                {"entry_id": entry.id, "memo": entry.memo, "amount": str(signed)}
            )
    total = sum(aging.values(), ZERO)
    for party in parties.values():
        party["balance"] = str(party["balance"])
    return {
        "parties": list(parties.values()),
        "documents": documents,
        "aging": {k: str(v) for k, v in aging.items()},
        "total": str(total),
        "control": str(control),
        "difference": str(control - total),
        "unlinked": manual,
    }
