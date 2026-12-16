"""Indirect cash flow bridge and register-to-ledger controls."""

import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import Response
from sqlalchemy import select

from models import (
    Account,
    Classification,
    Closing,
    Decision,
    Entry,
    Line,
    Occurrence,
    Plan,
)
from schedules import ZERO, cash_ids, details, owned, require, serialize

ROLES = {
    "Cash": "Asset",
    "Operating asset": "Asset",
    "Investing": "Asset",
    "Operating liability": "Liability",
    "Debt": "Liability",
    "Capital": "Equity",
    "Distribution": "Equity",
    "Gain": "Revenue",
    "Loss": "Expense",
}


def mappings(db, org):
    roles = {
        a.account: a.role for a in db.scalars(select(Classification).filter_by(org=org))
    }
    for a in db.scalars(select(Account).filter_by(org=org)):
        default = {"1100": "Receivables", "2000": "Payables", "3000": "Capital"}.get(
            a.code
        )
        if default:
            roles.setdefault(a.id, default)
    for p in db.scalars(select(Plan).filter_by(org=org)):
        t = p.terms
        if p.kind == "Asset":
            roles.update({t["asset"]: "Investing", t["contra"]: "Depreciation"})
        if p.kind == "Prepaid":
            roles[t["asset"]] = "Prepaids"
        if p.kind == "Accrual":
            roles[t["liability"]] = "Accruals"
    roles.update({a: "Cash" for a in cash_ids(db, org)})
    return roles


def closing_ids(org):
    return select(Decision.entry).where(
        Decision.org == org, Decision.entry.is_not(None)
    )


def reconciliation(db, org, end):
    expected = defaultdict(lambda: ZERO)
    for p in db.scalars(
        select(Plan).where(Plan.org == org, Plan.acquisition.is_not(None))
    ):
        t = p.terms
        source = owned(db, org, Line, p.acquisition)
        if owned(db, org, Entry, source.entry_id).day > end:
            continue
        rows = [
            r
            for r in details(db, p)["schedule"]
            if r["status"] == "Posted" and r["day"] <= str(end)
        ]
        disposed = any(r["action"] == "Dispose" for r in rows)
        used = sum((Decimal(r["amount"]) for r in rows), ZERO)
        expected[t["asset"]] += (
            ZERO if disposed else source.debit - (used if p.kind == "Prepaid" else ZERO)
        )
        if p.kind == "Asset":
            expected[t["contra"]] -= ZERO if disposed else used
    from sqlalchemy import func

    result = []
    for k, v in expected.items():
        gl = (
            db.scalar(
                select(func.sum(Line.debit - Line.credit))
                .join(Entry, Entry.id == Line.entry_id)
                .where(
                    Line.org == org,
                    Line.account_id == k,
                    Entry.posted,
                    Entry.day <= end,
                )
            )
            or ZERO
        )
        result.append(
            {
                "account": k,
                "register": str(v),
                "ledger": str(gl),
                "difference": str(v - gl),
            }
        )
    return result


