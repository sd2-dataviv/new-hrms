# 0021. The Jamaica country pack: a third pack, its statutory lines in the payslip's social items

- **Status:** Accepted
- **Date:** 2026-12-29
- **Deciders:** HRMS owner (§79, phase 13: "monthly only, plan and build the Jamaica country pack")

## Context
The client's SOPs are Jamaican. The payroll knew two shapes: India (PF, ESI, PT, LWF, TDS in their own columns) and
the Gulf (allowances, social insurance in `social_items`). Any other country got no deductions and a warning. Jamaica
needs NIS, NHT, Education Tax, HEART and PAYE, a pension plan, the ETRP Act's notice and redundancy, and its returns
(S01, S02, P24, P45). The owner confirmed monthly pay only.

## Options considered
1. **New payroll columns per Jamaican item** (`nis_employee`, `nht_employer`, ...): explicit, but ten columns, a
   migration, and every report, payslip and reconciliation taught about them.
2. **Jamaica's lines in the existing `social_items` JSON**, each with a code, totals in `social_employee` /
   `social_employer`, the employer's shares also in `employer_items`. PAYE is one of the lines, so `tds` stays India's.
3. **Reuse `tds` for PAYE**: one column fewer, but India's TDS returns, Form 16 and challans would have to learn to
   skip Jamaican rows.

## Decision
Option 2, with a third pack `jamaica` in `models/org.py` and every calculation in `services/jamaica_payroll.py`.
PAYE and the NIS ceiling are worked out per pay period (a twelfth of the yearly figures), the threshold is a dated
list, and every figure is an entity rule HR can change, as in the Gulf packs. The only schema change is the person's
TRN and NIS number (sealed like PAN and UAN).

## Consequences
- Positive: net pay, the payslip, the report builder and the bank reconciliation show Jamaican lines without change;
  India's TDS code never sees Jamaican tax; Gulf and India payslips are untouched.
- Negative / trade-offs accepted: the returns read lines by code from JSON, not from columns; cumulative PAYE and
  per-person pension rates need a later change if the client's adviser asks for them.
- Follow-up actions: the adviser confirms the seeded figures and the open questions in
  `docs/requirements/jamaica-country-pack.md`; weekly or fortnightly pay would be its own phase.

## References
- `backend/app/services/jamaica_payroll.py`, `backend/app/models/org.py` (`JAMAICA_RULES`),
  `backend/app/services/payroll_service.py`, `backend/alembic/versions/a43aaf4edc5b_jamaica_pack.py`,
  `docs/plans/2026-12-29-p13-jamaica-country-pack.md`
