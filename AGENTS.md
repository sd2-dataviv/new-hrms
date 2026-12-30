# For The Tester (Codex)

You test this HRMS; you don't change its code. Reports go in `qa-output/` (not in git).

## Before Every Round: Test The Current Code

```
bash scripts/tester_stack.sh status
```

It compares each running stack with the code in this folder (backend + frontend, tests left out).
If your stack (5215) says `OLD` or `UNKNOWN`, or it is stopped:

```
bash scripts/tester_stack.sh update     # build this code, back up your database, start (keeps your data)
bash scripts/tester_stack.sh fresh      # the same with an empty demo company
bash scripts/tester_stack.sh suite-data # the same with the company the browser specs are written for
```

The browser specs in `frontend/e2e/` expect that company (Shreeji India, Shreeji UAE, Nexora IT, a Pune Plant site,
Production and Quality departments, a UAE worker). On the plain demo company many of them fail for want of data, not
for a bug. Before a spec run: `suite-data` (it backs up your database first), then
`E2E_DB_CONTAINER=hrms-audit-db-1` and the 5215 address. A spec that fails only on other data is a test-data note,
not a finding; report it apart.

Put the `code in this folder:` value from `status` at the top of every report. A finding counts only for that code.

## Stacks

| Port | What | You |
|---|---|---|
| 5215 (API 8061 / 8062, DB 5490) | `hrms-audit`, your own stack | Test here; break anything |
| 5205 | `hrms-runs`, the developer's automated suites | Leave it alone |
| hrms-test.instavivai.com | The public test site (its own server; test data only) | Never touch it |

Demo sign-ins on 5215: `admin@company.com` / `admin123`, `alice@company.com`, `bob@company.com`, `carol@company.com` / `employee123`.

## What Changed Since Your Round Of 21 December

Your §49 to §52 round passed. New: commit `6eafa2b` plus two small follow-ups (branch `hrms-49-52`); details in
`docs/ENTERPRISE_HRMS_ROADMAP.md` §53. Run `bash scripts/tester_stack.sh status` first; 5215 should be `CURRENT`.

- **Company setup checklist (§53), System Console `/system` → Companies.** The root answers a checklist per company:
  8 starting points (Small Office, Office or Firm, IT or Startup, Factory in India, Gulf Company, Retail or Shops,
  Construction or Project Sites, All Features), then Company, Country & Rules (India only), Work & Attendance, Pay,
  People, Languages & Sign-in, AI, Review.
  - Review shows the pages per role and the three menus, what is hidden ("data stays"), single-module switches.
  - After Save the HR app's menus and command palette follow: hidden modules leave the menu only (their API stays
    with its own rights). Check each role on a small and a big preset, and that switching back brings pages back.
  - A signed-in person's language menu offers only the company's languages (English always). A new employee gets
    the setup's "Language for New People".
  - A new Payroll answer sets the company's salary mode once; a mode changed later in Edit Company stays.
  - Only the root may read or change a setup (`/api/system/companies/{id}/profile*`); every save is in Audit as
    `company_setup_saved` with before and after.
  - Companies list: "Complete Setup" or the preset name; turning a company, site, Admin or root off now asks first.
- **App UI fixes (UI audit of 21 December, `docs/UI_AUDIT_2026-12-21.md`).**
  - One shared tab row on 47 pages (arrow keys, Home/End, mirrored in Arabic/Urdu, 44 px on phones).
  - Dialogs: Tab stays inside, Esc closes only the top one, focus comes back; browser confirm boxes are now
    in-page dialogs (only "Close without saving?" stays a browser box).
  - Bell and Inbox tap areas; HR Attendance shows the day's register first, 100 rows a page; Leaves heading and
    leave bars; `/integrations` empty state.
  - Employees: "Create User" is now **Add Employee**. Payroll opens on **Run Payroll** for HR (`?tab=one` is the
    one-person form).

