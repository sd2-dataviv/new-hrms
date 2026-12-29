# Plan: Phase 14, the SOP details left after phase 13

## Context

Owner, 2026-12-29: "We need to build all the requirements mentioned in the 4 shared PDF files" (the Recruitment,
Onboarding and Offboarding SOPs and the HR People and Security use cases). The Jamaica pack (§79, phase 13) covered
the Jamaican points; the line-by-line check of the SOPs (`docs/plans/2026-12-24-sop-gap-analysis.md`, "Re-check of
the four files and Jamaica") left 16 details with no code: `docs/requirements/sop-details-after-p12.md` (D1-D16). This
phase builds them in one block, plus two found while planning (D0, D17).

Reserved numbers: roadmap **§80**, ADR **0022** (only if a decision needs one), alembic revision **`70edb1219965`**
with down_revision **`a43aaf4edc5b`** (§79). Built on top of `feat/jamaica-pack` once the owner has committed it, on a
new branch **`feat/sop-details-p14`** in the same worktree (`../new-hrms-jm`), so the two phases stay separate commits.

Still waiting for the client or a vendor (not in this phase): the CCTV cash-handling detection model (P0; the HRMS
side is built, §68), SV University enrolment and sign-in, host-to-host / ISO 20022 bank links, the eRecruiter, SAGE
and pension-administrator connectors, the Jamaican adviser's confirmations (§79's open questions).

Defaults keep today's behaviour for other companies; the client's values are settings (listed under Setup at the end).

## Recruitment

