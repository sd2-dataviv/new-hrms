# 0002. Let some company modules stay off until the system root switches them on

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** HRMS owner; architecture review (claude-framework `architecture-reviewer`)

## Context
Company modules (roadmap §53, §56) are opt-out: a module not in a company's `modules_off` list is on, and a new
module is therefore on for every existing company at once, including the client's live company. CCTV Alerts (ADR 0001)
must not appear anywhere until a company asks for it and its privacy review is done.

## Options considered
1. **Add it to every company's `modules_off` by a data migration** — fragile: presets and the setup checklist write
   new lists later without it.
2. **An opt-in list in code** — `company_kind.OPT_IN`: such a module is off unless the company's rules list it in
   `modules_on`.

## Decision
Option 2. `off_of` adds every `OPT_IN` module not in `rules["modules_on"]`. The root turns one on by leaving it out
of the modules-off list it saves (Edit Company) or by choosing it in the setup checklist's People Features; neither a
kind's preset nor "All Features" turns it on.

## Consequences
- Positive: safe by default for live companies; one place to mark future sensitive modules.
- Negative / trade-offs accepted: two lists to read (`modules_off`, `modules_on`); tests that compare exact lists of
  modules off now include the opt-in ones.
- Follow-up actions: none.

## References
- `backend/app/services/company_kind.py`, `backend/app/services/company_profile.py`, `docs/plans/2026-12-24-p0-cctv-security-monitoring.md`
