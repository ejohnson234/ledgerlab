# LedgerLab

A double-entry ledger for small businesses. Milestone 1 provides a local USD workspace with a chart of accounts, journal, dashboard and all-time trial balance.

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

Open [LedgerLab](http://localhost:5173) and enter the LEDGER_TOKEN value from .env. Keep it private. Visit [API docs](http://localhost:8000/docs) to authorize with the same token. The seed creates Alder Design Studio, a current-calendar-year open period, seven accounts and six posted entries including an invoice and partial collection. Reusing the same key fails the uniqueness check. A different key creates a separate sample organization.

In Journal, enter a date in the open year and a description. Debit Studio rent and credit Checking for equal amounts. Save the draft, expand its details to review, then choose **Post draft**. Check Trial balance for the updated account balances. Posting is permanent.

Use `docker compose down` to stop and `docker compose up -d` to restart. Migrations run on API startup. To diagnose startup use `docker compose logs api web db`. In environments with a private package proxy, supply the trusted PEM bundle as a Compose build secret named `ca` to both images.

## Accounting and access

- The backend resolves the organization from a SHA-256 digest of a random bearer key. Each key grants full ledger access to one organization. The browser holds it in memory. Refreshing requires sign-in again. Health and API documentation are public.
- Send money as decimal strings such as `"19.95"`. Each line has one positive side. Entries require at least two accounts, matching debit and credit totals and exactly one open period for the date. Python Decimal and PostgreSQL NUMERIC(18,2) preserve cents.
- Use GET or POST on `/api/accounts` and `/api/entries`. Replace a draft via PUT on `/api/entries/{id}`. POST to `/api/entries/{id}/post` locks the entry and period, revalidates and commits in one transaction. Posted entries cannot be edited through the API. Use a separate offsetting entry for corrections.
- GET `/api/trial-balance` nets posted lines per account before summing debit and credit balances. Dashboard totals come from this endpoint. The browser reloads data on sign-in and after writes.
- This development stack binds to loopback and serves Vite. Keep database access restricted. Direct SQL can bypass application posting rules. Period administration requires a database operator. Production deployment needs TLS, individual identities, roles, key rotation, backups, audit controls and a production web server.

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
