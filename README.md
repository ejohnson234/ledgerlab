# LedgerLab

A double-entry ledger for small businesses. The local USD workspace includes a chart of accounts, journal, dashboard, general ledger, financial statements, accounting periods and audit history. See the [API guide](API.md).

## Run locally

Install Docker with Compose v2, Bash, OpenSSL and curl. From a fresh checkout, create a private environment file once. Preserve it across restarts. The database password initializes a persistent PostgreSQL volume.

```bash
umask 077
(set -C; printf 'POSTGRES_PASSWORD=%s\nLEDGER_TOKEN=%s\n' \
  "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > .env)
docker compose up --build -d
curl --retry 20 --retry-connrefused --retry-delay 2 -fsS http://localhost:8000/health
```

Provision the sample organization once after the API is healthy. Only source a locally generated, trusted file.

```bash
(set -a; source .env; docker compose exec -T -e LEDGER_TOKEN api python seed.py)
```

Open [LedgerLab](http://localhost:5173) and select **Use organization key**. Enter the LEDGER_TOKEN value from .env. Keep it private. Visit [API docs](http://localhost:8000/docs) to authorize with the same token. The seed creates Alder Design Studio, a current-calendar-year open period, seven accounts and six posted entries including an invoice and partial collection. Reusing the same key fails the uniqueness check. A different key creates a separate sample organization.

In Journal, enter a date in the open year and a description. Debit Studio rent and credit Checking for equal amounts. Save the draft, expand its details to review, then choose **Post draft**. Check Trial balance for the updated account balances. Posting is permanent.

Use `docker compose down` to stop and `docker compose up -d` to restart. Migrations run on API startup. To diagnose startup use `docker compose logs api web db`. In environments with a private package proxy, supply the trusted PEM bundle as a Compose build secret named `ca` to both images.

## Move to individual sign-in

Back up the database and stop old API instances before upgrading. Run `docker compose up --build -d` to apply Alembic. Skip seeding on an existing ledger. The migration preserves keys and postings. Confirm the organization ID using authenticated GET /api/me in the API docs. The following example assumes organization 1.

A trusted database operator provisions accounts interactively. Passwords must be 14–256 characters. Use a password manager. Usernames are global and case sensitive. **Creating the first administrator disables the shared key for that organization in the same transaction.** Verify the ID and keep operator access available to provision a second administrator if needed.

```bash
docker compose exec api python identity.py 1 alex administrator
docker compose exec api python identity.py 1 lee accountant
docker compose exec api python identity.py 1 sam read-only
```

Sign in with the organization ID, username and password. To grant an existing identity access to another ledger, verify the person's identity and use e.g. `docker compose exec api python identity.py 2 sam read-only --existing`. Removing a membership in PostgreSQL cascades to its sessions. Keep at least one administrator. Never restart old API versions against migrated data because they ignore key retirement. Downgrade is blocked while memberships exist.

## Accounting and access

- The API stores salted PBKDF2-SHA256 password hashes and SHA-256 digests of random bearer tokens. Individual sessions expire after eight hours. Legacy keys retain the original ledger permissions until retired. The browser holds it in memory. Refreshing requires sign-in again. Health and API documentation are public.
- Send money as decimal strings such as `"19.95"`. Each line has one positive side. Entries require at least two accounts, matching debit and credit totals and exactly one open period for the date. Python Decimal and PostgreSQL NUMERIC(18,2) preserve cents.
- Use GET or POST on `/api/accounts` and `/api/entries`. Replace a draft via PUT on `/api/entries/{id}`. POST to `/api/entries/{id}/post` locks the entry and period, revalidates and commits in one transaction. Posted entries cannot be edited through the API. Expand a posted journal entry to post a linked reversal in an open period.
- GET `/api/trial-balance` nets posted lines per account before summing debit and credit balances. Dashboard totals come from this endpoint. The browser reloads data on sign-in and after writes.
- This development stack binds to loopback and serves Vite. Keep database access restricted. Direct SQL can bypass application posting rules. Before public deployment add TLS, login rate limiting, account recovery, backup and audit retention procedures, and a production web server.

## Development and verification

The API uses Python 3.12, FastAPI, Pydantic, SQLAlchemy 2 and Alembic. The frontend uses Node 24, React, TypeScript, Vite and Tailwind. To run tests against an isolated database with the Compose services running, use a fresh database name per run. Tests write synthetic organizations.

```bash
testdb="ledger_test_$(date +%s)"
docker compose exec -T db createdb -U postgres "$testdb"
docker compose exec -T api sh -ec '
  export DATABASE_URL="${DATABASE_URL%/*}/$1"
  alembic upgrade head
  alembic check
  python -m pytest -q
' sh "$testdb"
docker compose exec -T web npm run build
```

The test database remains available for inspection. GitHub Actions runs PostgreSQL migration checks, Pytest, TypeScript checks and the Vite build on pushes and pull requests.

For host development, set DATABASE_URL to a dedicated PostgreSQL URL using the postgresql+psycopg driver. In backend, install requirements.txt in a virtual environment, run `alembic upgrade head` then `uvicorn main:app --reload`. Set LEDGER_TOKEN before running `python seed.py` on a fresh database. In frontend, run `npm ci` then `npm run dev`. API_TARGET overrides the default proxy destination of http://localhost:8000.
