# Business operations and accounting controls

## Storage and lifecycle

Alembic revision `56bea9e5620e` follows `6ae4510510d9`. Composite foreign keys include organization IDs. Profiles live in `parties` with a code unique per organization and side. Deactivation preserves history. Each `documents` row holds a party, dates, immutable JSON line details, decimal discount and net total, and an optional journal ID. The document number is unique across the organization. Vendor references are unique per vendor. Each `payments` row applies to one document and requires a journal ID and organization-wide unique reference. The journal supplies the payment date. Identifiers are trimmed and uppercased at creation.

A draft has no journal or outstanding balance. The backend rounds quantity times unit price half up to cents per line and deducts a fixed invoice discount once. Posting locks the document, validates accounts and uses the existing journal and period checks. Journal, business link and audit writes commit together. Payment and reversal operations lock the same document before checking allocations. New events must be dated on or after the latest document activity to prevent historical overpayment. A retry with matching payment details returns its existing IDs.

| Event | Debit | Credit |
| --- | --- | --- |
| Service invoice at net value | 1100 Receivables | 4000 Service revenue |
| Customer payment | 1000 Checking | 1100 Receivables |
| Vendor bill | Selected expense or non-control asset per line | 2000 Payables |
| Vendor payment | 2000 Payables | 1000 Checking |
| Reversal | Original credits | Original debits |

Correct posted activity by reversing each affected payment, then the document if necessary, and posting a replacement with fresh identifiers. The original entries remain available. The same guards apply from Journal. Document state follows the journal link, dated reversals and unreversed allocations. Open amounts distinguish unpaid, partial and paid states.

## Reconciliation

A repeatable-read snapshot includes documents, payments and reversals effective through the selected date. Sum remaining posted amounts by party and due date. A document due today is current. Overdue intervals are 1–30, 31–60, 61–90 and 91+ calendar days. Compare that total with cumulative posted debits less credits on 1100, or credits less debits on 2000. Difference equals control minus subledger. Review listed unlinked entries and their reversals against source records before correcting a difference. Manual control postings can offset each other even when the difference is zero. Filters narrow the displayed history while reconciliation covers the entire organization.

## Limits

USD service invoices only. No sales tax, credit balances, split payments across documents, bank selection or file storage. Enter due dates explicitly. Drafts are create-and-post only. Profiles support creation and status changes. Reports load the full history for a side. Party contact and activation fields reflect current values. Historical documents use accounting dates, including for reversals. Existing customized ledgers need reviewed mapping of old transactions. The migration never guesses ownership of historical activity.
