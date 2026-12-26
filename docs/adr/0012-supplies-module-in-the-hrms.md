# 0012. Supplies stock and ordering live in the HRMS as an opt-in module, run by roles given to employees

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (§66 phase 10, decisions 2-7); architecture review of the plan

## Context
The client wants office supplies forecast, ordered on time, kept in stock and accounted for (requirement
`docs/requirements/supplies-forecasting.md`). new-hrms had no stock code. The requirement asked whether this belongs
in the HRMS or an ERP; the client has not named a purchasing system. The people who do the work are not HR: a
storekeeper (Facilities) and Procurement / Finance, and every employee asks for supplies.

## Options considered
1. **An ERP or purchasing system** — the natural home for purchasing and accounting, but the client has none named,
   and it would not know the employees, managers, departments, sites, the headcount plan or the Inbox.
2. **Inside the HRMS, run by HR** — reuses everything, but HR would move stock and approve purchases, which the
   requirement gives to others.
3. **Inside the HRMS as an opt-in module, with roles given to employees** — HR gives a Storekeeper role per store
   and a Buyer role (Procurement / Finance) per company, like CCTV staff (ADR 0001).

## Decision
Option 3. Module `supplies` is opt-in (ADR 0002): off for every company until the root switches it on. HR sets up
stores at sites and gives the roles; one person is never both storekeeper and buyer in one company, so the maker and
the checker are always two people (storekeepers raise orders and adjustments, buyers approve them). Managers approve
their team's requests; a request from someone with no manager goes straight to the store. Purchase orders are
documents (a PDF the buyer sends); there is no supplier portal, accounting entry or invoice matching. Employees and
managers never see stock quantities, costs or values.

## Consequences
- Positive: requests, approvals, the Inbox, notices, departments, sites and the headcount plan are reused; the
  module can be switched on per company; separation of duties is structural.
- Negative / trade-offs accepted: a small company needs two people (a storekeeper and a buyer) before stock moves
  and orders are approved; the HRMS holds purchasing data an ERP may hold later; on `hr_only` installs storekeepers
  and buyers who are not HR cannot sign in (the client runs `all_roles`).
- Follow-up actions: a connector to a purchasing system can replace the order step later without changing stock or
  requests; e-mailing the PO to the supplier is a later step.

## References
- `backend/app/services/supplies_access.py`, `backend/app/services/supplies_catalogue.py`,
  `docs/plans/2026-12-25-p10-supplies.md`, ADR 0001, ADR 0002
