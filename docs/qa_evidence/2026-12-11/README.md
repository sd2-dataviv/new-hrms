# Evidence: Nimbus Labs QA round 2 (2026-12-11)

The test report is `docs/QA_IT_STARTUP_2026-12-11.md` (section "Round 2"). This folder holds the evidence for it.

## How the testing was done
- **Hiring → pre-boarding → Day 1 → onboarding** ran on **5195** (Nimbus Labs) with scripts that call the same
  API the screens use. Each person acted as themselves: Priya (HR), Rahul (manager), Mohammed (interviewer),
  Nikhil (IT), Lakshmi (Admin), Arjun (CEO), and the joiner on his own public links.
  The scripts are in `scripts/` (`hire1.py` … `hire15.py`), and every call is logged in `logs/api_calls_5195.jsonl`
  (754 calls: 700 accepted, 54 refused). The refused calls are the checks being tested (e.g. a scorecard before
  the interview, a wrong code, an outsider's scorecard) and the bugs found before the fixes.
- **Screenshots** in `screens/` were taken afterwards on 5195, from the real screens, as each person.
- **Month end** ran on a copy of Nimbus Labs in the test-runs stack, so 5195's data was not touched. That copy was
  reset afterwards, so its screens no longer exist: the evidence is the files in `month_end/` (downloaded from the
  app during the run) and the scripts `scripts/me_*.py`.
- **Automated tests:** `logs/playwright_hiring_onboarding_63.txt` (60 passed, 1 failed, 2 did not run; the
  failure was a test choosing a 2027 leave date with no 2027 holidays. The test was fixed and the rerun passed
  3/3) and `logs/unit_full_suite.txt` (2,427 passed, 2 failed: one old test expecting the codes to be readable,
  updated; one timing flake, passes alone).

## Evidence by step

| Step | Result | Evidence |
|---|---|---|
| Requisition RQ-0001 (Rahul) → HR approval | Approved; the CTO cannot see it (finding 1) | `screens/00a_requisition.png`, API log |
| Vacancy V-0001 Backend Engineer, 2 rounds | Open | `screens/01_vacancy.png`, `02_hiring_pipeline.png` |
| Applicant Ishaan Bhatt, resume read by AI | Score 100 | `screens/00b_application_ishaan.png` |
| Round 1 (Mohammed) and round 2 (Rahul) | Scorecards submitted, both Pass | `screens/00c_interview_round1.png`, `00d_interview_round2.png` |
| Selected → offer → accepted with code + signature | Signed offer PDF | `documents/offer_letter_ishaan_signed.pdf`, `screens/03_joiner_ishaan.png` |
| Pre-boarding: details, bank, IDs, nominees, 5 documents, consent; IDs sent back once | Verified by HR | `screens/03_joiner_ishaan.png` |
| Background check, appointment letter signed by both | Ready to join | `screens/03_joiner_ishaan.png` |
| NDA SR-0002 signed by the joiner and the CEO | Completed, sealed PDF with an audit page | `documents/nda_ishaan_signed.pdf`, `screens/04_agreement_nda.png`, `12_agreements.png` |
| Appointment letter (v2) signed by the joiner, countersigned by HR | Signed PDF (signature lines on page 2 blank, finding 14-15) | `documents/appointment_letter_ishaan_signed.pdf` |
| Service agreement SR-0003 with an outside contractor + CEO, Finance in copy | Completed; checks on blanks, "I agree" and typed name | `documents/service_agreement_kiran_signed.pdf` |
| Onboarding tasks: IT accounts, laptop kept before Day 1, ID card, buddy, welcome | Done by their owners | `screens/05_onboarding_journey.png`, `30_nikhil_inbox_it_tasks.png` |
| Hire → employee NL-0021 | On probation, Engineering, reports to Rahul | `screens/08_employee_ishaan.png`, `09_employees.png` |
| Laptop LAP-0002 handed over on Day 1, acknowledged | Assigned, acknowledged | `screens/07_asset_laptop.png`, `06_asset_register.png`, `21_ishaan_my_assets_phone.png` |
| First sign-in, password change, button punch, policies accepted | Punched in 19:05 by web button | `screens/20_ishaan_punch_phone.png`, `22_ishaan_inbox_phone.png` |
| November payroll (22 people), finalised | Paid days, PF, PT, net correct | `month_end/me_run.json`, `me_plan.json`, `payslip_rahul_nov2026.pdf` |
| Bank batch (maker-checker, 2-step) | 19 rows = payslip net | `month_end/bank_file_nov2026_batch1.csv` |
| PF ECR | 15 members (5 without UAN listed by the app) | `month_end/pf_ecr_nov2026.txt` |
| Statutory dues | PF 1,14,373.34 / PT 4,000 / TDS 70,044.50 = payslip totals | `month_end/me_dues.json` |
| Leaver F&F (Ananya) | 18,730.77 after clearance | `month_end/me_fnf.json` |
| December payroll on 5195 (fixed pay, go-live) | Run 2: 21/21 | `screens/10_payroll.png` |

`logs/hire_ids.json` holds the record ids used (requisition, vacancy, applicant, joiner, offer, NDA, employee).

## Not covered
- No screen recording of each step as it happened; the screenshots show the end state.
- The joiner's pre-boarding and signing were done on his public links through the API, not by tapping the
  phone screens. Those screens are covered by the Playwright specs `preboarding`, `joiners` and `esign`, which pass.
- Month-end screens: see above (files only).
