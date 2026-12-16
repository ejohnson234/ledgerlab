# Reconciling a USD bank account

1. Choose **Banking → Add bank account**. Enter only the last four digits. Link one dedicated asset ledger account per bank. Code 1100 is reserved for receivables. The opening balance must equal posted cash immediately before the first statement day. Start before any outstanding activity. Linking creates no journal.
2. Select the account, then **Import statement**. Use a UTF-8 CSV up to 1 MB and 5,000 data rows. Map case-sensitive headers for date, description, debit, credit and optional reference and id. Enter YYYY-MM-DD and unsigned amounts with up to two decimals. Use one positive side per row. Bank withdrawals are debits and deposits are credits. Opening plus credits less debits must equal closing.
3. Inspect history for rejected attempts. Fix the source and retry the whole file. Repeated bank IDs fail within an account. Same-day rows with equal signed amount, description and reference require distinct IDs to disambiguate. The next period starts the day after the last approved statement and carries its closing balance.
4. Filter **Unmatched** and open a candidate. Check the source against the journal before confirming. Only unused posted cash lines from the linked account through period end qualify. Suggestions require equal signed amounts. A reference matching a payment reference, payment ID or journal ID adds 50 points, a shared description word adds 10 and date proximity adds 8 minus days apart with a floor of zero. The five highest scores appear in stable date and line order. Same date plus reference or identical description qualifies as exact unless the top score ties. Every match needs confirmation. Select multiple same-direction lines for a batch. Cancellation records the reason and releases all lines.
5. For unrecorded activity, open **Record unbooked activity**. Confirm the offset account before posting. A $12 fee debits Bank Charges and credits Cash. $2 interest debits Cash and credits Interest Income. Other withdrawals use expenses and other deposits use revenue. The posting date must be open. Each movement funds one journal at most. Posted adjustments stay attached. Use separate correcting entries for accounting mistakes.
6. For a documented bank error, an administrator can verify the row with evidence. This offsets the full signed amount on the bank side until the bank sends the opposite movement. Verify that correction with the same case reference. Both rows remain visible. Investigate every other unmatched row.
7. Inspect cleared and outstanding lines and export the CSV. Complete only after checking the opening gap, all unmatched rows and the difference. A separate administrator reviews the locked figures, enters notes and approves. An administrator can reopen the latest reconciliation with a reason. Prior snapshots remain in review evidence.

## Arithmetic and Alder example

All calculations use exact decimal USD cents with zero tolerance. Outstanding payments are uncleared cash credits and deposits in transit are uncleared cash debits since setup through statement end. Unmatched bank rows never become outstanding book items. Posted adjustments already affect the GL, so base books exclude the current session's adjustments before adding them once.

| Operating through February 28 | USD |
| --- | ---: |
| Opening | 0.00 |
| Owner investment and Finch receipt | 17,500.00 |
| Lease and Pixel payment | −1,689.95 |
| Fee and interest | −10.00 |
| Statement closing | 15,800.05 |
| Elm deposit in transit | 850.00 |
| Atlas payment and check 104 outstanding | −150.00 |
| Adjusted bank | 16,500.05 |
| Books before fee and interest | 16,510.05 |
| Adjusted books | 16,500.05 |
| Difference | 0.00 |

The original ten journals remain intact. The new supplies check, fee and interest bring earnings to $3,050.05. Assets and liabilities plus equity each total $18,250.05. Trial balance debits and credits each total $20,302. Receivables remain $1,750 and payables $200.

## Storage and controls

Revision 602c28bc65ea adds five tenant tables and a composite key on lines. Banks link to asset accounts. Bank statements combine import metadata, validation errors and reconciliation state. Bank movements retain normalized rows, verified corrections and unique adjustment entry links. Bank clearings join movements to unique ledger lines. Bank reviews record actions, preparers, reviewer notes and completion and approval snapshots alongside the existing audit log. CSV text is parsed in memory. The filename, mapping and SHA-256 digest identify the source. Retain original statements securely outside LedgerLab.

PostgreSQL transaction advisory locks serialize reconciliation changes with posting per organization. The journal engine blocks cash postings and reversals through completed or approved dates. Use the API for all writes. Back up before upgrading. Downgrading drops banking data.

## Limits and verification

One active statement per account, chronological approval, latest-only reopening, no partial allocations or splitting a single ledger line across bank rows. Groups support up to 100 book lines. Opening balances assume all earlier activity cleared. Monthly movement summarizes the selected statement and fees and interest reflect tagged adjustments. A full GAAP cash flow statement, multi-currency, and live feeds remain future work.

From backend with a disposable PostgreSQL DATABASE_URL and installed requirements run `alembic upgrade head && alembic check && python -m pytest -q`. Use `python -m pytest -q test_banking.py` for banking only. From frontend run `npm ci && npm run build`.
