# LedgerLab API

Open /docs for request schemas. Paths below use /api. Send JSON and an Authorization header containing `Bearer <token>` except on login. Amounts are USD decimal strings. Dates are inclusive ISO calendar dates. Invalid credentials return 401, insufficient privileges 403, unavailable records 404, state conflicts 409 and validation errors 422.

## Identity and permissions

POST /login with `{"org":1,"username":"alex","password":"<password>"}` returns a token scoped to one membership. GET /me returns org, actor and role. POST /logout revokes the individual token. Legacy sign-out clears browser memory only. See [operator provisioning](README.md#move-to-individual-sign-in).

| Capability | Read-only | Accountant | Administrator | Legacy key |
|---|---|---|---|---|
| Read organization records and reports | Yes | Yes | Yes | Yes |
| Create accounts, save drafts and post | No | Yes | Yes | Yes |
| Reverse postings | No | Yes | Yes | No |
| Manage periods | No | No | Yes | No |

## Posting and controls

- GET /accounts and GET /entries list the ledger. POST /accounts accepts code, name and kind. POST /entries and PUT /entries/{id} accept day, memo and lines with account_id and a positive debit or credit. POST /entries/{id}/post posts a draft.
- POST /entries/{id}/reverse with `{"day":"2026-03-31"}` swaps the original debits and credits and posts immediately. The new entry carries reversal_of. Only one reversal per original is allowed. A reversal cannot itself be reversed or predate the original. A closed original period may be corrected in a later open period.
- GET /periods lists periods. POST /periods with `{"start_date":"2027-01-01","end_date":"2027-01-31"}` creates an open, non-overlapping period. POST /periods/{id} with `{"closed":true}` closes it. Send false to reopen. Closing blocks posting outstanding drafts and creates no closing journal.
- GET /audit lists journal and period events newest first with actor, timestamp and subject_id. The action prefix identifies the subject type. Historical seed and pre-upgrade actions have no fabricated attribution.

## Posted reports

- GET /ledger?account_id=1&start=2026-01-01&end=2026-01-31 returns opening, chronological rows and closing. Running balances are debit minus credit, ordered by day, journal ID and line ID. Add &download=true for CSV.
- GET /trial-balance accepts optional start and end, as does /ledger. Omitted bounds are unbounded. Trial balances net movement within the range. Omit start for cumulative balances through end.
- GET /statements?start=2026-01-01&end=2026-03-31 returns income and sheet account rows with natural signs and totals. Income covers the range. The balance sheet includes all activity through end. Total equity combines posted equity, net earnings before start and net earnings within the range. No fiscal calendar is inferred. Compare prior year runs the same report one year earlier, mapping leap day to February 28.
