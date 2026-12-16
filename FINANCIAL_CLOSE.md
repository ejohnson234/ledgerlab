# Financial close and advanced accounting

## What a close proves

A trial balance tests equal debits and credits. It cannot detect an omitted liability, an incorrect period or a balanced entry to the wrong account. LedgerLab therefore combines ledger tests, register reconciliations, documentary evidence and independent review. GL is short for general ledger. All examples use USD.

A monthly close locks activity through its cutoff. Revenue and expenses keep accumulating. A fiscal close also transfers temporary balances into equity. The existing Period records define when the journal engine permits posting. The financial close adds a separate cutoff within those periods. For example, January can be locked inside an open calendar year. Opening a Period alone never releases a financial close.

## Accountant workflow

1. Choose the working dates in **Financial close**. Confirm the dedicated GL accounts, cash flow classifications and bank links. Keep control accounts separate from ordinary expenses, loans and accruals.
2. Inspect Recurring, Accrual, Prepaid and Fixed assets. Check source documents and schedule previews before generating through the cutoff. Drill into each draft and post in chronological order. Generated drafts must be posted from the register. Resolve due items and check register differences.
3. Reconcile cash in Banking, compare receivables and payables against their control accounts, then review the trial balance, income statement, balance sheet and indirect cash flow report. Investigate classification alerts even when the cash difference is zero.
4. Under Close, choose the first of the month. For a fiscal year choose the first day of its first month and one retained earnings account. Add organization-specific tasks and assign a named writer. The UI assigns one person per batch, while the API accepts a different user per task. Both standard review tasks are available to the team. Record evidence such as a workpaper reference and the basis of the conclusion. A timestamp and actor accompany each completion.
5. Inspect blockers and exceptions. Unbalanced debits and credits, pending draft journals, due schedules, unfinished tasks, AR/AP differences, register differences and cash differences block submission. A fiscal year also requires prior temporary balances to be cleared. Missing approved bank coverage and cash flow classification warnings require written exception notes. The reviewer should reject unresolved material issues.
6. Submit for review. This locks ordinary posting through the cutoff. A different administrator reviews the adjusted trial balance, income, exceptions, source journals and any fiscal preview. Approval rechecks the evidence against the submitted snapshot. Changed results require rejection and resubmission. Rejection returns the checklist to work in progress. The reviewer supplies notes for both outcomes.
7. Export the trial balances, schedules and cash flow reports. Historical approvals retain their evidence. To correct a closed cutoff, an administrator reopens in reverse chronological order with a reason. Reopening resets task evidence for a fresh review. A fiscal reopening posts an exact linked reversal dated at year-end. The accounting period must permit this posting. Reopen affected monthly closes separately. Use new correcting journals for ordinary posted errors.

## Recurrence and recognition

A plan stores its validated terms and unique reference. Each generated occurrence links to the existing journal table. Explicit processing through a date replaces a background timer. Repeated processing returns only new draft IDs. Pausing suppresses generation and resuming catches up missed dates if they remain open. A January 31 quarterly template runs April 30, July 31 and October 31. Dates use the original day capped at month end, which avoids drift.

An accrual records a cost incurred before payment. For the November payroll example, debit salary expense $4,000 and credit accrued salaries $4,000. Approve the recognition, then process through December 1 and approve the linked opposite entry. The subsequent payroll entry can then debit the normal expense account without duplicating November expense. The reversal does not pay cash. The demo isolates the accrual and reversal. Its annual net effect is zero. A closed or missing target period prevents generation. Dates never silently shift.

An existing debit of $12,000 to prepaid insurance against cash creates a future benefit. Select the acquisition line once. The register reads its cost and GL account and creates no acquisition entry. Each monthly recognition debits insurance expense $1,000 and credits the prepaid asset $1,000. At June 30 six postings have consumed $6,000 and the register should match a $6,000 debit balance. The schedule counts calendar month buckets from service start, groups them by frequency and caps the last date at service end. Partial buckets receive equal weight. Decimal amounts round half up to cents with a final true-up. Ten dollars over three months gives $3.33, $3.33 and $3.34.

