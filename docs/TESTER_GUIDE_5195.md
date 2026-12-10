# HRMS tester guide and KT (test site 5195)

This guide is for testers who are new to the HRMS. It explains what the product does, how to open the test site, which accounts to use, what every menu page is for, what to test step by step, and how to report a bug.

**Your first days**
- **Day 1:** read sections 1 to 4. Sign in with each of your accounts and open every page in your menu. Each page should open without an error, in English and in Hindi. Report anything broken.
- **Days 2 and 3:** work through the P1 checklist (section 5), the everyday work.
- **After that:** the P2 checklist (section 6), then languages, phone and layout (section 7).

Tick each step as you go. If a step fails, report a bug (section 8), then carry on with the next step.

## 1. Opening the site

- Address: **https://hrms-qa.instavivai.com**. It works from anywhere, on a computer or a phone.
- First, Cloudflare asks for your email. Type the email HR registered for you and press **Send login code**, then type the code from your inbox. This works only for emails HR has added. This step lasts 24 hours, then it asks again.
- Then the HRMS sign-in page opens. Sign in with your HRMS account (section 3).
- If the app suddenly shows errors after a day, the Cloudflare step has ended: reload the page and type a new code. That is not a bug.
- On a phone, allow the camera and location when the Punch page asks. To test the app as installed: Chrome menu → **Install app** (Android), or Safari → Share → **Add to Home Screen** (iPhone).
- Browser: Chrome or Edge on a computer, Chrome or Safari on a phone. Test the phone in portrait too.

## 2. The product in five minutes

**What it is.** An HR system for companies with offices and factories in India and the Gulf (UAE, Saudi, Qatar, Kuwait, Oman, Bahrain). It covers a person's whole time at the company: hiring, joining, attendance, leave, pay, performance and leaving. It also covers each country's labour-law work: PF/ESI, minimum wages, overtime, gratuity, WPS and contract labour.

**Three roles.** What you see depends on your role:
- **Employee:** only their own things: punch, attendance, leave, payslips, expenses, documents, help.
- **Manager:** the same, plus their team: approve leave, overtime, attendance corrections, expenses and gate passes; see team reports.
- **HR:** the whole company. An HR account can be limited to some areas (for example, payroll only) by a role made on **Roles and access**.

**Inbox.** Everything waiting for you (approvals, tasks, alerts) is listed in **Inbox**. Most flows end up there for the manager or HR.

**Attendance.** CCTV face cameras are the main source. Phone punch (face plus location), kiosks and fingerprint devices also feed it.

**The demo company.** The company on this site is **Shreeji**. Its data is made up.
- Entities: **Shreeji India** (INR), **Shreeji UAE** (AED) and **Nexora IT** (INR).
- Sites: **Pune Plant**, **Hyderabad Office**, **Bengaluru Office** and **Dubai Branch**.
- About 70 demo people, with their attendance from 1 October. The site was set up fresh for round 3 on 10 December 2026.

**Only people use this site.** Automated tests run on a separate copy, so everything here was made by the demo setup or by testers.

**Languages.** English, Hindi (हिन्दी) and Arabic (العربية) are complete; Arabic reads right to left. Other Indian languages are in beta. The selector is at the top of each page.

**What is not real on this site**
- **Nothing is sent outside.** WhatsApp, SMS and email are in test mode. HR sees the messages on the **Messaging** page. Codes for candidates and outside people (job applications, offer letters, pre-boarding) can be read there; staff sign-in codes are hidden.
- **Cameras and face match are simulated.** You cannot trigger a camera check-in by hand. The face check on Punch uses a test model that does not really recognise faces.
- **Outside services are in test mode:** Razorpay payments, Xero, ClearTax and bank files.
- **Uploaded files stay** when the site is updated. A "The file is missing" message is a bug: report it.
- **The site restarts sometimes** for new versions, for a minute or two. If a page stops loading, wait and refresh.
- **Not on this site:** the Android app. Use the web app, or install it from the browser as above.

## 3. Accounts

Each tester gets their own accounts. The HR lead hands out the sign-in details separately; they are not written in this guide. At the first sign-in you set your own password.

Many flows pass from one role to the next, so each tester has a **set of three linked accounts** (Tester 1 Employee, Tester 1 Manager, Tester 1 HR, and so on, at Pune Plant):

