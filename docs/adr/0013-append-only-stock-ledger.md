# 0013. Stock balances and values are sums of an append-only ledger

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (requirement: "the ledger is append-only; balances are derived"); architecture review

## Context
Stock must be accountable: every issue linked to a request, every difference explained, nothing changed after the
fact. A balance column updated in place loses that trail and drifts under concurrent writes.

## Options considered
1. **A balance per store and item, updated with each movement**, plus a history table — fast reads, but two
   sources of truth and a row that can be changed.
2. **An append-only ledger; on hand, value and average cost are sums** — one source of truth; reads are grouped
   sums (one query per page), fine for office-supply volumes with an index on (store, item, id).

## Decision
Option 2. `supply_ledger` holds every movement (opening, receipt, issue, return, transfer out / in, adjustment) with
its signed quantity, unit cost and value, who, where and for which request, order, adjustment or transfer. One
service function writes rows: it makes and locks the stock-level rows of the (store, item) pairs in that order
(`SELECT ... FOR UPDATE`), sums the ledger, refuses stock below zero and values the rows:
- receipts at the order price; issues, transfers out and losses at the moving average (sum of value / sum of
  quantity); returns at the issue's cost; the movement that empties a store-item takes its whole value, so no value
  is left without stock; at zero stock the average is the last receipt price, else the item's price; a surplus is
  valued at the highest of average, last receipt and item price (a find is never worth nothing).
Mistakes are put right by new movements (counts, adjustments), never by changing rows. The database guards it as
ADR 0006 guards the audit log: a trigger refuses UPDATE, DELETE and TRUNCATE, and the runtime login has no UPDATE or
DELETE on the table. Foreign keys from the ledger have no `ondelete` and nothing points back at ledger rows, so a
delete of a person, item or store with history stops at the foreign key (409), never at the trigger.

## Consequences
- Positive: balances can always be rebuilt and checked; concurrent issues of the last unit cannot both pass; the
  trail answers who, what, where and why.
- Negative / trade-offs accepted: reads are sums (cheap at this scale; a snapshot table could come later); an
  employee with stock history can only be deactivated; a wrong movement stays visible with its correction.
- Follow-up actions: none.

## References
- `backend/app/services/supplies_stock.py` (`post`, `balances`), migration `e4d9a8d35f23`, `backend/app/db_roles.py`,
  `backend/tests/test_supplies_pg_76.py`, ADR 0006