## Fixed assets

Select a posted cost debit and enter a unique reference, category, in-service date, residual value, expense and accumulated depreciation accounts. Cost is capitalized once. The register uses full months from the service month and excludes the disposal month. Depreciation posts at month end. No daily proration, tax depreciation or MACRS is included.

- Straight-line monthly expense equals (cost less residual) divided by useful life in months.
- Double-declining expense equals beginning book value times 2 divided by life in months, rounded to cents each month. For $2,400 over 24 months the first two charges are $200 and $183.33. Each charge is capped at book value less residual. The last month recognizes any remaining depreciable basis.
- Each charge debits expense and credits accumulated depreciation. For control purposes the latter has a negative debit-minus-credit balance. Net book value is original cost less posted depreciation. A disposed asset leaves both register balances.
- Complete depreciation through the preceding month before disposal. The administrator supplies cash, gain and loss accounts. The system removes original cost and accumulated depreciation, records proceeds and recognizes the difference. A $1,200 asset with $600 accumulated depreciation sold for $700 produces a $100 gain. Debit cash $700 and accumulated depreciation $600. Credit equipment $1,200 and gain $100. Zero proceeds on a $300 undepreciated retirement produce a $300 loss.

## Year-end accounting

The model assumes one entity, one USD ledger, twelve consecutive calendar months and one designated retained earnings or owner equity account. Classify dedicated drawings accounts as Distribution. Do not use the retained account for distributions. Partner allocations, consolidation and automatic income taxes are outside this model.

The adjusted trial balance contains cumulative posted balances through the cutoff. Reverse each nonzero revenue, expense and distribution balance in the preview. The balancing equity transfer equals earnings less distributions. At approval, the journal engine posts the preview and checks temporary balances and retained equity. A zero preview needs no journal. The equity rollforward includes beginning equity, direct activity during the year and the transfer. Permanent accounts carry forward through cumulative ledger queries.

Closing and reopening journals remain in the GL and trial balance. Income statement activity and indirect cash flows exclude their journal IDs. The balance sheet shows earnings already transferred separately so that reported income is counted once. A reviewer can compare pre-close and post-close trial balances while historical operating income stays unchanged.

## Indirect cash flow method

For each posted journal in the interval, the report traces signed credits less debits by account for the indirect bridge. Cash itself uses debits less credits. Earlier posted cash forms the opening balance. Closing GL cash is summed independently of the bridge. The report shows calculated ending cash less GL cash as a visible difference. No balancing plug is added.

| Activity | Treatment |
| --- | --- |
| Revenue and expense | Start with net income. Add back depreciation via accumulated depreciation credits. Remove disposal gains or add back losses. |
| Operating balances | Increases in receivables and prepaids use cash. Increases in payables and accrued liabilities conserve cash. Opposite changes reverse those signs. |
| Investing | Purchases use cash. Registered disposals use proceeds and exclude removed accumulated depreciation from depreciation expense. |
| Financing | Contributions and borrowing provide cash. Draws and principal payments use cash. Loan interest remains operating expense. |
| Transfers | Both sides are cash, so a pure transfer contributes zero to all sections. |
| Noncash | A debit to equipment funded by a note is disclosed with both signed components. It produces neither investing outflow nor financing inflow. |

Cash includes 1000, linked bank assets and explicit Cash mappings. Defaults include 1100 receivables, 2000 payables and 3000 capital. Plan mappings identify prepaids, equipment, accumulated depreciation and accrued liabilities. Use the classifications panel for other accounts. Disposal occurrence IDs identify generated disposals at transaction level. Ordinary revenue and expenses enter income. Unmapped balance sheet activity raises an alert. Avoid mixing cash and noncash consideration in a single manual journal. Split complex purchases into separately supported transactions and review warnings before relying on subtotals. Comparative columns have independent date boundaries. The CSV includes the bridge, source rows, warnings and noncash disclosures.

## Reproducing Alder Design Studio

Follow the fresh demo instructions in [README](README.md). The script starts with the ten-journal business demo. Earlier demonstrations remain separate. The close demo uses two cash accounts and no imported bank statements. Its synthetic accountant submits January and the calendar year for independent administrator approval.

