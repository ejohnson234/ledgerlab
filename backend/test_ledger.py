from identity import provision
from models import Login
from main import digest
from sqlalchemy import func
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from fastapi.testclient import TestClient
from main import Period, app, engine
from seed import seed
from sqlalchemy import update
from sqlalchemy.orm import Session


def tenant():
    token = secrets.token_hex(32)
    with Session(engine) as db, db.begin():
        org = seed(db, token)
    return TestClient(app, headers={"Authorization": "Bearer " + token}), org


@pytest.fixture
def ledger():
    c, org = tenant()
    a, b, *_ = c.get("/api/accounts").json()
    return (
        c,
        org,
        {
            "day": date.today().isoformat(),
            "memo": "Collection",
            "lines": [
                {"account_id": a["id"], "debit": "0.30"},
                {"account_id": b["id"], "credit": "0.10"},
                {"account_id": b["id"], "credit": "0.20"},
            ],
        },
    )


def test_post(ledger):
    c, _, data = ledger
    balance = "/api/trial-balance"
    before = c.get(balance).json()
    assert before["debit"] == before["credit"] == "19250.00"
    path = "/api/entries/" + str(c.post("/api/entries", json=data).json()["id"])
    assert c.get(balance).json() == before
    assert c.put(path, json=data).status_code == 200
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(lambda _: c.post(path + "/post").status_code, range(2))
        ) == [200, 409]
    assert c.put(path, json=data).status_code == 409
    after = c.get(balance).json()
    assert after["rows"][0]["debit"] == "15810.35"
    assert after["debit"] == after["credit"]
    assert len(c.get("/api/entries").json()) == 7


@pytest.mark.parametrize("bad", ["0.31", "0.301", "-1", "0", 0.30, "NaN"])
def test_invalid(ledger, bad):
    c, _, data = ledger
    data["lines"][0]["debit"] = bad
    assert c.post("/api/entries", json=data).status_code == 422


def test_closed(ledger):
    c, org, data = ledger
    entry = c.post("/api/entries", json=data).json()
    with Session(engine) as db, db.begin():
        db.execute(update(Period).where(Period.org == org).values(closed=True))
    assert c.post(f"/api/entries/{entry['id']}/post").status_code == 409
    assert c.post("/api/entries", json=data).status_code == 409
    assert not next(e for e in c.get("/api/entries").json() if e["id"] == entry["id"])[
        "posted"
    ]


def test_access(ledger):
    c, _, data = ledger
    other, _ = tenant()
    assert TestClient(app).get("/api/accounts").status_code in (401, 403)
    assert other.post("/api/entries", json=data).status_code == 422
    entry = c.post("/api/entries", json=data).json()
    assert other.post(f"/api/entries/{entry['id']}/post").status_code == 404
    account = {"code": "6000", "name": "Travel", "kind": "Expense"}
    assert c.post("/api/accounts", json=account).status_code == 201
    assert c.post("/api/accounts", json=account).status_code == 409
    assert len(other.get("/api/accounts").json()) == 7


def test_two_sided_line(ledger):
    client, _, data = ledger
    data["lines"][0].update(debit="0.40", credit="0.10")
    assert client.post("/api/entries", json=data).status_code == 422


def test_health_and_invalid_key():
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    response = client.get(
        "/api/trial-balance", headers={"Authorization": "Bearer invalid"}
    )
    assert response.status_code == 401


def member(org, role):
    username = secrets.token_hex(12)
    password = secrets.token_hex(20)
    with Session(engine) as db, db.begin():
        provision(db, org, username, role, password)
    credentials = dict(username=username, password=password, org=org)
    token = TestClient(app).post("/api/login", json=credentials).json()["token"]
    return TestClient(app, headers={"Authorization": "Bearer " + token}), credentials


