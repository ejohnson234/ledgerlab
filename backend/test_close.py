import secrets
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D

import pytest

from close_demo import build, end, send, start, year
from schedules import Terms, schedule
from test_ledger import member, tenant


def test_demo():
    c, a, m, y, _, _ = build(secrets.token_hex(32), secrets.token_hex(24))
    monthly = c.get(m).json()
    assert monthly["close"]["status"] == "Closed"
    assert monthly["report"]["post_trial"] == monthly["report"]["trial"]
    r = c.get(y).json()["report"]
    assert r["trial"]["debit"] == r["trial"]["credit"] == "31255.22"
    assert r["post_trial"]["debit"] == r["post_trial"]["credit"] == "26055.22"
    assert all(
        D(row["debit"]) == D(row["credit"]) == 0
        for row in r["post_trial"]["rows"]
        if row["kind"] in ("Revenue", "Expense")
    )
    assert r["ending_equity"] == r["transfer"] == "-13545.17"
    assert all(D(x["difference"]) == 0 for x in r["controls"])
    assert len(r["controls"]) == 3
    plans = c.get("/api/plans").json()
    assert [p["recognized"] for p in plans] == [
        "12000.00",
        "600.00",
        "1555.22",
        "1200.00",
        "0.00",
        "1200.00",
    ]
    assert plans[2]["remaining"] == "844.78"
    args = {"start": start, "end": end}

    def statements():
        return c.get("/api/statements", params=args).json()

    assert (
        statements()["closed_earnings"] == "-13345.17" and D(statements()["prior"]) == 0
    )
    assert statements()["earnings"] == "-13345.17"
    assert (
        statements()["totals"]["Asset"]
        == statements()["liabilities_and_equity"]
        == "9754.83"
    )
    reports = c.get(
        "/api/cash-flow", params=dict(**args, compare_start=start, compare_end=end)
    ).json()
    assert reports[0] == reports[1] == r["cash"]
    assert reports[0]["summary"] == {
        "opening": "0.00",
        "operating": "-11639.95",
        "investing": "-2900.00",
        "financing": "19300.00",
        "net": "4760.05",
        "ending": "4760.05",
        "ledger": "4760.05",
        "difference": "0.00",
    }
    assert reports[0]["breakdown"]["Depreciation"] == "3355.22"
    assert reports[0]["breakdown"]["Disposal adjustments"] == "-100.00"
    assert reports[0]["noncash"][0]["amounts"] == {
        "Investing": "-3600.00",
        "Debt": "3600.00",
    }
    assert not any(x["memo"] == "Reserve transfer" for x in reports[0]["rows"])
    assert (
        "operating,-11639.95"
        in c.get("/api/cash-flow", params=dict(**args, export=True)).text
    )
    assert a.post(y, json={"action": "approve", "notes": "again"}).status_code == 409
    assert a.post(y, json={"action": "reopen"}).status_code == 409
    assert (
        a.post(m, json={"action": "reopen", "notes": "out of order"}).status_code == 409
    )
    assert a.post(y, json={"action": "reopen", "notes": "correction"}).is_success
    assert statements()["earnings"] == "-13345.17"
    assert a.get(y).json()["history"][-2]["snapshot"] == r


@pytest.mark.parametrize(
    "kind,method,residual",
    [
        ("Prepaid", "Straight", "0"),
        ("Asset", "Straight", "1"),
        ("Asset", "Declining", "4"),
    ],
)
def test_rounding(kind, method, residual):
    terms = Terms(
        kind=kind,
        reference="X",
        description="Y",
        start="2026-01-15",
        end="2026-03-20",
        amount="10",
        life=3,
        residual=residual,
        method=method,
    )
    values = [v for _, v, _ in schedule(terms)]
    assert sum(values) == 10 - D(residual)
    if kind == "Prepaid":
        assert values == [D("3.33"), D("3.33"), D("3.34")]


def test_recurring():
    c, _ = tenant()
    other, _ = tenant()
    accounts = c.get("/api/accounts").json()
    t = {
        "kind": "Recurring",
        "reference": "R",
        "description": "Rent",
        "start": f"{year}-01-31",
        "end": end,
        "frequency": 3,
        "lines": [
            {"account_id": accounts[-1]["id"], "debit": "4"},
            {"account_id": accounts[0]["id"], "credit": "4"},
        ],
    }
    key = send(c, "plans", **t)["id"]
    path = f"/api/plans/{key}/process?through={end}"
    assert other.post(path).status_code == 404
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: c.post(path).json(), range(2)))
    assert sorted(map(len, results)) == [0, 4]
    entry = max(results, key=len)[0]
    assert c.post(f"/api/entries/{entry}/post").status_code == 409
    assert c.post(f"/api/generated/{entry}/post").is_success
    assert c.post(f"/api/generated/{entry}/post").status_code == 409
    assert c.get("/api/plans").json()[0]["schedule"][1]["day"] == f"{year}-04-30"
    assert c.post("/api/plans", json=t).status_code == 409
    send(c, f"plans/{key}/toggle")
    assert c.post(path).status_code == 409


