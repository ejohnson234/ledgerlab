"""Fresh synthetic organization only. Provision named users for independent review."""

import os
import secrets
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from demo import examples
from identity import provision
from main import app, engine

year = date.today().year
start = f"{year}-01-01"
end = f"{year}-12-31"


def login(org, user, password, role):
    with Session(engine) as db, db.begin():
        provision(db, org, user, role, password)
    response = TestClient(app).post(
        "/api/login", json={"org": org, "username": user, "password": password}
    )
    response.raise_for_status()
    return TestClient(
        app, headers={"Authorization": "Bearer " + response.json()["token"]}
    )


def send(c, path, **data):
    r = c.post("/api/" + path, json=data)
    if not r.is_success:
        raise ValueError(path, r.text[:400])
    return r.json()


def finish(c, a, annual=False, retained=None):
    key = send(c, "close", start=start, annual=annual, retained=retained)["id"]
    path = f"close/{key}"
    for i, note in enumerate(
        ["Checked register totals", "Agreed statements to trial balance"]
    ):
        send(c, path, action="complete", task=i, notes=note)
    send(c, path, action="submit", notes="Reviewed all controls")
    send(a, path, action="approve", notes="Independent review completed")
    return "/api/" + path


def build(token, password):
    base = examples(token)
    org = base.get("/api/me").json()["org"]
    suffix = secrets.token_hex(4)
    c = login(org, "prepare-" + suffix, secrets.token_urlsafe(24), "accountant")
    a = login(org, "review-" + suffix, password, "administrator")
    accounts = {x["code"]: x["id"] for x in c.get("/api/accounts").json()}
    for kind, items in [
        (
            "Asset",
            {
                "1010": "Reserve",
                "1200": "Prepaid insurance",
                "1500": "Equipment",
                "1590": "Accumulated depreciation",
            },
        ),
        ("Liability", {"2100": "Accrued salaries", "2200": "Notes payable"}),
        ("Equity", {"3100": "Retained earnings", "3200": "Distributions"}),
        ("Revenue", {"4100": "Gain on disposal"}),
        (
            "Expense",
            {
                "5300": "Insurance",
                "5400": "Salaries",
                "5500": "Depreciation",
                "5600": "Loss on disposal",
            },
        ),
    ]:
        for code, name in items.items():
            accounts[code] = send(c, "accounts", code=code, name=name, kind=kind)["id"]

    def gl(code):
        return accounts[str(code)]

    for code, role in [(1010, "Cash"), (2200, "Debt"), (3200, "Distribution")]:
        send(a, f"classifications/{gl(code)}?role={role}")

    def pair(dr, cr, value):
        return [
            {"account_id": gl(dr), "debit": str(value)},
            {"account_id": gl(cr), "credit": str(value)},
        ]

    def book(memo, dr, cr, value):
        key = send(c, "entries", memo=memo, day=start, lines=pair(dr, cr, value))["id"]
        send(c, f"entries/{key}/post")
        return next(
            (l["id"] for l in c.get("/api/acquisitions").json() if l["entry"] == key),
            None,
        )

    def plan(kind, ref, **terms):
        return send(c, "plans", kind=kind, reference=ref, description=ref, **terms)[
            "id"
        ]

    def run(key, through=end):
        for entry in send(c, f"plans/{key}/process?through={through}"):
            send(a, f"generated/{entry}/post")

    book("Working capital loan", 1000, 2200, 5000)
    book("Principal", 2200, 1000, 500)
    book("Draw", 3200, 1000, 200)
    book("Reserve transfer", 1010, 1000, 300)
    run(
        plan(
            "Prepaid",
            "Annual insurance",
            start=start,
            end=end,
            expense=gl(5300),
            acquisition=book("Policy", 1200, 1000, 12000),
        )
    )
    for i, life in enumerate([12, 24, 36]):
        key = plan(
            "Asset",
            f"Studio {i + 1}",
            start=start,
            life=life,
            category="Equipment",
            method="Declining" if i == 1 else "Straight",
            expense=gl(5500),
            contra=gl(1590),
            acquisition=book(
                f"Equipment {i + 1}", 1500, 2200 if i == 2 else 1000, life * 100
            ),
        )
        run(key, end if i else f"{year}-06-30")
        if not i:
            send(
                a,
                f"plans/{key}/dispose",
                day=f"{year}-07-01",
                proceeds="700",
                cash=gl(1000),
                gain=gl(4100),
                loss=gl(5600),
            )
    salary = plan(
        "Accrual",
        "Payroll Nov",
        amount="4000",
        start=f"{year}-11-30",
        reverse=True,
        expense=gl(5400),
        liability=gl(2100),
    )
    run(salary)
    run(salary)
    run(plan("Recurring", "Hosting", start=start, end=end, lines=pair(5200, 1000, 100)))
    monthly = finish(c, a)
    annual = finish(c, a, True, gl(3100))
    return c, a, monthly, annual, org, "review-" + suffix


if __name__ == "__main__":
    password = os.environ["DEMO_REVIEW_PASSWORD"]
    if len(password) < 14:
        raise ValueError("Use at least 14 characters")
    *_, org, user = build(os.environ["LEDGER_TOKEN"], password)
    print(org, user)