- **Also new (22 December, afternoon; roadmap §54).**
  - HR's **Company Setup** checklist: `/setup-checklist` (Settings -> Company Setup) and a card on the HR Dashboard.
    Items follow the company's setup; items done by the data tick themselves; Mark as Done / Undo for the rest;
    Hide on the card, "Show on Dashboard" on the page. Attendance opens its dialogs from `?open=holidays|locations`.
  - The setup answers now act. AI "off"/"hr" closes the assistant (for all / for non-HR). Approvals "none": leave
    goes straight to HR; "two": every leave goes manager then HR (short leave and WFH stay with the manager).
    Sign-in ways: a way the company did not choose is refused for employees (HR keeps every way), but only when a
    chosen way really works (codes on, an SSO provider active).
  - More dialogs on the shared Modal, 44 px icon buttons on phones, plurals instead of "(s)", HR Policies as a list,
    Report Builder grouped by area, Employees as cards on phones, Survey "Delete Draft" asks first.
  - Employee pages now in 10 languages: My Assets, Directory, Org Chart, Feed, Leaving the Company, Inbox, My Tax,
    Expenses (claim), Journeys. Badges from shared parts and labels the server sends are still English (known).
  - System Console opens on **Overview** (roadmap §55): the install's health and each company's state, with a
    Needs Attention list (who acts: the root with a tab link, or HR). Counts only, no names or emails.
  - **Company limits** (roadmap §56): the root sets active employees, sites and HR accounts per company
    (System Console -> Companies -> Edit; blank = no limit). Adding past a limit is refused on every path (add,
    import, reactivate, a move from another company, a new site, a new HR account) with "Your company's limit is
    N employees. Ask your system admin to raise it."; the import's check step marks the rows past the limit.
    HR sees a banner from 90 % (Dashboard, Employees); the Overview shows the use. A limit below today's count is
    allowed: nobody is removed, only new ones are refused (expected, not a bug).
  - A module the root switched off for a company now also refuses its API for that company's people
    ("... is switched off for your company"); HR over several companies only where it is off in all of them.
    Face and CCTV punches are never refused.
  - **Central Settings** (roadmap §57): the servers are the system root's (System Console -> Settings): the AI
    server and its models, the face models, WhatsApp / SMS providers and keys, email (SMTP), the IT alert email,
    the virus scanner; backups are status only. HR sees their state with "Set by your system admin" and keeps its
    own choices (AI features, messaging channel and events, a face model's live-view camera). HR changing a
    server part gets 403 "Only the system admin changes this (System Console → Settings)" (expected). Email and
    the scanner are checked before they are saved ("Nothing was saved."). No key or password is ever shown.
    Suites set messaging to test mode as the suites' own root `e2e-root@company.com` (made in the backend
    container, switched off after); never on the public test site.
    Incoming WhatsApp (the Meta verify token and app secret) is the root's too: HR's Self-service tab shows only
    whether Meta is connected. The root's test message says "from the HRMS".
  - **Attendance Agent** (roadmap §58, AI Agents page): off until HR turns it on; Ask Me to Approve by default;
    runs at 06:00 in each site's own time (Runs At on its card) or on Run Now. It suggests a missing check-out (last
    camera sighting, else the shift's end), asks a manager to confirm 3 h+ overtime, drafts a reminder on the
    month's 4th late day, reminds approvers of corrections waiting 2 days, notes off-shift / other-site punches, and
    leaves one "the day in short" item (company-wide HR only). Approving a check-out makes an approved correction
    (audited, "via attendance_agent"); nothing touches pay or overtime approval, nothing goes by WhatsApp. Run Now
    can take up to about 30 s when the AI writes the day in short (expected).
- **§58 follow-up: a changed face-model server.** When the root edits a face model's address and the new server runs
  the same camera address under a new id, the minute health check links the camera to it (audit `camera_relinked`);
  when the server has no camera at that address, it adds it there (audit `camera_readded`, at most every 10 min per
  camera; a failed add stays "Not on its server" with the reason). Save on such a camera adds it again too.
- **§59 Month-end close (47 D).** Timesheets -> Close Month (HR): the checks that stop a month, the payroll state,
  ready / blocked people, Sign Off N Ready. A correction in a month whose payroll is final is now allowed: the pay
  difference goes into the next open month as "Attendance arrears, <month>" (a pay input). Payroll Agent in the
  Agent Inbox (off until turned on): checks draft payslips (25 %+ net change, pay with no paid day -> Hold Salary,
  no bank, joiner/leaver days, long holds); it never finalises or pays.
- **§60 AI.** AI Insights needs the new `ai.insights` permission (full HR, or a custom role's "See AI Insights"
  switch; not assistant / payroll / auditor). AI change cards nobody answered are closed hourly and the asker is
  told. System Console -> Companies -> Edit -> AI Assistant: Allow Changes, Pay Questions, the company's own AI
  server (Check button).
- **§61 Employee Home cards.** "For You" on the employee's (and manager's) Home: missing check-out with a drafted
  correction, leave about to lapse, comp-off expiring, an ID expiring, a new payslip (Explain It). Not Now hides one.
- **§67 Phase 1 fixes (branch `fix/phase1-quick-fixes`).** An offer above the vacancy's band: the HR person who made
  it cannot sign it (409 `band_needs_other_signatory`); the signatory sees "pay above band". An applicant with no
  phone gets e-mail; the applicant page shows "not sent" when nothing could go. A course with an outside link and no
  quiz is not passed by opening it: HR presses Mark Completed (Learning Admin -> People).