def test_membership(ledger):
    legacy, org, data = ledger
    admin, _ = member(org, "administrator")
    assert legacy.get("/api/accounts").status_code == 401
    reader, credentials = member(org, "read-only")
    other, other_org = tenant()
    assert (
        reader.post("/api/login", json={**credentials, "org": other_org}).status_code
        == 401
    )
    assert (
        reader.post("/api/login", json={**credentials, "password": "bad"}).status_code
        == 401
    )
    assert reader.get("/api/accounts").status_code == 200
    assert reader.post("/api/entries", json=data).status_code == 403
    assert reader.post("/api/logout").status_code == 200
    assert reader.get("/api/accounts").status_code == 401
    foreign = other.get("/api/accounts").json()[0]["id"]
    assert admin.get(f"/api/ledger?account_id={foreign}").status_code == 404
    assert admin.get("/api/audit").json() == []


def test_controls(ledger):
    _, org, data = ledger
    admin, _ = member(org, "administrator")
    writer, credentials = member(org, "accountant")
    p = admin.get("/api/periods").json()[0]
    path = f"/api/periods/{p['id']}"
    overlap = dict(start_date=p["end_date"], end_date=p["end_date"])
    assert admin.post("/api/periods", json=overlap).status_code == 409
    entry = writer.post("/api/entries", json=data).json()
    url = f"/api/entries/{entry['id']}"
    assert writer.post(url + "/post").status_code == 200
    assert admin.post(path, json={"closed": True}).status_code == 200
    assert writer.post(path, json={"closed": False}).status_code == 403
    reversal = dict(day=data["day"])
    assert writer.post(url + "/reverse", json=reversal).status_code == 409
    assert admin.post(path, json={"closed": False}).status_code == 200
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: writer.post(url + "/reverse", json=reversal), range(2))
        )
    assert sorted(r.status_code for r in results) == [201, 409]
    assert next(r.json() for r in results if r.is_success)["reversal_of"] == entry["id"]
    assert writer.get("/api/trial-balance").json()["rows"][0]["debit"] == "15810.05"
    events = admin.get("/api/audit").json()
    assert events[0]["actor"].endswith(credentials["username"])
    assert [e["action"] for e in events][1:4] == [
        "entry.reversed",
        "period.reopened",
        "period.closed",
    ]


def test_reports(ledger):
    c, _, data = ledger
    year = date.today().year
    params = dict(start=f"{year}-01-03", end=f"{year}-01-08")
    c.post("/api/entries", json={**data, "day": params["start"]})
    s = c.get("/api/statements", params=params).json()
    assert s["totals"] == dict(
        Asset="17650.00",
        Liability="89.95",
        Equity="15000.00",
        Revenue="4250.00",
        Expense="89.95",
    )
    assert s["prior"] == "-1600.00" and s["earnings"] == "4160.05"
    assert s["liabilities_and_equity"] == "17650.00"
    tb = c.get("/api/trial-balance", params=params).json()
    assert tb["debit"] == tb["credit"] == "4339.95"
    params.update(account_id=data["lines"][0]["account_id"])
    report = c.get("/api/ledger", params=params).json()
    assert report["opening"] == "13400.00"
    assert report["closing"] == report["rows"][0]["balance"] == "15900.00"
    assert (
        "partial payment"
        in c.get("/api/ledger", params={**params, "download": True}).text
    )
    assert (
        c.get("/api/ledger", params={**params, "start": f"{year}-01-09"}).status_code
        == 422
    )


def test_expired_session_and_new_period(ledger):
    _, org, data = ledger
    admin, _ = member(org, "administrator")
    year = date.today().year + 1
    dates = dict(start_date=f"{year}-01-01", end_date=f"{year}-01-31")
    assert admin.post("/api/periods", json=dates).status_code == 201
    data["day"] = dates["end_date"]
    entry = admin.post("/api/entries", json=data).json()
    assert admin.post(f"/api/entries/{entry['id']}/post").status_code == 200
    statement = admin.get(
        f"/api/statements?start={data['day']}&end={data['day']}"
    ).json()
    assert statement["prior"] == "2560.05"
    assert statement["earnings"] == "0.00"
    assert (
        statement["totals"]["Asset"]
        == statement["liabilities_and_equity"]
        == "17560.05"
    )
    token = admin.headers["Authorization"].split()[1]
    with Session(engine) as db, db.begin():
        db.execute(
            update(Login)
            .where(Login.token_hash == digest(token))
            .values(expires=func.now())
        )
    assert admin.get("/api/audit").status_code == 401
