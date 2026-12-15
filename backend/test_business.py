import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from sqlalchemy import inspect

from demo import examples
from main import engine
from test_ledger import member, tenant

year = date.today().year
day = f"{year}-03-01"
end = f"{year}-12-31"


def report(c, side="AR", as_of=end):
    return c.get("/api/operations/" + side, params={"as_of": as_of}).json()


def test_examples():
    c = examples(secrets.token_hex(32))
    ar, ap = report(c), report(c, "AP")
    assert ar["total"] == ar["control"] == "1750.00"
    assert ap["total"] == ap["control"] == "200.00"
    assert ar["aging"]["91+"] == "1750.00"
    assert ap["aging"]["91+"] == "200.00"
    assert [d["status"] for d in ar["documents"]] == ["Partial", "Paid"]
    assert [d["status"] for d in ap["documents"]] == ["Paid", "Partial"]
    assert len(c.get("/api/entries").json()) == 10
    tb = c.get("/api/trial-balance").json()
    assert tb["debit"] == tb["credit"] == "20300.00"
    s = c.get("/api/statements", params={"start": f"{year}-01-01", "end": end}).json()
    assert s["earnings"] == "3110.05"
    assert s["totals"]["Asset"] == s["liabilities_and_equity"] == "18310.05"


@pytest.mark.parametrize("side", ["AR", "AP"])
def test_lifecycle(side):
    _, org = tenant()
    c, _ = member(org, "accountant")
    other, _ = tenant()
    reader, _ = member(org, "read-only")
    sale = side == "AR"
    profile = {"name": "North", "code": "N", "side": side}
    assert reader.post("/api/parties", json=profile).status_code == 403
    pid = c.post("/api/parties", json=profile).json()["id"]
    assert c.post("/api/parties", json=profile).status_code == 409
    account = c.get("/api/accounts").json()[-1]["id"]
    body = {
        "number": "D1",
        "party_id": pid,
        "day": day,
        "due": day,
        "discount": "0.01" if sale else "0",
        "reference": None if sale else "VR",
        "items": [
            {
                "description": "Work",
                "quantity": "1.50",
                "price": "10.01" if sale else "10.00",
                "account_id": None if sale else account,
            }
        ],
    }
    assert other.post("/api/documents", json=body).status_code == 404
    key = c.post("/api/documents", json=body).json()["id"]
    if not sale:
        assert (
            c.post("/api/documents", json={**body, "number": "D2"}).status_code == 409
        )
    path = f"/api/documents/{key}"
    assert other.post(path + "/post").status_code == 404
    assert report(c, side)["documents"][-1]["status"] == "Draft"
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: c.post(path + "/post").json(), range(2))
    assert a == b
    entry = f"/api/entries/{a['entry_id']}"
    assert c.put(path, json=body).status_code in (404, 405)
    total = "15.01" if sale else "15.00"
    assert report(c, side)["documents"][-1]["balance"] == total

    def pay(ref, amount="10.00"):
        return c.post(
            path + "/payments",
            json={"reference": ref, "method": "ACH", "amount": amount, "day": day},
        )

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(pay, ["A", "B"]))
    assert sorted(r.status_code for r in results) == [200, 409]
    success = next(r for r in results if r.is_success)
    ref = report(c, side)["documents"][-1]["payments"][0]["reference"]
    assert pay(ref).json() == success.json()
    assert pay(ref, "1").status_code == 409
    assert pay("C", "6").status_code == 409
    assert c.post(entry + "/reverse", json={"day": day}).status_code == 409
    assert pay("D", "5.01" if sale else "5").is_success
    doc = report(c, side)["documents"][-1]
    assert doc["status"] == "Paid"
    for p in doc["payments"]:
        assert c.post(
            f"/api/entries/{p['entry_id']}/reverse", json={"day": end}
        ).is_success
    assert c.post(entry + "/reverse", json={"day": end}).is_success
    assert report(c, side, day)["documents"][-1]["status"] == "Paid"
    assert report(c, side)["difference"] == "0.00"
    assert pay("E").status_code == 409
    assert c.post(f"/api/parties/{pid}/status", json={"active": False}).is_success
    assert c.post("/api/documents", json=body).status_code == 422


