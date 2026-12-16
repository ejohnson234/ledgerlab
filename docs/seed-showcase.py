"""Prepare both Alder examples on a fresh migrated database. Pipe stdout to screenshots.cjs."""

import json
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select
from sqlalchemy.orm import Session

from bank_demo import populate
from close_demo import build, engine, year
from demo import examples
from identity import provision
from models import Organization

if sys.stdout.isatty():
    raise SystemExit("Pipe this command directly to the screenshot script.")

with Session(engine) as db:
    if db.scalar(select(Organization.id).limit(1)):
        raise SystemExit("Use an empty, disposable LedgerLab database.")

client = examples(secrets.token_hex(32))
populate(client)
bank = client.get("/api/me").json()["org"]
*_, close, _ = build(secrets.token_hex(32), secrets.token_urlsafe(32))
password = secrets.token_urlsafe(32)
user = "Alder Analyst"
with Session(engine) as db, db.begin():
    provision(db, bank, user, "read-only", password)
    provision(db, close, user, "read-only")

print(json.dumps(dict(bank=bank, close=close, user=user, password=password, year=year)))