- **§68 CCTV Alerts (branch `feat/cctv-alerts`), new module, off for every company until switched on.**
  - Switch on: System Console -> Companies -> the company's setup -> People Features -> CCTV Alerts.
  - HR: Settings -> CCTV Setup (`/cctv/setup`): zones (purpose required), detection sources (the secret is shown
    once; Rotate gives a new one), cameras, rules, CCTV Staff (Operator or Supervisor per site; never oneself).
  - Events: there is no detector yet. Send one with the face stub: `POST http://127.0.0.1:9061/stub/cctv/emit`
    with `source_id`, `secret`, `camera` (the camera's source ref), `type` (a rule's event type), `confidence`,
    optional `clip_url`. The answer says `alerted`, `merged` or `not_alerted` with the reason.
  - Staff: CCTV Alerts (`/cctv`) on a phone and desktop: acknowledge, assign, escalate, resolve, false alarm, note;
    supervisors also reopen, legal hold, export (zip). Pictures carry the viewer's name. With `PORTAL_MODE=hr_only`
    a CCTV operator can sign in but reaches only the CCTV pages.
  - Known on 5215 only: the stack keeps no files between builds, so after `tester_stack.sh update` older alerts show
    "This picture does not match the one received" (correct for a missing file). Send new events.
- **§69 Offboarding playbooks (branch `feat/offboarding-playbooks`).**
  - Exits → Start: kind Redundancy; Keep Confidential (termination, redundancy, not confirmed); Notice Pay in Lieu.
  - A confidential exit: the person and their manager see nothing (Exits, My Exit, Journeys, Inbox, reports, My
    Data export, AI) until HR presses Release; only Security and IT steps run before that. Check each place.
  - End Access Now (any approved exit): login off at once; IT, Security and Finance tasks (set owners under
    Journeys → Owners, Security is new).
  - Death: no message to the person; next of kin; hidden announcement in the Feed; F&F to the next of kin, loan
    Recover / Waive before approval. Absconding: no relieving / experience letter; Documents Posted.
  - Exits → Alerts: absent > 3 working days with no leave, retirement in 90 days (age 60 by default; Exit Settings).
  - Letters: acknowledgement on approving a resignation, final payments letter on approving the F&F; Exit Meeting
    with Send Invite (.ics e-mail; in the calendar feed).
