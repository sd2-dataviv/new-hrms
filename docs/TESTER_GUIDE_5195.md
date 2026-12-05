# HRMS manual testing guide (test site 5195)

This guide is for the testers. It covers how to open the test site, which account to use, what to test, and how to report a bug.

## 1. Opening the site

- Address: **http://192.168.0.134:5195**. It works only from the office Wi-Fi/LAN.
- Browser: Chrome or Edge, desktop and phone. Test the phone in portrait too.
- Language: the selector at the top switches between English, Hindi (हिन्दी) and Arabic (العربية). Arabic must read right to left.
- This is a test site with a demo company called **Shreeji**. Its data is made up.

**Know before you start**
- **Nothing real is sent.** WhatsApp, SMS and email are in test mode. Messages only appear inside the app (Messaging → Self-service → conversations).
- **The site restarts sometimes** for new versions, for a minute or two. If a page stops loading, wait and refresh.
- **Uploaded files vanish** when the site is rebuilt. Documents can then show "The file is missing". That is expected here, not a bug.
- **Other people test at the same time.** Automated tests also create records named "E2E …", "LX …" or "test". Leave those records alone.

## 2. Accounts

Each tester gets their own account. The HR lead hands out the sign-in details separately; they are not written in this guide.

| Role | Use it for |
|---|---|
| Employee | Gate pass request, leave request, punch, My documents, payslip, WhatsApp chat |
| Manager | Approving the team's gate passes, leave and comp-off; being the host for visitors |
| HR | Gate desk, gate staff, records and reports, leave approvals, Messaging, documents check |

**2-step sign-in (HR accounts):** HR accounts must turn on 2-step within 7 days of their first sign-in.
1. Go to **Sign-in security**.
2. Choose the **authenticator app** and scan the QR code with Google Authenticator or Microsoft Authenticator on your own phone.
3. From then on, sign in with your password and the 6-digit code from the app.

Keep the recovery codes the app shows. **Do not choose the SMS or WhatsApp code**: no code is sent on this site.

## 3. What to test

Tick each step. If a step fails, report a bug (section 4). Then carry on.

### A. Gate pass: going out during the shift (Gate pass page)
1. Employee: open **Gate pass** and choose **Personal work**. Fill in a time out and a time back later today, and a reason. Then send.
   - Expected: the pass shows "Waiting for approval".
   - Expected: the line "Short-leave hours this month" is shown.
2. Try wrong inputs and check that each one shows a clear error:
   - a time back before the time out
   - more than 8 hours
   - a day in the past
   - a second pass on the same day
3. Manager: open **Gate pass → To approve** and approve it. The employee sees "Approved: show it at the gate".
4. Repeat steps 1–3 and **Reject** with a note. The employee sees "Not approved" and the note.
5. HR, on the **Gate desk** with the right site chosen: press **Out** for the approved pass, then **In**.
   - Expected: "Inside now" changes as you do.
   - Expected: the minutes out are shown.
6. Personal time adds to the short-leave hours. Company work and medical passes do not.
7. Cancel a pass while it is still waiting.

### B. Visitors
1. Employee: **Gate pass → My visitors → Invite a visitor** (name, phone, day). Expected: a 6-digit gate code is shown.
2. HR, on the Gate desk: type the code and press **Check**. Expected: the visitor appears.
3. Tick the safety brief, give a badge number, then let the visitor **In**, then **Out**.
4. HR, on the Gate desk: register a walk-in visitor with a photo, ID type and last 4 digits, and choose the person they are meeting.
   - Expected: the host sees "At the gate: waiting for you" and can **Allow** or **Not now**.
   - Expected: the desk shows the answer.
5. Check that **In** stays disabled until the safety brief is ticked.

### C. Material gate pass
1. Employee: **Gate pass → Material**. Create a **Returnable** pass with two items and a back-by date, then send it for approval.
2. Manager: approve it.
3. HR desk: mark it **Out**. Then mark part of it back (Part back), then the rest (All back).
4. Create a **Not returnable** pass. It closes as soon as it goes out.

### D. HR gate tools
1. **Gate pass → Staff:** make an employee a gate guard for a site. That employee should now see **Gate desk** in the menu.
2. **Gate pass → Records:** check the passes, visitors and material lists, and the month report.

### E. WhatsApp self-service: photos and files (HR: Messaging → Self-service → "Try it as a worker")
1. Choose an employee and type `hi`. Expected: a menu comes back. It includes "Gate pass" and "Waiting for you" for managers.
2. Gate pass by chat: choose Gate pass, give times such as `2-4 pm`, then a reason. Expected: the request appears on the Gate pass page.
3. Use **Attach** to send a photo of an ID (any sample picture is fine).
   - Choose "My documents" and the document type.
   - Expected: it appears in the employee's **My documents** as waiting for HR's check.
4. Send a photo of a bill. Expected: it becomes an expense claim line.
5. Send any file "to HR". Expected: a help ticket with the file.
6. Repeat a few steps in Hindi and Arabic, for example by typing `नमस्ते` or `مرحبا`.

### F. Leaves page (now in Hindi and Arabic too)
1. **My Balance:** the cards show days left, days used and carried days.
2. **Request Leave:** try full day, half day (first or second half) and short leave in hours. Try wrong dates, such as the end before the start.
3. **My History:** the status and the reject reason are shown.
4. Manager or HR: under **Pending Approvals**, approve one request and reject one with a reason.
5. **Comp-off:** claim a worked holiday or weekly off if one is listed. The manager approves it.
6. Switch to Hindi and Arabic and repeat a few steps. **No English should be left** apart from names and what people typed.

### G. Hindi and Arabic everywhere
Switch the language and walk through these pages:
- Dashboard
- Punch
- Leaves
- Gate pass
- My documents
- Help
- Payslip
- Gate desk (HR)

For each page, report:
- English text left over (apart from names, emails and typed data)
- words that are hard to understand or sound strange
- text that is cut off or overlapping
- Arabic text in the wrong direction, such as numbers and units the wrong way round

### H. Face check-in (HR: Camera log)
The cameras on this site are simulated, so testers cannot trigger a face check-in by hand.
- Check that the **Camera log** and the attendance pages open and read sensibly.
- Each sighting should appear **once**. A double check-in was fixed recently. If you see the same person at the same second twice, report it.

## 4. Reporting a bug

Write one bug per report, with:
1. **Title:** what is wrong, in one line.
2. **Where:** the page address (URL), your role and account, and the language.
3. **Steps:** numbered, from the start.
4. **Expected** and **what happened**.
5. **Screenshot or screen recording**, and the time it happened. The time helps us find it in the logs.
6. **Device:** desktop or phone, and the browser.

Never put passwords or 2-step codes in a bug report.
