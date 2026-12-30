# Plan: Phase 16, the client's SOP settings in one command

## Context

Owner, 2026-12-29: "jo set karna hai wo sab karo", after the list of client questions that the SOPs or the law
answer (`docs/client-questions-2026-12-29.md`, section 7: questions 27, 28, 30, 31, 32, 33). Every one of them is a
setting the app already has; nothing new had to be built. The client's company runs on its own server, so the
settings are made by a command the owner runs there after the deploy. Roadmap **§82**; no migration; branch
**`feat/p16-sop-settings`** stacked on §81 (`f0fad39`) in `../new-hrms-jm`.

## Built

`backend/scripts/sop_settings.py` (the command) over `backend/app/services/sop_settings.py` (the logic, tested):

- A dry run by default: it lists each difference ("now → new"); `--apply --by <full-HR email>` saves them. Each area
  is audited (`sop_settings_applied`, by that person). Running it again changes nothing.
- `--entity <id or name>` picks the company; without it, the only Jamaican one (else it stops and lists them).
- Values are set; what HR built is added when missing and never replaced (its own exit interview form, extra posting
  channels, extra or changed onboarding steps, the rest of a probation policy).

| Area | What it sets | From |
|---|---|---|
| Hiring | advert approval on, 48 hours' interview notice, "Would you hire?" Yes / No, offer reply 3 working days, channels Sunday Gleaner and caribbeanjobs.com (7 days each) | Recruitment SOP (Q28) |
| Probation | the company's policy: 90 days, check-ins at 30 and 60, reminder 14 days before the decision | Onboarding SOP (Q30) |
| Onboarding | template "Staff (Onboarding SOP)" for the company: background check, access ticket, ID card (The ID Man), business cards (Paperboy Ja.), building pass (Sagicor Property), laptop and desk, buddy, policies, payroll check, first week, 30 days | Onboarding SOP (Q31) |
| Exits | retirement 65 men / 60 women for the company; the SOP's six-section exit interview form | Offboarding SOP (Q27, Q33) |
| Disclosures | the related-party form (on, everyone, on joining and the first business day of January); the connected-party form (off until the client names who fills it in) | HR and Security use cases (Q32) |

Also: Jamaica's probation default (90 days, 90 more by letter, 14 days' notice) in `COUNTRY_DEFAULTS`, so a Jamaican
company without a saved policy gets 90 days; the two disclosure templates live in the API (`/disclosures/meta`) so
HR's editor and the command share one copy.

## Not set (and why)

- Steps by grade (home and vehicle tracking for AVP and above, company vehicle, credit card for SVP and above): the
  grade levels are the client's answer to Q31; HR adds them with a level once known.
- The redundancy counselling text (Q33) and the regret-letter signatory (Q29): the client's own content and person.
- The connected-party form's audience (Q32): off until named.

## On the client's server (the owner)

1. Back up, deploy `main` with §79-§82 merged (migrations run on start).
2. `./deploy/hrms.sh exec backend python scripts/sop_settings.py` and read the list.
3. `./deploy/hrms.sh exec backend python scripts/sop_settings.py --apply --by <full-HR email>` (RUNBOOK 13a).
4. Run step 2 again: "Nothing to change".

## Checks

`tests/test_p16_sop_settings.py` (7: dry run saves nothing, apply and audit, second run, HR's work kept, a Jamaican
joiner's template and 90 days, company and person checks, the command itself); the related probation and p14 tests;
the full unit suite; vite build; on 5205 the command against PostgreSQL (dry run, apply, again) and the disclosure
template picker (`p14_onboarding.spec.js`).

## Follow-up (2026-12-30): the onboarding template's documents and the missing steps

The SOP check of 2026-12-30 found the "Staff (Onboarding SOP)" template with no document list (a Jamaican joiner was
asked only for a photo and a photo ID) and without some of the Onboarding SOP's actions. The command now also:
- sets the joiner's documents (`ONBOARDING_DOCUMENTS`): photo, photo ID, TRN and NIS cards, qualifications, two
  letters of recommendation, birth certificate, marriage certificate (if married), the police record due 42 days after
  joining (restricted), the previous employer's P45 (if any) and the travelling officers' vehicle documents;
- adds the steps: parking space and sticker, the New Employee Notice to all staff, the orientation training sessions
  (Regulatory Compliance's schedule), the first-day meeting with the SVP - HR & Admin, the building tour, IT
  orientation, department orientation and the Chairman meeting after the first month;
- gives the background check to Security (the SOP), also on a template an earlier run made with HR as its owner.
HR's own steps, owners and documents are kept; a second run changes nothing. Steps by grade still wait for question 31.
