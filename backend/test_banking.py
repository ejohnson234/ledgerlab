import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest

from bank_demo import header, populate, start, year
from demo import examples
from test_ledger import member, tenant


def setup():
    c, org = tenant()
    cash = c.get("/api/accounts").json()[0]["id"]
    data = {
        "name": "Current",
        "institution": "Bank",
        "last4": "0123",
        "cash": cash,
        "start": start,
        "opening": "0",
    }
    bank = c.post("/api/banks", json=data).json()["id"]
    assert c.post("/api/banks", json=data).status_code == 409
    return c, org, f"/api/banks/{bank}/statements"


def upload(c, path, rows, closing="15000", **opts):
    body = {
        "start": start,
        "end": f"{year}-01-31",
        "opening": "0",
        "closing": closing,
        "filename": "sample.csv",
        "content": header + rows,
    }
    return c.post(path, json={**body, **opts}).json()


def test_alder():
    c = examples(secrets.token_hex(32))
    path = populate(c)
    org = c.get("/api/me").json()["org"]
    r = c.get(path).json()
    assert r["status"] == "Completed"
    assert r["totals"] == {
        "statement": "15800.05",
        "transit": "850.00",
        "outstanding": "150.00",
        "corrections": "0.00",
        "adjusted_bank": "16500.05",
        "base_books": "16510.05",
        "adjustments": "-10.00",
        "adjusted_books": "16500.05",
        "difference": "0.00",
        "fees": "12.00",
        "interest": "2.00",
        "opening_gap": "0.00",
    }
    assert len([b for b in r["books"] if b["cleared"]]) == 6
    tb = c.get("/api/trial-balance").json()
    assert tb["debit"] == tb["credit"] == "20302.00"
    end = f"{year}-12-31"
    for side, total in [("AR", "1750.00"), ("AP", "200.00")]:
        report = c.get("/api/operations/" + side, params={"as_of": end}).json()
        assert report["total"] == report["control"] == total
    statements = c.get("/api/statements", params={"start": start, "end": end}).json()
    assert statements["earnings"] == "3050.05"
    assert (
        statements["totals"]["Asset"]
        == statements["liabilities_and_equity"]
        == "18250.05"
    )
    assert "adjusted_bank,16500.05" in c.get(path + "?csv=true").text
    approve = {"action": "approve", "notes": "Agreed to bank"}
    assert c.post(path, json=approve).status_code == 403
    other, _ = tenant()
    assert other.get(path).status_code == 404
    admin, _ = member(org, "administrator")
    assert admin.post(path, json=approve).status_code == 200
    assert admin.post(path, json={"action": "start"}).status_code == 409
    original = r["books"][0]["entry"]
    reversal = f"/api/entries/{original}/reverse"
    assert admin.post(reversal, json={"day": start}).status_code == 409
    assert admin.post(reversal, json={"day": end}).status_code == 201
    assert admin.get(path).json()["books"] == r["books"]
    assert (
        admin.post(
            path, json={"action": "reopen", "notes": "Review clearing dates"}
        ).status_code
        == 200
    )
    assert admin.get(path).json()["reviews"][-2]["evidence"]["totals"] == r["totals"]


@pytest.mark.parametrize(
    "rows,error",
    [
        ("bad,D,,1,,X", "Invalid"),
        (f"{start},D,,1.001,,X", "amount"),
        (f"{start},D,1,1,,X", "positive"),
        (f"{start},D,,1,,X\n{start},D,,1,,X", "duplicate"),
        (f"{start},D,,1,,X", "Control"),
    ],
)
def test_rejections(rows, error):
    c, _, path = setup()
    result = upload(c, path, rows)
    assert result["status"] == "Rejected" and error in result["errors"][0]
    assert c.get(path).json()[0]["errors"] == result["errors"]


