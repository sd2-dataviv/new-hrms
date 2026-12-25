# Plan: Incentive plans and payroll-to-bank controls (Phase 7)

- **Date:** 2026-12-25
- **Status:** Built (owner's OK, 2026-12-25); see "As built" at the end and roadmap §73. Branch
  `feat/incentives-bank-controls` (worktree `../new-hrms-p7`, from `ff578a5`)
- **Related:** `docs/requirements/incentive-plans.md` (criteria I1-I7), `docs/requirements/payroll-bank-controls.md`
  (criteria B1-B8), `docs/plans/2026-12-24-sop-gap-analysis.md` (sections 5 and 6, Phase 7; the Gulf WPS file moved
  here from Phase 1, owner, 2026-12-24)

## Context
The client wants incentives worked out from set plans and approved before payroll, and approved payroll sent to the
bank with checks, two people, the bank's answer and a reconciliation. Checked in the code (base `ff578a5`):

**Incentives**
- There is no incentive plan. Incentive money reaches a payslip three ways, none approved:
  - a manual pay input of kind `incentive` (`backend/app/models/pay_inputs.py:16-18`), typed on Monthly Inputs or in
    the sheet's Incentive column (`backend/app/services/monthly_inputs.py:180-203`, :301), read by every compute
    (`monthly_inputs.py:89-100`, `backend/app/services/payroll_service.py:124-128`);
  - the shop-floor production incentive: above the day's target × the incentive rate for non-piece workers, the
    piece pay itself for piece workers (`backend/app/services/shopfloor.py:47-69`), added straight to gross
    (`payroll_service.py:423-431`);
  - an off-cycle run of kind `bonus`, labelled "Bonus / incentive" (`backend/app/models/payroll.py:136-138`).
- A new pay input reaches a payslip only when the month is computed again (Monthly Inputs recomputes drafts itself,
  `backend/app/routers/pay_inputs.py:132-141`, `monthly_inputs.py:591-594`). Months after a leaver's last month are
  never computed (`backend/app/services/payroll_run.py:39-44`), nor months the F&F settled
  (`payroll_service.py:698-704`). The "next open month" helper exists twice, identical
  (`backend/app/services/discipline.py:986`, `backend/app/services/referrals.py:203`).
- Eligibility data exists: department, join date, pay grade (`backend/app/models/employee.py:30`, :40, :106;
  `PayGrade` `backend/app/models/job.py:36`), released review ratings (`ReviewForm.final_rating`
  `backend/app/models/performance.py:119`).
- No formula engine: salary structures use typed lines (`backend/app/services/salary_structure.py:95`, :386).
- Payslips show one "One-time incentive" line, nothing on how it was worked out
  (`frontend/src/components/MyPayslips.jsx:64`, `backend/app/services/payslip_pdf.py:585-586`).
- Payroll finalise has no second person: one pay HR person computes and finalises
  (`payroll_run.py:208-248`, route `backend/app/routers/payroll.py:190-221`). A payslip records who finalised it, not
  who computed it (`models/payroll.py:93-95`). The monthly automatic run is on by default (day 1, 02:00;
  `backend/app/core/config.py:95`) and its payslips have no maker. An off-cycle run only stops a person finalising
  their own payslip (`backend/app/services/offcycle.py:260-261`).

**Payroll to bank**
- Payment batches (`backend/app/models/payout.py:67-127`, `backend/app/services/payouts.py`) are India only: the month
  and released sources read Indian payslips (`payouts.py:215`, :252), lines need an IFSC (`payouts.py:466`), and
  the company account refuses a Gulf company (`payouts.py:120-121`). Amounts are floats with no currency.
- Maker / checker is there: another pay HR person with a 2-step code, limits, the approver's own salary held back
  (`payouts.py:586-636`). A payslip sits in one live batch at most (`payouts.py:37-42`, :202-203). No control total
  against the payroll register, no currency check.
- The bank file: value date is the download day (`payouts.py:703-704`); the file is rebuilt on every download with
  no hash, size or count kept (`payouts.py:663-708`); a line with no account on file is skipped without a word
  (`payouts.py:694`); only each line's account hash exists (`models/payout.py:115`).
- Answer from the bank: RazorpayX by webhook; for files only a manual "mark paid" with failed lines picked by hand
  (`payouts.py:723-749`). No response file import, no whole-file rejection status (`models/payout.py:20`). Only the
  HDFC and Kotak layouts carry our line reference (`backend/app/services/bank_files.py:95`, :123); every India
  layout carries the employee code, the Gulf SIF the WPS person ID.
- Reconciliation covers Indian month batches only (`payouts.py:1072-1097`, India only at :1074).
- Reopening a payslip cancels its draft line but leaves the batch total as it was (`payouts.py:1103-1105`).
- The company's own account number is shown in full (`payouts.py:104`), the Gulf IBAN paid from too
  (`backend/app/services/gulf_bank_files.py:57`).
- **Eight money files outside any batch**, each built straight from final payslips:
  - Gulf: `GET /gulf/bank-file` (`backend/app/routers/gulf.py:479-490`; value date from the request, else today,
    :481 and `gulf_bank_files.py:181`), the UAE WPS SIF (`gulf.py:299-308`), the Qatar and Oman SIF
    (`gulf.py:403-421`), the Kuwait / Bahrain salary list (`gulf.py:423-453`); buttons in
    `frontend/src/pages/Compliance.jsx:408-500`.
  - India: the month's NEFT file (`backend/app/routers/compliance.py:773-788`, `Compliance.jsx:345`), an off-cycle
    run's NEFT file (`backend/app/routers/offcycle.py:77-87`, `frontend/src/components/OffCycle.jsx:335`) and the
    released salaries file (`backend/app/routers/salary_holds.py:75-88`, `frontend/src/components/SalaryHolds.jsx:194`).
  - Four need the approve switch (`backend/app/core/access_areas.py:85-89`); the three SIF and the released file only
    the download switch (`_FILE`, `access_areas.py:97`). Both switches bind custom roles only
    (`backend/app/core/dependencies.py:361-366`).
- The built-in Auditor reads every pay route (`backend/app/core/permissions.py:142`) and its guard lets every GET
  through (`dependencies.py:254-266`), so it can download bank files with full account numbers today.
- Stored files are encrypted at rest with a hash helper (`backend/app/services/filestore.py:105`, :172).

Other phases: Phase 5 (`feat/onboarding-handoffs`, being built) adds `payroll_checks.can_decide` and `approvers`
(who may approve pay for a company) and the error codes `maker_cannot_approve`, `payroll_check_needs_two`; this
plan uses the same codes and one shared helper (see Risks).

## Owner decisions (2026-12-25)
Asked with AskUserQuestion; the owner took the recommended answer each time.
1. **Scope:** all 15 criteria **in one block**, tested at the end (parts A to H are only the build order).
2. **Direct money files:** **all go**: every salary file, India and Gulf, comes only from an approved batch. Asked as
   seven files; the review found an eighth of the same kind (the released salaries file), covered by the same answer
   ("every salary file").
3. **Production incentive:** the above-target incentive moves to a **"Production Incentive" plan** made from the piece
   rates and is paid only from approved runs; piece pay stays the piece worker's wage.
4. **Manual Incentive input:** **no new manual incentives** (Monthly Inputs and the sheet); old entries stay; Bonus
   and Other Earning are unchanged.
5. **Finalise checker** (asked again after the review showed the automatic run is on by default): **Send for
   Finalising, then another person finalises.** Whoever computed or sent a payslip cannot finalise it, the automatic
   run's payslips included. When the company has only one pay HR person who may approve, that person may do both and
   the audit log records it (as a sole HR deciding their own leave, `dependencies.py:86-97`). On for new companies,
   a switch for the others.
6. **Formula:** **fixed formula types** (per unit above a target, achievement slabs, rating table, percent) with cap
   and pro-rata; no free formula text.
7. **Incentive approver:** **another pay HR person with the Approve switch**, not the maker; no 2-step code (the
   payment batch asks for it).
8. **Pay date:** **on each payment batch**, filled from the company's Usual Pay Day; a past date is refused.

## Architecture review (2026-12-25)
Verdict: approve with changes. Taken into this plan after checking each point in the code:
- The released salaries file added to the files that go (decision 2); the built-in Auditor refused in the file routes,
  not only custom roles; the finalise question asked again (decision 5).
- Approved incentives reach pay: affected drafts are recomputed; a person with no open month (left, or the F&F paid
  the month) gets a "Pay Outside Payroll" line listed on the run; one shared next-open-month helper.
- A negative correction is a negative pay input (as attendance arrears, `backend/app/services/attendance_arrears.py:82`),
  not a deduction, which comes off after tax and within the deduction limits (`india_compliance.py:468-480`).
- No separate duplicate fingerprint: the one-live-batch lock already refuses paying a payslip twice and lets failed
  lines be paid again; the refusal now names the batch.
- Bank responses match on the field each layout echoes (our reference, the employee code or the WPS person ID) plus
  the amount.
- `/api/incentives` joins the Payroll access area and its approve routes the approve switch.
- The off-cycle kind is relabelled "Bonus"; finalise refuses a non-piece production incentive computed before the
  switch (no double pay).
- The Gulf paying account and limits live in `CompanyBankAccount` like India's (one place for limits and masking).
- Smaller: no `pay_inputs` link column (the line keeps the input's id, as referrals do, `referrals.py:238-243`); no
  formula copy on the run (the version locks at approval and a changed version must be recalculated); the Gulf
  account hash includes the WPS person ID; a file that would leave a line out is refused; a missing stored file is a
  409, never rebuilt; stored files follow payroll retention; unmatched response rows are kept masked; the pay date is
  checked in the company's own time zone; a maker cannot change their own incentive line; how formula parts combine
  is written down.
- Corrected: which files need which switch; the line reference is only in two layouts; the Gulf SIF files have no
  value date; the control-total test.

## Scope
In: all criteria of both requirement files (I1-I7, B1-B8), in parts A to H below.
Out: sales system connectors (measures by sheet first); host-to-host / SFTP and ISO 20022 pain.001 (until the client
names a bank that needs one); bank statement matching (only the bank's response file); paying full-and-final
settlements; changing the existing float money columns of payroll and payouts to decimals (only the new incentive
tables use decimals); budgets across plans.

## Assumptions & open questions
Defaults until the client answers (HR can change them):
- Plan periods: monthly, quarterly, half-yearly or yearly from the plan's year start (April for India, January for
  the Gulf). A version starts on the first day of a period; a run uses the version in force on its first day (I1).
- Formula: the parts add up; an optional rating multiplier part multiplies the sum; then pro-rata; then the cap.
- Joiners and leavers in the period: pro-rata by days employed (per version: pro-rata / full / none).
- Approved lines are paid in the run's pay month (default: the month after the period), or the next open month when
  that payslip is final, as §59 does for attendance arrears.
- Usual Pay Day: the last day of the pay month (per company: day 1-28 of the next month, or the last day); "past" is
  judged in the company's time zone.
- Gulf payment limits (new): 50,000 per person and 2,000,000 per batch in AED / SAR / QAR; 5,000 and 200,000 in KWD /
  BHD / OMR. India keeps 500,000 and 10,000,000.
- Gulf file per company: the WPS SIF for UAE, Qatar and Oman, the bank's own layout for Saudi Arabia, the salary list
  for Kuwait and Bahrain; HR can pick the bank layout instead (all already exist). The SIF files have no value date
  field: the pay date is kept on the batch and shown, the file carries its creation time as today.
- Bank response: a CSV or Excel file with columns set per bank layout (match field, status, UTR, reason, amount, the
  words meaning paid / failed); presets match HDFC and Kotak on our reference, the other India layouts on the
  employee code, the Gulf ones on the WPS person ID, always with the amount.
Open (to the client; added to the discovery checklist in Task 12): which incentive schemes, formulas, cadence and
approvers; budget caps; which bank and response format; is the UAE file sent as SIF or the bank's layout.

## User flows
1. **Plan:** HR (pay area) adds a plan: name, company, cadence, currency → version 1 from a date: eligibility
   (grades, departments, sites, employment types, pay basis, minimum months of service, on notice yes / no), measures
   (each from a sheet, production or the review rating), formula parts, cap per person, pro-rata rule, optional budget
   per period. A version used by an approved run is locked; changes make version 2 from a later period.
2. **Measures:** HR downloads the plan-period sheet (employee code + one column per sheet measure), fills it, uploads
   → a check step lists errors and changes → Apply. Production and rating measures are read when the run calculates.
3. **Run:** HR starts a run (plan, period, pay month) → Calculate → every person in the plan's company is listed:
   eligible with their measures and amount, or not eligible with the reason → exceptions are flagged (above cap,
   joiner, leaver or on notice, missing measure, changed by hand, no open month, run over budget) → HR writes a note
   on each, may change an amount (note required; never their own line) → Recalculate as often as needed → Send for
   Approval.
4. **Approve:** another pay HR person with the Approve switch sees the run in their Inbox → Approve, or Return with a
   note. Their own line is held back for someone else (as payment batches do). Approved lines become pay inputs
   (Incentive, the plan's name) and the affected draft payslips are computed again; "Pay Outside Payroll" lines are
   listed for an off-cycle run or the F&F. After approval only a correction run changes amounts (the difference; a
   negative difference is a negative pay input with a note).
5. **Payslip:** the employee sees "Sales Incentive Q1" with How It Was Worked Out: measures, targets, the formula in
   words, cap and pro-rata.
6. **Finalise:** HR person A (or the automatic run) computes; A checks and presses Send for Finalising → B finalises.
   A sees "Another pay HR person finalises payslips you computed or sent". A recompute clears the sending. In a
   company with one pay HR person who may approve, A finalises and the audit log says so.
7. **Batch:** pay HR prepares a batch (India or Gulf company; month, off-cycle or released) with a pay date → the
   batch page shows the register total and any difference → another pay HR person approves with the 2-step code
   (refused while the totals differ) → the maker downloads the file: hash, size, rows, total and time are kept;
   another download gives the same file → Mark Sent.
8. **Bank answer:** pay HR uploads the bank's response → each line paid with UTR or failed with the reason; rows not
   matched are listed → failed lines go into a new batch. Or Rejected by Bank (reason) → every open line failed, the
   batch shows "Rejected by bank".
9. **Reconciliation:** month and company → regular, off-cycle and Gulf pay, per currency: computed, paid, processing,
   failed, held, not in a batch; each batch with its file hash and the response's unmatched rows.
Error states: the run or batch shows the exact reason (version locked or changed since calculating, exceptions
without a note, maker approving, not sent for finalising, totals differ, already in batch #N, pay date passed,
account changed after approval, a line without an account, stored file missing, response row not matched).

## API contract
All under `/api`; existing error shapes; pay HR = `require_pay_hr`; "approve" = the approve switch (`_APPROVE`) for
custom roles, never the Auditor.
| Method | Path | Who | What | Errors (new codes) |
|---|---|---|---|---|
| GET/POST | `/incentives/plans` | pay HR | list / add a plan | 422 |
| GET/PUT | `/incentives/plans/{id}` | pay HR | a plan with its versions / name, active | 404 |
| POST | `/incentives/plans/{id}/versions` | pay HR | a new version from a period start | 409 `version_overlaps` |
| PUT | `/incentives/versions/{id}` | pay HR | change an unlocked version | 409 `version_locked` |
| GET | `/incentives/plans/{id}/measures/template?period=` | pay HR | the measures sheet | — |
| POST | `/incentives/plans/{id}/measures/check`, `/apply` | pay HR | upload: check, then apply | 422 rows |
| GET/POST | `/incentives/runs` | pay HR | list / new run {plan_id, period, pay_year, pay_month, corrects_run_id?} | 409 `run_exists` |
| GET | `/incentives/runs/{id}` | pay HR | run, lines, reasons, exceptions | 404 |
| POST | `/incentives/runs/{id}/calculate` | pay HR | (re)calculate a draft or returned run | 409 `run_not_draft` |
| PUT | `/incentives/lines/{id}` | pay HR | note; amount with a note (not one's own line) | 409 `run_not_draft`, 403 |
| POST | `/incentives/runs/{id}/submit` | pay HR | send for approval | 409 `exceptions_need_note`, `recalculate_first` |
| POST | `/incentives/runs/{id}/approve` | pay HR + approve | approve | 403 `maker_cannot_approve`, 409 `recalculate_first` |
| POST | `/incentives/runs/{id}/return` | pay HR + approve | back to the maker, note required | 422 |
| POST | `/incentives/lines/{id}/approve` | pay HR + approve | a held-back line (another person) | 403 |
| GET | `/payroll/records/{id}/incentives` | the employee, pay HR | how each incentive line was worked out | 404 |
| GET/PUT | `/payroll/controls?entity_id` | pay HR (PUT full HR) | `finalise_checker`, `pay_day` | 422 |
| POST | `/payroll/send-for-finalising` | pay HR | {record_ids}: drafts marked sent | 409 not draft |
| POST | `/payroll/finalise` (changed) | pay HR + approve | when on: sent, and not by its computer or sender | 403 `maker_cannot_approve`, 409 `not_sent` |
| POST | `/payroll/off-cycle/{id}/send-for-finalising` | pay HR | the run marked sent | 409 |
| POST | `/payroll/off-cycle/{id}/finalise` (changed) | pay HR + approve | the same rule | 403 `maker_cannot_approve`, 409 `not_sent` |
| POST | `/payouts/batches` (changed) | pay HR | + Gulf companies, `pay_date` | 409 `duplicate_batch`, 422 `pay_date` |
| PUT | `/payouts/batches/{id}` | pay HR | draft only: pay date, note | 409 |
| POST | `/payouts/batches/{id}/approve` (changed) | pay HR + approve | + control total and currency | 409 `control_total_mismatch` |
| GET | `/payouts/batches/{id}/file` (changed) | pay HR + approve, not Auditor | the stored file; hash in `X-File-SHA256` | 409 `pay_date_passed`, `line_without_account`, `file_missing` |
| POST | `/payouts/batches/{id}/response` | pay HR | the bank's response file | 422 `response_unreadable` |
| GET | `/payouts/batches/{id}/responses` | pay HR (view) | uploads: counts, unmatched rows (masked), hash | — |
| POST | `/payouts/batches/{id}/rejected` | pay HR | whole file rejected, reason required | 409 |
| GET | `/payouts/reconciliation` (changed) | pay HR (view) | + off-cycle, Gulf, per currency, batches | — |
| GET/PUT | `/payouts/accounts` (changed) | pay HR | + Gulf companies; account masked without the bank switch | 422 |
| GET/PUT | `/gulf/bank-file-settings` (changed) | pay HR | + file format, limits; IBAN masked likewise | 422 |
| GET | `/gulf/bank-file`, `/gulf/wps-sif`, `/gulf/qatar-sif`, `/gulf/oman-sif`, `/gulf/bank-salary.csv`, `/compliance/bank-file.csv`, `/payroll/off-cycle/{id}/bank.csv`, `/payroll/holds/released.csv` | — | removed: 410 "Salary files now come from an approved payment batch (Payroll → Payouts)" | 410 `moved_to_batches` |

## Data model & migration
One migration after `f3a5c7e9b1d4` (Phases 4-6 add their own; the branch merged later re-points `down_revision`).
Money in the new tables is `Numeric(16, 3)`, worked with `Decimal`, rounded to the currency's places
(`gulf_payroll.money_dp`) and turned into a float once, where the pay input is written.
- New `incentive_plans`: id, entity_id (null = all companies), name, code (unique), cadence, year_start_month,
  currency, kind (`standard` / `production`), is_active, created_by, created_at.
- New `incentive_plan_versions`: id, plan_id, version, effective_from, eligibility JSON, measures JSON
  [{key, name, source: sheet / production / review, unit, review_cycle_id?}], formula JSON {parts: [{kind:
  per_unit / slabs / rating / percent, measure, params}], multiplier?, cap, min_payout, prorate}, budget, locked_at,
  created_by, created_at; unique (plan_id, version) and (plan_id, effective_from).
- New `incentive_measures`: id, plan_id, period_start, employee_id, measure_key, value Numeric, source, entered_by,
  entered_at; unique (plan_id, period_start, employee_id, measure_key).
- New `incentive_runs`: id, plan_id, version_id, period_start, period_end, pay_year, pay_month, kind (regular /
  correction), corrects_run_id, status (draft / submitted / approved / returned / cancelled), count, total,
  exceptions, inputs_sha256 (every input and the version's formula), created_by, calculated_by, calculated_at,
  submitted_by, submitted_at, approved_by, approved_at, return_note; one regular run per plan and period.
- New `incentive_lines`: id, run_id, employee_id, eligible, why_not, measures JSON, base JSON (basic, days, pro-rata
  factor), raw_amount, amount, flags JSON, note, changed_by, status (ready / held_back / approved /
  outside_payroll), pay_input_id (FK SET NULL).
- New `payout_responses`: id, batch_id, file_name, file_path, file_sha256, rows, paid, failed, unmatched JSON (masked),
  rejected_all, uploaded_by, uploaded_at.
- `payout_batches`: + currency (backfill INR), pay_date, file_path, file_sha256, file_size, file_rows, file_total,
  file_generated_at, file_generated_by, rejected_at, rejected_reason; status `rejected` (fits the 10 characters).
- `payout_lines`: + bank_code (Gulf routing code; the IBAN only masked and hashed with the bank code and WPS person
  ID, as India's account is).
- `bank_file_layouts`: + response JSON.
- `payroll_records`: + computed_by, sent_by, sent_at (FKs SET NULL); `offcycle_runs`: + computed_by, sent_by, sent_at.
- `pay_inputs.source` gets the value `incentive` (no new column).
- Data: Gulf companies' layout and IBAN copied from the app setting `gulf_bank_files` into `company_bank_accounts`
  (the employer IDs and the file format stay in the setting); a "Production Incentive" plan per company that has
  piece rates with an incentive rate, version 1 from the first open month, per unit above the day's target with the
  rates stored on each entry.
- No migration: `legal_entities.rules` keys `finalise_checker`, `pay_day`.

## Backend changes
**A. Plans and versions (I1, I2)**: new `backend/app/models/incentive.py`, `backend/app/services/incentives.py`,
`backend/app/routers/incentives.py`; `/api/incentives` added to the Payroll area and its approve routes to `_APPROVE`
(`access_areas.py:36-39`, :85-89). Eligibility reasons in words ("Not in grades M3, M4", "4 months' service, needs
6", "On notice"); version chosen by the period's first day; locked at approval; every save audited with before and
after.

**B. Measures**: the sheet with the shared Excel helpers and the check / apply pattern of Monthly Inputs
(`monthly_inputs.py:316-560`); production from `ProductionEntry` with each entry's stored rates (`shopfloor.rates_of`);
the rating from the released `ReviewForm.final_rating` of the version's cycle (or the latest released one).

**C. Runs (I3, I4)**: calculate stores every input on the line and `inputs_sha256`, so a recalculation from stored
inputs gives the same amounts; submit and approve refuse when the version changed after calculating
(`recalculate_first`). Flags: above_cap (the cap is applied, the raw amount shown), joiner, leaver, on_notice,
no_data, changed, negative, no_open_month; over budget at run level. Submit refuses flagged lines without a note.
Approve refuses the creator, the last calculator and the sender (`maker_cannot_approve`) and holds back the approver's
own line. Return needs a note. A correction run pays the difference against all approved runs of the plan and period.

**D. To payroll (I5, I7)**: one shared `next_open_month` in `monthly_inputs.py` replaces the two copies; approval
writes a `PayInput` (kind incentive, source incentive, label the plan and period) per line in the pay month or the
next open month, keeps its id on the line, and recomputes the affected drafts (the `pay_inputs.py:132-141` pattern).
A person with no open month (left before it, or the F&F paid it) gets `outside_payroll`, listed on the run. A negative
correction is a negative pay input. Monthly Inputs refuses changing or deleting `source = incentive` inputs and, by
decision 4, any new kind incentive (screen and sheet; old rows kept). By decision 3, `production_pay` returns only
piece pay for piece workers; finalise refuses a non-piece payslip still carrying a production incentive in a month
the Production Incentive plan covers ("compute it again"); Run Payroll warns when production above target has no
approved run. The off-cycle kind `bonus` is labelled "Bonus". `GET /payroll/records/{id}/incentives` explains each
incentive item (own payslip or pay HR).

**E. Finalise checker (I6)**: `compute_payroll` sets `computed_by` (the user; empty for the automatic run) and clears
`sent_by`. Send for Finalising sets `sent_by` / `sent_at` on drafts (any pay HR). When the company's
`finalise_checker` is on, `payroll_run.finalise` and `offcycle.finalise_run` need every payslip sent and refuse a
finaliser who computed or sent it (`maker_cannot_approve`); when no other active pay HR person may approve for that
company (the shared approvers helper), the same person may finalise and it is audited `payroll_finalised_sole_hr`.
`make_entity` (`backend/app/routers/org.py:402-411`) turns it on for new companies; existing ones stay off until HR
turns it on.

**F. Batch controls (B2-B5)**:
- Pay date: required on salary batches; default the off-cycle run's pay date or the company's Usual Pay Day; a past
  date (company time zone) refused at prepare; changeable on a draft only; the file's value date is the pay date
  where the layout has one; the first file after the pay date has passed is refused (`pay_date_passed`: cancel and
  prepare again).
- Control total at approve: each ready line's payslip is final with the same net (to the currency's places) and the
  batch's currency, and the lines add up to the batch total; otherwise 409 with batch total, register total,
  difference and the lines. The batch view shows the register check before anyone approves. The reopen guard
  recounts the batch (fixes `payouts.py:1103-1105`).
- Duplicates: the one-live-batch lock stays the rule; when every payslip of a new batch is already in a live batch the
  refusal is 409 `duplicate_batch` naming the batch; failed file lines stay payable again.
- File evidence: the first download builds the file, stores it encrypted (`filestore.write`), keeps SHA-256, size,
  rows, total, time and who; later downloads send the stored bytes (same hash), each audited with the hash; a missing
  stored file is 409 `file_missing`, never rebuilt. A line without an account refuses the file
  (`line_without_account`, replaces the skip at `payouts.py:694`); the account-changed check runs on every download.
  Stored files and responses follow the payroll retention period.

**G. Gulf through batches (B1, B7)**: `_candidates` takes a Gulf company for month, off-cycle and released sources
with the checks of `gulf_bank_files.people` (cash, no WPS ID, IBAN problem, held, contractor); lines in the company's
currency and places; payout mode refused. `save_account` accepts a Gulf company (IBAN as the account, a Gulf layout,
no RazorpayX, limits in its currency) and the Gulf settings screen writes to it. The SIF, salary list and layout
builders move from `routers/gulf.py` into `services/gulf_bank_files.py` and take the batch's rows, its file time and
pay date. The 8 direct downloads answer 410 (decision 2); `_APPROVE` drops them and adds the batch file route;
`/gulf/files` keeps readiness and the contribution, Mudad and GOSI files.

**H. Bank answer, reconciliation, masking (B6-B8)**: response upload (CSV / XLSX, 2 MB, stored encrypted with its
hash) matched on the layout's field plus the amount; paid with UTR, failed with the reason (paid again in a new batch,
as failed file lines are today), unmatched rows listed masked, rows for lines already settled counted and left.
Rejected by Bank fails every open line with the reason and sets `rejected`. Reconciliation adds off-cycle and Gulf
pay, per currency, and the month's batches with file hash and unmatched rows. `account_view` and the Gulf settings
mask the account / IBAN unless the viewer may see bank fields (`field_security.can_see(..., "bank_account")`); saving
a masked value keeps the old one. The batch file and response file routes refuse the built-in Auditor and any role
without the approve switch.

## Frontend changes
- `frontend/src/pages/Payroll.jsx`: new Incentives tab (HR, English) with Plans (version editor: eligibility,
  measures, formula parts in words, cap, pro-rata, budget), Measures (sheet download and upload with check), Runs
  (lines with Eligible / Not Eligible and why, exception notes, amount change, Send for Approval; approver: Approve,
  Return, Approve Held Line; Pay Outside Payroll list; correction run). Run Payroll: Send for Finalising, "Sent by"
  chips, the maker note on Finalise, Payroll Settings (Finalise Needs a Second Person, Usual Pay Day).
- `frontend/src/components/Payouts.jsx`: Gulf companies, pay date, currency, register check with the difference,
  file evidence card (hash with copy, size, rows, total, time), Upload Bank Response, Rejected by Bank (danger
  `ConfirmDialog`), responses with unmatched rows, layout editor Response Columns, reconciliation per currency and
  batch, the account masked.
- `frontend/src/pages/Compliance.jsx`, `frontend/src/components/OffCycle.jsx`, `frontend/src/components/SalaryHolds.jsx`:
  the salary-file buttons become "Pay by Payment Batch" (to Payroll → Payouts with the source, company and month);
  Gulf settings get File Format and Limits.
- `frontend/src/components/MyPayslips.jsx` (10 languages): the incentive line with the plan's name and How It Was
  Worked Out; the payslip PDF names the plan.
- Inbox: incentive runs waiting for approval, payslips sent for finalising. App notes and `build-app-map --check` (no
  new Sidebar item).

## Security considerations
- Two people on every money step: incentive approval, payroll finalise (when on; a sole pay HR person audited),
  payment batch approval; the approver's own incentive or salary held back.
- Formulas are data (typed parts), never code; measure sheets checked like other imports (`excel.csv_safe` on output).
- Bank files and responses hold full account numbers: encrypted at rest, kept for the payroll retention period,
  downloads gated by the approve switch and audited with the hash; the Auditor (built-in or custom) reads hashes and
  counts only.
- The company's account and IBAN masked without the bank switch; the employee sees only their own incentive detail.
- The removed downloads answer 410, so an old link or tool cannot build an unapproved file.

## Observability
Audit: `incentive_plan_saved`, `incentive_version_saved`, `incentive_measures_applied`, `incentive_run_calculated`,
`incentive_run_submitted`, `incentive_run_approved`, `incentive_run_returned`, `incentive_line_changed`,
`payroll_controls_saved`, `payroll_sent_for_finalising`, `payroll_finalised_sole_hr`, `payout_file_generated`,
`payout_file_downloaded` (+ hash), `payout_response_uploaded`, `payout_batch_rejected`. Logs: run counts and totals;
response matched / unmatched counts.

## Tasks
- [x] 1. Migration and models (with the two data steps); up / down / up on a throwaway Postgres 16;
      `compare_metadata` clean.
- [x] 2. A and B: plans, versions, eligibility, access area, measures sheet, production and rating — unit tests.
- [x] 3. C: calculate, exceptions, submit, approve / return, held line, correction, reproducibility — unit tests.
- [x] 4. D: pay inputs, next open month (shared), draft recompute, outside payroll, negative correction, production
      switch and double-pay guard, manual incentive refused, explain API — unit tests.
- [x] 5. E: `computed_by`, Send for Finalising, finalise checker (regular and off-cycle), sole pay HR, controls API —
      unit tests.
- [x] 6. F: pay date, control total, duplicate refusal, stored file and hash, missing file, line without account,
      reopen recount — unit tests.
- [x] 7. G: Gulf batches (6 countries, 3 file formats), Gulf account in `CompanyBankAccount`, 410 on the 8 old
      downloads, `_APPROVE` — unit tests; update the old Gulf, compliance, off-cycle, holds and access-role tests.
- [x] 8. H: response import, rejection, reconciliation, masking, Auditor refused — unit tests.
- [x] 9. Frontend: Incentives tab, Run Payroll, Payouts, Compliance, Off-cycle, Holds, My Payslips (10 languages),
      Inbox; app notes and map.
- [~] 10. Playwright (one worker): incentive plan → run → approve → payslip; send → finalise by another; Gulf
      batch → approve → file → response; India batch with a register difference; update
      `frontend/e2e/gulf_bank_files.spec.js`. Run on a local stack of this branch; on 5215 after the owner's OK.
- [x] 11. Looked at in Chrome (desktop, phone, Arabic): the new screens; axe clean.
- [x] 12. Roadmap "as built", tester notes in `AGENTS.md`, discovery questions added.

## Test plan
| Criterion | Level | Cases |
|---|---|---|
| I1 versions | unit | v2 from 1 April: March run uses v1 and records it; April uses v2; overlapping start refused; locked version refused; version changed after calculating → `recalculate_first` |
| I2 eligibility | unit | outside grade / department / service / on notice → no amount, reason listed; inside → line |
| I3 exceptions | unit | above cap: capped, flagged, submit refused without a note; joiner pro-rata; missing measure; over budget; maker changing own line → 403 |
| I4 maker | unit | creator, calculator or sender approving → 403; another approver → approved; own line held back, approved by a third person |
| I5 to payroll | unit | approved → pay input in the pay month and the draft recomputed; final month → next open month; leaver / F&F month → outside payroll; unapproved run → nothing; production incentive only after an approved run, an old draft with it cannot be finalised; manual incentive refused; correction difference and negative input |
| I6 finalise | unit | switch on: not sent → 409; computer or sender finalising → 403; another → ok; automatic-run payslips need sending too; sole pay HR → ok and audited; switch off → as today; off-cycle the same; new company on |
| I7 payslip | unit + Playwright | explain API returns plan, version, measures, result; another employee 404; payslip shows it |
| B1 Gulf | unit | Gulf month batch → approve → SIF / layout / list from the batch only; the 8 old routes 410 |
| B2 evidence | unit | hash, size, rows, total, time stored; second download same bytes and hash; audit has the hash; stored file gone → 409 |
| B3 control total | unit | a line whose payslip's net differs (changed in the database) → approve 409 with the difference; a reopened payslip's line cancelled and the batch recounted; currency mismatch refused |
| B4 pay date | unit | value date = pay date in India files and Gulf layouts; SIF unchanged (no value date field); past date refused at prepare and at first file |
| B5 duplicate | unit | the same payslips in a new batch → 409 naming the batch; after cancel → allowed; failed lines paid again → allowed |
| B6 response | unit | matched on reference, employee code or WPS ID plus amount: paid with UTR, failed with reason, unmatched listed masked; rejected file → all failed, re-batchable |
| B7 reconciliation | unit | off-cycle and Gulf batches counted per currency |
| B8 masking | unit | account / IBAN masked without the bank switch, full with it; masked save keeps the old value; built-in and custom auditor file download 403 |
| UI | Playwright | the journeys in Task 10, desktop and phone, axe |

## Risks & rollout
- The client's monthly routine changes: the direct files are gone, so every company needs two pay HR people (one with
  the 2-step code to approve batches) to pay. Release note and `AGENTS.md`; 5185 only on the owner's go.
- Factory payslips: from the switch month the production incentive waits for an approved run; old drafts carrying
  it must be computed again before finalising; final months are not touched.
- Stored bank files hold account numbers: encrypted, gated, audited; on 5215 stored files vanish between builds (known).
- Size: the biggest phase so far (15 criteria, two areas); the owner chose one block.
- Phase 5 overlap: it adds the "who may approve pay for a company" helper (`payroll_checks.can_decide`, `approvers`)
  and touches the payout and access-area code. If it merges first, this phase imports its helper; if not, this phase
  puts the helper in a shared `backend/app/services/pay_approvers.py` and Phase 5 uses it at merge. No second copy.
- Migration heads: Phases 4-6 are planned from other commits; the branch merged second points its migration at the
  other's head.
- Rollout: 5215 → 5205 suites → 5195; 5185 on the owner's go. Rollback: code revert; the downgrade drops the new
  tables and columns and copies nothing back (the Gulf app setting is left as it was), stored files stay on disk.

## ADRs needed
None: the work stays inside payroll, payouts and the Gulf files, with their existing patterns.

## As built (2026-12-25)
- Routes as planned, except the payslip explanation: `GET /payroll/record/{id}/incentives` (the payroll router's
  existing single-record path), not `/records/`.
- Migration `d6f8b0c2e4a7` (built as `c4e6a8b0d2f4`, renamed at the merge into main because §72 had the same id;
  since then down `b8d0f2a4c6e8`, and §72's migration follows it): incentive tables, `payout_responses`, the new columns; data steps
  copy the Gulf paying IBAN and layout into `CompanyBankAccount` with the Gulf limits, and make a "Production
  Incentive" plan for each company whose piece rates pay an above-target incentive (code `PRODUCTION`, or
  `PRODUCTION-<company id>`). The production switch is the app
  setting `incentive_production_from` (the migration month; missing = switched).
- Shared helpers: `services/pay_approvers.py` (`can_decide`, `approvers`, the names Phase 5 uses) and
  `monthly_inputs.next_open_month` / `payable_month` / `recompute_drafts` (referrals and discipline use them too).
- The run page's results carry `needs_send` and `mine` from `payroll_controls.judge`, the same rule finalising applies,
  so a company with the rule off finalises as before. A draft recomputed because inputs changed (an approved
  incentive) counts as computed by whoever changed them.
- Payout files are stored under `stored_documents/payouts` (encrypted with the files key); retention deletes stored
  bank files and responses after the pay records' retention, keeping their hashes; on 5215 they vanish between builds
  (409 `file_missing`, by design).
- Bank response matching: a layout's saved choice, else the WPS person ID for SIF and list files, our reference
  when the layout has that column (HDFC, Kotak), else the employee code.
- Open questions moved to the two requirement files (still for the client).
- Checks (2026-12-25): unit `test_incentives_p7` 13, `test_payroll_controls_p7` 8, `test_bank_controls_p7` 11 and
  the related suites pass; Playwright (Chrome, one worker) on a local stack of this branch (demo data, the e2e
  stack's settings): `incentives_bank_p7` 5, `gulf_bank_files` 2, `gulf` and `gulf_four` (salary files through
  batches), `payroll_run`, `offcycle`, `holds`, `payouts`, `shopfloor`, `inbox`, `sweep_money` pass; axe clean on
  the HR and worker pages with the Incentives and Payouts tabs added; screenshots of the new screens at desktop,
  phone and Arabic looked at (two headers fixed to wrap on phones).

