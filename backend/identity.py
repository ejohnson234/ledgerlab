import argparse
import hashlib
import secrets
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session
from models import User, Membership, Organization


def password_hash(password, salt):
    return (
        salt
        + "$"
        + hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), 600000
        ).hex()
    )


def provision(db, org, username, role, password=None):
    organization = db.get(Organization, org, with_for_update=True)
    if not organization:
        raise ValueError("Unknown organization")
    user = db.scalar(select(User).filter_by(username=username))
    if password is not None:
        if user or not 14 <= len(password) <= 256 or not 1 <= len(username) <= 100:
            raise ValueError("Choose a new username and a 14–256 character password")
        user = User(
            username=username,
            password_hash=password_hash(password, secrets.token_hex(16)),
        )
        db.add(user)
        db.flush()
    if not user:
        raise ValueError("Unknown user")
    db.add(Membership(org=org, user_id=user.id, role=role))
    if role == "administrator":
        organization.legacy_enabled = False


if __name__ == "__main__":
    from main import engine

    parser = argparse.ArgumentParser()
    parser.add_argument("org", type=int)
    parser.add_argument("username")
    parser.add_argument("role", choices=["administrator", "accountant", "read-only"])
    parser.add_argument(
        "--existing",
        action="store_true",
        help="Grant membership to an existing global user",
    )
    args = parser.parse_args()
    password = None
    if not args.existing:
        password = getpass("New password: ")
        if password != getpass("Confirm password: "):
            parser.error("Passwords differ")
    with Session(engine) as db, db.begin():
        provision(db, args.org, args.username, args.role, password)
