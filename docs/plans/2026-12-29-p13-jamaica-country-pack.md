# Plan: Phase 13, the Jamaica country pack

## Context

The owner shared the SOPs again on 2026-12-29 and asked to include the Jamaica points, which were reference only
since 2026-12-24. Requirement and acceptance criteria: `docs/requirements/jamaica-country-pack.md` (J1-J11). The
owner's answer the same day: **monthly payroll only**; "plan and build the Jamaica country pack"; "build whatever is
required in the shared files".

Reserved numbers: roadmap **§79**, ADR **0021**, alembic revision **`a43aaf4edc5b`** with down_revision
**`f9e35230ae45`** (main's head, checked unused across all branches). Worktree `../new-hrms-jm`, branch
**`feat/jamaica-pack`** from `main` `f1d5d2d`.

Not in this phase: weekly or fortnightly payroll (owner: monthly only); filing to TAJ by API (none is public);
per-person pension rates (the plan's rate is per company until the client answers); age rules over 65 (open
question); the 5185 live company (its data and deploys are the owner's: nothing here changes an existing entity).

Every Jamaican figure is seeded from the public sources in the requirement and kept as entity rules HR can edit,
as the Gulf packs do. The open questions keep their defaults below until the client's adviser answers.

## Design (ADR 0021)

- **A third pack.** `COUNTRIES["JM"]` = Jamaica, JMD, `America/Jamaica`, weekend `[5, 6]`, pack `jamaica`;
  `JAMAICA_RULES` in `models/org.py` beside the Gulf rules; `RULES_BY_PACK["jamaica"]`. A new service
  `services/jamaica_payroll.py` holds every Jamaican calculation; other code asks `jamaica_payroll.is_jamaica(ent)`.
- **Statutory lines in `social_items`.** NIS, NHT, Education Tax, HEART, the pension plan and PAYE are rows of the
  payslip's existing `social_items` JSON, each `{"code", "label", "employee", "employer", "wage"}` (PAYE adds
  `"threshold"`); `social_employee` / `social_employer` hold their totals, so net pay, the payslip, the report
  builder and the reconciliation need no new payroll column. `tds` stays India's TDS (0 for Jamaica), so India's
  TDS returns, Form 16 and challans never see Jamaican tax. The employer's shares also go into `employer_items`, so
  the payslip shows the employer's contributions and the cost to the company.
- **PAYE per pay period** (the default; cumulative is an open question): monthly statutory income = gross less
  employee NIS and approved pension (pension capped at 20 % of gross); tax = 25 % of (statutory income less one twelfth
  of the yearly threshold in force on the month's last day), 30 % on statutory income above one twelfth of
  J$6,000,000. The threshold is a dated list (`paye_threshold_schedule`).
- **NIS ceiling per pay period**: the yearly ceiling / 12 (J$416,666.67), as Jamaican payroll does.
- **Education Tax** on gross less employee NIS and pension; **NHT** on gross; **HEART** 3 % of gross (employer). The
  J$14,444 HEART floor applies to the whole payroll, so it is checked on the S01, not per person.
- **Monthly pay = the whole pay.** No 40 % HRA (India) and no Gulf allowances: a Jamaican monthly salary is basic.
  Salary structures stay India-only (`salary_structure.py:160`).
- **Overtime** uses the shift's overtime and holiday multipliers, as every non-Gulf entity does today; Jamaican
  shifts get 1.5 and 2.0 as their defaults when the entity is made.

## Backend (new files unless named)

1. **Migration `a43aaf4edc5b`**: `employee_statutory.trn` and `nis_number`, `SealedString(200)`, nullable. Up and
   down; PG test `tests/test_jamaica_pg.py` (pattern `test_p12_pg.py`).
2. **`models/org.py`**: `COUNTRIES["JM"]`, `JAMAICA_RULES`, `RULES_BY_PACK`, `ALL_RULE_DEFAULTS`, the ID document
   kinds `trn_card`, `nis_card`, `police_record`, `birth_certificate`, `marriage_certificate`, `vehicle_documents`,
   `previous_p45` with labels and categories.
3. **`services/jamaica_payroll.py`**: `is_jamaica`, `threshold_on`, `minimum_on`, `statutory(...)` (the lines above),
   `minimum_wage_check(...)`, `notice_weeks(years)`, `redundancy(...)`, `holidays(year)` (Easter-based dates, the
   Sunday-to-Monday rule as a setting), `check_rule(k, v)` for the dated lists.
4. **`services/payroll_service.py`**: the Jamaican branch (no HRA, the statutory lines, the minimum wage check, the
   warning "rules not built" gone for Jamaica).
5. **`routers/org.py`**: Jamaican rule validation through `jamaica_payroll.check_rule`; registration keys `trn`,
   `nis_employer`, `nht_employer`, `heart_number`, `companies_office` checked for format; new Jamaican entities get
   shift multipliers 1.5 / 2.0 and the maternity leave type.
6. **Statutory IDs**: `trn` (9 digits) and `nis_number` (a letter and 6 digits) on `EmployeeStatutory`, in the
   statutory form and the join link's statutory section for a Jamaican hire, masked through `field_security`
   (`TAX_ID_FIELDS`), revealed through the existing audited Show.
7. **Leave** (`services/leave_policy.py`): vacation (`earned`) for a Jamaican entity from `annual_leave_days` (10)
   and `annual_leave_days_after_10y` (10 until the adviser says 15); sick from `sick_leave_days` (10); leavers'
   vacation by days worked (`leaver_leave` `days_worked`, 1 day per 22); maternity as an entity leave type of 84
   calendar days, the first 56 paid.
8. **Holidays**: `POST /holidays/load-country` (`{year, location_id}`) adds the country's public holidays once for a
   Jamaican location (a second call adds nothing).
9. **Exits** (`routers/compliance.py` F&F, `services/exits.py`, templates): the Jamaican F&F (notice pay by the
   service table, redundancy pay by the schedule after 104 weeks with its working, vacation pay; no gratuity or
   end-of-service, no warning); `NOTICE_DEFAULTS["JM"] = 14`; retirement ages by gender per company
   (`retirement_ages_by_gender`); Jamaican versions of the labour notice (to the Ministry of Labour and Social
   Security, with the redundancy working and the job description synopsis), the retirement statement (NIS and the
   pension plan) and the P45 (in place of India's leaving tax statement); a new NIS contribution letter.
10. **Returns** (`services/jamaica_returns.py`, `routers/jamaica.py`): `GET /jamaica/s01?entity_id&year&month`
    (JSON and `.xlsx`/`.csv`), `GET /jamaica/s02?entity_id&year`, `POST /jamaica/p24?entity_id&year` (a PDF per
    employee published to My Documents); the statutory dues register gets kind `s01`, due on the 14th of the next
    month, from the month's final payslips.
11. **Bank file**: Jamaican presets in the bank file layouts (`ncb`, `jn`, `scotia`, generic JCBA ACH-style CSV);
    JMD batches go the India-style layout path (not WPS).
12. **Privacy**: `DataBreach` view gains `report_due_at` (found + 72 h) and `regulator` ("Information Commissioner"
    for a Jamaican entity, India's Board otherwise); a warning in the breach list when due within 24 h.
13. **AI notes** (`ai/app_notes.json`): Jamaican words on /payroll, /organisation and /compliance.

## Frontend

- Company setup and Organisation: Jamaica in the country list; a Jamaica Rules card (rates, ceilings, the threshold
  list, minimum wage list, leave days, pension plan) like `GulfRules.jsx`.
- Employee statutory form and join link: TRN and NIS number for a Jamaican company, masked with Show.
- Payroll: the Jamaican lines show through the existing `social_items` table; a Jamaica tab (S01, S02, P24) for a
  Jamaican entity.
- Holidays: "Load Jamaican Holidays" on a Jamaican location.
- Privacy: the breach's report due time and regulator.
- Employee text in 10 languages where it is employee-facing (join link fields, payslip line names come from data).

## Tests

- `tests/test_jamaica_payroll.py` (every acceptance criterion with numbers), `tests/test_jamaica_exits.py`,
  `tests/test_jamaica_returns.py`, `tests/test_jamaica_pg.py`; the full unit suite (log to a file).
- Frontend: vite build, check-i18n, check-contrast, build-app-map `--check`.
- E2E `frontend/e2e/jamaica_pack.spec.js` on a fresh 5205 stack (create the entity, rules, an employee with TRN/NIS,
  payroll lines, S01 download, holidays load, F&F redundancy; phone width for the join link), plus the related older
  specs (payroll, compliance, exits, organisation, preboarding); screenshots at 1440 and 390 px.
- Handover: stage on the branch and give the commit command.

## As built (2026-12-29)

Built as planned in one block (lead plus three agents: exits and letters, returns, frontend); the roadmap's §79 lists
everything and the checks. Differences from the plan:
- **Maternity:** a leave preset HR adds with one click (Maternity Leave (Jamaica): 84 days, 56 paid, after 52 weeks),
  like India's and the Gulf's, not a type made with the entity.
- **Notice pay:** a week's wage over its 7 days; left blank on the F&F (the Compliance form now sends blank as "the
  law's notice") it follows the service table for a Jamaican redundancy; a number HR types wins, with a warning when
  it is under the law's. Terminations get no automatic notice pay (misconduct can't be told from other dismissals).
- **Returns:** under Compliance → Monthly Files (India Files | Jamaica Returns), not a twelfth Payroll tab. The S01's
  HEART is 0 when the month's payroll is at most the floor; the pension is left out of the S01 due (it goes to the
  plan). A P24 is skipped only without a TRN. P24s are confidential pay documents; making them again replaces that
  year's only.
- **Access:** P24, P45 and the NIS letter are pay documents; a Jamaican labour notice is too (it shows the redundancy
  pay), India's stays as it was. The P24 preview counts as a file download for custom roles.
- **Found while testing:** India's minimum-wage warning read fields Jamaica's check does not have (its own wording
  now); the S01 name column broke names mid-word and currency fields hid big amounts behind "JMD" (fixed); one TRN per
  person (the API refuses a second).
- **Not built (open questions):** cumulative PAYE and the previous employer's P45, age rules over 65, per-person
  pension rates, TAJ upload formats beyond Excel / CSV, the banks' exact layouts, weekly or fortnightly pay.