def flow(db, org, start, end):
    from main import check_dates

    check_dates(start, end)
    roles = mappings(db, org)
    accounts = {a.id: a for a in db.scalars(select(Account).filter_by(org=org))}
    disposal = set(
        db.scalars(select(Occurrence.entry).filter_by(org=org, action="Dispose"))
    )
    totals = dict.fromkeys(
        [
            "Net income",
            "Depreciation",
            "Disposal adjustments",
            "Noncash consideration",
            "Receivables",
            "Payables",
            "Prepaids",
            "Accruals",
            "Operating asset",
            "Operating liability",
            "Investing",
            "Capital",
            "Distribution",
            "Debt",
        ],
        ZERO,
    )
    opening = closing = ZERO
    rows = []
    alerts = []
    noncash = []
    for e in db.scalars(
        select(Entry)
        .where(
            Entry.org == org,
            Entry.posted,
            Entry.day <= end,
            ~Entry.id.in_(closing_ids(org)),
        )
        .order_by(Entry.day, Entry.id)
    ):
        cash = sum(
            (l.debit - l.credit for l in e.lines if roles.get(l.account_id) == "Cash"),
            ZERO,
        )
        closing += cash
        if e.day < start:
            opening += cash
            continue
        parts = defaultdict(lambda: ZERO)
        for l in e.lines:
            a = accounts[l.account_id]
            role = roles.get(a.id)
            value = l.credit - l.debit
            if role == "Cash":
                continue
            if a.kind in ("Expense", "Revenue"):
                parts["Net income"] += value
                if e.id in disposal or role in ("Gain", "Loss"):
                    parts["Disposal adjustments"] -= value
            elif role in totals:
                parts[role] += value
            else:
                alerts.append(f"Journal {e.id} · classify {a.code} {a.name}")
        if e.id in disposal or (
            parts.get("Disposal adjustments") and parts.get("Investing") and cash
        ):
            parts.pop("Depreciation", None)
            parts["Investing"] = cash
        elif not cash and any(
            parts[k] for k in ("Investing", "Debt", "Capital", "Distribution")
        ):
            noncash.append(
                {
                    "entry": e.id,
                    "memo": e.memo,
                    "amounts": {k: str(v) for k, v in parts.items() if v},
                }
            )
            if not parts["Net income"]:
                continue
            alerts.append(f"Journal {e.id} · review noncash income or expense")
            parts["Noncash consideration"] = sum(
                parts[k] for k in ("Investing", "Debt", "Capital", "Distribution")
            )
            for k in list(parts):
                if k in ("Investing", "Debt", "Capital", "Distribution"):
                    del parts[k]
        elif (
            cash
            and parts.get("Investing")
            and any(
                parts.get(k) for k in ("Debt", "Capital", "Distribution", "Payables")
            )
        ):
            alerts.append(
                f"Journal {e.id} · split mixed cash and noncash consideration before relying on activity subtotals"
            )
        if not cash and not any(parts.values()):
            continue
        for k, v in parts.items():
            if v:
                totals[k] += v
                rows.append(
                    {
                        "entry": e.id,
                        "day": str(e.day),
                        "memo": e.memo,
                        "category": k,
                        "amount": str(v),
                    }
                )
    investing = totals["Investing"]
    financing = sum(totals[k] for k in ("Debt", "Capital", "Distribution"))
    operating = sum(totals.values()) - investing - financing
    net = operating + investing + financing
    summary = {
        "opening": opening,
        "operating": operating,
        "investing": investing,
        "financing": financing,
        "net": net,
        "ending": opening + net,
        "ledger": closing,
        "difference": opening + net - closing,
    }
    return {
        "start": str(start),
        "end": str(end),
        "summary": {k: str(v) for k, v in summary.items()},
        "breakdown": {k: str(v) for k, v in totals.items()},
        "rows": rows,
        "alerts": alerts,
        "noncash": noncash,
    }


def register(app):
    from main import DB, Org, audit, require_admin

    @app.get("/api/classifications")
    def classifications(db: DB, org: Org):
        return {"roles": ROLES, "current": mappings(db, org)}

    @app.post("/api/classifications/{key}")
    def classify(key: int, role: str, db: DB, org: Org):
        require_admin(db)
        serialize(db, org)
        a = owned(db, org, Account, key)
        require(
            ROLES.get(role) == a.kind and key not in mappings(db, org),
            "Choose an unmapped account of the correct type",
        )
        require(
            not db.scalar(select(Closing.id).filter_by(org=org, retained=key)),
            "Retained earnings is reserved",
        )
        db.add(Classification(org=org, account=key, role=role))
        audit(db, org, "flow.classified", key)
        db.commit()
        return role

    @app.get("/api/register-control")
    def control(end: date, db: DB, org: Org):
        return reconciliation(db, org, end)

    @app.get("/api/cash-flow")
    def report(
        start: date,
        end: date,
        db: DB,
        org: Org,
        compare_start: date | None = None,
        compare_end: date | None = None,
        export: bool = False,
    ):
        reports = [flow(db, org, start, end)]
        if compare_start or compare_end:
            require(compare_start and compare_end, "Provide both comparison dates")
            reports.append(flow(db, org, compare_start, compare_end))
        if not export:
            return reports
        out = io.StringIO()
        w = csv.writer(out)
        for r in reports:
            w.writerow([r["start"], r["end"]])
            w.writerows(r["summary"].items())
            w.writerows(r["breakdown"].items())
            w.writerow(["Journal", "Date", "Memo", "Category", "Amount"])
            for row in r["rows"]:
                w.writerow(
                    [
                        row["entry"],
                        row["day"],
                        "'" + row["memo"],
                        row["category"],
                        row["amount"],
                    ]
                )
            for row in r["noncash"]:
                w.writerow(
                    ["Noncash", row["entry"], "'" + row["memo"], str(row["amounts"])]
                )
            for alert in r["alerts"]:
                w.writerow(["Review", alert])
        return Response(
            out.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=cash-flow.csv"},
        )
