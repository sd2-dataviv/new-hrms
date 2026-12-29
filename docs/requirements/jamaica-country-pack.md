# Requirement: Jamaica country pack

- **Status:** Built (2026-12-29, §79, branch `feat/jamaica-pack`; monthly pay only, owner). The open questions stay for the client's adviser.
- **Owner:** the owner; every rate and rule below to be confirmed with the client's Jamaican payroll or legal adviser
- **Priority / target:** P1. The client's SOPs are written for Jamaica; the next phase after the owner's OK
- **Related:** `docs/plans/2026-12-24-sop-gap-analysis.md` (section 13 and "Re-check of the four files and Jamaica"),
  the Gulf packs (roadmap Phase 6 C and D), §69 offboarding playbooks, §73 payout batches, §77 exit letters

## Problem

On 2026-12-24 the owner ruled that the SOPs' Jamaica items (TRN, NIS, P45, Sagicor, the Ministry of Labour, the 65/60
retirement ages) were process references, mapped to India and the Gulf. On 2026-12-29 the owner asked to include
them. new-hrms knows India and six Gulf countries only, so a Jamaican company cannot run its payroll, returns or exits
in it today:

| Today | Evidence |
|---|---|
| No Jamaica in the country list; the pack decides payroll, calendar and rules | `COUNTRIES` and `RULES_BY_PACK`, `backend/app/models/org.py:24` and `:191`; `GULF` in `frontend/src/pages/system/CompanySetup.jsx:29` |
| Payroll has two branches: India (PF, ESI, PT, LWF, TDS) and the Gulf (allowances, overtime, social insurance). Any other country gets no deductions at all | `backend/app/services/payroll_service.py:383` (`is_gulf`) and `:443` (`contractor or not indian`) |
| The F&F has gratuity (India) or end-of-service (Gulf); any other country gets a warning | `backend/app/routers/compliance.py:1287-1312` |
| Payroll is monthly only (`year`, `month` everywhere); no weekly or fortnightly runs | no pay frequency in `backend/app/models/payroll.py` |
| Statutory IDs are India and Gulf ones (UAN, PF, ESIC, PAN, WPS person id, IBAN) | `EmployeeStatutory`, `backend/app/models/compliance.py:65` |
| Minimum wage is per Indian state and skill grade, monthly or daily | `MinimumWage`, `backend/app/models/org.py:309` |
| Exit letters have India-only branches (UAN, PF, gratuity, Form 16); the labour notice is addressed to an Indian labour officer | `backend/app/templates/retirement_statement.html:20`, `leaving_tax_statement.html`, `labour_office_notice.html:7` |
| The breach log records the report to India's Data Protection Board | `DataBreach.reported_to_board_at`, `backend/app/models/privacy.py:89` |
| Holidays are entered by HR per location; no country calendar is seeded (true for the Gulf too) | `Holiday`, `backend/app/models/holiday.py:9` |

What already fits and is reused: JMD amounts format through `Intl` (`frontend/src/services/money.js`); the configurable
bank file layouts (`BankFileLayout`, `backend/app/models/payout.py:51`) and payout batches (§73); retirement ages per
company (§69); the welfare support line on a death (§77 X4); the phone-number transfer and fixed-asset exit steps
(§77 X3); privacy requests due in 30 days (§77 P4); the statutory dues calendar (`backend/app/services/statutory_dues.py`).

## Goal & success metrics

- Goal: a Jamaican legal entity runs the SOPs' whole cycle in new-hrms: hire, onboard, pay with Jamaican deductions,
  file the monthly and yearly returns, pay salaries through a Jamaican bank file, and settle every kind of exit by
  Jamaican law. Every rate, ceiling, threshold and date is data that HR can change, as in the Gulf packs.
- Metric: for a test company of 10 people, payroll matches the client adviser's hand calculation to the cent for one
  month, and the S01 figures match the payroll register.

## Jamaican rules to seed (as of 2026-12-29; secondary sources, to confirm)