- **§70 Phase 4: hiring manager and panel steps (branch `feat/recruit-panel`).** Details: roadmap §70.
  - Requisitions: a "new" position needs a job description; HR has Return for Changes (note).
  - Hiring Settings: advert approval (off by default), the manager's shortlist days (2), booking notice (1 h),
    offer reply days (3, working days), JD with offers, panel sees pay, the rating sheet (traits, bands), reasons.
  - Advert approval on: Open is refused until the hiring manager approves (409 "... has not approved this advert
    yet"); a live approved advert's text cannot change (pause first); closing date and openings still change.
  - A passed screening is now "Screened" (HR review), not Shortlisted, and Meera offers no interview times
    (expected, ADR 0003). Per vacancy "Candidates Book Right After Screening" brings the old behaviour back.
  - HR: Phone Pre-screen; tick applicants -> Send to Manager. Manager: Hiring -> To Shortlist (a stand-in with an
    employee login: `/my-hiring`); Shortlist / Not Suitable (reason). Reminder the next working morning at 09:00,
    HR the working day after (the 30-minute approvals job).
  - Every rejection needs a reason. Regret letter: one per application, ever; e-mail candidates get a PDF, phone
    candidates the polite text; Send Regret Letters on the vacancy page; letters from closing a job go within 10 min.
  - Interviews: the panel gets a notification and the Candidate Pack (resume through `/my-interviews/<id>`), and
    confirms; reception (the site's gate keepers by default) gets the schedule only; the candidate gets a confirm
    link and the application form (`/interview-form/<token>`).
  - Rounds can use "One Joint Rating Sheet" (`/my-interviews/<id>/sheet`): 12 traits, total of 60, band; final when
    every panel member signs; a change clears signatures. The trait list is a placeholder until the client's SOP.
  - Panel: 2nd / 3rd choice. A declined or lapsed offer: the joiner page offers "Offer to the Next Candidate".
  - Known: the rating-sheet traits and bands are placeholders; staff hiring screens are English only (as before).
- **§71 Phase 5: onboarding hand-offs (branch `feat/onboarding-handoffs`).** Details: roadmap §71.
  - Payroll → New Hires (pay HR). Off for every company until turned on under "Check New Hires For" (it needs two
    pay HR people). Then hire, Add Employee and import open a check: pay is computed but held (bank, cash and WPS
    files, payouts, off-cycle, claims, advances) until another pay HR person approves. Whoever verified the joiner's
    bank or IDs, hired or added them gets 403; a custom role needs Payroll: Change and the Approve switch. Return
    with a reason asks the employee to check My Profile; Send to Payroll Again. The profile shows the state.
  - Restricted documents: HR without "See restricted documents" (assistant, payroll, auditor, a custom role without
    the new switch) sees "Restricted" with no number, file, edit or delete; opening the file by its address gives 404
    and the audit line `restricted_document_blocked`. Mark Restricted on the profile's ID documents and Check Documents.
  - Documents a joiner owes: Journeys → Templates → an onboarding template → Documents the Joiner Sends (due days
    from joining, restricted, a form to sign, grades). The join link lists them with due dates; an overdue required
    one stops Ready to Join until it is sent or HR presses Waive (joiner page → Documents Owed). After Day 1 they are
    sent from My Documents → Documents to Send. Reminders every 3 days. With no set, the country list stays.
  - Forms: Agreements → Templates → Filled by the Signer; such a template in a set is sent to the joiner, who fills
    it in and signs from the link ("Signed"), open until the item's due day (it moves with the joining day); filed
    in their vault at hire.
  - Grades: Joiner form → Grade (from the vacancy at selection); steps with Only For Grades; a grade change adds or
    skips steps; the hire copies the grade.
  - Owners: Facilities, Payroll, Outside vendor (a name and an e-mail). Within the hour (or Journeys → Run Reminders
    Now) the vendor gets an e-mail with a `/task/<token>` link: Mark Done with a note; Send Link Again stops the old
    link. On 5215 the test provider only logs the e-mail: take the link from Messaging → log.
  - HelpDesk step (onboarding only): within the hour an IT ticket opens for the joiner (from their manager);
    solving it ticks the step; the ticket shows For Joiner; a moved joining day adds a note; dropping the joiner
    closes it.
  - Orientation meetings (time, place, host): the joiner sees Your Meetings and, before Day 1, Your First Days on the
    join link; the host marks Attended / Not Attended or Move (an attended one is reopened first); a moved meeting
    keeps its new day when the joining day moves; both have it in their calendar feed.
  - The joiner's own journey shows only their steps and meetings (internal steps hidden: expected).
  - Joiner page → Send Welcome Notice (Ready to Join or hired): feed and e-mail, once; no Day-1 site welcome after it.
  - Browser spec: `frontend/e2e/onboarding_handoffs_p5.spec.js` (these flows on desktop and phone, axe on four pages).
- **§72 Platform hardening (branch `feat/platform-hardening`; roadmap §72).**
  - ID numbers masked everywhere (`••••1234`): the employee's Statutory & Bank card, document numbers, Payroll →
    Payouts → Settings (company account), Contractors (PAN), report previews, the salary TDS screen. Full HR, payroll,
    the auditor and a custom role with "See full ID numbers" get a Show button (back to masked after a minute); the
    assistant and other custom roles get none. Each Show is in the audit log as `sensitive_field_viewed` (never the
    number). Statutory Edit asks "Show Numbers and Edit" first. Files (ECR, bank files, Form 16) keep full numbers.
  - The contract-labour search finds a UAN only when typed whole (expected: the UAN is encrypted).
  - Webhooks: a failed delivery is retried for about a day, then shows under Integrations → Webhooks → Dead Letters
    (at once when the receiver answers 4xx): Send Again, Send All Again, Discard (reason required).
  - Organisation → HR Access → Access → "Only a Site or a Department": add a row; that HR then sees only those people.
  - Settings → Single Sign-on: Protocol SAML 2.0 (metadata address / XML / by hand); "Groups and HR Roles" (groups come
    from the identity provider over SCIM; full HR from a group needs a scope).
  - System health: Audit log "Append-only for the app" (the test stacks set `RUNTIME_DB_PASSWORD`), Point-in-Time
    Recovery (WAL archived; "base backup missing" is expected: the test stacks have no backup container), Webhook
    dead letters.
- **§73 Incentives and payroll-to-bank controls (branch `feat/incentives-bank-controls`).** Needs two pay HR people
  per company (one with the 2-step code to approve batches).
  - Payroll → Incentives: plans (eligibility, versions, formula parts, cap), runs (New Run, measures sheet,
    Calculate, Submit), approval by another pay HR person; the maker gets 403 `maker_cannot_approve`, the approver's
    own line waits for a third person. After approval: the incentive is on the draft payslip, and My Payslips shows
    How It Was Worked Out. Typing an incentive under Monthly Inputs, or filling the sheet's Incentive column, is refused.
  - Factories: the above-target production incentive is the "Production Incentive" plan: it reaches the payslip only
    after its run is approved.
  - Finalise: Send for Finalising first; the person who computed or sent cannot finalise (403). The only pay HR person
    of a company may do both. Payroll Settings: the switch and the Usual Pay Day. Off-cycle runs the same.
  - The 8 old salary file downloads (Gulf SIF / bank file, India bank file, off-cycle bank file, released holds file)
    answer 410: pay by Payments → Payment Batches. Check: pay date (past refused), Register Check, the file's SHA-256
    (the same on the second download), Upload Bank Response (paid with UTR, failed with reason, unmatched), Rejected
    by Bank, reconciliation per currency; the company's India account masked for everyone with an audited Show
    (§72's rule, kept at the merge); the Gulf paying IBAN masked without the bank field switch.
  - Known on 5215 only: stored bank files vanish between builds, so an older batch's file answers 409 `file_missing`
    (correct). Make a new batch.
- **§74 Succession planning and workforce reports (branch `feat/succession-reports`; roadmap §74).**
  - Workforce Reports (`/workforce-reports`, Insights): Staff Movement for a period by department, site or company;
    the "Balances" tick must always show (opening + joiners + transfers in − leavers − transfers out = closing); press
    a number for its people; Download. A leaver counts in the period of their last working day (out of that period's
    closing), but Headcount On a Date still counts them on that day (expected). Headcount On a Date: a past date,
    Group By, People on That Date, Download; a future date is refused.
  - The history behind it: change a person's type, status, department or site on the profile, then check Headcount On
    a Date for yesterday (old value) and today (new value). Employee page → Employment History → Show: each dated
    entry; Correct (a past date only, reason required; the old entry stays marked replaced; changing today's value is
    refused: change the profile). A job change dated in the past counts from its date. Data written outside the app
    shows within a minute of a restart or at 02:30 (the daily check).
  - Succession (`/succession`, People): full HR, or a custom role with the new Succession area (View reads, Change
    manages). Add Role, Add Successor with readiness, Readiness, Move Up / Down, Remove (reason), Retire; gaps per role;
    Summary. A department head (Organisation → Departments → head) or the holder's line manager sees only their roles
    and Propose Successor (a reason); HR gets an Inbox item and accepts or declines. Another manager, an employee, the
    HR assistant, payroll officer and auditor get 403 on `/api/succession/...`; the holder or someone on the slate never
    sees that role. Talent Reviews: the 9-box beside each person is input only; decisions change the slate; Close
    Review makes read-only minutes. Every view is in the audit log as `succession_viewed` (ids only, no names).
  - Hiring → Reports → Time per Stage: days per stage for applications that left a stage between the dates; still in
    a stage (days so far); then offer and joining. Applications from before the history are left out and counted.
  - Known: these HR screens are English in every language (the Inbox chip "Successor" is in 10); a fresh demo company's
    history starts on the day of the install (older dates show nobody).

Not applied yet (stored in the setup only, do not file): look and format. Known and not to report again: the translations of new texts have no native review; flaky
`contractors_reports` (download wait). The System Console stays English-only.

Still not done: `/system` behind Cloudflare Access (the owner's step), refresh token in a cookie.

## Running The Suites

- Unit: `cd backend && .venv/Scripts/python -m pytest -m unit -q -p no:cacheprovider`
- Everything with one gate: `scripts/test_all.sh` (it runs on 5205, so only when the developer isn't using it).
- Never pipe a test run: `cmd | tail` hides the exit code. Read the logs in `test-results/`.

## §75 Learning Nudges And The Outside LMS (branch `feat/learning-nudges`)

Details: roadmap §75. Run `bash scripts/tester_stack.sh status` first; 5215 should be `CURRENT`.
- Learning Admin → Reminders: rules (days before, on the day, overdue every N days, at most M, channels App /
  WhatsApp / E-mail, escalation to the manager / HR / a person after N overdue reminders, a note, the send hour, one
  default). Only HR for all companies changes rules; a company-scoped HR gets 403 `group_hr_only` (expected). The
  built-in Standard is the old cadence; its weekly overdue days are now due + 8, + 15 (was + 7, + 14, expected).
  Courses pick a rule in the course editor (Reminders and Suggestions), with Mandatory and Recommend For.
- Each step goes once per person and channel, from 09:00 in the person's site time (was: just after midnight). A step
  whose day was before the course was given is skipped (expected: "New training" went that day). Send Now sends what is
  due for your own people; then the Delivery Report: sent, delivered, failed, skipped, opened per course and channel.
  E-mail delivered "Not known" is expected; opened = opened from that message's link; WhatsApp read only with Meta.
- Employees (10 languages), My Learning: Recommended for You (up to 5, each with its reason); Start / Not Interested;
  the bell on an optional course stops its reminders; a mandatory course says they can't be turned off (409
  `mandatory_course`). Review results are never used for suggestions (expected).
- Outside LMS: System Console → Settings → Outside LMS (root): Off / File Import Only / Connected by API (checked
  before saving; the key never shown). Learning Admin → Outside LMS: catalogue (Create Course, Link, Unlink, Apply
  Change), waiting completions (Try Again, Pick a Person with a note), Import a File (Check, then Import with a note).
  A linked course passes only from the LMS (or a quiz, a trainer, HR's note); opening its link does not pass it.
- There is no fake LMS server on the stacks: test the LMS by File Import Only (the API connector has unit tests).
- Browser spec: `frontend/e2e/learning_nudges_p9.spec.js` (it turns the LMS to file mode as the suites' root and back).

## §76 Supplies (branch `feat/supplies`; roadmap §76)

A new module, off for every company until switched on: System Console -> the company's setup -> People Features ->
Supplies. Then:
- **HR:** Settings -> Supplies Setup (`/supplies/setup`): add a store at a site (Orders Charged To: a department; "The
  site's store for requests"); Roles: a Storekeeper per store, a Buyer (Procurement / Finance) per company. One person
  is never both in one company (409 "... one person is not both", expected); HR cannot give itself a role (another HR
  does). Settings: the adjustment limit (5,000 INR / 250 AED by default), overstock months, lead time.
- **Catalogue** (Supplies Desk -> Catalogue, buyers and HR): items (code, unit, pack size, price, supplier, "Employees
  may request", Most in One Request), suppliers, categories (HR: Add Default Categories); Copy from Another Company.
- **Employee** (`/supplies`, phone first, 10 languages): Request shows "In Stock" or "Will Be Back-Ordered" only, never
  quantities or prices; Send Request -> the manager (Team Requests, or the Inbox Approve / Reject with a reason). No
  manager: straight to the store. Cancel while nothing is issued.
- **Storekeeper** (`/supplies/desk`): Issue (all or part, never more than on hand: the rest shows Back-Ordered),
  Return / Cancel a line with a reason, Receive an approved order, Transfers to another store of the company, Counts
  (blind: the book quantity is not shown; a difference asks for a reason; above the limit it waits for a buyer),
  Damaged / Expired / Lost / Found, Opening Stock (sheet: Code, Quantity, Unit Cost; only items with no movement yet),
  Raise an Order.
- **Buyer:** Orders: a suggested order appears when an item's position goes below its reorder point (set under Stock
  -> the pencil); change quantities, price, supplier, department, Move Lines; Approve needs a budget for that
  department this month (Budgets tab; "No budget for ..." / "Over the budget ... short by ..." are expected refusals);
  Purchase Order PDF; Cancel / Close Short. Adjustments waiting: Approve / Reject. Forecast (Suggest Orders), Reports
  (stock-outs, overstock, fulfilment time, spend by department, stock value; Excel), Ledger (Excel).
- Expected, not bugs: an approved request already lowers the stock position, so the suggested order can appear at
  approval, before the issue; the ledger is never edited (a mistake is put right by a count or an adjustment); a
  storekeeper or buyer who is not HR cannot sign in on an `hr_only` install; a person with stock history can only be
  deactivated, not deleted; the Desk and Setup screens are English only.
- Browser spec: `frontend/e2e/supplies_76.spec.js` (opening count, phone request, Inbox approve, partial issue,
  budget, PO, receive, back-order, Arabic, axe).

## §77 SOP Leftovers (branch `feat/sop-leftovers-p11`; roadmap §77)

The smaller SOP items after phases 1-10. Run `bash scripts/tester_stack.sh status` first.
- **Offboarding:**
  - My Exit (10 languages, phone first): the resign form takes an optional Resignation Letter (PDF or photo, 8 MB). The
    person can Add or Replace it while the resignation waits; the manager never sees it.
  - Exits → the exit → Letters: Termination Letter (termination, not confirmed); Notice to the Labour Office
    (redundancy). The notice is a draft for HR; the Documents page has no Publish for it, and the API answers 409
    (expected).
  - Retirement Benefits Statement: refused until the F&F is made, as expected. Leaving Tax Statement: India only.
  - Exit Settings: Funeral and Welfare Support per company (0 = off) becomes a line of a death's F&F.
  - New default steps on exit templates: phone number, fixed assets, counselling (redundancy).
- **Onboarding and records:**
  - The join link shows Company Policies to accept before Day 1. It never stops Send. HR sees "Policies: x of y
    Accepted"; Pre-boarding Settings → Policies on the Join Link.
  - Organisation → Probation: Early Reminder (days before the decision).
  - ID documents: Review By; Check Documents → Category Settings (Restricted by Default, Review Every N Months).
- **Hiring:**
  - Templates: Version, Versions (Restore), JD (PDF only). Managers see Templates read-only with Propose a Change. HR
    gets the proposal in the Inbox and can Approve, or Return with a comment.
  - These refusals are expected:
    - a template HR changed since the proposal: 409 "HR changed …";
    - your own proposal: 409.
  - Jobs & Referrals (10 languages): Apply and My Applications with Withdraw. These refusals are expected:
    - while on notice: 409;
    - a second application to the same job, also after a withdrawal: 409.
  - Hiring Settings → Tell an Internal Applicant's Manager (off).
  - Knock-out: a new install sends failed knock-outs to HR review. 5215 keeps automatic rejection if it already had
    vacancies, as expected.
- **Platform:**
  - Sign-in Security → Two-Step Sign-in Required For: No One / HR Only / HR and Managers / Everyone. Non-HR can still
    sign in by code (expected); put it back to HR Only after testing.
  - Face Attendance → Match Threshold (0.30-0.90). Devices → a camera's own threshold (empty = the company setting).
  - Opening a punch photo, an unmatched face, a camera snapshot or a visitor photo writes an audit row (once per viewer
    and photo in 10 minutes).
  - My Privacy → My Requests (English); Privacy (HR) → Requests: Start Work, Add a Note, Move the Due Day (with a
    reason), Mark Done / Refuse (outcome needed), Download Their Data (access), Remove Their Personal Data
    (deletion). A deletion request for a current employee, someone on legal hold, or someone already removed is
    refused (expected).
- **Follow-ups:** Exits → a resignation → Resignation Letter: Add Letter / Replace Letter (HR); Hiring → Templates
  tab shows a count of proposals waiting for you; the pipeline card of an employee who applied says "Internal
  Applicant"; View File opens a viewer in the person's language (My Exit in Arabic, for example).
- Browser spec: `frontend/e2e/sop_leftovers_p11.spec.js` (it sets the two-step level, the face threshold, a welfare
  amount and a category interval, and puts each back).

## §78 Phase 12 Leftovers (branch `feat/sop-leftovers-p12`; roadmap §78)

- **Approval routes:** Workflow → Approval Routes (HR): New Route, choose the request (Leave, Overtime, Correction,
  Expense), add When conditions and Steps, Save Route; Try a Request shows who would approve. A routed request waits
  for the current step's people: others (and the requester) are refused; HR covering the person can step in (the
  steps say "stepped in"). The employee sees "Step N of M" on their own leave and claim. With no route the old steps
  apply: switch your test routes off afterwards.
- **Restrict access:** on a confidential exit, a discipline case or a confidential grievance, Restrict Access (who may
  see it, a reason). Another HR user then gets "not found" and does not see it in lists or reports (expected).
- **Performance:** Performance → Cycles → Review Templates → Approval Stages. The manager's send goes to the first
  stage; Approve / Send Back (a comment is needed); Version History on a review.
- **Audit chain:** Security Controls → Audit Row Chain → Verify Now.
- **Bank statements:** Payroll → Payouts → Bank Statements: Upload Statement (a bank CSV or Excel, MT940, camt.053);
  entries match payment lines or whole batches; Match to … by hand, Unmatch, Not Payroll. Mark Sent and Upload Bank
  Response say "Download the bank file first" until the file is made (expected).
- **Reports:** Report Builder dataset "Staff movements"; Workforce Reports → Headcount Trend.
- **Campaigns:** Hiring → Campaigns → New Campaign; its page shows spend against budget, sources and hires; Hiring →
  Reports → By Campaign.
- **Live video:** Devices → Face Models → Live Video (Group HR): Through the HRMS / From the Site Gateway / Off. The
  gateway needs a real one at the site (`deploy/mediamtx/`); on 5215 the player cannot connect (expected). Put it
  back to Through the HRMS after testing.
- Browser specs: `frontend/e2e/p12_approval_routes.spec.js`, `p12_case_access.spec.js`, `p12_performance_reports.spec.js`,
  `p12_bank_campaigns.spec.js`, `p12_live_video.spec.js` (each puts back what it changes).

## §79 Phase 13 Jamaica Country Pack (branch `feat/jamaica-pack`; roadmap §79)

Every figure is seeded from public sources and is to be confirmed by the client's adviser; a value that differs from
your own reading of Jamaican law is a question for the owner, not a bug, unless the screen ignores the rule.
- **Company:** Organisation → New Entity → Country Jamaica: JMD, America/Jamaica, Saturday-Sunday; Registrations (TRN
  9 digits, NIS / NHT employer numbers, HEART, Companies Office) and the Jamaica Rules card (statutory rates, PAYE
  thresholds by date, pension plan, minimum wage by date, leave, notice and redundancy tiers, holidays, breach hours).
- **People:** an employee's Statutory Details shows TRN and NIS Number for a Jamaican company, masked with Show
  (logged). Payroll warns when either is missing. A joiner at a Jamaican site gives the bank account (no IFSC / IBAN),
  the TRN and the NIS number on the join link.
- **Payslip:** NIS, NHT, Education Tax and PAYE are deductions; the employer's NIS, NHT, Education Tax and HEART show
  under the employer's contributions; no HRA; amounts in JMD. Pay below the national minimum (J$17,000 a 40-hour week
  from 1 Jul 2026) is warned.
- **Returns:** Compliance → Monthly Files → Jamaica Returns: the S01 for a month (masked IDs on screen, full ones in
  the Excel / CSV download, logged), the S02 for a year, Make P24s (each person finds their own under My Documents).
  Statutory Dues lists the S01, due on the 14th.
- **Holidays:** Attendance → Holidays → Load Jamaican Holidays for a Jamaican site (a second load adds nothing).
  Leave: Leave Types → presets → Maternity Leave (Jamaica): 12 weeks, 8 paid.
- **Exits:** a Jamaican redundancy's F&F has redundancy pay after 104 weeks' service with its working, and notice pay
  by the service table when the notice field is left blank; no gratuity or end-of-service. Letters: the labour notice
  goes to the Ministry of Labour and Social Security; P45 in place of India's leaving tax statement; an NIS
  Contribution Letter on a retirement. Exit Settings → Retirement Age by Gender.
- **Bank file:** Payroll → Payouts: a Jamaican company's bank account takes the bank and branch code (e.g. 077035);
  layouts NCB, JN, Scotiabank and Jamaica ACH; RazorpayX is refused (India only).
- **Privacy:** the breach log names the regulator (Information Commissioner for Jamaica) and the 72-hour report time.
- Browser spec: `frontend/e2e/jamaica_pack.spec.js` (own company, site and people, made inactive afterwards).

## §80 Phase 14 SOP Details (branch `feat/sop-details-p14`; roadmap §80)

The client's Recruitment, Onboarding and Offboarding SOPs, line by line. Settings that differ from the SOP on your
company are a setup question, not a bug (the client's values are listed under Setup in the roadmap's §80).
- **Hiring:** Hiring Settings → Posting Channels (add "Sunday Gleaner", newspaper, 7 days), Follow-Ups (panel reply
  2 days before, candidate 1 day before, form due next day), "Would You Hire?" (Yes / No or four levels), Regret
  Letters (the signatory saves their own drawn signature). A vacancy's Post dialog lists the named channels; each
  post runs its days and has its own apply link. Scheduling inside the notice warns and needs a reason. The rating
  sheet's default is the SOP's 12 traits and bands (sheets already signed keep theirs). A selected applicant: Record
  the Call.
- **Onboarding:** the join link also goes by e-mail (joining date and documents). Disclosures (HR: Disclosures admin
  page; new form from the Related-Party or Connected-Party template; who, when, Ask Now) and My Space → Disclosures
  (the person answers; reminders until done). Only HR with the Disclosures area sees answers (a payroll or assistant
  HR user is refused: expected). Pay Grades → Level; a journey step can be "Grade Level and Above". Assets: Parking
  pass and Workspace categories.
- **Pay:** Compliance → Loans & Deductions: kind Cash Shortage (a note is needed); the monthly inputs sheet has a Cash
  Shortage column.
- **Exits:** Exit Settings → the SOP's exit interview form, the counselling text or file, the pension statement days.
  On an exit: Pension Notice (type, plan), Separation Checklist (the person signs it by e-sign), Fixed Asset Notice,
  E-mail Documents (absconding), Show the Notice (death: feed and e-mail to all staff), Split Among Nominees (death
  F&F). A redundancy has two meetings: HR's can't be set before the manager's (expected). An absence alert needs the
  manager's and the next of kin's confirmation before Start Exit. New default exit steps (badge, toll pass, keys,
  vehicle, uniforms, health card, home security and tracking).
- Browser specs: `frontend/e2e/p14_recruitment.spec.js`, `p14_onboarding.spec.js`, `p14_offboarding.spec.js` (each puts
  back the settings it changes).

## §81 Phase 15 Client Gaps (branch `feat/p15-client-gaps`; roadmap §81)

- **Regret letters signed by someone outside HR:** Hiring Settings → Regret Letters → Signed By now lists everyone.
  The person named gets a notice; in My Profile the card "My Signature for Regret Letters" lets them draw and save it
  (others see no card). Letters then carry their name, title and signature.
- **Calendar:** My Profile → Calendar → My calendar link: a redundancy's meetings show for the person once the invite
  is sent, and for the manager and HR who hold them.
- **My Exit:** the exit's kind (Redundancy, Retirement, …) is in the person's language.
- Browser spec: `frontend/e2e/p15_client_gaps.spec.js` (puts the signatory back).
- Client questions to forward: `docs/client-questions-2026-12-29.md`.

## §82 Phase 16 SOP Settings (branch `feat/p16-sop-settings`; roadmap §82)

- Nothing new on the screens. The command `python backend/scripts/sop_settings.py` (dry run) and `--apply --by
  <full-HR email>` set the client's SOP settings; after it, check: Hiring Settings (advert approval on, 48 hours,
  Yes / No, the two channels), Probation (90 days, reminder 14 days before), Onboarding templates ("Staff (Onboarding
  SOP)"), Exit Settings (65 / 60, the six-section interview form), Disclosures (the related-party form on, the
  connected-party form off). Running it twice changes nothing.
- Disclosures → New Form still offers the two SOP forms (now from the API).

## §83 A Jamaican Company's Year So Far (branch `feat/jamaica-year-so-far`; roadmap §83)

- Payroll → Bulk Import → *Year So Far (Jamaica)* (only with a Jamaican company): download the template, one row per
  person and month the old payroll paid, Check, then Import. A month with an HRMS payslip, a person at an Indian
  company or a later month is refused with the reason on its row; importing a month again updates it.
- Then check: the P45 (an exit's letters) lists those months marked "(earlier payroll)"; Compliance → Monthly Files →
  Jamaica Returns: the S02 and the P24s add them, the S01 of those months stays empty. The India *Year So Far* tab
  works as before.