- **D0 Rating sheet defaults = the SOP.** `RATING_DEFAULT` (`services/recruit_core.py:63`, marked "placeholder until
  the client's SOP list arrives") becomes the SOP's 12 traits and its bands: Exceptional 48-60, Exceeds Expectations
  39-47, Meets Expectations 30-38, Below Expectations 21-29, Job Fit Not Demonstrated 12-20. Saved sheets keep theirs.
- **D1 Posting channels by name.** HR adds named channels in Hiring Settings (name, kind: newspaper / job board /
  intranet / other, a default run in days, 7 for the SOP); a post can be on several of them. `channel_posts` gets
  `channel_name`; the unique key becomes vacancy + channel + name. Campaign spend and source reports count them.
- **D2 Interview follow-ups.** Each panel invite has a reply-by time (setting: 2 days before) with a reminder and
  "not confirmed" on the schedule; an unconfirmed candidate gets a reminder (setting: 1 day before); the application
  form gets a due date (next day) and a reminder; the minimum notice is also checked when HR schedules, as a warning
  HR may override (logged).
- **D3 "Would you hire?"** A rating-sheet setting: yes / no (the SOP) or the four levels (today's default).
- **D4 Regret letter signatory.** Hiring Settings: who signs regret letters (a person with a saved signature: HR
  Manager, VP or SVP), else today's rule.
- **D5 Selection call.** On the selected application: Record the Call (date, who called, feedback given), shown on
  the timeline before the offer.

## Onboarding

- **D6 Welcome e-mail.** The join link also goes by e-mail (the joiner's address), with the joining date and the
  document checklist; the messaging log records it; WhatsApp / SMS stay as they are.
- **D7 Yearly disclosures.** HR defines a disclosure form (questions; who: everyone, grades from a level, named
  people; when: on joining, yearly on a date or the first business day of a month, and on request). People fill it in
  My Space with reminders until done; HR sees who is overdue and the answers (restricted to HR with the new
  "disclosures" area). New tables `disclosure_forms`, `disclosure_rounds`, `disclosure_answers`.
- **D8 Parking and workspace.** Two starter asset categories, "Parking pass" (lot, space, sticker number) and
  "Workspace" (building, floor, desk), so they are issued, acknowledged and returned at exit like any asset.
- **D9 Grade order.** `pay_grades.level` (a number); journey steps, benefits and disclosures can say "this level and
  above" (the SOP's AVP and above, SVP and above).

## Offboarding

- **D10 Cash shortage.** A deduction kind "Cash shortage" (monthly and in the F&F), inside the deduction limits.
- **D11 Pension administrator exit notice.** A document from the case: member, plan and policy numbers, exit date,
  member-exit type (resignation, redundancy, dismissal, death, retirement early / normal / late / disability,
  transfer); the "pension and insurer" step gets a due date for the statement (setting: 5 working days) and a reminder.
- **D12 Exit interview form.** HR sets the form (sections, a scale per section, comments); the SOP's six sections with
  a four-point agree scale as a ready template; saved interviews keep the form they were given.
- **D13 Separation checklist.** A checklist document of returned items and dates (from the asset register and the
  steps) that the person signs by e-sign; the default exit steps add the SOP's items (ID card, access cards, credit
  card, toll pass, name badge, parking pass, keys, company vehicle, uniform logos removed, health card kept or
  destroyed: kept when health cover continues).
- **D14 Home security and vehicle tracking.** An exit step for Security: cancel, or transfer to the person.
- **D15 Redundancy meetings and counselling.** The redundancy playbook has two meetings (the manager, then HR); the
  counselling step shares a document or text HR sets.
- **D16 Abandonment and death.** The abandonment alert records the manager's and the next of kin's confirmation
  before the exit starts; final documents can be e-mailed as well as posted. The death notice is e-mailed to all staff
  when HR shows it; the F&F can be split among the nominees by their shares.
- **D17 Fixed asset transfer notice.** A document for Finance listing the company assets returned (from the asset
  register), made at the "fixed-asset transfer" step instead of a tick.

## Migration `70edb1219965` (additive, reversible)

`channel_posts.channel_name` and the new unique key; `pay_grades.level`; `applications.selection_call` (JSON);
`disclosure_forms`, `disclosure_rounds`, `disclosure_answers`; data: the new default exit steps (D13, D14), undone on
downgrade. Settings stay in JSON.

## Tests and checks

New unit tests per area (patterns: `test_recruit_p4_manager.py`, `test_offboarding_69.py`, `test_sop_leftovers_p11_*`),
a PostgreSQL migration test, the full unit suite; vite build, i18n (employee-facing text in 10 languages), contrast,
app map; an e2e spec per area on a fresh 5205 stack plus the related older specs; screens at 1440 and 390 px.

## Setup on the client's company (settings, no code)

Advert approval on; interview notice 48 hours; probation 90 days with a 14-day reminder; the onboarding hand-offs as
journey steps by grade level (user access, background check, tracking for AVP and above, furniture, C-suite vehicle,
credit card for SVP and above, ID card and business cards from the vendors, building pass, first-week meetings); the
payroll new-hire check on; the regret-letter signatory; the yearly disclosure forms.

## As built (2026-12-29)

Built in one block (lead plus three agents: recruitment, onboarding, offboarding); the roadmap's §80 lists it all and
the checks. Differences from the plan:
- **Schema:** no `disclosures` change beyond the three tables; `exit_cases.meetings` and `exit_alerts.confirmations`
  (JSON) hold the redundancy meetings and the absence confirmations; the uniqueness of `channel_posts` keeps its name
  and adds `channel_name` (default ''). The data migration marks the exit steps it adds (`config.seed = "p14"`), so a
  downgrade removes only those and leaves HR's own steps with the same title.
- **D4:** a saved signature did not exist; the signatory (someone in HR) draws and saves their own, stored encrypted.
- **D2:** reminders run in the interview job (every 10 minutes); the minimum notice is checked when HR schedules
  through the screen (a reason goes ahead, logged).
- **D7:** answers are final once sent (HR asks again when something changes); a business day skips the company's
  weekend and company-wide holidays.
- **D13:** the checklist request is sent by e-sign; restricted exits hide it from other HR in Agreements (list, detail,
  files and counts).
- **D16:** the split is fixed by share when the F&F is approved; the final letter and the F&F card list it.
