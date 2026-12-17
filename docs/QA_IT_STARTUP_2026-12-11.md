# QA: HRMS as a small IT startup (5195, 2026-12-11)

Test company: **Nimbus Labs Pvt Ltd** (made up), Bengaluru, Karnataka. 21 people: CEO, CTO, engineering
manager, developers, QA, DevOps, product, design, sales, finance, an intern and a contract developer.
Hybrid work (office + WFH), Sat–Sun off, salaries on CTC (Staff structure), no CCTV and no biometric machine.

How it was set up (as a real client install):
1. 5195 wiped (backup: `hrms-backups/hrms5195_before_itco_wipe_20261211_1727.dump` + files `.tgz`), switched
   to `DEMO_MODE=false`, `ALLOW_SIGNUP=false`, `SYSTEM_ROOT_EMAIL` (docker-compose.5195.yml; own `SECRET_KEY_5195` in `.env`).
2. System root: set password → System Console → renamed the default company, set the site's state, invited the Admin.
3. Admin (HR/Ops lead): weekend, employee codes, shift, departments, holidays, bulk import of 20 people.
4. Then everyday use, by role: check-in, WFH, leave, short leave, missed-punch correction, approvals,
   expenses, laptops, December payroll, resignation + F&F, a new hire's offer letter, phone and desktop screens.

Severity: **Blocker** = the company can't run that process; **High** = wrong money / wrong data or a daily pain;
**Medium/Low** = friction, wording, polish.

---

## Blockers

