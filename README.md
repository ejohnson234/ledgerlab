# LedgerLab

A full-stack accounting application for small businesses. Follow an invoice from the first journal entry through payment, bank reconciliation and year-end reporting.

[![LedgerLab checks on main](https://github.com/ejohnson234/ledgerlab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ejohnson234/ledgerlab/actions/workflows/ci.yml)
![React and TypeScript](docs/badges/frontend.svg)
![Python and FastAPI](docs/badges/api.svg)
![PostgreSQL 17](docs/badges/database.svg)

![Alder Design Studio dashboard showing equal debit and credit balances and the journal lines behind a check and a bank fee](docs/screenshots/dashboard.png)

## Product overview

A studio can earn revenue in January, collect only part of it in February and still have a deposit outstanding when the bank statement arrives. The owner needs three different answers. How much did the studio earn? What do customers still owe? How much cash is available?

LedgerLab connects those answers through one double-entry ledger. Users can trace a report total back to a journal, compare the ledger with independent records and review the evidence behind a closed period. The screenshots show a local installation running synthetic Alder Design Studio data.

## Implemented features

| Workspace | What you can do |
| --- | --- |
| Ledger | Maintain accounts, review drafts, post balanced entries and reverse mistakes with linked journals. |
| Sales and purchasing | Issue invoices, record bills, apply partial payments, inspect aging and reconcile customer and vendor balances. |
| Banking | Map CSV columns, investigate duplicates, confirm suggested or grouped matches and approve reconciliations. |
| Adjustments | Generate recurring drafts, reverse accruals, amortize prepaids, depreciate assets and record disposals. |
| Financial close | Assign tasks, document exceptions, review adjusted balances and close temporary accounts at fiscal year-end. |
| Reporting | Inspect the general ledger, trial balance, income statement, balance sheet and comparative indirect cash flows. |

## Screenshot gallery

Expand a workflow to inspect the running application. The first two groups use the banking demo. The last two use the separate financial close demo.

<details>
<summary><strong>Books and journal entries</strong> · 4 screens</summary>

![Chart of accounts grouped by numerical code](docs/screenshots/chart-of-accounts.png)

**Chart of accounts.** Separate checking, reserve cash and receivables accounts make the source of each asset balance visible.

![Check 104 posted as a debit to supplies and a credit to checking](docs/screenshots/journal-entry.png)

**Journal entry.** Check 104 debits studio supplies and credits checking by $50.00 each.

![Checking account ledger with journal references and running balances](docs/screenshots/general-ledger.png)

**General ledger.** Follow receipts, payments, fees and interest to a closing checking balance of $16,500.05.

![Posted trial balance with debit and credit totals](docs/screenshots/trial-balance.png)

**Trial balance.** The two columns total $20,302.00 each. The next step is to verify the balances against customer, vendor and bank records.

</details>

<details>
<summary><strong>Collections, payments and banking</strong> · 3 screens</summary>

![Receivables aging and expanded Finch Coffee invoice](docs/screenshots/receivables.png)

**Receivables.** Finch Coffee paid $2,500.00 toward a $4,250.00 invoice. The remaining $1,750.00 agrees with the control account.

![Payables aging and expanded Atlas Software bill](docs/screenshots/payables.png)

**Payables.** A $100.00 payment leaves $200.00 outstanding on the Atlas Software bill.

![Completed operating account reconciliation with a zero difference](docs/screenshots/bank-reconciliation.png)

**Bank reconciliation.** A deposit in transit and two outstanding payments explain the gap between the statement and the books. The adjusted difference is $0.00.

</details>

<details>
<summary><strong>Recurring expenses and asset accounting</strong> · 4 screens</summary>

![Recurring hosting template with balanced lines and posted journals](docs/screenshots/recurring-journals.png)

**Recurring journals.** A $100.00 monthly hosting expense generates a separate journal for each occurrence.

![Annual insurance acquisition and monthly expense recognition](docs/screenshots/prepaid-expenses.png)

**Prepaid expenses.** The studio recognizes a $12,000.00 policy in twelve $1,000.00 installments.

![Fixed asset register with three equipment records and disposal status](docs/screenshots/fixed-assets.png)

**Fixed assets.** Compare three useful lives, acquisition costs, recognized depreciation and the status of a disposed asset.

![Double-declining schedule for the second studio asset](docs/screenshots/depreciation.png)

**Depreciation.** The first two monthly charges fall from $200.00 to $183.33 as the equipment's carrying value declines.

</details>

<details>
<summary><strong>Financial statements and year-end review</strong> · 3 screens</summary>

![Income statement with revenue, expenses and net loss](docs/screenshots/financial-statements.png)

**Income statement.** The report preserves the year's $13,345.17 loss after the closing entry posts.

![Closed fiscal year with completed tasks and equity rollforward](docs/screenshots/financial-close.png)

**Financial close.** Review task evidence and trace the loss and $200.00 owner distribution into retained earnings.

![Indirect cash flow statement reconciled to ledger cash](docs/screenshots/cash-flow.png)

**Cash flows.** Operating, investing and financing activities explain the $4,760.05 ending balance. The report compares that amount with posted cash.

</details>

## End-to-end accounting workflow

1. **Record the sale.** Posting Finch Coffee's invoice debits receivables and credits service revenue.
2. **Collect part of the balance.** The receipt increases checking and reduces receivables. Revenue was already recognized at invoicing.
3. **Check the customer balance.** Compare the invoice history and aging report with account 1100.
4. **Reconcile the bank.** Import the statement, confirm the receipt against its existing cash line and investigate unmatched transactions.
5. **Adjust and review.** Post approved fees, interest and scheduled expenses. Resolve blocking differences and document exceptions.
6. **Close and report.** A separate reviewer approves the close. Monthly closes lock activity. Fiscal closing also transfers temporary balances to equity.

## System architecture

```mermaid
flowchart TD
    UI[React and TypeScript workspace] --> API[FastAPI authentication and organization scope]
    API --> Ops[Invoices, bills and payments]
    API --> Bank[Statement import and matching]
    API --> Close[Schedules and financial close]
    API --> Journal[Journal validation and posting]
    Ops --> Journal
    Bank -->|Confirmed adjustments| Journal
    Close --> Journal
    Journal --> DB[(PostgreSQL)]
    Bank -->|Statements and clearings| DB
    Close -->|Tasks and review history| DB
    DB --> Reports[Ledger, statements and control reports]
    Reports --> UI
```

## Technology stack

| Layer | Tools |
| --- | --- |
| Interface | React, TypeScript, Tailwind CSS, Vite |
| API and accounting | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2 |
| Storage | PostgreSQL 17 in Compose, Psycopg, Alembic |
| Development and verification | Docker Compose, Node.js 24, pytest, Playwright, Chromium, GitHub Actions |

## Database and accounting integrity

Money travels through the API as decimal strings. Python `Decimal` and PostgreSQL `NUMERIC(18,2)` preserve cents. A journal needs at least two accounts, one positive side per line and equal debit and credit totals. The posting engine revalidates the journal inside a transaction.

Invoices, payments, bank adjustments and schedules use the same posting engine. Posted entries remain in place when a correction creates a linked reversal. Reports read posted activity, and source IDs connect balances to individual transactions.

## Internal controls

| Risk | Control |
| --- | --- |
| Cross-organization access | Membership checks, organization-scoped queries and composite foreign keys |
| Duplicate recognition | Unique occurrence and clearing references, plus transactional locks |
| Backdated posting | Open-period checks and reconciliation and financial close cutoffs |
| Unexplained differences | Bank, receivables, payables and register reconciliations |
| Unreviewed close | Task evidence, separate reviewer, stored approval snapshots and mandatory reopening reasons |

## Demonstration company and financial results

Alder Design Studio is fictional. Each demo script creates a separate organization with its own transaction history. **The banking and fiscal year figures below belong to different examples.**

| Banking demo · February 28 | USD |
| --- | ---: |
| Statement balance | 15,800.05 |
| Add deposit in transit | 850.00 |
| Less outstanding payments | (150.00) |
| Adjusted bank and book balances | **16,500.05** |
| Reconciliation difference | **0.00** |

| Financial close demo · full year | USD |
| --- | ---: |
| Net loss | (13,345.17) |
| Operating cash flow | (11,639.95) |
| Investing cash flow | (2,900.00) |
| Financing cash flow | 19,300.00 |
| Ending cash from a zero opening balance | **4,760.05** |
| Difference from ledger cash | **0.00** |

The $300.00 internal transfer leaves combined cash unchanged. Equipment acquired with a $3,600.00 note appears in the noncash disclosure. See the [worked cash flow and equity calculations](FINANCIAL_CLOSE.md).

## Automated testing and verification

[GitHub Actions](.github/workflows/ci.yml) runs migrations against PostgreSQL, checks the schema, executes pytest and builds the TypeScript frontend. The 42-test suite covers posting, organization isolation, duplicate requests, reconciliation, depreciation, fiscal closing and concurrent writes. Browser checks run separately.

With backend dependencies installed and `DATABASE_URL` pointing to a **disposable test database**, run from the repository root.

```bash
(cd backend && alembic upgrade head && alembic check && python -m pytest -q)
(cd frontend && npm ci && npm run build)
```

<details>
<summary><strong>Regenerate the screenshot gallery with Playwright</strong></summary>

Use Python 3.12, Node.js 24, Chromium and a **fresh, empty PostgreSQL database**. Set `DATABASE_URL` to its SQLAlchemy `postgresql+psycopg` URL in the backend and capture terminals. Run each block in a separate terminal from the repository root.

**1. Start the API** using a virtual environment with the backend dependencies.

```bash
cd backend
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn main:app --port 8047
```

**2. Build and serve the frontend** with the API proxy.

```bash
cd frontend
npm ci
npm run build
API_TARGET=http://127.0.0.1:8047 npx vite preview --port 5147 --strictPort
```

**3. Capture the gallery** after both servers are ready. Activate the same Python environment. Adjust CHROMIUM for your installation.

```bash
set -o pipefail
python docs/seed-showcase.py | UI_PORT=5147 CHROMIUM=/usr/bin/chromium node docs/screenshots.cjs
```

The [seed helper](docs/seed-showcase.py) creates the banking and close examples and pipes a temporary demo login directly to the [capture script](docs/screenshots.cjs). Keep the pipe intact and use only local test services. The account remains in the disposable database. The script refuses to seed a database with existing organizations. Use another empty database for the next run.

Playwright navigates the UI, expands records and writes 15 PNGs at 1440 × 1140 to [docs/screenshots](docs/screenshots/). Inspect the files before committing. Dates, record IDs and synthetic reviewer labels can vary between runs. For the standalone browser smoke test, see [Financial close verification](FINANCIAL_CLOSE.md).

</details>

## Local installation

Install Docker with Compose v2, Bash, OpenSSL and curl. In a fresh checkout, create a private `.env` once. Keep it for subsequent restarts.

```bash
umask 077
(set -C; printf 'POSTGRES_PASSWORD=%s\nLEDGER_TOKEN=%s\n' \
  "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > .env)
docker compose up --build -d
curl --retry 20 --retry-connrefused --retry-delay 2 -fsS http://localhost:8000/health
```

For a **new sample ledger**, load the banking example once.

```bash
(set -a; source .env; docker compose exec -T -e LEDGER_TOKEN api python bank_demo.py)
```

Open `http://localhost:5173`, choose **Use organization key** and enter the locally generated LEDGER_TOKEN. The API explorer runs at `http://localhost:8000/docs`. Use `docker compose down` to stop services. Skip seeding when upgrading an existing database.

See the [operator guide](docs/LOCAL_SETUP.md) for individual accounts, key retirement, alternative demo datasets, migrations, host development and isolated tests.

## API and technical documentation

- [API reference](API.md) covers authentication, request bodies, reports and exports.
- [Business operations](OPERATIONS.md) explains invoices, payments and AR/AP controls.
- [Banking](BANKING.md) documents CSV imports, matching rules and reconciliation arithmetic.
- [Financial close](FINANCIAL_CLOSE.md) explains depreciation, retained earnings and indirect cash flows.

## Development roadmap

Proposed future work includes budgets versus actuals, cash forecasts, department reporting and scenario analysis. These capabilities are planned and are outside the current application.

## Known limitations

- The local development stack needs additional security, backup and operational controls before public deployment.
- Banking uses USD and CSV imports. There are no live bank connections.
- Users explicitly generate schedules. Tax depreciation and automatic scheduling are outside the current scope.
- Complex cash and noncash transactions can require manual classification and review.
- Some posting and approval rules depend on the API. Restrict direct database access.
