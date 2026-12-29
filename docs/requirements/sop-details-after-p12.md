# Requirement: SOP details left after phase 12

- **Status:** Built (2026-12-29, §80, branch `feat/sop-details-p14`), with D0 and D17 added in the plan.
- **Owner:** the owner
- **Priority / target:** P2. None of these needs a client answer; Jamaica-specific items are in
  `docs/requirements/jamaica-country-pack.md`
- **Related:** `docs/plans/2026-12-24-sop-gap-analysis.md` ("Re-check of the four files and Jamaica"), §69, §70, §71,
  §77, §78

## Problem

On 2026-12-29 the owner shared the Recruitment, Onboarding and Offboarding SOPs and the HR People and Security use
cases again. A line-by-line check of main (`f1d5d2d`) against the SOPs' fine detail found the items below: each step
exists, but a detail the SOP names is missing, so HR still keeps that part on paper or in e-mail. Paths are under
`backend/app/` unless they start with `frontend/`.

## Requirements

**Recruitment**
- **D1 Posting channels by name.** HR adds channels by name (a newspaper such as the Sunday Gleaner, the intranet, a
  job board such as caribbeanjobs.com) with a default run length (the SOP's 1 week), and a vacancy can have more than
  one of them. Today `CHANNELS` is a fixed list (`models/recruit.py:45`) and `uq_channel_post` allows one "other" post
  per vacancy (`models/recruit.py:505`).
- **D2 Interview follow-ups.** A deadline for each panel member's yes / no (default 2 days before the interview) with a
  reminder; a reminder to a candidate who has not confirmed; a due date for the application form (default the next
  day) with a reminder; the minimum notice (`booking_notice_hours`) also checked when HR schedules, as a warning
  HR can override (`services/recruit_interviews.py:796`).
- **D3 "Would you hire?" as yes / no.** The rating sheet's hire question can be set to yes / no (the SOP) or the
  present four levels (`services/recruit_interviews.py:39`).
- **D4 Regret letter signatory.** HR picks who signs regret letters (a named HR Manager, VP or SVP, with their saved
  signature) in Hiring Settings; today the rejecting user or "Human Resources" (`services/recruit_regret.py:35`).
- **D5 Selection call.** HR records the call to the selected candidate (date, who called, the feedback given) on the
  application before the offer.

**Onboarding**
- **D6 Welcome e-mail.** The join link also goes by e-mail, with the document checklist and the joining date in it;
  today WhatsApp / SMS only (`services/preboarding.py:797`).
- **D7 Yearly disclosures.** A disclosure form (for example related-party transactions, stock-exchange connected
  parties, conflicts of interest) that every person in scope fills on joining, again every year on a set date (the
  SOP: the first business day) and when HR asks; reminders; HR sees who is overdue and the answers (restricted).
  Today a policy can be re-accepted every N months (`models/hr_policy.py:33`), which records no answers.
- **D8 Parking and workspace.** A parking record (lot, space, sticker or pass number, signed for) and a workspace
  record (building, floor, desk) per person, shown on the profile and returned at exit.
- **D9 Grade order.** Grades get a rank, so a step can be "this grade and above" (the SOP's AVP and above, SVP and
  above); today each grade is listed by hand (`services/journeys.py:195`).

**Offboarding**
- **D10 Cashier shortage.** A deduction kind for cash shortages, monthly and in the F&F (kinds today: canteen,
  uniform, fine, damage, other, `routers/compliance.py:1145`), within the deduction limits.
- **D11 Pension administrator exit notice.** A document made from the case: the member, plan number, exit date and the
  member-exit type (resignation, redundancy, dismissal, death, retirement early / normal / late / disability,
  transfer), and a due date for the administrator's statement (default 5 working days) with a reminder.
- **D12 Exit interview form.** HR sets the form: sections, a scale per section (the SOP: four points from strongly
  disagree to strongly agree), a comment per section; the present five ratings stay the default
  (`INTERVIEW_RATINGS`, `services/exits.py:38`).
- **D13 Separation checklist.** The employee signs for the items returned (the e-sign already used for forms), and the
  default exit steps add the SOP's items: ID card, building access cards, company credit card, toll pass, name badge,
  parking pass, keys, company vehicle, uniforms with the logo removed, health card kept or destroyed (kept when health
  cover continues, §69 `COVER_MONTHS`).
- **D14 Home security and vehicle tracking.** An exit step for Security: cancel, or transfer to the person's own
  account when they ask.
- **D15 Redundancy meetings and counselling.** The redundancy playbook has two meetings (the manager first, then HR);
  the counselling step carries a document or text HR sets (counselling and financial advice) that is shared with the
  person.
- **D16 Abandonment and death.** The abandonment alert records the manager's and the next of kin's confirmation
  before the exit starts; final documents can be e-mailed as well as posted. The all-staff notice on a death is
  e-mailed when HR shows it (today the feed only, `services/feed.py:588`); the F&F can be split among the nominees
  and their shares from pre-boarding (`services/preboarding.py:242`).

## Acceptance criteria

1. **Given** HR adds the channel "Sunday Gleaner" with a 7-day run, **when** they post a vacancy there and on
   caribbeanjobs.com, **then** both posts exist, end after 7 days unless extended, and the campaign report counts them.
2. **Given** an interview in 3 days, **when** a panel member has not answered 2 days before, **then** they and HR get a
   reminder, and the schedule shows "not confirmed".
3. **Given** HR schedules an interview 20 hours ahead with a 48-hour notice set, **when** they save, **then** they are
   warned and can go on, and the override is recorded.
4. **Given** the hire question set to yes / no, **when** the panel signs a sheet, **then** only yes or no can be chosen.
5. **Given** a named signatory for regret letters, **when** a regret letter is sent, **then** it carries that person's
   name, title and saved signature.
6. **Given** a joiner with an e-mail address, **when** HR sends the join link, **then** an e-mail with the link,
   the joining date and the document checklist is sent and logged.
7. **Given** a yearly disclosure due on the first business day of January, **when** that day comes, **then** everyone in
   scope is asked, reminded until they answer, and HR sees the overdue list; answers are seen only by the HR people
   allowed.
8. **Given** a parking space given to a joiner, **when** they leave, **then** the exit lists the parking pass to return.
9. **Given** grades ranked, **when** a step is "AVP and above", **then** it is added for AVP, SVP and higher, and not
   for lower grades.
10. **Given** a cash shortage of 2,000 recorded for a leaver, **when** HR saves the F&F, **then** it is a deduction line
    and the deduction limit check includes it.
11. **Given** a retirement exit, **when** HR makes the pension notice, **then** it shows "Retirement: normal" and the
    exit date, and a step is due 5 working days later for the statement.
12. **Given** an exit interview form with six sections, **when** the person fills it, **then** each section has its
    scale and comment, and older interviews still show as they were saved.
13. **Given** the separation checklist, **when** the person signs for the returned items, **then** the signed record is
    kept on the case and in their documents.
14. **Given** a redundancy, **when** the case opens, **then** the manager's meeting comes before HR's, and the
    counselling information is shared with the person.
15. **Given** an abandonment alert, **when** HR starts the exit, **then** the manager's and next of kin's confirmations
    (who, when, how) must be recorded first.
16. **Given** a death with two nominees at 60 % and 40 %, **when** HR approves the F&F, **then** the payee lines follow
    those shares, and the all-staff notice is e-mailed when shown.
17. **Given** a user without the HR permission, **when** they try any of the above, **then** they get an error and
    nothing changes.

## Setup only (no code; to do on the client's company)

- Rating sheet: the SOP's 12 traits and bands (Exceptional 48-60, Exceeds 39-47, Meets 30-38, Below 21-29, Not
  Demonstrated 12-20) in Hiring Settings; the shipped defaults are placeholders (`services/recruit_core.py:63`).
- Hiring: advert approval on (`advert_approval`, off by default), interview notice 48 hours, offer reply 3 working days
  (the default), shortlist due in 2 working days (the default).
- Probation: 90 days, decision reminder 14 days before (defaults 180 and 7).
- Onboarding steps by grade: the user access ticket, background check, home / vehicle tracking (AVP and above),
  furniture, company vehicle (C-suite), company credit card with its policy (SVP and above), ID card and business
  cards from the vendor, building access pass, first-week meetings; the payroll new-hire check on.
- Offboarding: abandonment after 3 days and health cover 3 / 6 months are the defaults already.

## Out of scope

- Digital signage: no system was named; the `employee.created` webhook can feed one.
- Jamaican items (P45, NIS letter, the labour notice's redundancy calculation, retirement by gender): the Jamaica
  requirement.

## Open questions

- [ ] Are the 2022 SOPs still the client's process for these details (they are marked "Under Review")? Owner / client.
- [ ] Which disclosures does the client collect each year, from whom, and who may read the answers? Client.
- [ ] Who signs regret letters (HR Manager, VP or SVP)? Client.