| # | Area | What happens | Evidence |
|---|------|--------------|----------|
| B1 | Attendance | The only self check-in (Punch page, phone app) needs a face photo matched by the face model, after HR registers 3+ photos per person. There is no plain "Check In / Check Out" button (with optional GPS / office IP). The desktop agent is a Windows-only Python script that logs keyboard/mouse activity with the employee's password in a plain `.env`: not usable for Macs, WFH laptops, or by a 20-person startup. Result: an IT team cannot mark attendance. | `/api/face/checkin` (face.py:269) always calls `face_model.recognize`; employee without a registered face: "No face found…". |
| B2 | Payroll | Pay is driven only by attendance. A day without a punch is absent = LOP; a month with no punches makes payroll refuse ("No attendance data found… log attendance before computing payroll"). IT companies pay a fixed salary and cut pay only for unpaid leave/marked absence. December run: **14 of 21 failed**, the rest were paid for the days punched. | payroll_service.py:178-188; payroll run #1. |
| B3 | Go-live mid-month / mid-year | No "go-live date". Every day before the company started using the system is **Absent** (the Admin had 10 absent days on her first login; Sneha's December has 8.5 LOP days before go-live). TDS: with no Apr–Nov payroll in the system, the year's salary is projected as ₹3.9 L instead of ₹15 L, so **TDS = ₹0** for someone with ~₹1 L tax, and nothing warns HR to import YTD. The employee's regime choice is already "locked on 30 Apr 2026". | Monthly report (absent_days 10); payroll record 6 (tds 0); My Income Tax page "Salary here ₹3,91,632". |
| B4 | Payroll: ESI bug | ESI eligibility is checked on **this month's earned (prorated) gross**, not the contracted wage. Sneha (gross ₹1,27,127/month) had ESI deducted (₹77 employee + ₹333 employer) because LOP brought the month's gross under ₹21,000. Hits every high earner with LOP, every mid-month joiner and leaver. | payroll_service.py:419 `esi_ok = esi_base <= limit`; record 6. |
| B5 | First setup (vendor → client) | When the root creates the client's Admin for "Nimbus Labs" (the natural choice), that Admin **cannot** change the weekend (stuck on Sunday only), **cannot set the employee code series** (page: "Day-1 hires here wait until it is"), or the registrations. The System Console can't set them either. Only "Group Admin" works, and nothing says so. | Organisation.jsx: edit/code series only when `groupHR`. |
| B6 | Install ships our staff | `backend/initial_employees.json` (16 Dataviv people, `@dataviv.in`) is in git and in the image, so **every clean client install creates our employees** in the client's HRMS. | Seed log on 5195 ("Created employee: projectmanager@dataviv.in" …). Removed by hand on 5195. |
| B7 | Weekend ≠ shift | Changing the company weekend to Sat–Sun does not change the default shift (still Sunday only), although the form says "The entity's default shift takes these as its weekly offs". December showed 27 working days; every Saturday would be absent/LOP. Fixed only after editing the shift by hand. | /api/shifts weekly_offs [6] after the entity save. |

## High

| # | Area | What happens |
|---|------|--------------|
| H1 | Shifts | No flexible / core-hours shift. Anyone who starts at 10:30 or 11:00 (normal in IT) is "Late" every day, and lates can cut pay. |
| H2 | Managers | Only **direct reports** are visible. CEO sees 4 people, CTO sees 3 of ~12 people in tech; no skip-level approvals, attendance or reports. |
| H3 | Finance | The Finance Manager (a normal manager) gets "HR only" on expenses and payroll. The only way in is turning him into an HR "admin" with Payroll officer, which also gives org-wide leave approvals. |
| H4 | Notice period | Offer letter: "30 days during probation and **60 days** thereafter". The exit module uses one notice per country (India 30). A confirmed engineer's resignation was worked out on 30 days. |
| H5 | Project time | No projects / clients / billable hours. "Timesheets" is a monthly attendance sign-off. An IT services company bills clients from project timesheets. |
| H6 | Holidays | No optional / restricted holidays (most IT companies give 2 of a list). |
| H7 | Leave eligibility | No rule by employment type: the intern got 5 EL days and could apply; the contract developer got CL/SL/EL balances. Only service days and gender rules exist. |
| H8 | Factory product for an office | 86 menu items, including Factory Dashboard (shown to engineering managers: production lines, safety incidents, cameras), Shop Floor, Gate Pass/Desk, Contract Labour, Face Attendance, Manpower Plan. Standalone installs can't switch modules off (only cloud plans can, and not these). Defaults also read as factory: the exit checklist has "PPE", "punch machine and face cameras", "locker key" and no GitHub/Slack/Google Workspace/cloud access removal or laptop wipe; onboarding templates are "India factory worker", "Gulf worker", "Contractor", "India staff"; Compliance is titled "India factory compliance"; the employee Attendance page says "in a factory, only approved overtime is paid". |
| H9 | Metrics without the desktop agent | Dashboard shows "Productivity 0%" for everyone forever, and names a "Top Performer" with 0 h tracked. Manager screens disagree on the same day: dashboard "Team Attendance 100%" / "Present 3/7", Team Efficiency "Present 20%, Unplanned Absence 80%" (pre-go-live days counted as unplanned absence). |
| H10 | Seeded HR policies | 12 policies are created with made-up content: ₹5 L health cover, 9:00–18:00 hours, "salary prorated by active hours", "WFH tracked via the desktop agent", ₹1,000 internet allowance. They contradict this company's real settings; if HR publishes them as they are, employees read false promises. |
| H11 | Expense categories | Fixed list (travel, local conveyance, mileage, food, lodging, mobile/internet, medical, other). No training/certification, software/SaaS, client entertainment, home-office equipment, and HR can't add one. |

## Medium / Low

| # | Area | What happens |
|---|------|--------------|
| M1 | Deployment default | `PORTAL_MODE` defaults to `hr_only` (config.py and `.env.production.example`): on a standard install employees and managers can't sign in at all. A self-service client needs `all_roles`; easy to miss. |
| M2 | Ops | nginx in the web container resolves `backend` once at start. After recreating the backends (IPs swapped), the 5195 web talked to the HR-only backend: employees got "This portal is for the HR team" until the web container was restarted. |
| M3 | Site state | The site's state is free text and drives PT/LWF/minimum wage. A typo ("Karnatka") silently means no PT. Should be a list. |
| M4 | System Console wording | Tab and forms say "Factories"/"Factory"; the Admins page says "Add a company first" when a company exists; every Admin is created as "HR Head" in department HR (a founder/CEO admin is common in startups). |
| M5 | Phone header | The page title shrinks to one letter ("D", "M") on a 390 px phone. |
| M6 | PT display | Salary preview shows PT ₹208.33/month (yearly ÷ 12); the payslip correctly uses ₹200 (₹300 in Feb). |
| M7 | Import columns | No date of birth, gender, personal email, address, emergency contact; "language: en, hi or ar" though 10 languages exist. Gender matters for maternity/paternity eligibility. |
| M8 | Offer letter | No IP/invention assignment, non-solicitation or moonlighting clauses (standard in IT offers); signed by the reporting manager rather than HR/authorised signatory. |
| M9 | Resignation | The request showed shortfall 0 days for a last day 2 days before the earliest allowed; approval then showed 2 days. |

## What worked well

- System Console → company → Admin invite with a set-password link; root 2-step code in the log when email is not set.
- Bulk import: template, dry run, all-or-nothing, a one-time credentials sheet (second download refused), forced password change.
- Leave: weekends and holidays skipped, CL/SL/EL proration for 2026 joiners, over-balance flagged as LOP, long EL goes to HR after the manager, WFH, short leave, manager team queue, team calendar, opening balances import.
- Missed-punch correction → manager approval.
- Expenses: claim → receipt → manager → HR, policy limits as warnings, pay with salary.
- Assets: laptop add → assign → employee acknowledges.
- Payroll maths given the inputs: CTC → structure breakup, PF cap, Karnataka PT and LWF, new-regime tax (₹1,01,481 for ₹16 L checks out).
- Exit: resignation → approval → clearance journey → F&F (EL encashment at basic ÷ 26, gratuity correctly 0 under 5 years).
- Offer letter with CTC table, probation, shift and Sat–Sun off from the real settings.
- Present for an IT company: OKRs, 1:1s, reviews, feedback, learning, helpdesk with IT category, SSO/SCIM, Slack/Teams channels, calendar feeds.

## Suggested order to fix (for an IT client to go live)

1. B6, B5, B7 (setup) — small.
2. B4 (ESI on contracted wage) — small, money.
3. B1 + B2: a "staff office" attendance mode: a plain web/phone Check In (optional GPS/IP, no face), and a payroll option "pay full month unless absence/LOP is marked".
4. B3: a go-live date per company (no absence or LOP before it) + a payroll warning when the financial year has no YTD; regime lock based on the go-live.
5. H1–H4, H7, H8 (module switches for standalone + office-style defaults).
6. The rest.

## Fixed (roadmap §45, 2026-12-11, on 5195)
- **B1** Sites can punch by Button (or Button or Face); Nimbus Labs' Bengaluru Office is set to Button. Optional
  office network: a button punch from elsewhere is recorded and flagged for HR.
- **B2** Company setting "Fixed Monthly" (Nimbus Labs): a missed punch is "No Punch" and paid; HR uses "Mark
  Unpaid" on the Attendance day list; built-in "Unpaid Leave (LOP)"; managers get a Monday No Punch list.
- **B3** Go-live date (Nimbus Labs: 11 Dec 2026): earlier days are "Before Go-live" and paid. December payroll
  rerun: 21 of 21 computed, 0 failed (run 1 had 14 failures). A TDS warning names the earlier months to enter.
- **B4** ESI is decided on the full month's wages; once covered, the rest of the contribution period stays covered.
- **B5** A company's own Full Admin can edit its weekend, registrations, address, pay mode and go-live; the
  console's Edit Company has weekend and registrations.
- **B6** `initial_employees.json` is no longer in the image.
- **B7** A new weekend moves the company's shifts that were on the old one.
- High / Medium items are not fixed yet.

## Round 2 (2026-12-11 evening): month end, hiring, pre-boarding, onboarding

### Month end (November, on a copy of Nimbus Labs in the test-runs stack)
Set up: go-live 1 Nov, Fixed Monthly; 22 people with late days, No Punch days, casual leave, unpaid leave and
WFH; a joiner on 16 Nov; a leaver on 20 Nov.
- Run 22/22, then finalised. Paid days, no late cut, PT, PF at 12% to the 25,000 ceiling, stipend without PF/ESI,
  net = gross − deductions: all right.
- TDS: 0 until the April–October pay was imported (Bulk Import, Year So Far); after it, ₹34,231.58 (hand
  calculation: ₹34,232).
- Timesheet sign-off, payslip PDF, employee sees only their own payslip.
- Bank payouts: maker-checker, 2-step approval, the approver's own salary held back for another approver; the
  bank file matched net pay. Marking paid with one failed line: the bank check report shows "Failed: pay again".
- Dues match the payslips exactly: PF ₹1,14,373.34 (employee + employer), PT ₹4,000, TDS ₹70,044.50.
  ECR, ESIC, registers, PT summary and the salary register download.
- Checks: attendance vs paid days and PF/ESI wages show 0 differences.
- F&F: blocked until clearance is done (right). Then salary not paid twice, leave encashment at basic ÷ 26,
  gratuity 0 under 5 years, an unreturned ID card charged −₹500.

### Hiring → pre-boarding → Day 1 → onboarding (on 5195, Nimbus Labs)
Requisition (Engineering Manager) → HR approval → vacancy with 2 rounds → referred applicant with resume (AI
parse, score 100) → 2 interviews with scorecards → selected → offer (code + drawn signature, signed PDF) →
pre-boarding on the joiner's link (details, bank, IDs, nominees, 5 documents, consent) → HR sent IDs back once
→ verified → background check → appointment letter signed by both → NDA (e-sign) signed by the joiner and the
CEO, sealed PDF with an audit page → IT/Admin/manager tasks → Hire (NL-0021) → first sign-in with the
one-time password, forced password change → button punch → laptop acknowledged → policies accepted.
New employee: **Ishaan Bhatt (NL-0021)**, Backend Engineer.

### Fixed in this round (on 5195)
- **Security:** HR could read a joiner's, an applicant's and a signer's one-time codes in the message log (with
  the link HR also has, HR could sign an offer or NDA as that person). They are now masked like sign-in codes.
