"""Explicit import for an untouched Milestone 2 sample only."""

import argparse
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from main import engine
from models import Account, Entry, Organization, Party
from seed import EVENTS, link_examples


def link(db, org):
    def verify(condition):
        if not condition:
            raise ValueError(
                "Expected an untouched six-entry Alder sample without profiles"
            )

    tenant = db.scalar(select(Organization).filter_by(id=org).with_for_update())
    verify(tenant and tenant.name == "Alder Design Studio")
    verify(not db.scalar(select(Party.id).filter_by(org=org)))
    accounts = db.scalars(
        select(Account).filter_by(org=org).order_by(Account.code)
    ).all()
    verify(
        [a.code for a in accounts]
        == ["1000", "1100", "2000", "3000", "4000", "5100", "5200"]
    )
    rows = db.scalars(
        select(Entry).filter_by(org=org).order_by(Entry.day).with_for_update()
    ).all()
    verify(len(rows) == len(EVENTS))
    year = rows[0].day.year
    ids = {}
    for row, (day, memo, a, b, amount) in zip(rows, EVENTS):
        verify(
            row.posted
            and not row.reversal_of
            and row.memo == memo
            and row.day.isoformat() == f"{year}-01-{day:02}"
        )
        verify(
            [(l.account_id, l.debit, l.credit) for l in row.lines]
            == [
                (accounts[a].id, Decimal(amount), 0),
                (accounts[b].id, 0, Decimal(amount)),
            ]
        )
        ids[day] = row.id
    link_examples(db, org, year, ids, accounts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("organization", type=int)
    with Session(engine) as db, db.begin():
        link(db, parser.parse_args().organization)
