"""Create a fresh Alder tenant and exercise the actual HTTP workflows in-process."""

import os
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from main import app, engine
from seed import seed


def examples(token):
    with Session(engine) as db, db.begin():
        seed(db, token)
    client = TestClient(app, headers={"Authorization": "Bearer " + token})

    def submit(path, **body):
        result = client.post("/api/" + path, json=body)
        result.raise_for_status()
        return result.json()

    year = date.today().year
    software = next(
        a["id"] for a in client.get("/api/accounts").json() if a["code"] == "5200"
    )
    for side, name, amount, paid, description in [
        ("AR", "Elm Press", "850.00", "850.00", "Catalogue layout"),
        ("AP", "Atlas Software", "300.00", "100.00", "Team licenses"),
    ]:
        sale = side == "AR"
        party = submit(
            "parties",
            side=side,
            name=name,
            code=side + "002",
            terms=15,
            contact="accounts@" + name.split()[0].lower() + ".example",
        )
        doc = submit(
            "documents",
            number=side + "-002",
            reference=None if sale else "ATLAS-205",
            day=f"{year}-02-01",
            due=f"{year}-02-16",
            party_id=party["id"],
            items=[
                {
                    "description": description,
                    "price": amount,
                    "account_id": None if sale else software,
                }
            ],
        )
        path = f"documents/{doc['id']}"
        submit(path + "/post")
        receipt = {
            "day": f"{year}-02-10",
            "method": "ACH",
            "reference": "ACH-" + side + "002",
            "amount": paid,
        }
        first = submit(path + "/payments", **receipt)
        if first != submit(path + "/payments", **receipt):
            raise RuntimeError("Unexpected payment retry result")
    return client


if __name__ == "__main__":
    examples(os.environ["LEDGER_TOKEN"])
