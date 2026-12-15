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
