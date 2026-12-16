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

## Business operations

Use the existing bearer credentials and /api prefix. Read-only members may retrieve reports. Send amounts and quantities as decimal strings with at most two fractional digits. The following example uses placeholder IDs and dates in an open period.

| Method and path | Input or result |
| --- | --- |
| POST /parties | `{"side":"AR","code":"C01","name":"Finch Coffee","address":"Portland, OR","contact":"billing@finch.example","terms":15}` or use AP for a vendor. Terms range from 0 to 365 days. |
| POST /parties/{id}/status | `{"active":false}` prevents new drafts and issuance. Existing obligations can still be settled. |
| POST /documents | `{"party_id":1,"number":"INV-42","day":"2026-01-03","due":"2026-01-18","items":[{"description":"Brand design","quantity":"2","price":"2125.00"}],"discount":"0"}` creates a draft. For a vendor include a vendor invoice reference in `reference`, each line’s expense or eligible asset ID in `account_id` and optionally a supporting file reference in `attachment`. |
| POST /documents/{id}/post | No body. Returns document id and entry_id. A retry returns the original link. |
| POST /documents/{id}/payments | `{"day":"2026-01-08","amount":"2500.00","reference":"ACH-42","method":"ACH"}` returns payment id and entry_id. Reuse the same reference and payload on retries. |
| POST /entries/{entry_id}/reverse | `{"day":"2026-01-09"}` posts the opposite journal. Reverse payments before their document. Individual write access required. |
| GET /operations/AR?as_of=2026-01-31 | Use AP for payables. Defaults to today. Returns parties with balances, documents with items and payments, aging, total, control, difference and unlinked journal activity. The UI filters these records and exports CSV locally. |

Unknown or foreign record IDs return 404. Invalid inputs generally return 422. Conflicting references, closed periods, overpayments and invalid reversal sequences return 409. A reversed receipt keeps its original reference. Use a new reference for a replacement.

## Banking

Use the existing bearer token. Read-only members can inspect and export. Administrators control activation, bank errors, reopening and approval. Other writes follow the existing accountant and organization key permissions. See [workflow](BANKING.md) for controls.

| Method and route | Purpose |
| --- | --- |
| GET /api/banks | List linked accounts and posted balances |
| POST /api/banks | Create with name, institution, last4 (four digits as text), cash (asset ID), start, opening and optional currency USD |
| POST /api/banks/{bank}/status?active=false | Deactivate, or pass true to activate |
| GET /api/banks/{bank}/statements | List history including validation findings and source metadata |
| POST /api/banks/{bank}/statements | Submit JSON with CSV text. Inspect returned status and errors even on HTTP 200 |
| GET /api/reconciliations/{statement} | Inspect books, movements, suggestions, monthly movement, totals and reviews. Append ?csv=true for export |
| POST /api/reconciliations/{statement} | Submit one action below |

Example import for an account opened January 1 at zero. Use ISO dates and decimal strings.

```json
{
  "filename":"january.csv",
  "start":"2026-01-01","end":"2026-01-31",
  "opening":"0.00","closing":"-12.00",
  "mapping":{"description":"Narrative"},
  "content":"date,Narrative,debit,credit,reference,id\n2026-01-19,Service charge,12.00,,,B12\n"
}
```

Action bodies take an `action` string and optional `notes`. Use IDs from the report and chart.

| Action | Additional fields and behavior |
| --- | --- |
| start | Begin work. Matching also starts a draft |
| match | movement and lines (array of cash line IDs) |
| cancel | movement and required notes. Reverses clearing or verified error |
| adjust | movement, category (Fee, Interest or Other) and account (offset ID). Explicitly posts and clears |
| correct | movement and required evidence in notes |
| complete | Validate, snapshot and lock |
| approve | Required notes from another administrator or an administrator reviewing an accountant's work |
| reopen | Required reason in notes |
| void | Required reason in notes. Cancel matches first. No posted adjustments allowed |

HTTP 403 indicates a permission failure, 404 an unavailable tenant record and 409 a business conflict. Refresh after conflicts. Supply Content-Length with a JSON request up to 2.2 MB. Oversized envelopes can return 413 and invalid request fields return 422. These requests do not create imports.

## Financial close and schedules

Use bearer authorization as above, ISO calendar dates, positive decimal amounts as strings, and organization-local IDs from the API. Requests below are relative to /api. POST actions without a payload accept an empty object. Read-only members can inspect and export. Use individual sign-in for task completion and review. A second administrator or an administrator reviewing an accountant's submission performs approval or rejection.

| Route | Meaning |
| --- | --- |
| GET /plans | Terms, acquisition journal and date, next ungenerated occurrence, schedule, linked drafts, posted history and balances |
| GET /acquisitions | Eligible posted asset debits. Use the returned line ID, not the entry ID |
| POST /plans | Create an immutable schedule from the examples below |
| POST /plans/{id}/process?through=YYYY-MM-DD | Generate all missing drafts through this date in one transaction. Returns new entry IDs or an empty array |
| POST /plans/{id}/toggle | Pause or resume a recurring schedule |
| POST /generated/{entry}/post | Post in date order. Administrator approval required for accruals and reversals |
| POST /plans/{id}/dispose | Administrator posts disposal. Send day, proceeds, cash, gain and loss. Use zero proceeds for retirement |
| GET /register-control?end=YYYY-MM-DD | Signed expected and GL balances with register less GL differences |
| GET /classifications | Available roles and effective account mapping |
| POST /classifications/{account}?role=Debt | Administrator permanently classifies an unmapped account. URL encode roles containing spaces |
| GET /cash-flow?start=YYYY-MM-DD&end=YYYY-MM-DD | Array of indirect reports with summary, breakdown, source rows, alerts and noncash disclosures. Optional compare_start and compare_end together. Add export=true for CSV |
| GET /close | Checklists and available writers |
| POST /close | Submit start on day one, annual boolean, retained equity ID for annual closes, and optional tasks array of name and assignee user ID |
| GET /close/{id} | Current checks or approved snapshot, trial balances, preview, statements, register controls, cash flow and decision history |
| POST /close/{id} | Submit action and notes. Actions are complete (also send zero-based task index), submit, approve, reject and reopen |

Each line below is a separate example POST /plans body. Replace IDs with actual eligible records. Frequency is a numeric month interval of 1, 3 or 12.

```jsonl
{"kind":"Recurring","reference":"HOST-26","description":"Hosting","start":"2026-01-31","end":"2026-12-31","frequency":1,"lines":[{"account_id":7,"debit":"100.00"},{"account_id":1,"credit":"100.00"}]}
{"kind":"Accrual","reference":"PAY-11","description":"November salaries","start":"2026-11-30","amount":"4000.00","expense":12,"liability":13,"reverse":true}
{"kind":"Prepaid","reference":"POLICY-1","description":"Insurance","start":"2026-01-01","end":"2026-12-31","acquisition":101,"expense":14,"frequency":1}
{"kind":"Asset","reference":"CAM-01","description":"Camera","start":"2026-01-12","acquisition":102,"expense":15,"contra":16,"category":"Equipment","residual":"100.00","method":"Declining","life":36}
```

The default asset method is Straight. Life is in months. On accruals, process again after approving recognition to generate the linked reversal. Conflicts return 409, invalid inputs 422 and unavailable organization records 404. Refresh on conflict. See [accounting controls](FINANCIAL_CLOSE.md).
