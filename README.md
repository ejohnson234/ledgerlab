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

## Receivables and payables

Open **Receivables** or **Payables**, set the reporting date, then select a customer or vendor for its statement. Choose **Open** for unpaid and partially settled documents. Expand a row for line details, CSV export, journal links by ID and payment history. Use an individual accountant or administrator login for reversals.

The API container runs Alembic at startup. Revision `56bea9e5620e` adds business tables without changing existing journals. Existing unlinked control activity appears in the reconciliation. For an untouched six-entry Alder demo created before this upgrade, run `docker compose exec api python link_alder.py ORG_ID` once with its numeric organization ID. The command checks the sample chart codes, dates, memos, posting state and exact journal lines and refuses changed or already linked samples.

New seeds automatically link the six original entries. For an expanded **fresh** sample, substitute `python demo.py` for `python seed.py` in the provisioning command above. Use a new key. View December 31 of the seed year for all examples. Finch Coffee owes $1,750 after a $2,500 payment on $4,250. Pixel Cloud is settled. Elm Press paid $850 in full and Atlas Software received $100 against $300. Payment retries reuse the original posting. Trial balance totals are $20,300 per side.

See [business operations](OPERATIONS.md) and the [API](API.md). With a disposable PostgreSQL DATABASE_URL and backend requirements installed, run `alembic upgrade head && alembic check && python -m pytest -q` from backend. The populated upgrade test needs permission to create a temporary schema. From frontend run `npm ci && npm run build`.

## Banking and reconciliation

Back up the ledger, stop old API instances and upgrade to Alembic revision `602c28bc65ea` before using Banking. Existing organizations can link dedicated USD cash accounts without reseeding. Read the [accountant workflow and worked example](BANKING.md) and [API guide](API.md).

For the full banking demo, substitute `python bank_demo.py` for `python seed.py` in the fresh provisioning command with a new key. Operating has a completed statement ready for administrator review. Reserve contains a rejected duplicate file and an unresolved deposit. Provision a named administrator as described above to approve. No bank credentials or external connections are used.

## Financial close and indirect cash flows

See [Financial close](FINANCIAL_CLOSE.md) for the accountant walkthrough, register controls, worked examples, browser test and limits. [API reference](API.md) covers generation and review requests.

Back up the database and stop older API instances before upgrading. Revision `290c17d9821f` follows banking and adds five tables. Existing journals need no conversion. Run `alembic upgrade head` from backend or rebuild Compose as above. Use **Financial close** to review schedules, compare cash flows and prepare month or year-end checklists. Use separate named preparer and administrator accounts for review.

For a **new synthetic organization only**, from backend with the dependencies and a disposable DATABASE_URL, run the following in Bash. The script prints the organization ID and reviewer username. Keep the password private. Earlier seed, demo and bank_demo commands remain independent.

```bash
export LEDGER_TOKEN="$(openssl rand -hex 32)"
read -rsp "New demo reviewer password (14–256 characters) " DEMO_REVIEW_PASSWORD
export DEMO_REVIEW_PASSWORD
python close_demo.py
```

The administrator login disables this demo's organization key. The demo uses the current calendar year and produces a $13,345.17 loss and $4,760.05 ending cash. It generates a January close and a fiscal year close. Use a separate open practice organization for editing exercises.
