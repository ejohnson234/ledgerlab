"""Month and fiscal year review, approval and historical evidence."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import Field
from sqlalchemy import select

from banking import ZERO, owned, require
from business import snapshot
from cashflow import flow, mappings, reconciliation
from models import (
    Account,
    Bank,
    Closing,
    Decision,
    Entry,
    Membership,
    Plan,
    Statement,
    User,
)
from schedules import Form, Text, account, details, journal, line, month, serialize


class Task(Form):
    name: Text
    assignee: int


class New(Form):
    start: date
    annual: bool = False
    retained: int | None = None
    tasks: list[Task] = Field(default_factory=list, max_length=50)


class Action(Form):
    action: Literal["complete", "submit", "approve", "reject", "reopen"]
    notes: str = Field(default="", max_length=1000)
    task: int | None = Field(default=None, ge=0)


def checks(db, c):
    from main import balance, statements

    org = c.org
    trial = balance(db, org, end=c.end)
    blocks = []
    exceptions = []
    if trial["debit"] != trial["credit"]:
        blocks.append("Unbalanced trial balance")
    for key in db.scalars(
        select(Entry.id).where(Entry.org == org, ~Entry.posted, Entry.day <= c.end)
    ):
        blocks.append(f"Draft journal {key}")
    for side in ["AR", "AP"]:
        if Decimal(snapshot(db, org, side, c.end)["difference"]):
            blocks.append(side + " control difference")
    for b in db.scalars(select(Bank).where(Bank.org == org, Bank.start <= c.end)):
        if not db.scalar(
            select(Statement.id).where(
                Statement.org == org,
                Statement.bank == b.id,
                Statement.status == "Approved",
                Statement.start <= c.end,
                Statement.end >= c.end,
            )
        ):
            exceptions.append("Missing approved statement · " + b.name)
    for p in db.scalars(select(Plan).filter_by(org=org, active=True)):
        due = details(db, p)["next"]
        if due and due <= str(c.end):
            blocks.append(f"Due · {p.reference} on {due}")
    controls = reconciliation(db, org, c.end)
    if any(Decimal(r["difference"]) for r in controls):
        blocks.append("Register difference")
    if any(not t.get("completed") for t in c.tasks):
        blocks.append("Checklist incomplete")
    cash = flow(db, org, c.start, c.end)
    exceptions.extend(cash["alerts"])
    if Decimal(cash["summary"]["difference"]):
        blocks.append("Cash flow difference")
    roles = mappings(db, org)
    accounts = {a.code: a for a in db.scalars(select(Account).filter_by(org=org))}
    preview = []
    opening = retained = change = ZERO
    if c.annual:
        if c.start > date.min:
            before = balance(db, org, end=c.start - timedelta(days=1))
            for row in before["rows"]:
                a = accounts[row["code"]]
                value = Decimal(row["credit"]) - Decimal(row["debit"])
                if a.id == c.retained:
                    opening = value
                if value and (
                    a.kind in ("Revenue", "Expense")
                    or roles.get(a.id) == "Distribution"
                ):
                    blocks.append("Close preceding fiscal year first")
                    break
        for r in trial["rows"]:
            a = accounts[r["code"]]
            value = Decimal(r["debit"]) - Decimal(r["credit"])
            if a.id == c.retained:
                retained = -value
            if value and (
                a.kind in ("Revenue", "Expense") or roles.get(a.id) == "Distribution"
            ):
                preview.append(line(a.id, -value))
                change -= value
        if change:
            preview.append(line(c.retained, -change))
    return {
        "blocks": blocks,
        "exceptions": exceptions,
        "trial": trial,
        "statements": statements(db, org, c.start, c.end),
        "cash": cash,
        "controls": controls,
        "preview": preview,
        "opening_equity": str(opening),
        "equity_activity": str(retained - opening),
        "transfer": str(change),
        "ending_equity": str(retained + change),
        "tasks": c.tasks,
    }


def register(app):
    from main import DB, Org, audit, balance, require_admin

    @app.get("/api/close")
    def listing(db: DB, org: Org):
        people = db.execute(
            select(User.id, User.username)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.org == org, Membership.role != "read-only")
        ).all()
        return {
            "people": [{"id": i, "name": n} for i, n in people],
            "closes": db.scalars(
                select(Closing)
                .filter_by(org=org)
                .order_by(Closing.end.desc(), Closing.annual.desc())
            ).all(),
        }

    @app.post("/api/close")
    def create(data: New, db: DB, org: Org):
        serialize(db, org)
        require(data.start.day == 1, "Start on the first of a month")
        end = month(data.start, 11 if data.annual else 0, True)
        if data.annual:
            account(db, org, data.retained, "Equity")
            require(
                mappings(db, org).get(data.retained) != "Distribution",
                "Choose retained earnings",
            )
        require(
            not db.scalar(
                select(Closing.id).where(
                    Closing.org == org,
                    Closing.annual == data.annual,
                    Closing.start <= end,
                    Closing.end >= data.start,
                )
            ),
            "Overlapping close",
        )
        people = {r["id"]: r["name"] for r in listing(db, org)["people"]}
        tasks = [
            {"name": "Review adjustments", "assignee": None},
            {"name": "Review financial statements", "assignee": None},
        ]
        for t in data.tasks:
            require(t.assignee in people, "Choose a member")
            tasks.append(
                {"name": t.name, "assignee": t.assignee, "username": people[t.assignee]}
            )
        c = Closing(
            org=org,
            start=data.start,
            end=end,
            annual=data.annual,
            retained=data.retained if data.annual else None,
            status="Draft",
            tasks=tasks,
        )
        db.add(c)
        db.flush()
        audit(db, org, "close.created", c.id)
        db.commit()
        return c

    @app.get("/api/close/{key}")
    def view(key: int, db: DB, org: Org):
        c = owned(db, org, Closing, key)
        history = db.scalars(
            select(Decision).filter_by(org=org, closing=key).order_by(Decision.id)
        ).all()
        return {
            "close": c,
            "history": history,
            "report": history[-1].snapshot if c.status == "Closed" else checks(db, c),
        }

    @app.post("/api/close/{key}")
    def change(key: int, data: Action, db: DB, org: Org):
        serialize(db, org)
        c = owned(db, org, Closing, key)
        actor = db.info["actor"]
        action = data.action
        require(actor != "Organization key", "Individual sign-in required")
        if action in ("approve", "reject", "reopen"):
            require_admin(db)
        evidence = {}
        entry = None
        if action == "reopen":
            require(
                c.status == "Closed" and data.notes,
                "Reopening requires a closed period and reason",
            )
            require(
                not db.scalar(
                    select(Closing.id).where(
                        Closing.org == org,
                        Closing.id != key,
                        Closing.status.in_(["Closed", "Pending review"]),
                        (Closing.end > c.end)
                        | ((Closing.end == c.end) & Closing.annual),
                    )
                ),
                "Reopen later closes first",
            )
            prior = db.scalar(
                select(Decision)
                .filter_by(org=org, closing=key, action="approve")
                .order_by(Decision.id.desc())
            )
            if prior.entry:
                source = owned(db, org, Entry, prior.entry)
                db.info["fiscal"] = True
                entry = journal(
                    db,
                    org,
                    c.end,
                    f"Reopen fiscal close {key}",
                    [line(l.account_id, l.credit - l.debit) for l in source.lines],
                    True,
                    source.id,
                ).id
            c.status = "In progress"
            c.tasks = [
                {k: v for k, v in t.items() if k in ("name", "assignee", "username")}
                for t in c.tasks
            ]
        elif action in ("approve", "reject"):
            require(
                c.status == "Pending review" and c.preparer != actor and data.notes,
                "Independent review and notes required",
            )
            if action == "reject":
                c.status = "In progress"
            else:
                evidence = checks(db, c)
                require(not evidence["blocks"], "Close controls failed")
                submitted = db.scalar(
                    select(Decision)
                    .filter_by(org=org, closing=key, action="submit")
                    .order_by(Decision.id.desc())
                )
                require(
                    evidence == submitted.snapshot,
                    "Controls changed. Reject and resubmit.",
                )
                if evidence["preview"]:
                    db.info["fiscal"] = True
                    entry = journal(
                        db, org, c.end, f"Fiscal close {key}", evidence["preview"], True
                    ).id
                evidence["post_trial"] = balance(db, org, end=c.end)
                if c.annual:
                    for row in evidence["post_trial"]["rows"]:
                        a = db.scalar(
                            select(Account).filter_by(org=org, code=row["code"])
                        )
                        value = Decimal(row["credit"]) - Decimal(row["debit"])
                        if a.id == c.retained:
                            require(
                                value == Decimal(evidence["ending_equity"]),
                                "Retained earnings mismatch",
                            )
                        if a.kind in ("Revenue", "Expense"):
                            require(not value, "Temporary account did not clear")
                c.status = "Closed"
        else:
            require(c.status in ("Draft", "In progress"), "Close locked")
            if action == "complete":
                require(
                    data.task is not None and data.task < len(c.tasks) and data.notes,
                    "Select task and attach evidence",
                )
                tasks = list(c.tasks)
                t = tasks[data.task]
                require(
                    not t["assignee"] or actor.split(" ")[0] == str(t["assignee"]),
                    "Assigned member required",
                )
                tasks[data.task] = dict(
                    **{
                        k: v
                        for k, v in t.items()
                        if k in ("name", "assignee", "username")
                    },
                    actor=actor,
                    completed=datetime.now(UTC).isoformat(),
                    evidence=data.notes,
                )
                c.tasks = tasks
                c.status = "In progress"
                evidence = tasks[data.task]
            else:
                require(
                    not db.scalar(
                        select(Closing.id).where(
                            Closing.org == org, Closing.status == "Pending review"
                        )
                    ),
                    "Another review pending",
                )
                require(
                    not db.scalar(
                        select(Closing.id).where(
                            Closing.org == org,
                            Closing.status == "Closed",
                            (Closing.end > c.end)
                            | ((Closing.end == c.end) & Closing.annual),
                        )
                    ),
                    "A later close is locked",
                )
                evidence = checks(db, c)
                require(
                    not evidence["blocks"]
                    and (not evidence["exceptions"] or data.notes),
                    "Resolve blockers and document exceptions",
                )
                c.preparer = actor
                c.status = "Pending review"
        db.add(
            Decision(
                org=org,
                closing=key,
                actor=actor,
                action=action,
                notes=data.notes,
                snapshot=evidence,
                entry=entry,
            )
        )
        audit(db, org, "close." + action, key)
        db.commit()
        return c