| Rule | Value to seed | Notes |
|---|---|---|
| Currency, time zone, weekend | JMD (2 decimals), `America/Jamaica`, Saturday and Sunday | |
| Employer registrations | TRN, NIS employer number, NHT employer number, HEART/NSTA Trust registration, Companies Office number | kept in `LegalEntity.registration` |
| Person IDs | TRN (9 digits), NIS number | sealed and masked like PAN and UAN |
| NIS | employee 3 %, employer 3 %, on gross pay up to J$5,000,000 a year | ceiling since April 2022 |
| NHT | employee 2 %, employer 3 %, on gross pay, no ceiling | |
| Education Tax | employee 2.25 %, employer 3.5 %, on gross less employee NIS and approved pension | |
| HEART/NSTA Trust | employer 3 % of gross pay; none when the month's payroll is at most J$14,444 | |
| PAYE income tax | nil up to the threshold, 25 % up to J$6,000,000 a year, 30 % above | statutory income = gross less employee NIS and approved pension (up to 20 %) |
| PAYE threshold | J$1,799,376 a year to 31 Mar 2026; J$1,902,360 from 1 Apr 2026; J$2,003,496 announced from 1 Apr 2027 | dated rows, as `gosi_new_annuity_schedule` does |
| Minimum wage | J$17,000 a 40-hour week (J$425 an hour) from 1 Jul 2026; J$16,000 before | security guards: the same from the same date |
| Vacation leave | 10 working days a year after 220 days worked; 1 day per 22 days between 110 and 219 days | some sources say 15 days after 10 years: to confirm |
| Sick leave | 10 days a year after 110 days worked (1 per 22 days) | |
| Maternity leave | 12 weeks, 8 of them paid by the employer, after 52 weeks' service | public sector paternity leave only; none required in the private sector |
| Public holidays | New Year's Day, Ash Wednesday, Good Friday, Easter Monday, Labour Day (23 May), Emancipation Day (1 Aug), Independence Day (6 Aug), National Heroes Day (3rd Monday of October), Christmas Day, Boxing Day | weekend substitution to confirm |
| Notice from the employer | 2 weeks (4 weeks to 5 years of service), 4 (5-10), 6 (10-15), 8 (15-20), 12 (20 years or more) | the employee gives 2 weeks |
| Redundancy pay | after 104 weeks' service: 2 weeks' pay a year for years 1-10, 3 weeks' pay a year after | the 10th-year boundary and the wage base (last normal week or 13-week average) to confirm |
| NIS pension age | 65, men and women | the SOP's company policy is 65 men / 60 women |
| Returns | S01 monthly by the 14th (PAYE, NIS, NHT, Education Tax, HEART); S02 yearly by 31 March; P24 certificate to each employee yearly; P45 at leaving, filed on TAJ e-Services, 2 copies to the employee | |
| Data protection | Data Protection Act 2020, in force 1 Dec 2023: breach reported to the Information Commissioner within 72 hours; a Data Protection Officer | |
| Bank payments | JCBA ACH layout or the bank's CSV (NCB e-Link, JN LIVE, Scotiabank); ISO 20022 migration led by the Bank of Jamaica | |

Sources (checked 2026-12-29, mostly payroll vendors; none replaces the adviser): TaxAtlas and Zettaz Paytime (PAYE
2026), Workzoom and activpayroll (NIS, NHT, Education Tax, HEART), Caribbean National Weekly and Tradewinds Brief
(minimum wage), JIS Family Matters and Workzoom (maternity), the MLSS Holidays with Pay Order 1973, laws.moj.gov.jm and
the ILO NATLEX copy of the ETRP Act Regulations (notice and redundancy), triblockhr and activpayroll (S01, S02, P24,
P45), Myers Fletcher & Gordon (Data Protection Act breaches), JIS (NIS pension age), the JCBA ACH specifications and
NCB / JN guides (bank files). Links are in the gap analysis, section "Re-check of the four files and Jamaica".

## Users & permissions

| Role | Can | Cannot |
|---|---|---|
| Group HR / System admin | create a Jamaican entity, edit its rules and registrations, seed holidays | |
| Payroll HR | run Jamaican payroll, export S01 / S02 / P24 / P45, make the bank file in a batch | see an ID in full without the logged Show |
| HR | settle Jamaican exits, issue the Jamaican letters | change statutory rates |
| Employee | see the payslip and P24 / P45 in My Documents, enter TRN and NIS on the join link | see others' figures |

## Requirements

- **J1 Entity.** Country `JM` with pack `jamaica`: currency, time zone, weekend and registrations above; HR can create
  and edit it like a Gulf entity.