def test_locks():
    _, org = tenant()
    writer, _ = member(org, "accountant")
    reader, _ = member(org, "read-only")
    admin, _ = member(org, "administrator")
    assert reader.post("/api/close", json={"start": start}).status_code == 403
    key = send(writer, "close", start=start)["id"]
    path = f"/api/close/{key}"
    assert writer.post(path, json={"action": "submit"}).status_code == 409
    for i in range(2):
        send(writer, f"close/{key}", action="complete", task=i, notes="Agreed")
    send(writer, f"close/{key}", action="submit")
    assert (
        writer.post(path, json={"action": "approve", "notes": "self"}).status_code
        == 403
    )
    accounts = writer.get("/api/accounts").json()
    j = {
        "day": start,
        "memo": "Late",
        "lines": [
            {"account_id": accounts[-1]["id"], "debit": "1"},
            {"account_id": accounts[0]["id"], "credit": "1"},
        ],
    }
    assert writer.post("/api/entries", json=j).status_code == 409
    send(admin, f"close/{key}", action="reject", notes="Review again")
    send(writer, f"close/{key}", action="submit")
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(
                lambda _: (
                    admin.post(
                        path, json={"action": "approve", "notes": "Verified"}
                    ).status_code
                ),
                range(2),
            )
        ) == [200, 409]
    assert writer.post("/api/entries", json=j).status_code == 409
    send(admin, f"close/{key}", action="reopen", notes="Correction")
    assert writer.post("/api/entries", json=j).is_success
    assert any(
        "Draft journal" in s for s in writer.get(path).json()["report"]["blocks"]
    )


def test_loss():
    _, org = tenant()
    a, _ = member(org, "administrator")
    cash, *_, expense = a.get("/api/accounts").json()

    def asset(code):
        return send(a, "accounts", code=code, name=code, kind="Asset")["id"]

    gl = asset("1510")
    e = send(
        a,
        "entries",
        day=start,
        memo="Laptop",
        lines=[
            {"account_id": gl, "debit": "300"},
            {"account_id": cash["id"], "credit": "300"},
        ],
    )
    send(a, f"entries/{e['id']}/post")
    source = a.get("/api/acquisitions").json()[0]
    t = {
        "kind": "Asset",
        "reference": "Asset",
        "description": "Laptop",
        "start": start,
        "expense": expense["id"],
        "acquisition": source["id"],
        "category": "IT",
        "contra": asset("1591"),
    }
    p = send(a, "plans", **t)
    assert a.post("/api/plans", json={**t, "reference": "copy"}).status_code == 409
    gain = next(x for x in a.get("/api/accounts").json() if x["kind"] == "Revenue")
    r = send(
        a,
        f"plans/{p['id']}/dispose",
        day=start,
        proceeds="0",
        cash=cash["id"],
        gain=gain["id"],
        loss=expense["id"],
    )
    assert r["gain"] == "-300.00"
    flow = a.get("/api/cash-flow", params={"start": start, "end": end}).json()[0]
    assert flow["breakdown"]["Disposal adjustments"] == "300.00"
    assert flow["summary"]["difference"] == "0.00"


def test_accrual_approval_and_reversal():
    _, org = tenant()
    c, _ = member(org, "accountant")
    admin, _ = member(org, "administrator")
    expense = c.get("/api/accounts").json()[-1]["id"]
    payable = send(
        c, "accounts", code="2140", kind="Liability", name="Accrued salaries"
    )["id"]
    key = send(
        c,
        "plans",
        kind="Accrual",
        description="Salaries",
        reference="S1",
        start=start,
        expense=expense,
        liability=payable,
        amount="4000",
        reverse=True,
    )["id"]
    path = f"plans/{key}/process?through={end}"
    (initial,) = send(c, path)
    assert not send(c, path)
    assert c.post(f"/api/generated/{initial}/post").status_code == 403
    send(admin, f"generated/{initial}/post")
    (reverse,) = send(c, path)
    send(admin, f"generated/{reverse}/post")
    assert not send(c, path)
    posted = next(e for e in c.get("/api/entries").json() if e["id"] == reverse)
    assert posted["reversal_of"] == initial and posted["day"] == f"{year}-02-01"
    assert (
        posted["lines"][0]["account_id"] == payable
        and posted["lines"][0]["debit"] == "4000.00"
    )
    assert (
        admin.post(f"/api/entries/{initial}/reverse", json={"day": end}).status_code
        == 409
    )


def test_bank_exception_and_racing_submit():
    _, org = tenant()
    c, _ = member(org, "accountant")
    cash, *_, expense = c.get("/api/accounts").json()
    send(
        c,
        "banks",
        cash=cash["id"],
        name="Main",
        institution="Local",
        last4="1000",
        start=start,
        opening="0",
    )
    key = send(c, "close", start=start)["id"]
    path = f"/api/close/{key}"
    for i in range(2):
        send(c, f"close/{key}", action="complete", task=i, notes="Evidence")
    assert c.post(path, json={"action": "submit"}).status_code == 409

    def submit():
        return c.post(
            path, json={"action": "submit", "notes": "Bank statement delayed"}
        ).status_code

    def draft():
        return c.post(
            "/api/entries",
            json={
                "day": start,
                "memo": "Late cost",
                "lines": [
                    {"account_id": expense["id"], "debit": "8"},
                    {"account_id": cash["id"], "credit": "8"},
                ],
            },
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda f: f(), [submit, draft]))
    assert results in ([200, 409], [409, 201])


def test_unclassified():
    _, org = tenant()
    c, _ = member(org, "administrator")
    cash = c.get("/api/accounts").json()[0]["id"]
    loan = send(c, "accounts", name="Notes", code="2600", kind="Liability")["id"]
    e = send(
        c,
        "entries",
        day=start,
        memo="Loan",
        lines=[
            {"account_id": cash, "debit": "80"},
            {"account_id": loan, "credit": "80"},
        ],
    )
    send(c, f"entries/{e['id']}/post")

    def report():
        return c.get("/api/cash-flow", params={"start": start, "end": end}).json()[0]

    assert report()["alerts"] and report()["summary"]["difference"] == "-80.00"
    send(c, f"classifications/{loan}?role=Debt")
    assert not report()["alerts"] and report()["summary"]["difference"] == "0.00"