| Independent calculation | USD |
| --- | ---: |
| Business demo earnings | 3,110.05 |
| Insurance and twelve $100 hosting expenses | −13,200.00 |
| Depreciation on three assets | −3,355.22 |
| Disposal gain | 100.00 |
| Net loss | −13,345.17 |
| Distribution | −200.00 |
| Ending retained deficit | −13,545.17 |

The 12-month asset depreciates six months before its July disposal. The 24-month declining asset retains $844.78 after twelve charges totaling $1,555.22. The 36-month straight-line asset retains $2,400 after twelve $100 charges. Its $3,600 purchase was financed entirely with a note. These balances explain the $3,355.22 depreciation add-back and $3,244.78 remaining net equipment.

| Cash bridge | USD |
| --- | ---: |
| Net loss plus depreciation less gain less $1,750 AR increase plus $200 AP increase | −11,639.95 |
| $700 proceeds less $1,200 and $2,400 cash purchases | −2,900.00 |
| $15,000 capital plus $5,000 loan less $500 principal and $200 draw | 19,300.00 |
| Opening cash | 0.00 |
| Ending cash across checking and reserve | 4,760.05 |
| GL difference | 0.00 |

The $300 reserve transfer does not change combined cash. A second check starts with $16,560.05 business demo cash, adds $4,500 net borrowing, subtracts $200 drawings, $12,000 insurance, $1,200 hosting and $3,600 cash equipment, then adds $700 proceeds. Assets equal $4,760.05 cash plus $1,750 AR plus $3,244.78 equipment, or $9,754.83. Liabilities equal $200 AP plus $8,100 debt. Equity equals $15,000 capital less $13,545.17 deficit. Trial balance totals are $31,255.22 adjusted and $26,055.22 post-close on each side.

## Architecture and limits

Alembic revision 290c17d9821f follows 602c28bc65ea. Plans reference optional unique acquisition lines. Occurrences reference a plan and unique journal, with uniqueness by plan, date and action. Classifications map accounts. Closings identify the organization, end and close type. Decisions preserve actors, timestamps, notes, evidence and optional unique fiscal journal links. Composite foreign keys include the organization. Existing journal rows remain intact. Downgrading removes the new control records and would discard fiscal reporting metadata. Restore a coordinated backup instead of downgrading a used ledger.

Period locks precede the organization transaction advisory lock. The close and generation services take these locks before reading controls. Existing writes lock their affected period and check the financial cutoff. A submit racing a draft either sees the draft and fails or locks the date before the draft can be saved. Changes and audit events commit together. The existing save and post functions enforce journal balance, open periods and banking controls.

Application code enforces workflow transitions, approval separation, task ownership, JSON account mappings, immutability and role checks. Database constraints alone cannot stop direct privileged SQL from bypassing those controls. Use the API and restrict database access. The earlier Period switch is an administrative posting restriction without checklist evidence. Use Financial close for reviewed closes and mandatory reopening explanations.

Schedules use up to 1,200 occurrences and dedicated control accounts. There is no automatic scheduler, schedule editor, split acquisition, backdated depreciation catch-up wizard or automated correction for posted register errors. Review inputs before generating. Supporting evidence is text. Account classifications are permanent in the interface. Live reports use current mappings. Approved snapshots retain the original results. Review unusual combinations and unclassified activity with an accountant.

## Verification

Run against a disposable PostgreSQL database with permission to create a schema. From backend, install requirements and run `alembic upgrade head && alembic check && python -m pytest -q`. The existing populated migration test builds an older schema, loads journals, upgrades and compares the original lines. The close tests also check independent totals and concurrent writes.

From frontend run `npm ci && npm run build`. With the API, Vite and a fresh close demo running, export DEMO_ORG, DEMO_USER and DEMO_REVIEW_PASSWORD for the printed administrator. Run `node close-smoke.cjs` in frontend. CHROMIUM defaults to /usr/bin/chromium and UI_PORT to 5173. The smoke test checks sign-in, six views, journal drill-down and CSV download. API tests cover writes.
