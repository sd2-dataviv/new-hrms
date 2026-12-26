# 0009. Succession data: its own access, manager reach, never the person's own

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (§66 phase 8 decisions 2, 3 and 7)

## Context
Succession plans name the people who could replace someone and how ready they are: the most sensitive people data
in the app. The requirement asks for restricted access with its own switch, audited views, managers who propose for
the roles they lead but see nothing else, nothing shown to the employee about their own status, and readiness never
inferred from age, gender or other personal data. The talent review uses the 9-box of review calibration, as input.

## Options considered
1. **A switch on an existing area (Performance)** — would put succession in front of everyone who calibrates reviews,
   and change an existing area line that parallel phases also edit.
2. **Its own area, decided in one place** — a new custom-role area `succession` (View reads, Change manages), and a
   single leadership check in `services/succession.py` used by the routes, the Inbox and the notifications.

## Decision
Option 2. Leadership = full HR, or a custom HR role with the Succession area; the HR assistant, payroll officer and
auditor get none (the built-in sub-roles are not shaped by the custom-role templates, so the rule lives in the
service; the templates also leave the area out). The routes use `get_current_user`: a custom role without the area is
narrowed to manager or employee by `narrow_for_role`. A manager reaches the roles of the departments they head and
the roles their direct reports hold (no skip-level, as elsewhere in the app); never a role they hold or whose slate
they are on; everyone else gets 403 `not_your_role`. Nobody adds, accepts, changes or removes their own place
(`own_place`). Readiness is only what a person chose; the 9-box is returned beside it as input and never copied.
Slates and the people search carry no date of birth, age, gender or nationality; the holder's retirement day (from the
date of birth) is shown only to leadership who may see personal details. Every view writes `succession_viewed`;
changes are audited with ids only, because the auditor reads the audit log. A scoped HR sees the roles of their
companies, with people outside their scope shown as "Outside your scope" but still counted in the gaps. Succession
rows are not in My Data, are deleted when a person is anonymised, and no AI tool reads them.

## Consequences
- Positive: one place decides access; managers help build slates without seeing other departments; the person is
  never told; the audit trail does not leak the plans to readers of the audit log.
- Negative / trade-offs accepted: a formal data access request for succession data is answered by HR by hand (it is
  left out of the self-service My Data export, as the requirement asks); the readiness scale is fixed at three steps
  until the client's HR asks for another.
- Follow-up actions: none.

## References
- `backend/app/services/succession.py`, `backend/app/routers/succession.py`, `backend/app/core/access_areas.py`
- `backend/tests/test_succession.py`
