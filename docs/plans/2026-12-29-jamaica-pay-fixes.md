# Plan: three Jamaica pay fixes (offers, pension exit notice, bank file)

Date: 2026-12-29. Branch: `fix/jamaica-pay-gaps` (from `main` 0f3f1e6). Bug fixes, no migration, no new roadmap number.

## 1. Offers follow the company's payroll pack (HRA only for India)

Found:
- `services/candidates.py` `pay_parts()` and `pay_text()` treat every monthly amount without a salary structure as
  Basic and add 40 % HRA (gross = basic x 1.4). `letter_extras()` builds `today_rule` the same way.
- `routers/documents.py:250` and `services/salary_structure.py:786` build the same `today_rule` dict. The salary
  view is already India-only (`applies_to`); the documents one is not.
- Templates: `offer_letter.html` always prints the "House Rent Allowance (HRA, 40% of Basic)" row;
  `appointment_letter.html` prints "(Basic X + HRA 40%)".
- Payroll (`payroll_service.py`) adds HRA only to India's monthly pay. Gulf and Jamaica get none (`hra = 0.0`).
  The packs are `india`, six Gulf packs and `jamaica`, so "Indian company" (`india_compliance.is_indian`) is the
  same rule as payroll's.
- Frontend: `Joiners.jsx` works the gross out itself (`* 140 / 100`, line 145) and labels the form "Monthly basic
  (no structure)" / "Gross = basic + 40 % HRA"; `hiring/interviewCommon.jsx` (selection form) does the same.
  `linkCommon.jsx` (offer and join pages) shows what `pay_parts` sends.

Fix:
- One helper `salary_structure.today_rule(basic, entity)`: `{basic, hra, gross}` with HRA 40 % for an Indian
  company, else `hra 0` and `gross = basic`. Used by the salary view, documents and `letter_extras`.
- `pay_parts(t, india=True)` and `pay_text(t, india=True)`: outside India a monthly amount is the monthly pay
  ("JMD 205,000 per month"), with no basic/gross split. Callers pass the candidate's company
  (offer page, appointment page, letters).