- **J2 Person IDs and joining documents.** TRN and NIS number for each employee, sealed, masked in lists with the
  logged Show (the New Hires masking pattern), asked on the join link for a Jamaican hire, checked for format; vault
  document kinds for the TRN card, NIS card, police record, birth certificate, marriage certificate, motor vehicle
  documents and the previous employer's P45; a Jamaican default in the join link's required documents
  (`REQUIRED_DOCS` has India and the Gulf only, `backend/app/services/preboarding.py:42`), with the police record due
  within 6 weeks after joining (the joiner documents' `due_days` already allows that).
- **J3 Deductions.** NIS, NHT, Education Tax, HEART and PAYE from the table, each rate, ceiling and threshold dated
  data; approved pension contributions (employee and employer %, for example a Sagicor plan) as payroll lines that
  reduce statutory income; payslip and register show each line and the employer's share.
- **J4 Minimum wage.** A national weekly and hourly minimum for Jamaica, dated; payroll warns as it does for Indian
  states.
- **J5 Leave and holidays.** Vacation, sick and maternity leave rules for a Jamaican entity (days earned by days
  worked, as Karnataka's rule does); a one-click load of a year's Jamaican public holidays for a Jamaican location,
  which HR can then edit.
- **J6 Overtime.** Overtime rates and the weekly hours they start after, as entity rules (values from the open
  question).
- **J7 Exits.** The Jamaican F&F: notice pay or notice shortfall by the service table, redundancy pay by the schedule
  with a written statement of how it was worked out, vacation pay; no gratuity or end-of-service, and no warning.
  Jamaican versions of the exit letters: the labour notice to the Ministry of Labour and Social Security (redundancy
  calculation and a synopsis of the job description), the retirement statement (NIS and pension plan wording, no UAN
  or gratuity) and the P45 in place of India's leaving tax statement; an NIS contribution letter for a retiree. The
  default notice for a Jamaican resignation (2 weeks; `NOTICE_DEFAULTS` has no `JM`, `backend/app/services/exits.py:36`);
  a retirement age per company that can differ by gender (the SOP's 65 men / 60 women; today one age per company,
  `retirement_age_for`, `backend/app/services/exits.py:80`).
- **J8 Returns.** S01 monthly figures and export, on the statutory dues calendar with the 14th as the due day; S02
  yearly export; P24 certificates per employee (PDF, published to My Documents); P45 at leaving (PDF, 2 copies, and
  the figures TAJ e-Services asks for).
- **J9 Bank file.** JMD salaries through payout batches only, with Jamaican presets in the bank file layouts (NCB, JN,
  Scotiabank CSV) and the JCBA ACH layout; the file hash, control total and bank response import of §73 and §78 apply.
- **J10 Data protection.** For a Jamaican entity the breach log counts 72 hours to the report to the Information
  Commissioner, warns before it runs out and names the Data Protection Officer on the report; the India wording
  ("Data Protection Board") becomes "the regulator" with the regulator named per country.
- **J11 Reports and AI.** Jamaican entities appear in the workforce reports and payroll reports in JMD; the AI
  assistant's app notes and tools know the Jamaican statutory names.

## Acceptance criteria

1. **Given** Group HR, **when** they create an entity with country Jamaica, **then** it gets JMD, `America/Jamaica`,
   Saturday-Sunday weekends, pack `jamaica` and the seeded rules, all editable, and the change is audited.
2. **Given** a Jamaican employee on J$300,000 a month with no pension, **when** payroll runs for May 2027, **then**
   NIS is J$9,000 (3 %), NHT J$6,000 (2 %), Education Tax 2.25 % of J$291,000, PAYE 25 % of (J$291,000 less one
   twelfth of the threshold in force), and the employer lines are NIS 3 %, NHT 3 %, Education Tax 3.5 % and HEART 3 %.
3. **Given** a Jamaican employee whose year's pay passes J$5,000,000, **when** later months run, **then** NIS stops at
   the ceiling and NHT and Education Tax continue.
4. **Given** an approved pension of 5 %, **when** payroll runs, **then** the pension line is deducted and statutory
   income for PAYE and Education Tax is reduced by it.
5. **Given** a threshold change dated 1 April, **when** March and April run, **then** each month uses the threshold in
   force for it.
6. **Given** pay below J$17,000 for a 40-hour week after 1 Jul 2026, **when** payroll runs, **then** it warns, as for an
   Indian state minimum.
7. **Given** a Jamaican location with no 2027 holidays, **when** HR loads the Jamaican holidays, **then** the ten days
   are added once (a second load adds nothing) and can be edited.
8. **Given** a Jamaican employee with 110 days worked, **when** they ask for sick leave, **then** the balance follows
   1 day per 22 days worked, up to 10.
9. **Given** a redundancy after 12 years on a normal week's wage of J$80,000, **when** HR saves the F&F, **then**
   redundancy pay is (10 x 2 + 2 x 3) weeks x J$80,000, the detail shows the working, notice pay follows the 10-15
   year row, and there is no "rules not built" warning.
10. **Given** a dismissal for misconduct, **when** HR saves the F&F, **then** no redundancy pay is offered.
11. **Given** a Jamaican redundancy, **when** HR makes the labour notice, **then** it is addressed to the Ministry of
    Labour and Social Security and shows the calculation and the job description synopsis.
12. **Given** a Jamaican leaver, **when** HR publishes exit letters, **then** the P45 is offered (not the India leaving
    tax statement) and shows the year's pay and each deduction to the last day.
13. **Given** a paid month, **when** Payroll HR exports the S01, **then** its totals equal the payroll register's NIS,
    NHT, Education Tax, HEART and PAYE, and the dues calendar shows it due on the 14th of the next month.
14. **Given** a finished year, **when** Payroll HR makes the P24s, **then** each employee sees their own in My Documents
    and no one else's.
15. **Given** a JMD batch, **when** Payroll HR makes the bank file with the NCB preset, **then** the file matches the
    layout, the control total equals the batch, and the file hash is kept.
16. **Given** a Jamaican employee, **when** a manager opens the team list, **then** TRN and NIS are masked, and Show is
    refused and logged for someone not allowed.
17. **Given** a breach at a Jamaican entity found 60 hours ago and not reported, **when** HR opens the breach log, **then**
    it warns that the 72-hour report to the Information Commissioner is due in 12 hours.
18. **Given** an Indian or Gulf entity, **when** anything above runs, **then** its results are exactly as before (the
    existing payroll, F&F and letter tests pass unchanged).

## Edge cases & error states

- An employee moving between a Jamaican and an Indian entity in a year: each entity's deductions on its own months.
- A part month (joiner, leaver, unpaid leave): NIS ceiling and PAYE threshold share by the months paid.
- Missing TRN or NIS number: payroll lists the person as a problem for the S01 and the bank file, as the WPS file does.
- A holiday on a Sunday or a Saturday: moved by the rule from the open question.
- Rates changed in the middle of a run: the run uses the values at its start, and the rerun uses the new ones.

## Non-functional requirements

- Security and privacy: TRN, NIS and bank numbers sealed, masked and revealed only through the logged Show;
  statutory exports audited; the Jamaican Data Protection Act's 72-hour breach clock.
- Accessibility: WCAG 2.2 AA (the app's level). Language: English (no new language); amounts in JMD.
- No change for India and Gulf entities (criterion 18).

## Out of scope

- Filing to TAJ through an API (none is public): the S01, S02 and P45 are exported for upload by hand.
- Weekly and fortnightly payroll, unless the owner's answer below says it is needed (it would be its own phase).
- NIS benefit claims, employees' own tax returns, HEART training programmes.
- The SOPs' gaming-industry trainings (AML, POCA, responsible gaming): courses come from the LMS (§75).

## Open questions

- [ ] Which rates and rules does the client's adviser confirm (the whole table above)? Owner / client.
- [ ] Does the Jamaican company pay monthly only, or also fortnightly or weekly (for example hourly staff)? Owner / client.
- [ ] The pension plan (Sagicor or other): employee and employer %, approved superannuation, which pay it is on? Client.
- [ ] Overtime: after how many hours a week, at what rates on normal days, rest days and public holidays? Client adviser.
- [ ] PAYE per pay period or cumulative over the year; does the new employer use the previous employer's P45
      year-to-date figures? Client adviser.
- [ ] Age rules: an extra allowance over 65, and when NIS and Education Tax stop? Client adviser.
- [ ] Holidays on a weekend: which move to Monday? Vacation 15 days after 10 years: law or company policy? Client adviser.
- [ ] Redundancy: does the 3-week rate start in year 10 or year 11; which wage is the base? Client adviser.
- [ ] TAJ e-Services upload formats for the S01, S02 and P45 (file layout or keyed in by hand)? Client payroll team.
- [ ] Which banks pay salaries, and their file specifications? Client finance.
- [ ] Retirement at 65 men / 60 women: keep the company's gender rule or use 65 for all (the NIS age)? Client HR.
- [ ] Is the Jamaican company the live company on 5185 (hrms-test.instavivai.com)? If so, its existing entity changes
      country, which needs a data migration plan and the owner's go. Owner.