- **Laptop before Day 1:** the onboarding task "Laptop or desk" is due 3 days before joining, but a laptop from
  the register could not be handed to someone not yet hired ("Choose an active person"). Now IT keeps it for the
  joiner (nobody else can take it) and it is handed over on Day 1, waiting for the joiner's acknowledgement.
- **Button-punch office:** Day 1 no longer adds a "Register the face" task.
- **Wrong company name:** the welcome WhatsApp and the authenticator app said "Acme Technologies Pvt. Ltd."
  (a built-in default); they now use the employee's company.
- **Zero salary:** a person with no salary (here the HR head created in the console) got a silent ₹0 payslip;
  the run now warns.
- Text: the YTD warning now points to "Bulk Import, Year So Far".

### Found, not changed (need a decision)
Evidence for this round: `docs/qa_evidence/2026-12-11/README.md`.

1. A manager's own manager (the CTO) cannot see or approve a requisition from their team; only HR approves.
2. Select with both a monthly salary and a CTC: the CTC wins without saying so (₹1,00,000 asked →
   ₹1,04,354.50 a month on the offer). The offer then shows a monthly figure, not the CTC.
3. The appointment letter can be sent before the background check is done.
4. Pre-boarding asks for 3 face photos by default, even when all sites punch by button (HR can switch it off).
5. Journey owners (IT, Admin) and asset category owners are two separate settings: the IT owner could not hand
   over a laptop until also made the Laptop owner.