- Templates: the HRA row and "+ HRA 40%" only when `rule.hra`; outside India the row reads "Monthly Salary".
- `Joiners.jsx` and `interviewCommon.jsx`: the basic/gross wording and the x1.4 only for an Indian company (from the
  company's `payroll_pack`, which `/api/org/entities` already sends).

## 2. Money formats

- `components/hiringCommon.jsx:95` `money()` uses `en-IN` for every currency ("JMD 1,90,000"). Use `en-IN` for INR
  only, as `incentiveCommon.jsx:137` does.
- Checked: `suppliesCommon.jsx` amounts already use the shared `services/money.js` (right). Its `qty()` and
  `hiring/Reports.jsx` `num()` format counts and quantities, not money: left as they are.

## 3. Indian placeholders on the Joiners page

- `Joiners.jsx`: the offer note placeholder names Aadhaar (line 991), and the "next candidate" phone placeholder is
  always "+91 98765 43210" (line 1116). `PHONE_EXAMPLE` has no Jamaica.
- Fix: add `JM: '+1 876 555 0123'`; the next-candidate phone uses the country's example; the note placeholder names
  Aadhaar only for India ("a photo ID" elsewhere).

## 4. Pension Exit Notice: 500 for a Jamaican company

Found: `exit_details._contributions` reads `a["pension_employer"]` from `jamaica_returns._amounts()`, whose `NUM` /
`PARTS` hold only `pension_employee`: a `KeyError` on every Jamaican notice, also when the year has no payslips.
The employer's share is on each final payslip: the `pension` item's `employer` side (`jamaica_payroll.statutory`).

Fix: `_contributions` adds both shares from the payslips' `pension` items itself; `NUM`, `PARTS`, `HEADERS`,
`S01_CODES` and the S01/S02 files stay as they are. No final payslip in the last day's year (a last day in January):
no contributions block (the template already leaves it out), the notice is made.

## 5. Payouts: a Jamaican batch's bank file is always refused

Found:
- `payouts._account_changed()` sends every non-INR line to the Gulf hash (`_ghash`), but a Jamaican line was stored
  with `_hash(bank_account, bank_routing_code)`: every line looks changed, so the file never downloads.
- Expense-claim and salary-advance batches (`_prepare_claims`, `_prepare_advances`) need `bank_ifsc`, which a
  Jamaican employee does not have (they have `bank_routing_code`), and hash with it.
- `Payouts.jsx` lists only Indian and Gulf companies (`payable()`), so a Jamaican company can't be chosen; "Everyone"
  then sends no company and `_candidates` reads Indian payslips only: "Nothing to pay in this batch".
- The batch view calls a Jamaican batch `region: "india"` (column "IFSC"); the settings show RazorpayX and limits in ₹.

Fix:
- `_account_changed`: a Jamaican batch's line compares `_hash(bank_account, bank_routing_code)`; Gulf and India as
  today. Claims and advances use the routing code for a Jamaican company, as salaries do.
- `_candidates`: with no company chosen and one active company only, that company.
- Batch view: `region: "jamaica"` (column "Bank Code").
- `Payouts.jsx`: Jamaican companies in the list; bank file only (no RazorpayX) with the line "A Jamaican company pays
  by bank file"; the settings' limits in the company's currency and no RazorpayX choice for a Jamaican company.
- Left as is (noted): a contractor (payee) has no routing-code field, so a Jamaican contractor's branch goes in
  `bank_ifsc`.

## Tests

- New `backend/tests/test_jamaica_pay_fixes.py`:
  - offers for an Indian, a Jamaican and a UAE company (`pay_parts`, `pay_text`, the letter's rows); a Jamaican and
    a UAE joiner's offer gross equals the payroll gross for a full month; an Indian one shows basic + 40 % HRA, as
    payroll pays;
  - the pension notice: a Jamaican exit with a plan and final payslips (200, both shares), one without a plan, one
    with no payslips in that year;
  - payouts: a Jamaican company prepares, approves and downloads an NCB layout file, marks it sent and imports a
    response with one failed line; a really changed account is refused; "Everyone" with one Jamaican company works.
- Related suites: `test_payouts.py`, `test_jamaica_*.py`, `test_p14_offboarding.py`, the offer and hiring tests;
  then the full unit suite.
- Frontend: `vite build`, `check-i18n`, `check-contrast`; in Chrome at 1440 and 390 px: the offer letter, the
  joiner page and the candidate's offer page for a Jamaican company, and Payroll → Payouts.

## Handover

Staged on the branch; the owner runs `git commit`.

## As built (2026-12-29)

- Offers: `salary_structure.today_rule(basic, entity)` is the one place for "Basic + 40 % HRA" (salary view, documents,
  offer letters); `candidates.pays_hra(db, c)` tells the offer and appointment pages; `pay_parts` / `pay_text` take
  `india`. The offer letter also prints "Employer contributions to PF and ESI" only for INR. The hiring lookups send
  each site's `payroll_pack`, so the selection form (`interviewCommon.jsx`) shows "Monthly salary" and no structure
  picker outside India; the Joiners form clears a structure when the site's company is not Indian.
- Payouts: `_branch()` / `_bank_ok()` pick the routing code for a Jamaican company; `_own_company()` gives a Jamaican
  claims or advances batch its company and JMD (they were always INR); `_only_company()` serves "Everyone" for the
  month and released sources.
- Tests: `backend/tests/test_jamaica_pay_fixes.py` (13). On the old code all of them fail; the bank-file test shows the
  reported "The bank account changed after approval for Worker0, Worker1".

## Follow-up (2026-12-30): a Jamaican offer's probation and notice

The offer letter said "six (6) months ... extendable at the Company's discretion" and "thirty (30) days ... sixty (60)
days thereafter" (India's wording) for a Jamaican joiner. `candidates.jamaica_terms()` now writes them from the
company's probation policy (else Jamaica's default: 90 days, 90 days' extension, 14 days' notice), Exit Settings'
notice for Jamaica (14 days) and the company's ETRP Act notice tiers. India's and the Gulf's wording is unchanged.
Tests: `test_jamaica_pay_fixes.py` (a Jamaican offer, HR's own policy, an Indian offer).
