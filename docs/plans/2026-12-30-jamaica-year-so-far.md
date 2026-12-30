# Plan: a Jamaican company's year so far from the old payroll (roadmap §83)

Date: 2026-12-30. Branch `feat/jamaica-year-so-far` (worktree `../new-hrms-jy`, from `main` 901a4e3).
Alembic revision `9562a6a60ba6` (down `70edb1219965`, unused in every branch). Owner's OK: 2026-12-30.

## The problem

A Jamaican company that starts payroll in the HRMS part-way through a calendar year gets year forms without the
months its old payroll paid:
- `bulk_import` kind `ytd` (28 P) has India's columns only (basic, HRA, PF, ESI, PT, TDS) and fills `YtdFigure`;
  only India's TDS code reads it (`income_tax`, `tds_certificates`).
- The P45 (`exit_extras._p45`), the NIS contribution letter (`_nis_years`) and the pension notice
  (`exit_details._contributions`) all read `exit_extras._jm_payslips`: final HRMS payslips only.
- The S02 and the P24s (`jamaica_returns._year`) add up the S01 rows of each month (`_month`), also HRMS payslips
  only.

## What HR will do

Payroll → Bulk Import → a new tab **Year So Far (Jamaica)**, shown when there is an active Jamaican company. One row
per person and month the old payroll paid, from the template:

| Column | |
|---|---|
| Employee code, Month (YYYY-MM) | required |
| Gross | required, more than 0 |
| Statutory income | optional; blank: gross less NIS and pension (employee) |
| NIS employee, NIS employer, NHT employee, NHT employer, Education Tax employee, Education Tax employer | 0 or more |
| PAYE, HEART (employer), Pension employee, Pension employer | 0 or more |

Checked like today's `ytd`: the person is at a Jamaican company; the month has no HRMS payslip; a second import of
the same person and month updates it. India's `ytd` kind stays as it is, except that it refuses a person at a
Jamaican company and points to the Jamaica tab.

## Design

- **Storage:** `ytd_figures` gets one nullable JSON column `social_items`, the same shape as a payslip's lines
  (`{"code", "employee", "employer", "wage"}` for nis, nht, edtax, paye, heart, pension). A Jamaican row keeps
  `gross` and these lines; India's columns stay 0 and India's code is unchanged. One additive migration.
- **One place reads them:** `exit_extras._jm_payslips` also returns the person's earlier months (up to the month
  asked, the same year filter), as payslip-like rows (`gross_salary`, `social_items`, `year`, `month`,
  `run_kind="regular"`, `earlier=True`). So the P45, the NIS contribution letter and the pension notice count them
  with no change of their own. The P45 marks those months "(earlier payroll)".
- **S02 and P24:** `jamaica_returns._year` adds each person's earlier months of that year to the S01 rows it already
  sums; the P24's period then starts in the first earlier month (or the joining day).
- **Not changed:** the S01 (`_month`), the statutory dues register and payment batches read HRMS payslips only, so
  the months the old system filed and paid stay out of them.

## Files

Backend: `models/payroll.py` (the column), migration `9562a6a60ba6`, `services/bulk_import.py` (kind `ytd_jm`,
the India kind's refusal), `services/exit_extras.py` (`_jm_payslips`, the P45 mark), `services/jamaica_returns.py`
(`_year`), `templates/p45.html` (the mark). Frontend: `pages/BulkImport.jsx` (the tab, its label). Docs: this plan,
roadmap §83, `AGENTS.md` §83, the RUNBOOK's mid-year switch note.

## Tests

- New `backend/tests/test_jamaica_year_so_far.py`: a person who started in the HRMS in April with January to March
  imported:
  - the S02 and the P24 add all six months; the P24's period starts on 1 January;
  - the S01 of February is empty and the S01 of April has the HRMS payslip only;
  - the P45 lists January to June, the first three marked, with the year's totals;
  - the pension notice's contributions include the imported months;
  - the NIS letter counts them;
  - the import refuses: a person not at a Jamaican company, a month with an HRMS payslip, a negative amount; India's
    `ytd` refuses a Jamaican person; re-importing a month updates it.
- A PostgreSQL migration test up and down (pattern `test_jamaica_pg.py`).
- India's `ytd` tests (`test_hrms_migration.py`, `test_office_mode_45.py`, `test_sweep_money.py`; `test_bulk_import_api.py`
  needs a live API, run on 5205) and the Jamaica suites; then the full unit suite.
- Frontend: `vite build`, `check-i18n`, `check-contrast`; the import tab in Chrome at 1440 and 390 px with a sample
  file, and the P45 letter.

## Handover

Staged on the branch; the owner runs `git commit`.

## As built (2026-12-30)

- As planned: kind `ytd_jm` (`bulk_import.JM_YTD_LINES`, `_jm_month` builds the payslip lines; PAYE's line always
  carries the statutory income); `jamaica_returns.earlier()` is the one reader; `_jm_payslips` and `_year` use it.
- The P45's "By month" line says when months come from the previous payroll (`_p45` returns `earlier`).
- Tests: `test_jamaica_year_so_far.py` (7; with the old readers the four document tests fail),
  `test_jamaica_year_so_far_pg.py` (3, on PostgreSQL 16). India's live import tests (`test_bulk_import_api.py`) pass on
  5205 after the fresh-stack seed (they need the Production department).
