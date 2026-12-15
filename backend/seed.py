"""Provision a synthetic ledger using the same rules as API writes."""

import os
from datetime import date

from main import Journal, digest, engine, post, save
from models import Account, Entry, Organization, Period
from sqlalchemy.orm import Session


def seed(db, token):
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
    for day, memo, a, b, amount in [
        (1, "Owner investment", 0, 3, "15000.00"),
        (2, "January studio lease", 5, 0, "1600.00"),
        (3, "Brand identity invoice · Finch Coffee", 1, 4, "4250.00"),
        (5, "Design software subscription on credit", 6, 2, "89.95"),
        (8, "Finch Coffee · partial payment", 0, 1, "2500.00"),
        (9, "Pay software bill", 2, 0, "89.95"),
    ]:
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
    return org.id


if __name__ == "__main__":
    with Session(engine) as db, db.begin():
        seed(db, os.environ["LEDGER_TOKEN"])