def test_history_and_manual():
    c, _ = tenant()
    assert report(c, "AP", f"{year}-01-08")["total"] == "89.95"
    assert report(c, "AR", f"{year}-01-07")["total"] == "4250.00"
    for n, label in zip(
        [0, 1, 30, 31, 60, 61, 90, 91],
        ["Current", "1–30", "1–30", "31–60", "31–60", "61–90", "61–90", "91+"],
    ):
        assert (
            report(c, "AR", date(year, 1, 18) + timedelta(days=n))["aging"][label]
            == "1750.00"
        )
    _, ar, ap, *_ = c.get("/api/accounts").json()
    key = c.post(
        "/api/entries",
        json={
            "day": day,
            "memo": "Opening",
            "lines": [
                {"account_id": ar["id"], "debit": "20"},
                {"account_id": ap["id"], "credit": "20"},
            ],
        },
    ).json()["id"]
    assert c.post(f"/api/entries/{key}/post").is_success
    for side in ["AR", "AP"]:
        r = report(c, side)
        assert r["difference"] == "20.00" and r["unlinked"][0]["entry_id"] == key


def test_closed_and_schema():
    assert {"parties", "documents", "payments", "entries"} <= set(
        inspect(engine).get_table_names()
    )
    _, org = tenant()
    c, _ = member(org, "administrator")
    period = c.get("/api/periods").json()[0]["id"]
    c.post(f"/api/periods/{period}", json={"closed": True})
    d = report(c)["documents"][0]
    assert (
        c.post(
            f"/api/documents/{d['id']}/payments",
            json={"reference": "C", "method": "ACH", "amount": "1", "day": day},
        ).status_code
        == 409
    )
    assert report(c)["total"] == "1750.00"


def test_populated_migration(monkeypatch):
    import subprocess

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from sqlalchemy.schema import CreateSchema, DropSchema

    from business import snapshot
    from link_alder import link
    from models import Line
    from seed import original_ledger

    schema = "migration_" + secrets.token_hex(8)
    url = engine.url.update_query_dict({"options": "-csearch_path=" + schema})
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    isolated = create_engine(url)
    with engine.begin() as conn:
        conn.execute(CreateSchema(schema))
    try:
        subprocess.run(["alembic", "upgrade", "6ae4510510d9"], check=True)
        query = select(
            Line.id, Line.entry_id, Line.account_id, Line.debit, Line.credit
        ).order_by(Line.id)
        with Session(isolated) as db, db.begin():
            org, *_ = original_ledger(db, secrets.token_hex(32))
            before = db.execute(query).all()
        subprocess.run(["alembic", "upgrade", "head"], check=True)
        with Session(isolated) as db, db.begin():
            assert snapshot(db, org, "AR", date.max)["difference"] == "1750.00"
            link(db, org)
            assert db.execute(query).all() == before
            assert snapshot(db, org, "AR", date.max)["difference"] == "0.00"
            assert snapshot(db, org, "AP", date.max)["difference"] == "0.00"
            with pytest.raises(ValueError):
                link(db, org)
    finally:
        isolated.dispose()
        with engine.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))


def test_payment_retry_and_unique_reference_rollback():
    c, _ = tenant()
    invoice = report(c)["documents"][0]
    path = f"/api/documents/{invoice['id']}/payments"
    receipt = {"amount": "100.00", "reference": "wire1", "method": "wire", "day": day}
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: c.post(path, json=receipt), range(2)))
    assert responses[0].is_success and responses[0].json() == responses[1].json()
    assert report(c)["total"] == "1650.00"
    # The vendor settlement already owns this reference. A failed insert must
    # also undo its newly flushed journal and audit records.
    assert (
        c.post(path, json={**receipt, "reference": "ach-bill-001"}).status_code == 409
    )
    assert len(c.get("/api/entries").json()) == 7
    assert report(c)["control"] == "1650.00"
    assert len(c.get("/api/audit").json()) == 2
