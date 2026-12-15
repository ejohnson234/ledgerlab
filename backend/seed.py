"""Provision a synthetic ledger using the same rules as API writes."""

import os
from datetime import date

from sqlalchemy.orm import Session

from main import Journal, digest, engine, post, save
from models import Account, Document, Entry, Organization, Party, Payment, Period


def link_examples(db, org, year, entries, accounts):
    for side, name, day, paid, total, amount, number in [
        ("AR", "Finch Coffee", 3, 8, "4250.00", "2500.00", "INV-001"),
        ("AP", "Pixel Cloud", 5, 9, "89.95", "89.95", "BILL-001"),
    ]:
        sale = side == "AR"
        party = Party(
            org=org,
            side=side,
            name=name,
            code=side + "001",
            terms=15,
            address="Portland, OR",
            contact="billing@" + name.lower().replace(" ", "") + ".example",
        )
        db.add(party)
        db.flush()
        doc = Document(
            org=org,
            party_id=party.id,
            number=number,
            reference=None if sale else "PIX-100",
            attachment="",
            day=date(year, 1, day),
            due=date(year, 1, day + 15),
            items=[
                {
                    "description": "Brand identity" if sale else "Design software",
                    "quantity": "1",
                    "price": total,
                    "total": total,
                    "account_id": None if sale else accounts[6].id,
                }
            ],
            discount=0,
            total=total,
            entry_id=entries[day],
        )
        db.add(doc)
        db.flush()
        db.add(
            Payment(
                org=org,
                document_id=doc.id,
                amount=amount,
                entry_id=entries[paid],
                reference="ACH-" + number,
                method="ACH",
            )
        )


EVENTS = [
    (1, "Owner investment", 0, 3, "15000.00"),
    (2, "January studio lease", 5, 0, "1600.00"),
    (3, "Brand identity invoice · Finch Coffee", 1, 4, "4250.00"),
    (5, "Design software subscription on credit", 6, 2, "89.95"),
    (8, "Finch Coffee · partial payment", 0, 1, "2500.00"),
    (9, "Pay software bill", 2, 0, "89.95"),
]


def original_ledger(db, token):
    if len(token) < 32:
        raise ValueError("Use a high entropy key of at least 32 characters")
    org = Organization(name="Alder Design Studio", token_hash=digest(token))
    db.add(org)
    db.flush()
    year = date.today().year
    db.add(Period(org=org.id, start_date=date(year, 1, 1), end_date=date(year, 12, 31)))
    accounts = []
    for code, name, kind in [
        ("1000", "Checking", "Asset"),
        ("1100", "Accounts receivable", "Asset"),
        ("2000", "Accounts payable", "Liability"),
        ("3000", "Owner capital", "Equity"),
        ("4000", "Design services", "Revenue"),
        ("5100", "Studio rent", "Expense"),
        ("5200", "Software", "Expense"),
    ]:
        accounts.append(Account(org=org.id, code=code, name=name, kind=kind))
    db.add_all(accounts)
    db.flush()
    entries = {}
    for day, memo, a, b, amount in EVENTS:
        data = Journal(
            day=date(year, 1, day),
            memo=memo,
            lines=[
                {"account_id": accounts[a].id, "debit": amount},
                {"account_id": accounts[b].id, "credit": amount},
            ],
        )
        entry = save(db, org.id, data, Entry(org=org.id))
        post(db, org.id, entry)
        entries[day] = entry.id
    return org.id, year, entries, accounts


def seed(db, token):
    org, year, entries, accounts = original_ledger(db, token)
    link_examples(db, org, year, entries, accounts)
    return org


if __name__ == "__main__":
    with Session(engine) as db, db.begin():
        seed(db, os.environ["LEDGER_TOKEN"])