def test_matching():
    c, org, path = setup()
    reader, _ = member(org, "read-only")
    assert reader.post(path, json={}).status_code == 403
    rows = f"{start},Owner investment,,15000,,X"
    assert upload(c, path, rows, mapping={"date": "missing"})["errors"]
    result = upload(
        c,
        path,
        rows,
        content=header.replace("date", "Posted") + rows,
        mapping={"date": "Posted"},
    )
    assert result["status"] == "Draft"
    assert upload(c, path, rows)["status"] == "Rejected"
    url = "/api/reconciliations/" + str(result["id"])
    m = c.get(url).json()["movements"][0]
    assert m["suggestions"][0]["exact"]
    data = {
        "action": "match",
        "movement": m["id"],
        "lines": [m["suggestions"][0]["line"]],
    }
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(lambda _: c.post(url, json=data).status_code, range(2))
        ) == [200, 409]
    assert c.post(
        url, json={"action": "cancel", "movement": m["id"], "notes": "Verify"}
    ).is_success
    assert c.post(url, json={"action": "complete"}).status_code == 409
    period = c.get("/api/periods").json()[0]["id"]
    admin, _ = member(org, "administrator")
    assert admin.post(f"/api/periods/{period}", json={"closed": True}).is_success
    revenue = next(
        a["id"] for a in admin.get("/api/accounts").json() if a["kind"] == "Revenue"
    )
    response = admin.post(
        url,
        json={
            "action": "adjust",
            "movement": m["id"],
            "category": "Interest",
            "account": revenue,
        },
    )
    assert response.status_code == 409 and "period" in response.text


def test_group():
    c, _, path = setup()
    accounts = c.get("/api/accounts").json()
    for _ in range(2):
        journal = {
            "day": start,
            "memo": "Deposit",
            "lines": [
                {"account_id": accounts[0]["id"], "debit": "10"},
                {"account_id": accounts[-1]["id"], "credit": "10"},
            ],
        }
        key = c.post("/api/entries", json=journal).json()["id"]
        assert c.post(f"/api/entries/{key}/post").is_success
    s = upload(c, path, f"{start},Deposit,,10,,A\n{start},Batch,,20,,B", "30")
    url = "/api/reconciliations/" + str(s["id"])
    a, b = c.get(url).json()["movements"]
    assert len(a["suggestions"]) == 2 and not any(x["exact"] for x in a["suggestions"])
    ids = [x["line"] for x in a["suggestions"]]

    def match(m, lines):
        return c.post(
            url, json={"action": "match", "movement": m["id"], "lines": lines}
        ).status_code

    assert match(b, ids[:1]) == 409
    assert match(b, ids) == 200
    assert match(a, ids[:1]) == 409


def test_corrections_and_continuity():
    c, org, path = setup()
    result = upload(c, path, f"{start},Bank error,5,,,X", "-5")
    url = "/api/reconciliations/" + str(result["id"])
    m = c.get(url).json()["movements"][0]
    correction = {"action": "correct", "movement": m["id"], "notes": "Bank case 104"}
    assert c.post(url, json=correction).status_code == 403
    admin, _ = member(org, "administrator")
    reviewer, _ = member(org, "administrator")
    assert admin.post(url, json=correction).is_success
    assert admin.post(url, json={"action": "complete"}).is_success
    approve = {"action": "approve", "notes": "Verified case"}
    assert admin.post(url, json=approve).status_code == 409
    assert reviewer.post(url, json=approve).is_success
    for opening, external in [("0", "Y"), ("-5", "X"), ("-5", "Y")]:
        second = upload(
            admin,
            path,
            f"{year}-02-01,Bank refund,,5,,{external}",
            "0",
            opening=opening,
            start=f"{year}-02-01",
            end=f"{year}-02-28",
        )
        assert bool(second["errors"]) == (external == "X" or opening == "0")
    assert admin.post(url, json={"action": "reopen", "notes": "old"}).status_code == 409
    url = "/api/reconciliations/" + str(second["id"])
    r = admin.get(url).json()
    assert r["totals"]["corrections"] == "5.00"
    correction["movement"] = r["movements"][0]["id"]
    assert admin.post(url, json=correction).is_success
    assert admin.get(url).json()["totals"]["difference"] == "0.00"


def test_adjust_once():
    c, _, path = setup()
    s = upload(c, path, f"{start},=Bad(),5,,,X", "-5")
    url = "/api/reconciliations/" + str(s["id"])
    m = c.get(url).json()["movements"][0]
    account = c.get("/api/accounts").json()[-1]["id"]
    data = {
        "action": "adjust",
        "movement": m["id"],
        "category": "Fee",
        "account": account,
    }
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(lambda _: c.post(url, json=data).status_code, range(2))
        ) == [200, 409]
    assert len(c.get("/api/entries").json()) == 7
    assert "'=Bad()" in c.get(url + "?csv=true").text