6. The exit clearance for an office has factory steps (PPE, punch machine and face cameras).
7. F&F encashes the whole year's earned leave (15 days) for someone leaving on 20 Nov; joiners are prorated.
8. Signing off a batch of timesheets fails as a whole when one of them is the HR person's own.
9. A joiner can ask for 5 codes an hour on one link; a quick back-and-forth with HR can reach it.
10. The PF file leaves out people without a UAN (the Statutory Files page lists them).
11. People without a salary structure have an empty "PF wages" column (the PF amount is right).
12. A key mismatch on a copied database gives a raw 500 on sealed fields (bank details).
13. Joiner page "What Happened": Hired shows "Dec 11, 05:30 AM" (the joining date at midnight UTC), not the real
    time (about 7:04 PM); "Pre-boarding started" and "Ready to join" show no time (seen in the evidence
    screenshot `docs/qa_evidence/2026-12-11/screens/03_joiner_ishaan.png`).
14. Signed offer and appointment letters: the signature lines on the letter page stay blank (company and
    candidate, "Date: ____"); the signatures are only on the last page's record. The NDA and service agreement
    (e-sign) put each signature in its place.
15. Appointment letter: the company block names "Rahul Verma, Engineering Manager", but it was countersigned by
    Priya Nair (HR); the record page calls it "reference OFR/00002" while the letter says "APT/2026/00002".
16. A "copy" recipient of an e-sign document stays "pending" after the document is completed (they are told).
Tested after the evidence question: signed offer, appointment letter, NDA and a service agreement with an outside
contractor (SR-0003: blanks required before sending, the "I agree" tick and the same typed name enforced,
contractor and CEO signed, contractor downloads the final copy). PDFs in `docs/qa_evidence/2026-12-11/documents/`.
