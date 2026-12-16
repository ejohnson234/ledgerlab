"""Optional banking extension for a fresh Alder dataset."""

import os
from datetime import date

from demo import examples

year = date.today().year
start = f"{year}-01-01"
header = "date,description,debit,credit,reference,id\n"


def populate(client):
    def create(path, **data):
        response = client.post("/api/" + path, json=data)
        response.raise_for_status()
        return response.json()

    cash = client.get("/api/accounts").json()[0]["id"]

    def account(code, name, kind):
        return create("accounts", code=code, name=name, kind=kind)["id"]

    fee = account("5300", "Bank charges", "Expense")
    interest = account("4100", "Interest income", "Revenue")

    supplies = account("5400", "Studio supplies", "Expense")
    check = create(
        "entries",
        day=f"{year}-02-28",
        memo="Check 104 · paper stock",
        lines=[
            {"account_id": supplies, "debit": "50.00"},
            {"account_id": cash, "credit": "50.00"},
        ],
    )
    create(f"entries/{check['id']}/post")

    def bank(name, number, gl):
        return create(
            "banks",
            name=name,
            institution="Cascade Community",
            last4=number,
            cash=gl,
            start=start,
            opening="0.00",
        )["id"]

    checking = bank("Operating", "4812", cash)
    reserve = bank("Reserve", "7110", account("1010", "Reserve cash", "Asset"))

    def upload(b, rows, closing):
        return create(
            f"banks/{b}/statements",
            filename="alder.csv",
            content=header + rows,
            start=start,
            end=f"{year}-02-28",
            opening="0",
            closing=closing,
        )

    unknown = f"{year}-02-22,Unidentified transfer,,35,,R1\n"
    upload(reserve, unknown * 2, "70")
    upload(reserve, unknown, "35")
    rows = f"""{start},Owner investment,,15000,,A1
{year}-01-02,January studio lease,1600,,,A2
{year}-01-08,Finch Coffee,,2500,ACH-INV-001,A3
{year}-01-09,Pixel Cloud,89.95,,ACH-BILL-001,A4
{year}-02-27,Monthly Fee,12,,,A5
{year}-02-28,Interest,,2,,A6
"""
    statement = upload(checking, rows, "15800.05")
    path = "reconciliations/" + str(statement["id"])
    for row in client.get("/api/" + path).json()["movements"]:
        if row["suggestions"]:
            (option,) = row["suggestions"]
            if not option["exact"]:
                raise ValueError(option)
            create(path, action="match", movement=row["id"], lines=[option["line"]])
        else:
            charge = row["external"] == "A5"
            create(
                path,
                action="adjust",
                movement=row["id"],
                category="Fee" if charge else "Interest",
                account=fee if charge else interest,
            )
    create(
        path,
        action="complete",
        notes="February ACH batch and check 104 still outstanding",
    )
    return "/api/" + path


if __name__ == "__main__":
    print(populate(examples(os.environ["LEDGER_TOKEN"])))
