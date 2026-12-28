# 0017. Approval routes: HR designs the steps; a request keeps the steps it started with

- **Status:** Accepted
- **Date:** 2026-12-28
- **Deciders:** HRMS owner (§78, phase 12); architecture review

## Context
Each module codes its own approval steps: leave goes to the manager and then to HR when `leave_policy.needs_hr` says
so; overtime and attendance corrections have one manager step; expense claims a manager step and then HR or Finance.
The client's SOPs ask for routes such as "more than 3 days: manager, department head, HR" that differ per company
and per request. Headcount plans already copy configurable levels onto the plan when it is sent (§74).

## Options considered
1. **A general workflow engine** that owns every request's status — one model for all, but a rewrite of every
   module's approval code and of the 27 files that read today's status values.
2. **A route layer beside the modules**: a route chooses the steps; a flow row per request keeps them; each module
   asks the flow who may decide now and calls its own final approve or reject at the end.
3. **More settings per module** (extra steps as switches) — small, but every module grows its own version.

## Decision
Option 2, for leave (with WFH and short leave), overtime, attendance corrections and expense claims. HR saves routes
(conditions on the request's facts, 1-5 steps: reporting manager, skip-level manager, department head, HR, Finance or
named people). At submit the first matching active route is copied into an `approval_flows` row; no match keeps
today's built-in steps, untouched. Only the current step's approvers decide; HR covering the person may step in on
the current step only, and the history says so. A step that finds nobody, or only the requester, goes to HR covering
the person. The request keeps its status values. The Inbox and the reminders follow the current step.

## Consequences
- Positive: a company sets its own routes without code; requests on their way are never changed by a later edit.
- Negative / trade-offs accepted: two ways to approve exist side by side (built-in and routed); routes cover four
  request types, others keep their own steps; an approver must hold a manager or HR login.
- Follow-up actions: the client gives the route shapes they want; more request types can join the same layer.

## References
- `backend/app/services/approval_routes.py`, `backend/app/models/approval_route.py`,
  `frontend/src/components/approvalSteps.jsx`, `docs/requirements/sop-leftovers-p12.md` (A)