| Account | Use it for |
|---|---|
| Employee (reports to your manager account) | Punch, attendance corrections, leave, gate pass, expenses, payslip, My documents, help tickets, surveys and learning |
| Manager (the employee's manager) | Approving the team's leave, corrections, overtime, expenses and gate passes; reviews; team reports |
| HR | Everything on the HR side: employees, shifts, payroll, joiners, exits, compliance, reports, settings |

**Signing in:** use your email (or employee code) and password. Do not use **Code on my phone**: no code is sent on this site.

**2-step sign-in (HR accounts must turn it on within 7 days):**
1. Open **Sign-in security**. Under **Authenticator app**, click **Set up two-step sign-in**.
2. Scan the QR code with Google Authenticator or Microsoft Authenticator on your own phone. Type the 6-digit code from the app and click **Turn on and sign in**.
3. Save the 10 recovery codes (**Download** or **Copy all**), tick **I have saved these codes**, click **Done**.
4. From then on: password, then the 6-digit code from the app, then **Verify and sign in**.

**Flows that change an account:** do them on a new test employee you make yourself on **Employees**, never on your own accounts. These are exits ("End access now" locks the person out), roles and HR access, and deactivating someone.

## 4. Module map

What each page in the left menu is for, and who sees it. HR accounts limited by a role see fewer pages.

**Overview**

| Page | Who | What it is for |
|---|---|---|
| Inbox | Everyone | Everything waiting for you: approvals, tasks, alerts |
| Dashboard | Everyone | Your day; managers and HR also see team and company figures |
| Feed | Everyone | Company posts, birthdays, awards |
| Factory dashboard | Manager, HR | Live headcount by plant and line |
| AI Assistant | HR | Ask questions about HR data in plain words |

**People**

| Page | Who | What it is for |
|---|---|---|
| Employees | HR | Add, edit and import people; pay, site, manager, HR access |
| Hiring | Manager, HR | Vacancies, applicants, interviews, selection |
| Manpower plan | HR | Planned headcount against actual |
| Jobs & referrals | Everyone | Open jobs inside the company; refer someone |
| Joiners | HR | From offer letter to the first day (pre-boarding) |
| Face Attendance | HR | Face model link and enrolled faces |
| AI review write-up | HR | AI draft of a performance review text |
| My profile | Everyone | Your details, change requests, phone notifications |
| Sign-in security | Everyone | 2-step sign-in and where you are signed in |
| Privacy | Everyone | Your consents; download your data |
| Directory, Org chart | Everyone | Find people; who reports to whom |
| Profile changes | HR | Approve details people asked to change |
| Job changes | Manager, HR | Promotions, transfers, new designations |
| Pay grades, Salary structures, Salary benchmarks | Pay HR | Pay bands, salary components, market pay |
| Pay revisions | Manager, HR | Salary raises |
| Performance, OKRs, Feedback, 1:1s | Everyone | Reviews, goals, feedback, manager meetings |
| My interviews | Interviewers | Interviews you take; scorecards |
| Awards, Surveys, Learning | Everyone | Nominations, surveys, courses with quizzes |
| Survey admin, Learning admin | HR | Make surveys and courses; assign them |
| Access review | Manager, HR | Confirm who should keep which access |

**Workforce, pay and documents**

| Page | Who | What it is for |
|---|---|---|
| Punch | Everyone | Punch in and out with face and location |
| Attendance | Everyone | Days, late marks, corrections, overtime requests; managers and HR see the team |
| Shifts | HR | Shift times and rosters |
| Timesheets | Manager, HR | Corrections, sign-off, exceptions |
| Workflow | Manager, HR | Approval steps and rules |
| Journeys | Everyone | Your joining and leaving task lists |
| Probation, Interns, Exits | Manager, HR | Probation reviews, internships, people leaving |
| Organisation | HR | Entities, sites, departments, holidays, settings |
| Devices | HR | Cameras, kiosks, fingerprint devices |
| Messaging | HR | WhatsApp/SMS/email templates, the message log, the WhatsApp self-service bot |
| Integrations, Single sign-on | HR | Accounting, bank and tax tools; company sign-in |
| Roles and access | Full HR | Custom HR roles |
| Security controls, Privacy (HR) | Full HR, auditors | ISO/SOC security checks and registers; consent and data requests |
| Agencies | HR | Manpower agencies and contractors |
| Compliance | Manager, HR | Overtime, monthly statutory files, minimum wages, PT & LWF, loans and fines, bonus, full & final |
| Contract labour | HR | Contractor licences, work orders, the register of contract workers |
| Shop floor | Manager, HR | Production lines and piece rate |
| Leaves | Everyone | Balances, requests, approvals, comp-off |
| Payroll | Everyone | Your payslips; HR runs the monthly payroll |
| Expenses | Everyone | Expense claims and travel requests |
| My assets, Assets | Everyone; Manager, HR | What you hold; the company's asset register |
| Gate pass, Gate desk | Everyone; guards, HR | Passes to go out, visitors, material passes; the guard's desk |
| Field staff | Manager, HR | Field visits and live GPS |
| My documents, Check documents | Everyone; HR | Your ID papers, policies, letters, e-sign; HR checks uploads |
| My tax, Income tax | Everyone (India); Pay HR | Tax declarations; TDS work |
| My benefits | Everyone | Group insurance |
| Help, Helpdesk | Everyone; Manager, HR | Help articles and tickets; answering tickets |
| Documents, Agreements, HR Policies | Everyone; HR; Everyone | Company documents; e-sign requests; policies |

**Insights**

| Page | Who | What it is for |
|---|---|---|
| Analytics, Reports, Attrition | HR | Company figures and standard reports |
| Report builder | HR (managers: reports shared with them) | Report library; make your own reports |
| AI Insights | HR | AI notes on trends |
| Audit Logs | HR | Who changed what, and when |

## 5. P1 checklist: the everyday work

### P1.1 Sign-in security (any account)
1. Turn on 2-step as in section 3. Expected: the card shows **On since <date>** and "10 of 10 recovery codes left".
2. Sign out and sign in again with the code from the app.
3. On **Sign-in security**, **Where you're signed in** marks the current session **This device**. **Sign out** on another row removes it.
- A wrong code shows "That code is not right. Try the newest code from the app."
- 5 wrong passwords show "Too many wrong tries. This account is locked for 15 more minutes." Try this on a test employee, not your own account.

### P1.2 Punch in and out (Employee, Punch)
1. Open **Punch** and allow the camera and location. Expected: your shift today ("Your shift today: …"), your site and distance, and "You are punched out".
2. Click **Punch in**. Expected: "Punch in at HH:MM" and "You are punched in since HH:MM".
3. Click **Start break**, then **End break**. Then **Punch out**. Expected: the timeline lists all four, each tagged **At site**.
4. HR, **Attendance**: the row shows the check-in and check-out. The "N punches" link opens the list.
- Away from the site: a strict site refuses ("…punches must be made within 200 m"); a lenient site records it as **Flagged**.
- Offline (turn off the phone's data): the punch is "saved on this phone" and "Waiting to send". Back online: "Your offline punch was sent".

### P1.3 Attendance correction (Employee, then Manager)
1. Employee, **Attendance**: pick a day, click **Request a correction** on your row. Enter times (HH:MM) and **Why are the times wrong?**, click **Send request**. Expected: "Correction requested. Your manager has been told."; **My correction requests** shows **pending**.
2. Manager, **Timesheets → Corrections**: the card shows "Recorded:" and "Asked for:". Click **Approve** (or **Reject** with a note).
3. Employee reloads: the new times show; the request is **approved**.
4. Manager or HR, **Timesheets → Sign-off**: tick a person, click **Sign off 1**. Expected: "Signed off 1 timesheet".
- An employee has no **Timesheets** page in the menu.

### P1.4 Shifts (HR)
1. **Shifts → Shifts & policies → New shift**. Fill **Shift name**, **Starts**, **Ends**, **Grace (minutes)**, lunch times and **Weekly offs**. Click **Create shift**. Expected: "Shift created".
2. **Roster** tab: tick a person, **Assign shift**, set **From**, click **Assign to 1**. Expected: "1 person on <shift>".
3. On **Attendance**, a check-in after the start plus grace shows **Late**.
- Lunch outside the shift: "Lunch … must be within the shift". Assign with nobody ticked: "Select at least one person".

### P1.5 Adding employees (HR, Employees)
1. Click **Create user**. Fill **Full name**, **Work email**, the password choice (**Generate** fills one), the role, **Employee code**, **Department**, **Designation**, **Reports to**, **Office location** and **Joining day**. Click **Create user**. Expected: "<name> can now sign in".
2. **Bulk import → Download template**. Fill a few rows, upload, click **Check file**. Expected: a summary, row errors and a preview.
3. Click **Import N rows**. Expected: **Import finished** with Added / Updated / Skipped counts.
4. The new person signs in. Expected: **Set your own password** before anything else.
- Rows with a bad email or a non-number salary are listed as errors and skipped.

### P1.6 Leaves (Employee, then Manager)
1. **My Balance:** the cards show days left, days used and carried days.
2. **Request Leave:** try full day, half day (first or second half) and short leave in hours.
3. **My History:** the status and the reject reason are shown.
4. Manager or HR, **Pending Approvals**: approve one request and reject one with a reason.
5. **Comp-off:** claim a worked holiday or weekly off if one is listed; the manager approves it.
- Wrong dates (the end before the start) show a clear error.

### P1.7 Payroll (HR, then Employee)
1. **Payroll → One employee:** pick the person, month and year. Under **This month's inputs**, add a Bonus. Click **Compute Payroll**. Expected: the salary breakdown, paid days, late-day cuts and "Draft: finalise it on Run payroll".
2. **Monthly inputs:** **Download sheet**, fill it, upload it, click **Apply**. Expected: "Saved: N row(s)…".
3. **Run payroll:** choose the month and **Who** (everyone, an entity or a site), click **Run payroll**. Expected: progress, then **Done**.
4. Click **Finalise all OK (N)**. Expected: "N payslip(s) final"; rows show **Final**.
5. Employee, **Payroll**: net pay, earnings, deductions, paid days and **Download PDF**. Before HR finalises: "No payslip yet…".
- A person with no attendance shows **Failed** with "No attendance".
- **Compliance → Dues & challans** (pay HR) lists the PF, ESI and other dues the payroll made.

### P1.8 Expenses (Employee, Manager, HR)
1. Employee: **New claim**, fill **Name of the claim**, **Start the claim**. Then **Add an expense** (date, category, what for, amount), **Add the expense**. Attach the bill (**Photo or PDF**).
2. **Send for approval → Yes, send it**. Expected: **With the manager**.
3. Manager: **Inbox → Expenses → Approve**. Expected: **With HR / Finance**.
4. HR: open the claim. To cut a line, type the lower amount and **Why less**. Click **Approve ₹…**. Expected: **Approved**; it appears on **To pay**.
5. Travel: employee **Request travel** (from, to, days, purpose, cost, advance), **Send the request**. After approvals, HR **Advance paid**. The employee then uses **New claim for this trip**.
- A future date: "The date can't be in the future". A cut without a reason: "Say why the amount is cut".

### P1.9 Gate pass: going out during the shift (Employee, Manager, HR)
1. Employee: open **Gate pass** and choose **Personal work**. Fill in a time out and a time back later today, and a reason, then send. Expected: "Waiting for approval" and the line "Short-leave hours this month".
2. Manager: **Gate pass → To approve**, approve it. The employee sees "Approved: show it at the gate".
3. Repeat and **Reject** with a note. The employee sees "Not approved" and the note.
4. HR, on the **Gate desk** with the right site chosen: press **Out**, then **In**. Expected: "Inside now" changes and the minutes out are shown.
5. Personal time adds to the short-leave hours; company work and medical passes do not. Cancel a pass while it is still waiting.
- Each of these must show a clear error: a time back before the time out, more than 8 hours, a day in the past, a second pass on the same day.

### P1.10 Help desk (Employee, then HR)
1. Employee: **Help → Raise a ticket**, pick a category, fill **In a few words** and the details, **Next: the details**, attach a photo, **Raise the ticket**. Expected: status **Open**.
2. HR, **Helpdesk**: add an internal note (tick **Internal note (the person doesn't see it)**), then reply, then **Mark solved**.
3. Employee: sees the reply but not the note; gives stars and **Save the rating**. Expected: **Closed**.
- **Save the rating** with no stars: "Choose 1 to 5".

## 6. P2 checklist: more modules

### P2.1 Joiners: offer to first day (HR, plus the candidate on a phone)
1. **Joiners → Add a joiner** (name, mobile, site, job, pay, joining day), **Add joiner**.
2. **Make offer → Preview letter → Send to <name>**. Read the candidate's code and link on **Messaging**.
3. Candidate (private window): open the link, enter the code, sign and **Accept offer**. HR sees **Accepted** and **Download signed letter**.
4. Candidate fills the pre-boarding form (details, bank, IDs, nominees, documents, face photos), **Send to HR**.
5. HR: **Mark as checked** on each section, background check **Clear**, **Send appointment letter**; both sign; **Hire now**. Expected: "<name> is hired (<code>)".
- **Hire now** stays disabled while "Still to do before Day 1:" lists items.

### P2.2 Exits and full & final (Employee, Manager, HR); use a test employee
1. Employee: **Leaving the company?** (sidebar link), reason and last day, **Yes, send my resignation**. Fill the exit interview.
2. Manager: **Inbox → Exits → Acknowledge**.
3. HR, **Exits**: set the last working day; for short notice choose **Waive them** or **Recover them in F&F (a buyout)**; **Approve**.
4. **Make the F&F** (expected: "Total payable: …"), **Make relieving and experience letters**, **End access now**.
5. The person signs in again: only the alumni page, with payslips and letters.

### P2.3 Hiring (HR, candidate, interviewer)
1. **Hiring → Vacancies → New vacancy** (site, designation, title, openings, pay range, questions, rounds), **Save**, then **Open**.
2. **Where it is posted → Post** on WhatsApp → **Kit**: copy the **Tracked apply link**.
3. Candidate (private window): apply with name and mobile, the code from **Messaging**, a resume, the consent tick, **Send my application**. Expected: "Application sent".
4. HR: the applicant's resume is read by AI (can take a minute). **Move…** to another stage.
5. **Interviews → Open times → Make the times**; **Send booking link**; the candidate books a time.
6. Interviewer, **My interviews → Scorecard → Submit**. HR: **Select…** with a joining date. Expected: the joiner record is ready.
- Applying without the consent tick shows "Please tick the box to agree…".

### P2.4 Performance and OKRs
1. HR, **Performance → Cycles → New cycle** (name, forms, due dates), **Save draft**, choose departments, **Launch**.
2. Employee: **Performance → Mine**, rate each line, **Send to manager**.
3. Manager: **My team**, rate, comment, **Proposed rating**, **Potential**, **Send review**.
4. HR: **Calibration → Change** (a reason is needed), then **Release ratings**. Employee sees the rating and clicks **Acknowledge**.
5. **OKRs → New objective** with a key result; **Check in** progress with **At risk**. The manager sees it on **My team**.

### P2.5 Assets (HR, Employee)
1. **Assets → Add asset** (kind, model, serial), **Add to the register**. **Hand over** to a person.
2. Employee, **My assets**: **I have received it**.
3. HR: **Take back** as Damaged to repair (a note is needed). Expected: In repair.
- The same serial twice shows an error.

### P2.6 E-sign (HR, Employee)
1. **Agreements → New request**, pick a starter template (NDA), fill the fields, choose the employee and an HR signer, **Send to sign**.
2. Employee: **My documents → To sign → Read and sign**: draw, type the name, tick, **Sign**.
3. HR signs. Expected: Completed; the signed PDF opens.
- **Sign** stays disabled ("Still needed: …") until all three are done.

### P2.7 Compliance (Employee, Manager, HR)
1. Employee: **Attendance → Request overtime** (date, hours, why). Manager: **Compliance → Overtime → Approve**.
2. HR, **Compliance**: add a minimum wage; add a fine under **Loans & deductions** (a reason is needed); download the registers on **Monthly files**; look at **PT & LWF** by state; **Full & final → Work it out**.

### P2.8 Contract labour (HR)
Set up first: a contractor on **Agencies**, and a contract worker on **Employees** with that contractor and a site.
1. **Contract labour → Contractors & sites**: the contractor shows "No licence". Click **Licence**, fill the licence number, most workers, dates and state, **Save**. Expected: "Licence saved"; near the end date it shows "Ending soon".
2. Type the site's registration number and click away. Expected: "<site> saved".
3. **Work orders → New work order** (contractor, site, number, most workers, start, nature of work), **Save**. Expected: Running.
4. **Workers**: the row shows "N missing". Edit: work order, father's/spouse's name, relation, Aadhaar last 4, address; **Save**.
5. Click the card icon: the employment card PDF downloads (English or Hindi).
6. **Alerts → Check now**: the licence alert shows.
7. The contract worker: **My documents → Employment card → Download card**.
- Ticking **A core activity of the establishment** needs a reason of at least 10 characters.

### P2.9 Reports (HR, Manager)
1. **Report builder**: search the library, star a report, open it, fill the month, **Show**, then **Excel**.
2. Open the template **Headcount by department and site**, name it, **Save report**, share it with a manager, **Pin to dashboard**.
3. Manager: no **New report** button; the shared report shows only their team.

### P2.10 Roles and access (full HR); use a test HR account
1. **Roles and access → New role**: set **View** for Employees, **Create role**.
2. On **Employees**, give a test HR person **HR access → Custom roles →** the new role.
3. Sign in as that person: **Employees** is in the menu; **Compliance**, **Income tax** and **Roles and access** are not; changes are refused.

### P2.11 Field staff and GPS (HR, Manager, Employee on a phone)
1. HR, **Field staff**: find the person, **Turn on field visits**.
2. Employee on a phone: **Punch in**, open **Field visits**, agree to location, **Start visit** at a new place, later **End visit**.
3. Manager: **Live** map, **Alerts** (**OK, seen**), the day replay; HR: **Day map**.
- In a browser the phone must stay on (background GPS needs the Android app, not on this site).

### P2.12 Learning and surveys
1. HR, **Learning admin → New course** with a text item and two quiz questions, **Save the course**; assign it to a person.
2. Employee, **Learning**: a wrong answer gives **Try again (2 left)**; a right one gives "You passed…" and a certificate.
3. HR, **Survey admin → New survey → Monthly pulse**, **Save draft**, **Open**. Employee answers it. HR sees results; with fewer than 5 answers it says so and shows no names.

### P2.13 Security controls (full HR)
1. **Security controls → Record now**. Expected: "Recorded <date>".
2. **Registers → Vendors → Add** a vendor that gets data. Expected: "Shares data without a DPA".
3. **Actions → Add**, then set it to Done (a note on how is needed).

### P2.14 Visitors and material passes
1. Employee: **Gate pass → My visitors → Invite a visitor** (name, phone, day). Expected: a 6-digit gate code.
2. HR, **Gate desk**: type the code, **Check**, tick the safety brief, give a badge number, **In**, then **Out**. **In** stays disabled until the safety brief is ticked.
3. HR desk: register a walk-in visitor with a photo, ID type and last 4 digits, and the person they meet. The host sees "At the gate: waiting for you" and can **Allow** or **Not now**.
4. Employee: **Gate pass → Material**, a **Returnable** pass with two items and a back-by date. Manager approves; HR desk marks **Out**, then part back, then all back. A **Not returnable** pass closes when it goes out.
5. HR: **Gate pass → Staff** makes an employee a gate guard (they now see **Gate desk**); **Gate pass → Records** shows the lists and the month report.

### P2.15 WhatsApp self-service (HR: Messaging → Self-service → "Try it as a worker")
1. Choose an employee and type `hi`. Expected: a menu, with "Gate pass" (and "Waiting for you" for managers).
2. Ask for a gate pass by chat (`2-4 pm`, then a reason). It appears on the Gate pass page.
3. **Attach** a photo of an ID → "My documents". It appears in the employee's **My documents** waiting for HR's check.
4. Send a photo of a bill: it becomes an expense line. Send a file "to HR": it becomes a help ticket.
5. Repeat in Hindi and Arabic (type `नमस्ते` or `مرحبا`).

## 7. Languages, phone and layout

**Hindi and Arabic.** Switch the language and walk through Dashboard, Punch, Leaves, Gate pass, My documents, Help, Payroll (payslip) and Gate desk (HR). For each page, report:
- English text left over (apart from names, emails and typed data)
- words that are hard to understand or sound strange
- text that is cut off or overlapping
- Arabic text in the wrong direction, such as numbers and units the wrong way round

**Phone.** Do P1.2 (Punch), P1.6 (Leaves), P1.8 (Expenses, with a camera photo of a bill) and My documents on a phone, in portrait. Also install the app (section 1) and check it opens on Punch.

**Camera log (HR).** Cameras are simulated here. Check that **Camera log** and the attendance pages open and read sensibly. Each sighting should appear once: if you see the same person at the same second twice, report it.

## 8. Reporting a bug

Write one bug per report, with:
1. **Title:** what is wrong, in one line.
2. **Where:** the page address (URL), your role and account, and the language.
3. **Steps:** numbered, from the start.
4. **Expected** and **what happened**.
5. **Screenshot or screen recording**, and the time it happened. The time helps us find it in the logs.
6. **Device:** desktop or phone, and the browser.
7. **How bad:** Blocker (you cannot go on), Major (wrong result: pay, dates, access), Minor (works, but looks or reads wrong).

Never put passwords or 2-step codes in a bug report.
