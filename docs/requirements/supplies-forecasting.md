# Requirement: Supplies: stock, requests, reorder and forecasting

- **Status:** Draft
- **Owner:** HRMS owner (to confirm with the client's Facilities, Procurement and Finance)
- **Priority / target:** Phase 10 of `docs/plans/2026-12-24-sop-gap-analysis.md`

## Problem
The client wants better forecasting, timely ordering, adequate stock and accountability for office supplies.
new-hrms has no inventory code at all; assets are one row per serial-numbered item (gap report section 8).

## Goal & success metrics
- Goal: supplies are requested, issued and reordered from tracked stock, with suggested order quantities.
- Metric: stock-outs of tracked items reduced by the client's target; every issue linked to a request.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| Employee | Request items | See stock values |
| Manager | Approve team requests | Issue stock |
| Storekeeper (Facilities) | Receive, issue, transfer, adjust stock with a reason | Approve their own adjustments above a limit |
| Procurement / Finance | Approve suggested orders, set budgets | Change stock counts |

## User stories
- As an employee, I want to request supplies and see when they are issued.
- As a storekeeper, I want stock on hand per location and alerts at reorder points.
- As Procurement, I want suggested order quantities from past use, headcount and lead times, to approve before ordering.

## Acceptance criteria
1. **Given** an item with a reorder point of 20 at a location, **when** an issue brings stock to 19, **then** a reorder suggestion is created.
2. **Given** a request approved by the manager, **when** the storekeeper issues it, **then** stock drops and the ledger records who, what, where and for which request.
3. **Given** a stock count differs from the ledger, **when** the storekeeper adjusts, **then** a reason is required and adjustments above the limit need approval.
4. **Given** 6 months of issues and the headcount plan, **then** the forecast shows next month's expected use per item and a suggested order (forecast − stock + safety stock, rounded to the pack size).
5. **Given** a suggested order, **then** nothing is ordered until Procurement approves it within the department's budget.
6. **Given** the reports page, **then** stock-outs, overstock, fulfilment time and spend by department are available.

## Edge cases & error states
- Item with no history: forecast falls back to the reorder point.
- Request for an item out of stock: shown as back-ordered.

## Non-functional requirements
- The ledger is append-only; balances are derived.

## Out of scope
- Supplier portals and outside purchasing systems (later connector).

## Open questions
- [ ] Which item categories and locations are in scope? (client Facilities)
- [ ] Is there a purchasing system already? (client Procurement)
- [ ] Should this live in the HRMS at all, or in an existing ERP? (owner / client)
