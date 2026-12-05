# HRMS → Truein-style attendance: master plan and checklists

The client wants the HRMS to have **Truein's features** (truein.com), not its look. The mobile app
is an **installable web app (PWA)**, not a native app.

**How each phase runs:** Claude plans the phase and you approve the plan. Claude builds it, and it
passes these automated checks:
- unit tests
- integration tests on the test stack (both portal modes)
- AI tests
- Playwright browser tests
- a Claude in Chrome walkthrough

Then **you** test it by hand with the checklist below. The next phase starts only after your OK.

**Test stack (disposable, separate from real data):** `docker compose -f docker-compose.e2e.yml up -d --build`

| | Address |
|---|---|
| Web app | http://localhost:5185 |
| API (all roles) | http://localhost:8031 |
| API (HR-only portal) | http://localhost:8032 |
| Face-model stub | http://localhost:9031 |

**Demo logins** (or use the **Use** buttons on the login page):

| Who | Email | Password |
|---|---|---|
| HR Head | admin@company.com | admin123 |
| Manager (Alice's and Bob's) | carol@company.com | employee123 |
| Employee | alice@company.com | employee123 |
| Employee | bob@company.com | employee123 |

Nothing is deployed to hrms.instaviv.in without your agreement.

---

## Status

| Phase | What it covers | Automated checks | Your manual test |
|---|---|---|---|
| 0 | Test stack, Playwright, face-model stub | ✅ | not needed |
| 1 | Shifts, attendance rules, roster | ✅ | ✅ approved |
| 2 | Mobile app (PWA), GPS geofencing, multiple punches and breaks | ✅ | ✅ approved |
| 3 | Correction requests, timesheet sign-off, AI TimeGuard | ✅ | ✅ approved (11 Nov) |
| Change | Ollama replaces Groq; model chosen at runtime | ✅ | ✅ approved (11 Nov) |
| 4 | Offline punching, shared tablet kiosk, liveness | ✅ | ✅ approved (11 Nov) |
| Fix | Payroll counts punched hours (no desktop agent needed) | ✅ | ✅ approved (12 Nov) |
| Change | Monthly pay by day, 3 late days allowed then 2 h less each, half-day leave | ✅ | ✅ approved (12 Nov) |
| Fix | TimeGuard AI summary speed; repeated lateness from the 4th late day | ✅ | ✅ approved (12 Nov) |
| 5 | Leave extras, contractors, scheduled reports | ✅ | ✅ approved (12 Nov) |
| 6 | Factories, India and the Gulf (entities, compliance, UAE and Saudi payroll) | ✅ 6A, 6B, 6C | ✅ approved (12 Nov) |
| Run payroll | Payroll for everyone, draft → final, monthly auto-run | ✅ | ✅ approved (12 Nov) |
| 7A | Attendance devices, CCTV (IP cameras) first, ZKTeco / eSSL | ✅ | ✅ approved (12 Nov) |
| 7C | Hindi and Arabic on the workers' screens | ✅ | ✅ approved (12 Nov) |
| 7B | WhatsApp / SMS to employees (test mode) | ✅ | ✅ approved (12 Nov) |
| 7D | Shop floor: piece rates, skills and staffing, canteen, safety | ✅ | ✅ OK (12 Nov) |
| 6D | Qatar, Kuwait, Oman and Bahrain payroll | ✅ | ✅ approved (12 Nov) |
| 8A | Go-live: bulk registration, employee-code login, opening balances, bulk face photos | ✅ | ✅ approved (13 Nov) |
| 8B, 8C | Integrations (Tally / GL, API keys, webhooks); factory dashboard | ✅ | ✅ approved (13 Nov) |
| 8D | ERP writes (employees, punches, leave requests), 14 webhook events, Tally cost centres, actual overtime cost | ✅ | ✅ approved (13 Nov) |
| 9 | Go-live items with researched data and simulators: 2026 rates, WPS layouts, WhatsApp / Twilio mocks, Hindi / Arabic PDF, ZKTeco and CCTV simulators | ✅ | ✅ approved (13 Nov) |

**Latest automated results (13 Nov, Phase 9; on the second test stack, 5195 / 8041):**

| Suite | Result |
|---|---|
| Unit | 379 passed (10 new: rates, PDF shaping, WPS layouts) |
| Integration (all roles) | 414 passed (5 new: the machine and camera simulators, WhatsApp / Twilio mocks, PDF) |
| HR-only portal | 31 passed |
| Playwright | 82 passed |

- The migration (`f4a5b6c7d8e0`: 4 rate rows, 14 minimum-wage rows) downgrades and upgrades cleanly.
- **Fixed while testing:**
  - The rates migration missed `created_at`.
  - The *test* WhatsApp message had no template name.
  - Saving Twilio Content SIDs failed (500).
  - Three tests expected the old figures or line ends (Oman 3 → 5 insurance lines, Qatar SIF CRLF, `000001`).

**Earlier results (13 Nov, Phase 8 D; on the second test stack, 5195 / 8041):**

| Suite | Result |
|---|---|
| Unit | 369 passed |
| Integration (all roles) | 409 passed (5 new) |
| HR-only portal | 31 passed |
| Playwright | 82 passed (1 new) |

- 8D adds no database change. The latest migration downgrades and upgrades cleanly.

**Earlier results (13 Nov, Phases 8 B and 8 C; on the second test stack, 5195 / 8041):**

| Suite | Result |
|---|---|
| Unit | 367 passed (6 new) |
| Integration (all roles) | 404 passed (4 new) |
| HR-only portal | 31 passed (1 new) |
| Playwright | 81 passed (5 new) |

- The migration downgrades and upgrades cleanly.
- Claude in Chrome: the Factory dashboard and Integrations pages load with live data, with no console errors.
- The 2,000-row bulk-import test now allows 240 s, because a busy machine made it slow.

**Earlier results (12 Nov, Phase 8 A):**

| Suite | Result |
|---|---|
| Unit | 361 passed (8 new, including 2,000 rows in about 15 s) |
| Integration (all roles) | 400 passed (6 new) |
| HR-only portal | 30 passed (1 new) |
| Playwright | 76 passed (3 new) |

- The migration downgrades and upgrades cleanly.
- Claude in Chrome: checked a file with 1 bad row (4 problems named by column), imported 2 rows, and confirmed the list shows the code and "No email" and never the internal id. No console errors.
- **Fixed while testing:**
  - A file of changes to employees (no *Name* column) was refused. Now only the *Employee code* column is required in the header.
  - The PAN / IFSC / IBAN errors were shown under "statutory". They now name their own column.
  - Two shop-floor tests sometimes picked a Sunday (the weekly off), which has no attendance to pay. They now pick a weekday.
  - Two Playwright tests used the old Employees search placeholder.

**Earlier results (12 Nov, Phase 6 D):**

| Suite | Result |
|---|---|
| Unit | 353 passed (9 new) |
| Integration (all roles) | 394 passed (4 new) |
| HR-only portal | 29 passed (1 new) |
| Playwright | 71 passed before the fix below; Gulf specs 8 passed after it (5 new for 6D) |

- The migration downgrades and upgrades cleanly.
- **Fixed while testing:** a Kuwait entity couldn't be saved from the form. The browser refused the resignation share 0.6667 (step 0.05). The share and % fields now take any value, and a Playwright test saves Kuwait, Oman and Bahrain from the form.

**Earlier results (12 Nov, Phase 7 B):**
- 338 unit tests (7 new)
- 383 integration tests (3 new)
- 27 HR-only portal tests
- 61 Playwright tests (2 new)
- The migration downgrades and upgrades cleanly
- **Fixed while testing:**
  - When HR approved overtime directly (not a request), no message was made.
  - The consent checkbox didn't tick until the server answered.
- **Incident:** before a guard was added, two unit tests reached graph.facebook.com and api.twilio.com once, with a made-up token and test number. The calls were refused and nothing was delivered. The guard now makes any such test fail.

**Earlier results (12 Nov, Phase 7 A + 7 C):**
- 331 unit tests (14 new for 7A)
- 380 integration tests (7 new for 7A, 1 for 7C)
- 26 HR-only portal tests
- 59 Playwright tests (4 new for 7A, 3 for 7C)
- 11 face-model tests (3 new)
- The migrations downgrade and upgrade cleanly
- **Claude in Chrome:**
  - The sign-in page in Hindi and in Arabic (right to left), and Alice's Punch and My Payroll in Arabic, all checked on screen.
  - The recording (`phase7c_hindi_arabic.gif`) has just one frame: the steps were scripted.
- Fixed while testing:
  - **7A:** an exit camera within 2 minutes of the entry one was treated as a repeat. De-duplication is now per camera.
  - **7A:** a CSV with "User ID" headers wasn't recognised.
  - **7A:** linking an unknown face stamped the time in UTC.
  - **7C:** on a desktop in Arabic the menu slid off screen.

**Earlier results (12 Nov, Run payroll):**
- 317 unit tests (4 new)
- 372 integration tests (2 new; existing file tests now finalise first)
- 25 HR-only portal tests
- 52 Playwright tests (1 new)
- The migration downgrades and upgrades cleanly
- Recording: `run_payroll.gif`
- Fixed while testing:
  - When one person failed, the run's counts were lost. They are now kept and saved with the run.
  - `/payroll/runs` and the Excel download were caught by the older `/payroll/{employee_id}` route.
  - History kept showing "running" after a run finished.
  - The comp-off Playwright test failed when the last Sunday was a holiday (Diwali, 8 Nov 2026).

**Earlier results (12 Nov, Phase 6 C):**
- 313 unit tests (15 new for 6C)
- 370 integration tests, including 6 new for 6C
- 24 HR-only portal tests
- 51 Playwright tests (3 new for 6C)
- The 6C migration downgrades and upgrades cleanly
- Recording: `phase6c_gulf_payroll.gif` (a short one: most of the walkthrough was driven by script, which the recorder doesn't capture)
- Fixed while testing:
  - The payslip showed Hijri dates only by HR's own entity. It now follows the employee's entity.
  - A Gulf payslip showed a ₹ icon.

**Earlier results (12 Nov, Phase 6 A + 6 B):**
- 298 unit tests (13 new for 6B)
- 364 integration tests (the document tamper test needs `HR_BACKEND_CONTAINER=hrms-e2e-backend-1`)
- 23 HR-only portal tests
- 48 Playwright tests, including 4 for compliance and 3 for the organisation
- The 6B migration downgrades and upgrades cleanly
- Recording: `phase6b_india_factory_compliance.gif`
- Fixed while testing:
  - Leave encashment counted 0 days when the worker had no leave row for the year yet. It now uses the year's entitlement.
  - Monthly files lists missing UAN / ESIC numbers as one line per issue.
  - The HR access window scrolls when there are many entities, and inactive entities are dimmed.

**Earlier results (12 Nov, Phase 5):**
- 267 unit tests
- 345 integration tests, including the 8 AI tests
- 21 HR-only portal tests
- 40 Playwright tests (38 passed in the full run)
- 8 tests in the face model (liveness)

The two Playwright tests that failed both waited on the live Ollama server, which took 30-90 s a reply with the largest model. With the test stack on **qwen2.5:7b** (`OLLAMA_MODEL`), all AI tests now pass:
- 8 AI integration tests: 60 s, against more than 14 minutes before.
- "Test connection": 4 s.
- AI summary: 3 s.


---

## Phase 1: shifts and attendance rules ✅ approved

**Built:**
- Shifts with their own:
  - hours
  - grace period (late mark)
  - lunch and check-out windows
  - half-day and overtime thresholds
  - overtime pay rates (normal and holiday)
  - weekly offs
  - an unpaid break (added in Phase 2)
- A default "General" shift with the old fixed rules.
- A weekly roster.
- Night shifts.
- Everything that judges a day follows each person's shift: late, half-day, absent, leave day counts, the monthly report and payroll overtime.

**Manual checklist:**
- [x] As HR, open **Shifts**: General shows its hours and "late after".
- [x] Create two shifts, for example Morning 07:00–16:00 with Saturday and Sunday off, and Evening 14:00–23:00.
- [x] On **Roster**, assign people (one with an end date) and move between weeks.
- [x] On **Attendance**, log times just inside and just outside the grace period: Late, Present and Half day follow the person's shift.
- [x] The **Monthly summary**'s working days follow the shift's weekly offs.
- [x] **Payroll** overtime uses the shift's overtime rate.
- [x] As an employee: no Shifts menu, and the punch page shows your own shift.

## Phase 2: mobile app, GPS geofencing, multiple punches ✅ approved

**Built:**
- **Installable app:** an "Install app" button, which opens on **/punch**, and phone tabs at the bottom.
- **Punch page:** a live selfie, GPS distance to the site, and **Punch in / Start break / End break / Punch out**, any number of times a day, plus today's timeline.
- **Geofence editor (HR):** in **Locations**, a map with a circle or a drawn site outline.
  - **Off** records GPS only.
  - **Lenient** flags an outside punch and notifies the manager.
  - **Strict** refuses it.
- **Attendance page:** every punch with its distance, a map link and a Flagged badge.
- **Worked time:** in/out pairs minus breaks.

**Manual checklist** (Chrome: F12 → ⋮ → More tools → Sensors → Location, to simulate GPS):
- [x] **Install app** works and opens on the Punch page.
- [x] At the site: punch in, start and end a break, punch out; the timeline and worked time are right.
- [x] Lenient site, location 1.4 km away: the punch is recorded and flagged; HR sees the Flagged badge and gets a notification.
- [x] Strict site with "Punch in only": a check-in from far away is refused, a check-out from far away is allowed.
- [x] A site outline drawn in the editor is used instead of the circle.
- [x] Phone layout (Ctrl+Shift+M): the bottom tabs work.
- [x] "Location unavailable": a clear message, and a strict site refuses the punch.

## Phase 3: corrections, timesheet sign-off, AI TimeGuard ✅ approved

**Built** (decisions you approved: the manager decides corrections with HR as fallback; managers and HR sign off and only HR reopens; 31-day correction window; payroll only warns; TimeGuard thresholds as listed):
- **Correction requests:**
  - The pen icon on your own Attendance row → new times and a reason → your manager (or HR) approves or rejects with a note.
  - You're notified, and **My correction requests** shows the result.
- **Timesheets page** (managers for their team, HR for everyone):
  - **Corrections:** the queue to decide.
  - **Sign-off:** lock a finished month (HR can **Reopen**). A locked month refuses edits, Log Attendance and corrections, and shows a lock icon.
  - **Exceptions (TimeGuard):** marked OK or Actioned, plus an **AI summary**. The rules:
    - punch outside the geofence
    - impossible travel
    - punch far outside shift hours
    - overtime spike
    - repeated lateness (now: more late days than allowed, from the 4th)
    - missing check-out
    - low face match
- **Payroll:** warns when the month isn't signed off.
- **Daily HR email:** includes yesterday's exceptions.

**Manual checklist:**
- [x] **As Bob**, on Attendance: go back a few days, click the pen on your row, enter new times and a reason, and send. It shows as *pending* under **My correction requests**.
- [x] **As Carol** (Bob's manager): **Timesheets → Corrections** shows the recorded and requested times. Approve with a note, and the bell shows the notification.
- [x] **As Bob**: the day shows the new times, and the request says *approved* with Carol's note.
- [x] Each of these is refused with a clear message: a future date, more than 31 days back, a second request for the same day, and a check-out before the check-in.
- [x] **As Carol**: **Sign-off**, month = October, tick Bob, **Sign off 1**. It shows "Signed by Carol Singh", and Carol has no Reopen button.
- [x] **As HR** on Attendance for an October day: Bob's row shows a lock; editing and Log Attendance are refused.
- [x] **As HR** on **Payroll** for a month that isn't signed off: the amber warning appears. After signing off, it's gone.
- [x] **As HR**: **Timesheets → Sign-off → Reopen** for Bob in October. The row goes back to "Open" and edits work again.
- [x] **Exceptions**: Bob's 9 Nov Night Ops exception is listed. Mark it **OK**, check it under "All, with reviews", then **Reopen** it.
- [x] **AI summary** gives a short summary written by your Ollama model.
- [x] **As Alice** (employee): no Timesheets menu, and opening /timesheets goes back to the dashboard.

## Change: Ollama replaces Groq ✅ approved

**Built:**
- The AI Assistant, performance reviews and the TimeGuard summary use your Ollama server (https://ollama.datavivservers.in).
- No model name is hard-coded:
  - **Auto** uses the largest model that can chat and use tools.
  - HR can pin a model in **AI Assistant → AI settings**, which also changes the server and key, shows the live model list and has **Test connection**.
- Groq is removed from the code, the settings and `backend/.env`.

**Manual checklist:**
- [x] **As HR**, the AI Assistant page header shows "Model: … (auto)".
- [x] **AI settings** shows the server, the model in use, and the model list. The embedding models are greyed out.
- [x] **Test connection** reports that the model answered, and how fast.
- [x] Pin **qwen3.5:9b** and ask the assistant something: the answer is faster. Then put it back to **Auto**.
- [x] Ask "Show the attrition risk for all employees". It looks the data up and names employees.
- [x] **As Alice**, the AI Assistant works and has no AI settings button.

**Before production:**
- [ ] Revoke the old Groq keys at console.groq.com.
- [ ] Put a key or an IP allow-list on the Ollama server, then enter the key in AI settings.
- [ ] Add `OLLAMA_URL` to the production `.env` when you deploy.

---

## Phase 4: offline punching, shared tablet kiosk, liveness ✅ approved

**Deployment target:** the client runs the HRMS **on its own (standalone)**, not as a WorkflowHub / AI
Ecosystem application. The face model (`../Attendence/face`) still runs as its own service and is
connected **by URL**: `FACE_MODEL_URL` + `FACE_MODEL_API_KEY` in `backend/.env`, or the Face Attendance
page. The model sends CCTV attendance back to the HRMS's `HR_API_URL`. Nothing in Phase 4 depends on WorkflowHub. Its two
hooks stay switched off unless configured:
- the model watchdog, which needs `AIE_*`
- platform sign-in (SSO), used only when the platform calls it

**Portal mode decides how staff punch:**
- **All roles:** employees sign in and use the phone Punch page (with offline support).
- **HR-only:** employees can't sign in, so they punch at a **tablet kiosk** (or on CCTV). A kiosk needs no
  employee login.

Phase 4 builds both, so either mode works.

### A. Offline punching (phone Punch page)
- **No network:** the punch (photo, kind, GPS, time taken, punch id) is saved on the phone (IndexedDB).
  - The page shows "Saved, will send when online" and a count of waiting punches.
  - The buttons still follow in → break → out, worked out from the last known state plus the waiting punches.
- **Sending:** the page sends waiting punches, oldest first, when the network comes back, when the app opens, and every 30 s while it is open.
  - Nothing is sent while the app is closed. Background Sync works only in Chrome on Android and would need a hand-written service worker, so it is left out.
- **Server:** `/face/checkin` accepts `captured_at`, the time the punch was taken.
  - **Validity:** refused if more than 2 minutes in the future or older than the offline window (default 48 h).
  - **Clock check:** the phone also sends its clock at sending time. The server corrects `captured_at` by the phone's clock error. A clock wrong by more than 5 minutes is flagged ("device clock off by 2 h").
  - **Order:** the day's punches are replayed with the new one in time order. If that breaks the order (for example, a later punch is already recorded), it is refused with a reason.
  - **Same rules as online:** geofence (judged with the GPS from when the punch was taken), signed-off months, face match. The punch id stops a punch being counted twice.
  - **Stored:** new punch columns `offline` (yes/no) and `captured_at`. The Attendance timeline shows an "offline" tag.
- **Refused punches:** they stay on the phone under "Couldn't send", with the reason. There are two buttons:
  - **Discard.**
  - **Request a correction:** opens the Phase 3 form, already filled in.
- **New TimeGuard rule:** *late sync*, for a punch that arrived more than 12 h after it was taken (low severity).

### B. Shared tablet kiosk
- **Pairing:**
  - HR opens **Locations → Kiosks → Add kiosk** (name, site), which shows a 6-digit code that works once, for 10 minutes.
  - The tablet opens **/kiosk** and enters the code. It then gets a long-lived device token. Only a hash of the token is stored on the server.
  - HR can rename a kiosk, revoke it, and see when it was last seen.
  - New table `kiosk_devices`.
- **Access:** the kiosk is a device, not a person. It can call only the `/api/kiosk/*` endpoints, in both portal modes, and every action is audited.
- **Kiosk screen:**
  - Full screen, with the camera always on. Every ~1.5 s it sends a small frame to the HRMS, which asks the face model who is there. The face model never sees the token.
  - A recognised person sees "Hello Alice" and big buttons for the actions open to them (Punch in / Start break / End break / Punch out). They tap one, and it closes by itself after 8 s.
  - **Recording a punch:** the tap records the punch with source **kiosk**, at the kiosk's site. Taps are idle for 60 s afterwards, so one person can't double-punch.
  - **Flags and refusals:**
    - Someone from a different site is recorded and flagged ("punched at Pune kiosk").
    - The tablet's own GPS is checked against the site's geofence on every punch. A tablet moved away from the site follows the site's mode: off, lenient (flag) or strict (refuse).
- **Kiosk offline:** frames can't be recognised without the server, so the kiosk saves the photo and time as a "sighting". The face is recognised when the kiosk is back online, and the punch then fills check-in / lunch / check-out by the shift windows, as CCTV does.
- **Registering staff at the kiosk:** off (default). Staff are registered on the Face Attendance page as today.

### C. Liveness (anti-spoofing): changes `../Attendence`
- **The check:**
  - Adds a passive anti-spoof check to the face model: MiniFASNet, the open-source "Silent-Face-Anti-Spoofing" model, Apache-2.0, about 2 MB, run with onnxruntime.
  - `/api/v1/recognize` returns a `liveness` score for each face.
  - It is switched on with `LIVENESS=1` in the model's `.env`.
  - An older model without it keeps working; its punches simply have no liveness score.
- **Download:** **needs your OK.**
  - The weights come from the model's GitHub repository (minivision-ai/Silent-Face-Anti-Spoofing).
  - I convert them to ONNX with the PyTorch already in the face project.
  - The converted file is kept in the face project (`face/models/antispoof/`) and copied into its Docker
    image, so the client's server never downloads anything at start-up.
- **In the HRMS:**
  - A new setting, **Off / Flag / Block**, defaults to **Flag**. Below the threshold (default 0.80, editable):
    - **Flag** records the punch flagged ("possible photo/screen") and alerts HR.
    - **Block** refuses it.
  - It is shown in the Face Attendance settings.
  - It applies to phone, kiosk and CCTV punches.
  - It is stored as `liveness_score` on each punch.
  - New TimeGuard rule *spoof suspected* (high severity).
- **Limits:**
  - A passive check stops most printed photos and phone screens, not every high-quality replay.
  - The threshold needs tuning on your real cameras.
  - Automated tests use the stub, and I never use your real camera, so real-world accuracy is part of your manual test.
- **Updating the face model:** on the client's server, `docker compose up -d --build` in `Attendence/face`
  rebuilds the model with liveness. This is your step, done when you choose. I don't deploy it.
  - The HRMS needs no change: it keeps calling the same `FACE_MODEL_URL`.
  - The face model's README gets a short "standalone with the HRMS" section: the URL, API key,
    `HR_API_URL` and webhook secret, plus `LIVENESS=1`.

### D. Tests (the usual gate)
- **Unit:**
  - offline: time validation, clock correction, order replay, punch id
  - kiosk: pairing code expiry and one-time use, token hash, revoke
  - liveness: off / flag / block, the TimeGuard rules
- **Face project:** its own tests plus a liveness test on sample images (a real face vs a photo of a screen).
- **Integration:** on the test stack in both portal modes. The kiosk works in HR-only mode, and a kiosk token is refused everywhere else.
- **Playwright:**
  - The phone goes offline (`context.setOffline`), punches, comes back, and the punch is sent once.
  - Pairing a kiosk, recognising a face (stub), tapping Punch in.
  - A stub "spoof" face is flagged, then blocked.
  - **Stub change:** the face stub learns a `:spoof` marker that returns a low liveness score.
- **Claude in Chrome:** a walkthrough with a GIF, using a simulated camera and GPS, then your checklist.

### Decisions (approved 11 Nov with the defaults)
1. **Offline window:** a punch may be sent up to **48 h** after it was taken (or 24 h / 72 h).
2. **Kiosk enrolment:** **no**, staff are registered on the Face Attendance page only.
3. **Failed liveness:** **Flag** (or Block). HR can change it later in settings.
4. **Kiosk punch:** **tap to confirm** the action (or fully automatic: punch in when out, punch out when in).
5. **OK to download** the anti-spoof model weights (about 2 × 1.7 MB from GitHub, Apache-2.0)?

Built in this order: A, then B, then C. Each part is tested before the next one starts.

### As built (differences from the plan)
- **CCTV cameras get no liveness score.** The anti-spoof models are trained on faces close to the camera
  (phones, tablets). At CCTV distance most real people would fail, so the face model only scores
  photos sent to `/api/v1/recognize` (the Punch page and the kiosks). The HRMS would still apply
  Off / Flag / Block to a CCTV score if the model sent one.
- **New TimeGuard rules:**
  - *Possible photo or screen*: high severity.
  - *Phone clock was wrong*: medium.
  - *Offline punch sent late*: low.
  - *Punched at another site's kiosk*: low.
  - A flagged punch is listed under each of its reasons.
- **Where the anti-spoof models live:** in `Attendence/face/antispoof/`, with their Apache-2.0 licence and a NOTICE. The `models/`
  folder is excluded from the Docker build, so they couldn't go there.
- **Kiosk screens:**
  - HR manages kiosks under **Attendance → Kiosks**, next to Locations.
  - The tablet opens **/kiosk**.

### Manual checklist
Offline (Chrome: F12 → Network → "Offline", or turn Wi-Fi off; phone layout with Ctrl+Shift+M):
- [x] **As Alice** on Punch, go offline. A grey "You're offline" bar shows.
  - Punch in: "saved on this phone", shown in the timeline as *Waiting to send*.
  - Start break also works offline.
- [x] Go back online. "2 offline punches were sent" shows, and the timeline says *sent later*. On Attendance (as HR), the punches show an **offline** tag.
- [x] Offline, at a strict site, punch in from far away (Sensors → Location). Back online, it shows under **Couldn't send** with the reason.
  - **Request a correction** opens the request for that day.
  - **Discard** removes it.

Kiosk (both portal modes):
- [x] **As HR**: **Attendance → Kiosks → Add and get a code**. A 6-digit code appears, with a countdown.
- [x] In another browser (or a private window): open **/kiosk** and enter the code. The site name and clock show.
- [x] Stand in front of the camera as a registered employee:
  - "Hello, <name>" appears. Tap **Punch in** and you get a green confirmation.
  - Look again within a minute: "Punch in at … recorded", and no buttons.
- [x] On Attendance, the punch shows source **kiosk**.
  - Someone whose site is different is **Flagged** ("Punched at the … kiosk").
- [x] Turn the kiosk's network off: **Tap to record your attendance**, then "Saved". Back online, it becomes a sighting for that person.
- [x] **As HR**: **Unpair**. The tablet returns to the pairing screen, saying it was unpaired.

Liveness (needs the real face model with `LIVENESS=1`, rebuilt with `docker compose up -d --build` in `Attendence/face`):
- [x] **Face Attendance → Liveness** shows Off / Flag / Block and the threshold.
  - The face model's `/health` shows `liveness.enabled: true, models: true`.
- [x] **Flag:**
  - Punch with your real face: no flag, and a score above 0.80 is recorded.
  - Hold a printed photo or a phone screen showing a registered face up to the camera: the punch is **Flagged** "Possible photo or screen".
  - HR gets a "Face spoofing alert", and TimeGuard lists it.
- [x] **Block:** the same photo is refused, on both the Punch page and the kiosk.
- [x] If real faces fail or photos pass, tell me the scores you see. The threshold may need tuning for your cameras.

## Fix: payroll counts punched hours ✅ approved (done before Phase 5, 11 Nov)

**The problem:** payroll counted only the desktop agent's hours. Staff who punch by phone, kiosk or CCTV got
"No attendance data" and couldn't be paid.

**Now:** each day's hours come from the first of these that has data:
1. the desktop agent's hours, when it reported any (agent months are unchanged)
2. the punches: in/out pairs minus breaks
3. check-out minus check-in

**Since then:** monthly pay is **by day**, not by hours (next section). The hours are still used for overtime and
shown as "Hours worked".

**Manual checklist:**
- [x] **As HR** on Attendance, log check-in and check-out only (no desktop agent) for a staff member on a few days of a past month.
  - Payroll → compute that month: it works, with "Hours worked" equal to the logged hours.
- [x] Leave one of those days without a check-out. The amber warning names that day: it is paid as a day present, with 0 hours.
- [x] A staff member with desktop-agent hours gets the same pay as before.

## Change: monthly pay by day, late cut, half-day leave ✅ approved (11 Nov)

Your decisions: pay by day, with the days in the month as calendar days. A half day of work pays ½, absence pays 0, and **a late day is paid 2 hours less**.

**Pay:**
- Every calendar day of the month is worth:
  - **1:** present, a weekly off, a holiday or paid leave.
  - **Late:** the month's **first 3 late days are allowed** (paid as 1, by company policy). From the 4th late day on, each pays 1 − 2 h ÷ shift hours (for the 10:00–19:00 shift, 1 − 2/9).
  - **½:** a half day (worked under the shift's half-day limit).
  - **0:** absent or unpaid leave.
  - **Half-day leave:** ½ for the leave (0 if unpaid), plus ½ when the other half was worked.
- **Basic** = monthly salary × paid days ÷ days in the month. HRA is 40% of basic; PF, ESI and TDS keep their usual rules.
- **Overtime** is unchanged: hourly, at the shift's rate.
- **Hours worked** is still shown, from the desktop agent, the punches or check-in/out.
- **No more double cut for unpaid leave.** The old separate "LOP = salary ÷ 26 per day" cut is gone: an unpaid day earns 0. The payslip shows *Paid days X / 31*, *Loss of pay (unpaid days)* and *Late days (Rs. … less)*.
- **A month that isn't over** is paid up to today, with a warning. A day with no check-out is paid as present (0 hours, so no overtime), also with a warning.
- **Settings** in `backend/.env`:
  - `LATE_DEDUCTION_HOURS`: default 2; 0 turns the late cut off.
  - `LATE_ALLOWED_PER_MONTH`: default 3; 0 cuts from the first late day.
- **Joining date isn't used.** It can't be edited in the HRMS (it's the day the record was created). Working days before someone joined have no check-in, so they're unpaid anyway.

**Half-day leave:**
- **Leaves → Request Leave → Duration:** *Half day: first half* or *second half*, for one day. It uses 0.5 of the balance.
- **On that day:**
  - Attendance shows "½ leave (first half)".
  - With a first-half leave, coming in after lunch is not late.
  - With a second-half leave, the morning is still judged for lateness.
  - Working only half the shift isn't flagged as a half day.
- **Monthly report:** counts the leave as 0.5.

**Manual checklist:**
- [x] **As HR** on Payroll: compute a past month for someone with a few days logged.
  - *Paid days* = days present + Sundays + holidays + paid leave, out of the month's days.
  - Basic = salary ÷ days × paid days.
- [x] Log 3 days with a check-in after the grace time. *Late days 3 (3 allowed)* shows, with no cut.
- [x] Log a 4th late day. *Late days 4 (3 allowed) −₹…* shows, equal to the per-day salary × 2 ÷ 9.
- [x] A month with unpaid leave: those days show under *Unpaid days*, and there's no separate LOP line in deductions.
- [x] Generate the payslip (Documents) for that month: *Paid days* and *Late days* are on it.
- [x] **As an employee**: Leaves → Request Leave → Duration *Half day: first half* → a weekday → Submit.
  - History shows "½ day (first half)".
  - After HR approves it, the balance drops by 0.5.
- [x] On that day, punch in after lunch. Attendance shows Present plus "½ leave (first half)", not Late.

## Fix: TimeGuard AI summary speed, and repeated lateness ✅ approved (11 Nov)

**Root cause** (measured on the Ollama server):
- **The gateway:** a Cloudflare gateway in front of the server cuts every request off at **~90 s** (504), and holds a streamed answer back until it is (nearly) complete.
- **One model at a time:** the GPU (~10 GB) holds one model. Switching between gemma4:26b and qwen3.5:9b costs **14–49 s** to load.
- **Slow generation:** neither model fits fully in the GPU memory, so the answer comes at **~9 tokens/s**.
- **The result:** the old summary (one line per exception, up to 700 tokens, ~320 written) took 58–85 s. Close to, or over, the limit.

**Fixed in the HRMS:**
- **A compact prompt:** one line per person and rule, with how many times, which days and one example. The 40 most serious lines are sent.
- **A short answer:** 3–5 one-line bullets, capped at 300 tokens. ~120–135 tokens, **~20–26 s** with the model loaded, ~75 s worst case with a model swap.
- **Streamed to the page:** the Exceptions tab shows "The AI model is reading…" and then the words as they come.
  - A keep-alive goes out every 10 s, so the HRMS's own proxies never close the connection.
  - If the AI fails, the rule-based summary shows, marked as such.
- **Repeated lateness:** now flagged when late days in a month exceed `LATE_ALLOWED_PER_MONTH`, so from the 4th. The detail says "(3 allowed)".

**Still on the Ollama server (your side):**
- Raise the gateway's 90 s timeout, and turn off response buffering for `/v1` and `/api/chat`.
- Keep the HRMS on the model the other apps use (**AI settings** → pin it), so models stop swapping, or add GPU memory.

**Manual checklist:**
- [x] **As HR:** **Timesheets → Exceptions → AI summary**. "The AI model is reading…" shows, then 3–5 bullets marked *AI summary*, in well under a minute when the model is already loaded.
- [x] Someone late 3 times in a month isn't under *Repeated lateness*. A 4th late day lists them, with "(3 allowed)".

## Phase 5: workforce extras ✅ approved (plan approved 12 Nov with the defaults)

Built in three parts, each tested before the next: **A** leave, **B** contractors (and the payroll fix),
**C** reports and broadcasts.

### A. Leave
- **Half-day leave:** done already (see "Change: monthly pay by day…" above).
- **Hourly leave (short leave):** 1 to 4 hours on one day, for coming late or leaving early.
  - It comes from a monthly **short-leave allowance** (default 4 h a month), not from the day balances.
  - While it covers the time, the day isn't marked late or half-day.
- **Comp-off:** working on a holiday or a weekly off earns comp-off.
  - 0.5 day for at least a half day's work, 1 day for a full day.
  - The employee **claims** it (the Leaves page lists the days that qualify), and their manager or HR approves it.
  - It goes into a **Comp-off** leave balance, which is used like any other leave.
  - Each credit **expires after 60 days**.
  - New table `comp_off_credits`.
- **Carry-forward:** unused leave carries into the new year, up to a cap per type.
  - Default caps: Earned 30 days; Casual and Sick 0.
  - It runs on 1 January, or when HR presses **Run year-end**, and is audited.
  - The balance shows it as "carried from last year".
- **Two-level approval:** HR approves as well, after the manager, when the leave is longer than **3 days** or is unpaid (LOP).
  - The request then shows "Waiting for HR". Each level is notified and audited.
- **Weekly-off scheduler:** on the **Roster**, HR (or a manager, for their team) can click a day to make it an off day or a working day for that person.
  - For example, retail staff can each have a different day off.
  - It overrides the shift's weekly offs for that date only. Leave day counts, attendance status and payroll all follow it.
  - New table `weekly_off_overrides`.

### B. Contractors, and the payroll fix
- **Agencies:**
  - New **Agencies** page: name, contact, email, phone, GSTIN, active.
  - A staff member is linked to an agency on their profile (employment type "contract").
- **Pay basis per person:** **Monthly** (today's rules), **Daily** (a rate × days present, with a half day counting half) or **Hourly** (a rate × hours worked).
  - Overtime is paid at the shift's rate.
- **Contractor statement:** agency staff get a contractor statement instead of a payslip. **No PF, ESI or TDS** is deducted, because the agency handles those.
- **Agency summary for a month:** staff, days, hours, overtime and amount, so HR can check the agency's invoice. It can be downloaded as Excel.
- **Agency default shift:** used when the roster has nothing for one of its staff.
- **Payroll fix:** done already, before Phase 5 (see "Fix: payroll counts punched hours"). Daily and hourly pay use the same worked time.

### C. Reports and broadcasts
- **Scheduled timesheet reports:** a **Reports** page where HR sets up:
  - **Frequency:** daily (yesterday), weekly (last Monday to Sunday, sent on Monday) or monthly (last month, sent on the 1st).
  - **Delivery:** the time, and the e-mail recipients.
  - **Who it covers:** everyone, a site, a department or an agency.
- **Report content:** an **Excel file**.
  - **Summary sheet:** per person, the days present, late and absent, leave, hours and overtime.
  - **Daily sheet:** per person per day, check-in, check-out, hours, status and flags.
  - **Exceptions sheet:** TimeGuard's exceptions.
- **Sending and history:**
  - **Send now** and **Download** (any date range).
  - Each run is kept (when it ran, whom it went to, whether it was sent) with its file to download again.
  - Without e-mail settings (SMTP), the report is still made and kept, marked "not e-mailed".
- **Broadcast messages:** a **Broadcast** button (HR) sends an announcement to everyone, a department or a site.
  - It appears in each person's notification bell, with an optional e-mail copy.
  - The backend for this exists already; it gets a screen and site targeting.

### Tests (the usual gate)
- **Unit:**
  - half-day and hourly leave on the day status
  - comp-off earning, expiry and claiming
  - carry-forward caps
  - the two-level approval rules
  - weekly-off overrides
  - daily and hourly pay
  - worked time from punches
  - the report's sheets
- **Integration, all roles:** permissions for employee, manager and HR, plus the audit entries.
- **Integration, HR-only portal:** the HR-side flows.
- **Playwright:**
  - half-day leave
  - a comp-off claim approved
  - a two-level approval
  - an agency staff member's statement
  - a report run and download
  - a broadcast reaching the bell
- **Claude in Chrome:** a walkthrough with a GIF, then your checklist.

### Decisions (proposed defaults)
1. **Hourly leave:** a separate **4 h a month** short-leave allowance (or take it from the day balances as a fraction of a day).
2. **Comp-off:** **claimed and approved**, 0.5 or 1 day, **expires after 60 days** (or credited automatically with no approval).
3. **Carry-forward caps:** **Earned 30, Casual 0, Sick 0**.
4. **When HR approves as well:** leave **longer than 3 days, or unpaid** (or every leave, or never).
5. **Contractors:** **no PF, ESI or TDS**; pay is rate × days or hours, plus overtime.
6. **Payroll fix:** done already, before Phase 5 (see above).
7. **Live location tracking:** **don't build it.** A web app can't track location in the background on Android or iPhone, and it's a privacy burden. It would need native apps.
8. **New library `openpyxl`** (MIT licence) for the Excel files: **yes**.


### As built (12 Nov)
- **Where things are:**

  | What | Where |
  |---|---|
  | Short leave, comp-off | **Leaves**: Request Leave → type *Short leave* / *Comp-off*; a **Comp-off** tab; two new balance cards |
  | Comp-off claims, HR's second approval | **Leaves → Pending Approvals** |
  | Year-end carry-forward | a button on **Leaves → Pending Approvals** (HR); also runs by itself on 1 January |
  | Weekly-off scheduler | **Shifts → Roster**: hover a day → *Make off* / *Make working* / *Reset* |
  | Agencies | **Agencies** in the Workforce menu |
  | Agency and pay of a person | **Employees** → edit: *Agency*, *Paid*, *Rate* |
  | Scheduled reports, Download, Broadcast | **Reports** in the Insights menu |
- **Settings** (`backend/.env`, defaults shown):
  - `SHORT_LEAVE_HOURS_PER_MONTH=4`
  - `COMP_OFF_EXPIRY_DAYS=60`
  - `LEAVE_HR_APPROVAL_DAYS=3`
  - `LEAVE_CARRY_FORWARD=earned:30,casual:0,sick:0`
- **Small extras:**
  - A manager now lands on *Pending Approvals* when opening Leaves. Before, the starting tab was picked before permissions loaded.
  - The Edit buttons on the Employees list have an accessible name.
- **Reports without e-mail:** the test stack has no e-mail settings, so "Send now" makes the report and keeps it as *Not e-mailed*, to download from History. With SMTP set in `backend/.env`, it is e-mailed with the Excel file attached.
- **Payroll:** contract staff use the same rules as everyone else: pay by day, the 3 allowed late days, and the 2-hour late cut.
  - Daily rate: days worked × rate. Weekly offs, holidays and leave are unpaid for daily-rate staff.
  - Hourly rate: hours × rate, no late cut.
  - Agency staff: no PF, ESI or TDS, and the payslip is titled *Contractor statement*.

### Manual checklist
Leave (all-roles portal; demo manager Carol, employees Alice and Bob):
- [x] **As Alice**: Leaves → Request Leave → *Short leave (a few hours)* → a weekday, 10:00–12:00 → Submit.
  - History shows "2 h (10:00–12:00)".
  - *Short leave this month* drops to 2 h.
  - A second request for 3 h that month is refused.
- [x] Approve that short leave (as Carol). On that day, a check-in at 11:45 shows *Present*, not Late.
- [x] **As HR**: log a Sunday (or a holiday) with 10:00–19:00 for Alice on Attendance.
  - **As Alice**: Leaves → **Comp-off** tab shows that day, 1 day → **Claim**.
  - **As Carol**: Pending Approvals → *comp-off claims* → **Approve**.
  - Alice's Comp-off card shows 1, and she can request *Comp-off* for a weekday.
- [x] **As Alice**: a 4-day casual leave.
  - **As Carol**: Approve → it shows *Manager approved · needs HR* for HR; Carol can't approve it again.
  - **As HR**: Approve → *approved*, and the balance goes down.
- [x] **As HR**: Pending Approvals → **Run year-end** into next year. It says how many days were carried. The earned-leave card of next year includes them (shown as "incl. X carried").
- [x] **As HR**: Shifts → Roster → next week → hover Alice's Sunday → **Make working**.
  - The cell is dashed and no longer Off.
  - **Make off** on her Saturday. Attendance and leave days follow that.
  - **Reset** puts the shift's rule back.

Contractors:
- [x] **As HR**: **Agencies → New agency** (name, GSTIN 27AAPFU0939F1ZV, contact, an optional default shift) → Save.
- [x] **Employees** → edit someone → *Agency* = that agency, *Paid* = Daily rate, *Rate* 1,200 → Save changes.
- [x] Log 3 working days for them in a past month.
  - **Payroll** for that month says *Contractor statement: no PF, ESI or TDS* and *1,200 × 3 day(s) worked*.
  - The payslip (Documents) is titled *Contractor statement*.
- [x] **Agencies → Month summary** for that month shows them with ₹3,600. **Excel** downloads the file.

Reports and broadcast:
- [x] **Reports → New schedule**: weekly, two e-mail addresses → Save → **Send now**.
  - Without SMTP it says *not e-mailed*.
  - **History** has it, and **Excel** downloads it, with the sheets Summary, Daily and Exceptions.
- [x] **Reports → Download**: a range and a site → the Excel file has only that site's people.
- [x] **Reports → Broadcast**: a title, to *A site* → Broadcast. Staff of that site see it in their bell.

---

## Phase 6: factories, India and the Gulf 🔨 building (approved 12 Nov with the defaults)

**Why:** the clients are factories, and the workers are on the shop floor. The product is sold in India **and the Gulf**
(UAE, Saudi Arabia, Qatar, Kuwait, Oman, Bahrain). Today the HRMS is built for India only:
- **Payroll:** it uses India's PF, ESI and TDS.
- **Money:** amounts show in ₹ and "Rs." on 13 screens and templates.
- **Time:** the Asia/Kolkata timezone and IST are the defaults.
- **No country concept:** there is nothing for country, currency or company entity.

**Done already (12 Nov):** role-based access was checked route by route.
- 115 HR-only or permission-guarded routes all refuse an employee, and the 93 not meant for managers refuse a manager.
- No employee can read a colleague's records.
- These are now an automatic test (`tests/test_rbac_matrix_api.py`) that covers every new route by itself.
- The one gap for the Gulf is in **6A**: an HR Head today sees every country's people and pay.

**Testing speed (done 12 Nov):** a new setting `OLLAMA_MODEL`. The test stack uses **qwen2.5:7b**: it answered in 2 s when warm and made a correct tool call, while the largest model took 30–90 s. Production leaves it empty, which means Auto, the largest model. HR's choice on AI settings still comes first.

### 6A. Foundation: companies per country, scoped HR
- **Built to grow:** the structure is **Group → legal entity (one per country) → division → site → department**. When ABC opens a new division, HR adds it, with no code change. HR access can be limited to an entity or to a division (added 12 Nov, at your request).
- **Legal entities:** a company per country (for example, ABC India Pvt Ltd and ABC FZE in Dubai). Each entity has:
  - its country and currency (INR, AED, SAR, QAR, KWD, OMR, BHD)
  - its timezone and weekend (Gulf: Friday–Saturday; UAE: Saturday–Sunday since 2022)
  - its payroll rules (6B or 6C)
- **Who belongs where:** sites belong to an entity, and staff belong to one through their site. Today's data becomes one India entity.
- **Scoped HR access:**
  - An HR Head can be limited to one or more entities, and sees only those people, their pay and their reports.
  - A **Group HR** role sees every entity.
  - The automatic access test is extended to prove an HR Head can't see another entity.
- **Money and dates per entity:** amounts show in the entity's currency on every screen, payslip, report and Excel file (no more hard-coded ₹), and dates use the entity's timezone.
- **Visa and document expiry**, which matters most in the Gulf:
  - Each person's passport, visa or residence (Emirates ID, Iqama), work permit or labour card, medical insurance, and licences (forklift, driving).
  - Alerts 90, 60 and 30 days before expiry.
  - The Roster warns when someone with an expired work permit is rostered.

#### 6A as built (12 Nov)
- **Where:**
  - **Organisation** page (Workforce menu): *Entities & divisions*, *HR access* (Group HR only) and *Expiring documents*.
  - **Locations**: each site has an *Entity*.
  - **Employees** (edit): *Division*.
  - **Employee page**: *ID documents & expiry*.
  - **Roster**: a red "⚠ Work permit expired …" on days after a work authorisation expired.
  - **Header**: a scoped HR Head sees which entities they're viewing.
- **Your existing data:** it became one entity, "*your company* (India)", INR. Every site is in it and every HR Head is Group HR, so nothing changed until you add an entity.
- **How scoped access works:** it's enforced at the database, on every query and every write of a request.
  - Screens, reports, Excel, analytics and AI answers all show only the HR Head's people.
  - Adding attendance or pay for someone outside is refused (403).
  - An automatic test asks *every* employee route about an outside person.
- **A new entity:**
  - It gets its country's currency, timezone and weekend (UAE Saturday–Sunday; Saudi Arabia, Qatar, Kuwait, Oman and Bahrain Friday–Saturday).
  - It gets its own default shift with that weekend, which its staff follow.
- **Money:** payroll, payslips and the employee list show the entity's currency. For a Gulf entity, Indian PF, ESI and TDS are **not** applied, with a warning until 6C brings that country's rules.
- **Divisions:** HR adds a division to an entity, assigns staff to it, and can limit an HR Head to one division.

#### 6A manual checklist
- [ ] **As HR**: **Organisation → New entity** → country *United Arab Emirates*. AED, Asia/Dubai and Sat–Sun fill in → Save. Add a division *Packaging*.
- [ ] **Attendance → Locations** → a new site with *Entity* = that entity. The timezone fills in.
- [ ] **Employees** → add a person at that site (salary 4,500). The list shows **AED 4,500.00**. Their Payroll says "Indian PF, ESI and TDS are not applied".
- [ ] Add a second HR Head at that site. **Organisation → HR access** → *Access* → tick the UAE entity → Save.
- [ ] **Sign in as that HR Head**:
  - The header shows the UAE entity.
  - Employees, Attendance, Payroll, Reports and Organisation show only UAE people and sites.
  - Opening `/employees/<an India person's id>` says not found.
  - *HR access* isn't shown.
- [ ] An employee page → **ID documents** → *Residence ID*, expiring in 20 days → "≤ 30 days".
  - **Organisation → Expiring documents** lists it.
  - A *Work permit* that has already expired shows "⚠ Work permit expired" on the Roster.
- [ ] Put the HR Head back to Group HR (untick everything): they see everyone again.

### 6B. India factory compliance
- **Overtime pay:** factory entities default to **2×** (Factories Act Section 59). Today it is 1.5×.
- **Overtime limits per day, week and quarter, and the spread-over limit**, with warnings, plus **overtime approved before it is worked** (a supervisor approves; unapproved extra time is flagged and not paid).
- **Minimum wages:** by state and skill grade (unskilled, semi-skilled, skilled), with VDA updates. Anyone paid below it is flagged at payroll.
- **More statutory items:**
  - Professional Tax by state, Labour Welfare Fund, Bonus (8.33–20%) and Gratuity.
  - **PF ECR** and **ESIC** monthly files.
  - Registers: muster roll, overtime register, wage register, fines and deductions.
- **Contractors:** each contractor's PF/ESI challans and licence, uploaded monthly, with a flag when one is missing.
- **Advances, loans and deductions** (canteen, uniform, fines) within the legal limits, plus a **bulk bank (NEFT) file** and a cash register.
- **Full & final settlement:** gratuity, leave encashment and dues on exit.

#### 6B as built (12 Nov)
- **Where:**
  - **Organisation → entity → Factory rules** (India entities): tick *This entity is a factory*. The defaults are: overtime at least 2×; 10 h a day and 60 h a week, with overtime; a 10.5 h spread-over; 75 h of overtime a quarter; overtime approved first; bonus 8.33 %.
  - **Locations**: each site has a *State*. Minimum wage, Professional Tax and LWF follow it.
  - **Employees** (edit): *Skill grade* and *Date of joining* (used for gratuity).
  - **Employee page**: *Statutory & bank*, with the UAN, ESIC IP, PAN, bank account and IFSC, and cash or bank. The employee sees their own, masked.
  - **Agencies**: the contract labour licence number and its expiry.
  - **Attendance → My overtime**: an employee asks before working overtime.
  - **Compliance** (Workforce menu):
    - *Overtime*: managers and HR approve requests, or approve hours directly. HR also sees the Factories Act limits broken that month.
    - *Monthly files*: PF ECR, ESIC, the bank NEFT file, the cash register, and registers (muster roll, overtime, wages, fines and deductions).
    - *Minimum wages*.
    - *PT & LWF*.
    - *Loans & deductions*.
    - *Contractors*: PF and ESI challans uploaded each month, missing ones flagged, and the licence checked.
    - *Bonus*: the April–March year, with an Excel file.
    - *Full & final*.
- **Payroll** (only for an entity marked as a factory, or for India rules where noted):
  - **Overtime rate:** at least 2× the ordinary rate.
  - **Approval before overtime:** a day's overtime is paid only up to the hours approved for that day. The rest is listed as not paid, and HR can approve it afterwards.
  - **Factories Act limits:** hours a day, a week, spread-over and a quarter. Any broken limit is shown as a warning, and TimeGuard flags *Factories Act hours limit* and *Overtime without approval*.
  - **Professional Tax and LWF:** by the site's state. Starting values are seeded for Maharashtra, Karnataka, Gujarat and West Bengal, each marked "confirm with your compliance advisor".
  - **Minimum wage:** anyone paid below their state's minimum for their grade is flagged.
  - **Deductions:** fines, canteen, uniform, damage and loan instalments are taken automatically. Fines stay within 3 % of wages, and all deductions together within 50 %. A loan instalment that doesn't fit waits until the next month.
  - **The payslip** shows each of these lines.
- **Full & final:** the last month's salary up to the last working day (unless payroll already paid it), unused earned leave, and gratuity (5 years' service, 15/26 of the monthly basic a year, capped at ₹20 lakh), less notice not served and loan balances. Extra items can be added. It is saved as a draft, then approved, which closes the loans. Each settlement downloads as Excel.
- **Your existing data:** no entity is a factory until you tick it, so pay doesn't change. PT and LWF apply once a site has a state.
- **Not in 6B:** the Gulf's end-of-service benefit, WPS and GOSI come in 6C. A Gulf entity's full & final says so.

#### 6B manual checklist
- [ ] **Organisation** → edit your India entity → tick *This entity is a factory* (2×, approval first) → Save. The card shows "Factory · overtime ≥ 2× …".
- [ ] **Attendance → Locations** → edit a site → *State* = Maharashtra.
- [ ] **Employees** → a worker → set *Skill grade* and *Date of joining* (more than 5 years ago). On their page, fill in **Statutory & bank** (UAN 12 digits, IFSC like HDFC0001234).
- [ ] **Compliance → Minimum wages** → Maharashtra, their grade, a monthly amount above their salary.
- [ ] Log a long day for them last month (for example 09:00–21:30). **Payroll** → compute that month:
  - The warnings say the overtime wasn't approved before (not paid), the Factories Act limit was broken, and the pay is below the minimum wage.
  - Professional Tax shows.
- [ ] **Compliance → Overtime** → approve hours for that worker on that day → compute again. The overtime is now paid at 2×.
- [ ] **As an employee:** Attendance → *My overtime* → *Request overtime* for tomorrow. **As their manager:** Compliance → Overtime → *Approve*.
- [ ] **Compliance → Loans & deductions**:
  - Add an advance (amount and a monthly instalment).
  - Add a *Fine*. Without "What for" it is refused.
  - Compute payroll: the instalment and the fine show on the payslip.
- [ ] **Compliance → Monthly files** → download the PF ECR, ESIC, NEFT, cash register and registers. Check a few rows against the payroll.
- [ ] **Agencies** → set a licence that expired. **Compliance → Contractors** shows it expired. Upload a PF challan (PDF), then open it.
- [ ] **Compliance → Full & final** → the worker, last working day → *Work it out*. Gratuity, notice, the loan balance and the total show. Then *Save draft* → *Approve*, and the loan closes.
- [ ] **Compliance → Bonus** → last financial year → the eligible staff and the Excel file.

### 6C. Gulf payroll (UAE and Saudi Arabia first, then Qatar, Kuwait, Oman and Bahrain)
- **No income tax**, and allowances by contract: housing, transport, food, and an annual air ticket.
- **WPS salary files:**
  - UAE: the SIF file for MOHRE, through the bank.
  - Saudi Arabia: the Mudad payroll file.
- **End-of-service benefit (gratuity), by country:**
  - UAE: 21 days' basic pay a year for the first 5 years, then 30 days.
  - Saudi Arabia: half a month a year for the first 5 years, then a month, reduced on resignation.
- **Social insurance for nationals:** Saudi Arabia's GOSI, and the UAE's GPSSA for UAE nationals.
- **Overtime rules by country:** for example, the UAE pays at least +25%, and +50% at night or on a rest day; Saudi Arabia pays +50%. Overtime limits are checked too.
- **Ramadan hours:** shorter hours during Ramadan for the right people, by country.
- **Midday work ban** (in summer, for outdoor work): roles marked "outdoor" can't be rostered in the banned hours.
- **Emiratisation / Saudization (Nitaqat):** a dashboard of the share of nationals per entity against the target.
- **Annual leave defaults by country** (UAE 30 days; Saudi Arabia 21, then 30), and **Hijri dates** shown where wanted.

#### 6C detailed plan (draft for approval, 12 Nov)
Every rate, limit and file layout below is **data per entity** (Organisation → entity → *Country rules*). Each is seeded from the public rules and marked "confirm with your compliance advisor / bank".

**A. People and pay structure (UAE and Saudi Arabia entities)**
- **Employee fields:**
  - nationality (country code)
  - *Outdoor work* (yes/no), for the midday ban
  - *Ramadan hours* (yes/no), used only where the country applies Ramadan hours per person. We don't record religion.
  - WPS details: the person's MOHRE / labour card number (UAE) or Iqama / national ID (KSA), and the bank IBAN
- **Allowances by contract** (Employee page → *Allowances*):
  - Housing, transport, food and other, each monthly with a "from" date.
  - An **annual air ticket** (its value accrues 1/12 a month, paid when HR marks it taken).
  - Allowances are paid by day like the basic: an unpaid day loses its share.
- **Gulf payslip:**
  - Basic, allowances and overtime.
  - Social insurance where it applies.
  - Deductions and loans (from 6B, within 50 % of wages).
  - **No income tax.**

**B. Social insurance (nationals)**
- **Saudi Arabia, GOSI** (on basic + housing, capped at SAR 45,000):
  - Saudis: annuities 9 % employee + 9 % employer, and SANED 0.75 % + 0.75 %.
  - Occupational hazards: 2 % employer, for everyone.
  - Newer joiners' higher annuity rates are a data table.
- **UAE, GPSSA** (UAE nationals): 11 % employee, 12.5 % employer (the government share is shown, not paid).
- **GCC nationals:** their home-country rates are data. None are seeded until the client needs them.

**C. Overtime, Ramadan and the midday ban**
- **UAE overtime:**
  - +25 % on normal days, +50 % for overtime between 22:00 and 04:00, +50 % on the rest day.
  - At most 2 h of overtime a day; anything beyond that is flagged.
- **Saudi Arabia overtime:** the hourly wage plus 50 % of the basic hourly rate. 8 h a day and 48 h a week are checked.
- **Ramadan:** HR enters each year's Ramadan dates for the entity.
  - UAE: the shift ends 2 h earlier for everyone.
  - Saudi Arabia: 6 h a day / 36 h a week for staff marked *Ramadan hours*.
  - Late marks, overtime and pay follow the shorter day.
- **Midday ban** (UAE: 15 June – 15 September, 12:30–15:00; KSA's dates as data):
  - Staff marked *Outdoor work* can't be rostered on a shift that covers those hours, unless the shift's break covers them.
  - TimeGuard flags an outdoor worker's punches inside the ban.

**D. Files**
- **UAE WPS SIF:**
  - One EDR line per employee: labour card no., the bank's routing code, IBAN, pay period, days, fixed and variable pay, and leave days.
  - One SCR line: the employer's MOHRE id, the bank, the month, the count and the total.
  - The file is named as the bank expects.
- **Saudi Mudad:** a payroll Excel in Mudad's column order: ID / Iqama, name, IBAN, basic, housing, other earnings, deductions and net.
- **GOSI monthly contribution report** (Excel).
- **Before go-live:** both file layouts must be checked with the client's bank and Mudad. Banks differ.

**E. End-of-service and exit**
- **UAE end-of-service benefit:**
  - Needs at least 1 year's service.
  - 21 days' basic a year for the first 5 years, then 30 days a year, pro rata for part years.
  - Capped at 2 years' basic.
  - Basic a day = monthly × 12 / 365.
- **Saudi Arabia end-of-service benefit:**
  - Half a month's wage a year for the first 5 years, then a month a year. The wage is basic + housing (a setting).
  - On resignation:
    - under 2 years: nothing
    - 2–5 years: one third
    - 5–10 years: two thirds
    - 10 years or more: full
- **Full & final** uses these instead of Indian gratuity. It also covers leave encashment (basic / 30 a day), the accrued air ticket, and loans.

**F. Leave, calendar and dashboards**
- **Annual leave defaults:**
  - UAE: 30 days after a year (2 days a month after 6 months).
  - Saudi Arabia: 21 days, 30 after 5 years.
  - They apply to new balances in those entities.
- **Hijri dates:** shown next to the Gregorian date on Attendance, Leaves and payslips for entities that turn it on. The browser's built-in Umm al-Qura calendar is used, with no new library.
- **Emiratisation / Saudization dashboard (Organisation):**
  - The share of nationals per entity, against a target:
    - UAE: a % of skilled staff, raised each year
    - Saudi Arabia: Nitaqat bands for the entity's sector and size, as data
  - A warning when the entity is below its target.

**G. Tests**
- **Unit tests:** allowances by day, GOSI and GPSSA, UAE and KSA overtime (night and rest day), Ramadan days, the midday-ban roster check, both end-of-service formulas (resignation bands, the 2-year cap), and the SIF lines.
- **Integration tests (both portal modes):** a UAE and a KSA entity, payroll, files, full & final, and access (a UAE HR can't see KSA).
- **Playwright:** allowances, a UAE payslip in AED, the SIF download, the midday-ban refusal, the Nitaqat card.
- **Claude in Chrome:** a walkthrough with a recording.
- Then your manual checklist.

**Decisions (defaults proposed)**
1. Only **UAE and Saudi Arabia** now; Qatar, Kuwait, Oman and Bahrain later on the same structure.
2. **Allowances are paid by day** like the basic.
3. **Ramadan hours:** UAE for everyone; Saudi Arabia for staff HR marks. No religion field.
4. **Midday ban:** **refuse** the roster for outdoor staff. The alternative is to warn only.
5. **Saudi end-of-service wage = basic + housing.** UAE = basic only, by law.
6. **Hijri dates:** off by default; on per entity.
7. **SIF / Mudad / GOSI layouts:** built from the public formats, checked with the client's bank before go-live.

#### 6C as built (12 Nov)
- **Where:**
  - **Organisation → New / edit entity** (UAE or Saudi Arabia) → **Country rules**:
    - overtime rates and limits
    - Ramadan dates and hours
    - the midday ban (dates, hours, and refuse, warn or off)
    - the nationals target or basis
    - annual leave
    - UAE WPS ids (the MOHRE establishment id and the bank routing code)
    - Saudi end-of-service on basic + housing
    - Show Hijri dates

    A new entity starts from its country's defaults.
  - **Organisation → Nationals:** Emiratisation and Saudization per entity.
    - UAE: the share of skilled staff, against a 10 % target.
    - Saudi Arabia: the Nitaqat bands, Red to Platinum. These are example bands; set them for your sector and size.
  - **Employees** (edit): *Nationality*, *Works outdoors*, *Ramadan hours*.
  - **Employee page:**
    - *Allowances*: housing, transport, food, other, and the annual air ticket, which shows what has accrued and has a "Ticket given today" button.
    - *Statutory & bank* adds the labour card / Iqama number, the IBAN and the bank routing code.
  - **Compliance → Monthly files → UAE and Saudi Arabia:** the WPS SIF (UAE), Mudad and GOSI (Saudi), and who is missing details.
  - **Roster:** "☀ Outdoor: works through the midday ban" on the cells affected.
  - **Attendance, Leaves and Payroll** show the Hijri date when the entity has it on.
- **Payroll for UAE and Saudi staff:**
  - **Pay:** basic and allowances, both paid by day. No HRA and no income tax.
  - **UAE overtime:** the basic hourly rate (monthly × 12 / 365 / 8) × 1.25, or × 1.5 between 22:00 and 04:00 and on the rest day. More than 2 h of overtime in a day is flagged.
  - **Saudi overtime:** (the wage hourly rate + 50 % of the basic hourly rate) for each hour. Over 720 h of overtime a year is flagged.
  - **Rest days and holidays:** every hour worked counts as overtime.
  - **GOSI** (on basic + housing, SAR 1,500 to 45,000):
    - Saudis: 9 % + 0.75 % from the employee, 9 % + 0.75 % + 2 % from the employer.
    - Everyone else: 2 % from the employer.
  - **GPSSA** (UAE nationals, AED 3,000 to 70,000): 11 % from the employee, 12.5 % from the employer.
  - **The payslip** shows the allowances, the social insurance (employee and employer) and the air ticket accrued.
- **Ramadan:** the shift ends earlier on the Ramadan dates. Late marks, overtime and pay follow the shorter day.
  - UAE: 2 h shorter, for everyone.
  - Saudi Arabia: at most 6 h, for staff marked *Ramadan hours*.
- **The midday ban:** assigning an outdoor worker to a shift that works through 12:30–15:00 (Saudi Arabia 12:00–15:00) between 15 June and 15 September is refused, unless the shift's break covers those hours. TimeGuard flags outdoor work during the ban.
- **Full & final** for UAE and Saudi staff, instead of Indian gratuity:
  - the end-of-service benefit: UAE 21 / 30 days a year, capped at 2 years' basic; Saudi ½ / 1 month a year, with the resignation reductions
  - the air ticket accrued
  - leave encashment at basic / 30
- **Annual leave:** new balances in a UAE entity have 30 days. In a Saudi entity they have 21, or 30 after 5 years.
- **Your existing data:** India entities are unchanged.
- **Different from the plan:**
  - **Saudi hour limits:** the plan said 8 h a day and 48 h a week would be checked. Those are the normal hours, so every overtime day would be flagged. The yearly overtime limit (720 h) is checked instead.
  - **Hijri dates** are on the payroll screen, not on the PDF payslip.
  - **UAE first-year leave:** the "2 days a month after 6 months" rule is not applied. New balances have 30 days.
  - **Qatar, Kuwait, Oman and Bahrain:** built later as 6D (below).

#### 6C manual checklist
- [ ] **Organisation → New entity → United Arab Emirates.** Country rules shows overtime 1.25 / 1.5 / 1.5, the midday ban 06-15 to 09-15, 12:30–15:00, and Emiratisation 10 %.
  - Fill the WPS ids (13 and 9 digits).
  - Add Ramadan dates (for testing, a week this month).
  - Tick *Show Hijri dates*.
  - Save, then add a site in it.
- [ ] **Employees:** add a worker at that site, AED 9,000, nationality **AE**, skill grade *Skilled*. Add a second worker, nationality **IN**, with *Works outdoors* ticked.
- [ ] **On the first worker's page:**
  - *Allowances*: Housing 3,000 and an Air ticket 2,400 a year.
  - *Statutory & bank*: labour card no., IBAN (AE + 21 characters), routing code.
- [ ] **Log** a few weekdays of attendance last month, one of them to 23:30. **Payroll** → compute:
  - Housing shows and there is no HRA.
  - GPSSA is 1,320 for the employee and 1,500 for the employer.
  - Overtime is paid, with the hours after 22:00 at 1.5×.
  - "No income tax" shows, and AED throughout.
- [ ] **Attendance** on a Ramadan date: the worker's shift ends 2 h earlier, so overtime starts earlier. The Hijri date shows next to the day.
- [ ] **Shifts:** make a shift 07:00–16:00 with lunch 13:00–14:00. Assign it to the outdoor worker for June–July → refused ("Midday ban"). Assign it for October → fine.
- [ ] **Compliance → Monthly files → UAE and Saudi Arabia** → download the WPS SIF. One EDR line per worker and the SCR line at the end.
- [ ] **Organisation → Nationals:** the UAE entity's share against 10 %.
- [ ] **Saudi Arabia:** a new entity, a worker with nationality **SA** (SAR 8,000 + housing 2,000). Payroll → GOSI 975 / 1,175. Mudad and GOSI download.
- [ ] **Compliance → Full & final** for the UAE worker:
  - the end-of-service benefit, the air ticket accrued, leave encashment at basic / 30
  - no Indian gratuity

### 6D. Qatar, Kuwait, Oman and Bahrain (12 Nov; you said "implement now next one")
**Plan (the defaults, shown when work started):** each country gets its own rules pack, social insurance for nationals, the end-of-service benefit by country, WPS and bank files, and 3 decimals for KWD, OMR and BHD.

**As built:**
- **Each country has its own pack.** Until now these entities had an empty "gulf" pack and their payroll said "not built yet". A migration (`c1d2e3f4a5b7`) moves existing entities to their country's pack and keeps the rules saved on them.
- **The rules.** All of them are data on Organisation → entity → *Country rules*, seeded from the public rules. **Every figure must be confirmed with the client's advisor before go-live.**

  | | Qatar | Kuwait | Oman | Bahrain |
  |---|---|---|---|---|
  | Overtime | +25 %; 21:00–06:00 +50 %; rest day +50 %; at most 2 h a day | +25 % (no night extra); rest day +50 %; 2 h a day, 180 h a year | +25 %; 21:00–06:00 +50 %; rest day +50 % | +25 %; 21:00–06:00 +50 %; rest day +50 % |
  | Ramadan | 6 h a day, everyone | 6 h a day, everyone | 6 h a day, staff marked *Ramadan hours* | 6 h a day, staff marked *Ramadan hours* |
  | Midday ban | 1 Jun – 15 Sep, 10:00–15:30 | 1 Jun – 31 Aug, 11:00–16:00 | 1 Jun – 31 Aug, 12:30–15:30 | 1 Jul – 31 Aug, 12:00–16:00 |
  | Social insurance | Qataris: GRSIA 7 % + 14 % | Kuwaitis: PIFSS 10.5 % + 11.5 % (cap KWD 2,750) | Omanis: SPF 7 % + 11.5 % and job security 1 % + 1 %; everyone: work injury 1 % (employer); cap OMR 3,000 | Bahrainis: SIO 7 % + 12 %; everyone: injury 3 % and unemployment 1 % + 1 %; expats: end-of-service 4.2 % (first 3 years), then 8.4 %; cap BHD 4,000 |
  | End-of-service (expats) | 21 days' basic a year (a day = basic / 30), after 1 year | 15 days a year for 5 years, then 26 (a month); a day = wage / 26; at most 18 months; on resignation: under 3 years none, 3–5 half, 5–10 two thirds | a month's basic a year, after 1 year | paid by SIO from the monthly contributions, so nothing is due at exit (the old 15 / 30 days tiers are kept if this is turned off) |
  | Annual leave | 21 days; 28 after 5 years | 30 | 30 | 30 |

  - Nationals get no end-of-service benefit, because their pension covers it. A tick box turns it on.
  - The social insurance is a **table**. Each line has a name, who it applies to (nationals / expats / everyone), the employee and employer %, the wage (basic, or basic + housing), the floor and cap, and optionally a range of years of service. HR can add lines or change them.
  - The end-of-service benefit is a **table of tiers** (up to year N: X days a year), with the divisor for a day's pay, the minimum service, the cap and the resignation shares.
- **Fils and baisa:** pay in KWD, OMR and BHD is worked out to 3 decimals: basic, allowances, overtime, social insurance, gross, net and the end-of-service benefit. Screens already showed 3 decimals.
- **Files** (Compliance → Monthly files → Gulf; each entity shows its own buttons):
  - **Qatar:** the WPS SIF (Qatar Central Bank layout, CSV), and the GRSIA contributions (Excel).
  - **Oman:** the WPS SIF (Central Bank of Oman layout, CSV; civil id for Omanis, passport for others), and the SPF contributions.
  - **Kuwait, Bahrain:** a bank salary file (ID, name, IBAN, net, currency), and the PIFSS / SIO contributions.
  - The employer details for the WPS files (establishment id or CR number, the payer bank and account) are on Country rules. Each employee needs their ID (QID / Civil ID / CPR), IBAN and bank code on *Statutory & bank*. The bank code field now takes 3 to 9 letters or digits; in the UAE it is still the 9-digit routing code.
- **Full & final** uses the country's end-of-service rules. The "not built yet" warning is gone.
- **Different from the plan / not built yet:**
  - The WPS layouts follow the public specifications. Banks differ, so **check them once with the client's bank** before the first real upload.
  - GCC nationals working in another GCC country (for example a Kuwaiti in Qatar) are covered by their home country's scheme. That is not built; for now they count as expats.
  - Overtime on public holidays uses the rest-day rate. Kuwait pays +100 % on holidays, so that difference is not applied.
  - Social insurance rates change. Bahrain's and Oman's are being raised year by year, so check them every January.
- **Test results (12 Nov):** see *Latest automated results* at the top.

#### 6D manual checklist
- [ ] **Organisation → New entity → Qatar.** *Country rules (Qatar)* shows the midday ban 06-01 to 09-15, 10:00–15:30, end-of-service *21 days' pay a year*, and *GRSIA pension 7 / 14 %*.
  - Fill the WPS establishment id, the payer bank and the IBAN, then save. Add a site in it.
- [ ] **Employees:** add a Qatari (nationality QA, QAR 20,000) and an Indian (IN) worker at that site. Log a few weekdays of attendance last month. **Payroll:** the Qatari has GRSIA 1,400 / 2,800; the Indian has none.
- [ ] **Statutory & bank** for both: QID, IBAN (QA…) and bank code (e.g. QNB). Finalise the payroll. **Compliance → Monthly files** → *WPS SIF (Qatar)* downloads a CSV with both workers.
- [ ] **Kuwait:** a new entity, a worker on KWD 650.125. The payslip shows 3 decimals (fils). A Kuwaiti has PIFSS; an expat has none.
- [ ] **Full & final** for a Kuwaiti expat with 7 years' service: the end-of-service benefit is 15 days × 5 + 26 days × 2 at wage / 26. On resignation at 4 years it is half.
- [ ] **Bahrain:** an expat's payslip shows the employer's SIO end-of-service share (4.2 % in the first 3 years). Their full & final shows the end-of-service benefit as *paid by the social insurer*.
- [ ] **Change a rule:** on Country rules, edit an insurance % or an end-of-service tier, then compute again. The new figure is used.

### Run payroll for everyone (plan for approval, 12 Nov)
**Why:** today HR computes payroll one employee at a time, and the monthly files (PF ECR, ESIC, NEFT, SIF, Mudad) include only those computed. For a plant with hundreds of workers, that doesn't work.

- **Run payroll (Payroll page → *Run payroll*):**
  - HR picks a month and who: everyone, an entity or a site.
  - One click computes every active employee (and anyone who left that month) in the background, with a progress bar.
  - **Results table:** name, gross, net, and *OK*, *warnings* (with the reasons) or *failed* (for example no attendance). It can be filtered and downloaded as Excel.
  - A scoped HR Head runs only their own people.
  - Each run is saved in *History*: who ran it, when, and the counts.
- **Draft → Final:**
  - A computed payroll is a **draft**. HR checks it, then **finalises** all the OK ones together (or one by one).
  - A final payroll is locked: computing again is refused until HR **reopens** it. Every step is audited.
- **Automatic run:** on the **1st of every month at 02:00**, last month's payroll is computed for everyone as a draft, and HR gets a notification with the counts. It is a setting (`PAYROLL_AUTO_RUN_DAY`; 0 = off).
- **Employees** see a payslip only once it is final.
- **Monthly files** (PF ECR, ESIC, NEFT, cash, registers, SIF, Mudad, GOSI) use **final payroll only**. The Files page says how many are still drafts.
- **Tests:**
  - Unit: run, draft / final / reopen, the lock, and scope.
  - Integration in both portal modes.
  - Playwright: run, finalise, the employee sees the payslip.
  - Claude in Chrome walkthrough, then your checklist.

**Decisions (defaults proposed)**
1. **Automatic run:** on, on the 1st at 02:00, as a draft. The alternative is manual only.
2. **Draft → final** with a lock. Only HR reopens.
3. **Employees** see final payslips only. The alternative is drafts too.
4. **Monthly files** use final payroll only. The alternative is drafts with a warning.

#### Run payroll as built (12 Nov; approved with the defaults)
- **Where:** **Payroll → Run payroll**:
  - Pick the month and who (everyone, an entity or a site) → **Run payroll**.
  - A progress bar fills, then the results table shows *OK*, *Warnings* (with the reasons), *Failed* (the reason) or *Was final* (left as it was).
  - **Finalise all OK**, finalise the ones you tick, or finalise or reopen one at a time.
  - **Excel** of the run, and the **History** of runs (manual and automatic).
- **Draft → final:**
  - Every computed payroll is a **draft**. A final one is locked: *Compute* answers "final, reopen it first".
  - Employees see only final payslips, and get a notification when theirs is final.
  - The monthly files (PF ECR, ESIC, NEFT, cash, registers, bonus, SIF, Mudad, GOSI) use final payroll only. The Files page says how many are still drafts.
- **Automatic:** on the 1st of every month at 02:00 IST, last month runs for everyone as drafts, and Group HR is notified with the counts. The setting is `PAYROLL_AUTO_RUN_DAY` (1–28; 0 = off).
- **Who:**
  - Staff who are active, plus anyone who left during the month and has attendance in it.
  - A scoped HR Head runs, and sees, only their own people's runs.
- **Your existing data:** payroll records that existed before this change became *final*, so employees still see them.

#### Run payroll manual checklist
- [ ] **Payroll → Run payroll** → last month, *Everyone* → Run. The progress bar fills, and people with no attendance show *Failed* with the reason.
- [ ] Open a *Warnings* row's warnings. Then **Finalise all OK**: those rows show *Final*.
- [ ] **One employee** tab → compute a person who is final → "final, reopen it first". On Run payroll, **reopen** them, and computing works again.
- [ ] **Sign in as an employee** whose payslip is final: they see it, and they don't see a draft one.
- [ ] **Compliance → Monthly files** for that month: the counts include only the final ones, and a note says how many are still drafts.
- [ ] **History** lists the runs. **Excel** downloads the run.

## Phase 7 A: attendance devices, with CCTV (IP cameras) first (plan for approval, 12 Nov)
**Your direction:** IP cameras are the primary source of attendance. Biometric machines (ZKTeco / eSSL) and turnstiles come second. Phone and kiosk stay as they are.

**What exists today:**
- The face model (`../Attendence/face`) reads CCTV cameras itself (`camera_worker.py`, RTSP, 5 frames a second). When it recognises someone, it posts to `POST /api/attendance/detected`.
- HRMS → Face Attendance can add, remove and see the cameras, take a snapshot, and register a face from a camera.

**The gaps for factories:**
1. **HRMS doesn't know where a camera is.** It has no site and no direction, and the detection doesn't say which camera saw the person. Check-in or check-out is guessed from the time of day.
2. **Only one face-model server.** A plant with many cameras, or plants in India and the Gulf, need one server (GPU) per plant.
3. **Nobody is told when a camera stops.** A dead camera means every worker at that gate is "absent".
4. **No proof at punch time.** No picture of the face is kept for disputes.
5. **Unknown faces create employees.** A face the model knows, but whose e-mail HRMS doesn't, quietly creates a new employee, with no site and no entity.
6. **No biometric machines.**

**A. Face-model servers (several)**
- **Organisation → Devices → Face servers:** a name, URL, API key, its own webhook secret, and the sites it serves. HRMS checks each one every minute: online, version, cameras, GPU.
- Today's single setting becomes the first server, so nothing changes.

**B. Cameras in HRMS**
- **Each camera has:**
  - a name, its **site**, its **server**
  - a **direction**: *Entry* (check-in), *Exit* (check-out), *Both* (by time of day, as today), or *Watch only* (no attendance)
  - the RTSP address, kept encrypted in HRMS and sent to its server
- **The model reports which camera saw the person.** So:
  - An entry camera's first sighting is the check-in.
  - An exit camera's last sighting is the check-out.
  - A *Both* camera follows the shift windows, as today.
- **Seen at another site's camera:** recorded and flagged, like the kiosk's "other site". A person who works at two sites can be marked as allowed.
- **Devices page:** a live grid of every camera, showing online, last frame, faces now and today's count, with the snapshot.

**C. Camera health: the camera is the attendance**
- **Offline alerts:** a camera with no picture for **10 minutes** → the HR Heads of its entity get a notification, and it goes into the daily e-mail. Another notification follows when it comes back.
- **Downtime shows on Attendance:** "Gate 2 camera was offline 09:05–09:40". A TimeGuard rule ties a missing check-in to the camera being down, so HR knows to correct it rather than mark the person absent.

**D. Proof at punch time**
- **The picture:** the face picture from the moment of the punch is kept with the punch, shown in the punch timeline, and visible to HR (and to the employee, for their own).
- **Retention:** kept **90 days**, then deleted. This is a setting, because of India's DPDP Act and the UAE / Saudi PDPL.

**E. Unknown faces**
- **No more auto-created employees:** a detection whose e-mail HRMS doesn't know goes to a **review list** (Devices → *Not matched*), with the picture. HR links it to an employee, or ignores it.
- **Today's behaviour:** it creates employees, and stays available as a setting.

**F. Biometric machines and turnstiles (ZKTeco / eSSL)**
- **Push (ADMS / iclock):** the machine sends punches to HRMS by itself; most ZKTeco and eSSL models do this.
- **Each machine has** a serial number, its site and its direction.
- **Each employee has** a **device user ID**, the number enrolled on the machine.
- **Machine status:** online / offline from its heartbeats, with the same offline alerts as the cameras.
- **CSV / USB import:** for machines that can't push (the eTimeTrack / USB export format).
- **Turnstiles** on the same protocol work the same way.

**G. One timeline, from every source**
- **Merged and de-duplicated:** punches from the camera, the machine, the phone and the kiosk land on the same day. The same direction within **2 minutes** counts once.
- **Each punch shows its source:** camera name, machine, phone or kiosk.

**H. Changes to the face model (`../Attendence/face`)**
- **The changes:**
  - send the camera id with each detection
  - send the face picture
  - report each camera's health
  - take its cameras from HRMS
- **Old versions still work:** a model without these changes keeps working as today (the *Both* direction, no picture).

**I. Tests**
- **Unit tests:**
  - entry, exit and both
  - other site
  - de-duplication
  - unknown faces
  - offline detection and alerts
  - ADMS parsing
  - retention clean-up
- **Integration tests (both portal modes):** the face stub, extended with camera ids, health and pictures, and a **simulated ZKTeco machine** that pushes real ADMS messages.
- **Face model:** its own tests for the new fields.
- **Playwright:** add a server and a camera; a camera goes offline → alert; an entry / exit day; a not-matched face linked; a machine punch.
- **Claude in Chrome:** a walkthrough, then your checklist.

**Decisions (defaults proposed)**
1. **Several face-model servers**, one per plant, each serving its sites.
2. **Camera direction:** *Both* by default, which keeps today's behaviour. Set *Entry* / *Exit* per camera.
3. **Seen at another site:** record it and flag it. The alternative is to refuse.
4. **Unknown faces:** go to the review list. No more auto-created employees.
5. **Face pictures:** kept with each punch for **90 days**.
6. **Offline alert:** after **10 minutes**, to that entity's HR Heads.
7. **The face model changes (H):** done in `../Attendence/face`, keeping old versions working.
8. **Biometric:** ADMS push and CSV import, tested with a simulator until a real machine is available. If you know the client's machine model, tell me.

#### 7A as built (12 Nov; approved with the defaults)
- **Where:** a new **Devices** page (Workforce menu), with these tabs:
  - **Cameras:**
    - Every camera has its site, direction (*Entry*, *Exit*, *Both*, *Watch only*), server, last picture, faces in view and today's punches.
    - It shows *Online*, or *Offline since …*. *Picture* shows the live snapshot.
    - **Add camera:** name, site, direction, server, RTSP address. The password is kept encrypted and never shown again.
    - **Import** the cameras a server already has. **Check now** checks them all at once.
  - **Face servers** (Group HR): one per plant, each with its own webhook secret, shown once. The Face Attendance settings stay the default server.
  - **Biometric machines:**
    - ZKTeco / eSSL machines that contacted HRMS (ADMS push). A new one shows *Waiting*; HR gives it a site and a direction, then *Turn on*.
    - **Import punches from a CSV**, for machines that can't push.
  - **Not matched:** faces the camera knew whose e-mail is no employee's, with the picture. *Link* it to an employee (its punches are recorded, and that face is them from then on), or *Ignore* it.
  - **Outages:** each day's offline cameras and machines.
- **Attendance:**
  - Each punch shows its source and the camera or machine ("CCTV · Gate 1 entry"), and a camera icon opens the face picture.
  - An orange banner lists the devices that were offline that day.
- **Employees:** *Device user ID* (the number on the machines, one per person) and *Works at several sites*.
- **How a punch is made:**
  - An *entry* camera or machine gives the first check-in. Seeing them again there changes nothing.
  - An *exit* camera or machine moves the check-out to the latest time they were seen.
  - A *Both* camera or machine goes by the shift's windows, as before. A *watch-only* camera records nothing.
  - The same camera or machine again within **2 minutes** counts once. An exit right after an entry is not a repeat.
  - **Another site's camera or machine:** the punch is recorded and flagged, unless the person is marked *Works at several sites*.
- **Camera health:**
  - Checked every minute. A camera with no picture for **10 minutes**, or whose server doesn't answer, opens an outage, and the HR Heads of its entity get a notification. Another follows when it is back.
  - **TimeGuard** shows *Camera was offline at check-in time* for people with no check-in, or a late one, while their entry camera was down.
- **Unknown faces** no longer create employees: they wait on *Not matched*. The old behaviour is the setting `CAMERA_AUTO_CREATE_EMPLOYEES`.
- **Face pictures** are kept with each punch for **90 days** (`FACE_PHOTO_RETENTION_DAYS`), then deleted every night. An employee sees their own; HR sees all.
- **Machines:**
  - They call `/iclock/...` on the HRMS address. The frontend passes it to the backend, so the same address users use works.
  - Only a known serial number that HR turned on counts. The ADMS protocol has no password, so keep the machines on the factory network or a VPN.
- **The face model (`../Attendence/face`):**
  - Each CCTV punch now sends the camera id, its name and a small face picture (`SEND_FACE_PHOTO=1`; 0 = off). The outbox keeps the camera for a resend.
  - It has 3 new tests (11 in all pass).
  - Older HRMS versions ignore the new fields, and an older model still works with this HRMS, as *Both* with no picture.
- **Your existing data:** nothing changes until you add cameras on Devices. Cameras already on the face model can be imported.
- **Not done yet:** a real ZKTeco / eSSL machine and a real multi-camera plant haven't been tried. A simulator and the face stub were used.

#### 7A manual checklist
- [ ] **Devices → Cameras → Add camera:** a real RTSP camera (or the face model's test camera), site, *Entry*. The card turns *Online*, and *Picture* shows it.
- [ ] Walk past it: **Attendance** shows the check-in as "CCTV · *camera name*", and the camera icon shows your face.
- [ ] Add an *Exit* camera (or switch one): walking past it later moves your check-out.
- [ ] Unplug a camera (or give it a wrong address) for 10 minutes:
  - It shows *Offline since …*, and HR gets "Camera offline".
  - Attendance shows the orange banner.
  - Plug it back in, and "back online" follows.
- [ ] Register a face on the model with an e-mail that is no employee's, then walk past. **Devices → Not matched** shows it with the picture. *Link* it to an employee, and their punch appears.
- [ ] **Employees:** set a worker's *Device user ID*.
  - If you have a ZKTeco / eSSL machine, point its ADMS / Cloud server at the HRMS address. It shows *Waiting* under Biometric machines; give it a site, then *Turn on*, and punch on it.
  - Otherwise, import a CSV with "User ID,DateTime".
- [ ] A worker seen at another site's camera is flagged. Tick *Works at several sites* and they aren't.
- [ ] **Devices → Face servers** (Group HR): add a second server and copy its secret.

## Phase 7 C: Hindi and Arabic on the workers' screens (12 Nov; you asked to build it in parallel)
**Plan (the defaults, shown when work started):**
- The workers' own screens come in **English, हिन्दी and العربية**, and Arabic is laid out right to left.
- Each employee's choice is saved on their account. The kiosk and the sign-in page keep their choice on the device.
- HR screens stay in English for now.
- There is no new library: a small translation file per screen.
- A native speaker checks the Hindi and Arabic.

**As built:**
- **Translated:**
  - Sign-in (58 texts)
  - **Punch**, the phone (71)
  - **Kiosk**, the gate tablet (30)
  - the menu and the phone's bottom tabs, with page titles
  - the header
  - *My overtime*
  - the leave request form
  - *My Payroll*
- **Choosing the language:**
  - Each of those screens, and the header, has a **language switch**.
  - The choice is saved on the employee's account (`employees.language`), so it follows them to any phone.
  - On the kiosk and the sign-in page it stays on that device.
- **Arabic:** the page turns right to left (`<html dir="rtl">`), the menu opens from the right, and times, amounts and IDs stay in Latin digits and left to right.
- **My Payroll (new):**
  - Employees now see their **final payslips** on screen, by month: net pay, paid days, earnings and deductions (Gulf allowances and GOSI / GPSSA included), and the Hijri month where it is on.
  - Before this, employees had no payslip on screen at all.
- **Tests:**
  - A Playwright test checks that every text exists in all three languages with the same `{placeholders}`, and covers the sign-in switch, RTL, and an employee's saved language.
  - The English stayed word-for-word, so the existing tests still pass.
- **Not done:** the **PDF payslip stays in English**. Its PDF engine (xhtml2pdf) can't join Hindi letters or Arabic script correctly. To get Hindi / Arabic PDFs, the PDF engine has to change (WeasyPrint, which adds system libraries to the backend image). That is your decision.
- **To check:** the Hindi and Arabic are first drafts. A native speaker should read `frontend/src/i18n/messages/*.js` before the workers see them.

#### 7C manual checklist
- [ ] **Sign-in page** → the language switch (top corner) → *हिन्दी*: the form is in Hindi. Then *العربية*: the page turns right to left. Sign in.
- [ ] **As an employee:** choose Arabic in the header. Sign out, then sign in on another browser: it is still Arabic.
- [ ] **Punch** on a phone (or DevTools device mode) in Hindi and in Arabic: the buttons, messages and today's punches are translated, and times stay as 09:05.
- [ ] **Kiosk:** switch the language on the tablet: the greeting after a face is in that language.
- [ ] **Leaves → Request leave** and **Attendance → My overtime** in Hindi.
- [ ] **My Payroll** (an employee with a final payslip): the month list opens to the breakdown, in their language.
- [ ] Ask a Hindi and an Arabic speaker to read the texts (`frontend/src/i18n/messages/`).

## Phase 7 B: WhatsApp / SMS to employees (12 Nov; you said "implement next phase")
**Plan (the defaults, shown when work started):**
- **Providers:**
  - WhatsApp Cloud API (Meta)
  - Twilio (SMS or WhatsApp)
  - **Test mode**: the default, which records the message and sends nothing until the client's account exists
- **When a message goes:**
  - a payslip is final
  - leave is approved or rejected
  - overtime is approved or rejected
  - an attendance correction is decided
  - the shift changes
- **Language:** each message is in the employee's language.
- **Consent:** only staff with a phone number who said yes get messages.

**As built:**
- **Messaging page** (Workforce menu, HR; changes by Group HR only):
  - **Settings:** the provider (Test / Meta / Twilio / Off) and the channel (WhatsApp / SMS).
  - **Events:** each one on or off, with its WhatsApp **template name** and its parameter order (`{{1}} name, {{2}} month, …`).
  - **Credentials:** the provider's details. Tokens are stored encrypted and never shown again.
  - **Send test** to an employee.
  - **Log:** every message, with the number masked, the text, the language and the status: test / sent / failed with the reason.
- **Employees:**
  - A card on their dashboard: **"Messages on WhatsApp / SMS: Yes, send me messages"**, in their language.
  - The time they said yes is kept (`whatsapp_opt_in_at`), because WhatsApp requires consent.
- **Phone numbers:**
  - Saved without a country code, a number gets its entity's code (India +91, UAE +971, Saudi Arabia +966, …).
  - A number with + is used as it is.
- **Texts:** a message for every event in English, Hindi and Arabic. Leave types are named in the language.
- **WhatsApp templates:** WhatsApp only allows business-initiated messages from templates Meta has approved.
  - The client creates one per event and language in their WhatsApp Business account, with the parameters in the order shown on the page. The defaults are named `hrms_<event>`.
  - SMS through Twilio sends the text as it is.
- **A failed message never stops the HR action:** the leave is still approved, and the log shows why the message failed.
- **Not built yet:**
  - delivery or read receipts from the provider (webhooks)
  - employees replying by WhatsApp
  - messages for anything other than the events above
- **Tests:**
  - **Unit tests:** with a fake HTTP client.
  - **Integration and Playwright:** in test mode.
  - **Safety:** a guard makes any test that tries to reach a real messaging API fail.

#### 7B manual checklist
- [ ] **Messaging:** the provider is *Test mode*. Choose an employee with a phone number → *Send test*. The log shows the message (number masked) with status *test*.
- [ ] **Sign in as that employee** → Dashboard → tick *Yes, send me messages*. Choose Hindi in the header.
- [ ] **As HR:**
  - Approve overtime for them, approve their leave, and finalise their payslip on Run payroll.
  - Each one shows in the Messaging log, in Hindi.
- [ ] **An employee who didn't say yes:** their decisions show no messages.
- [ ] **When the client's account is ready:**
  - Choose *WhatsApp Cloud API* (phone number ID + access token) or *Twilio*.
  - Create and approve the templates.
  - *Send test* to your own phone.

## Phase 7 D: the shop floor (12 Nov; you said "now work on next phase")
**Plan (the defaults, shown when work started):** piece-rate pay and production incentives, a skills matrix with line staffing, canteen meals deducted with payroll, and safety (incidents and PPE).

**As built:**
- **New page: Shop floor** (Workforce menu; HR and managers). Its tabs:
  - **Production:** the day's good and rejected pieces per worker and operation, for a line or all my people. Managers enter pieces only for their direct reports; HR enters them for anyone. A signed-off month is locked. Entering 0 and 0 removes an entry.
  - **Operations (HR):** each operation has a code, name, unit, rate per piece, an optional daily target and an incentive rate above that target. An operation can be turned off.
  - **Lines & staffing:** HR sets up lines with a site, a headcount and skill needs, e.g. "2 people at Welding level 3+". For any date, each line card shows present against headcount, the absent names, and the gaps. Managers see this tab as *Staffing*.
  - **Skills:** a matrix of people × skills with levels 1–4 (learning → can train others). A skill that needs a certificate needs its valid-until date, and an expired certificate counts as no skill. A list shows certificates expiring in the next 30 days.
  - **Canteen (HR):** pick a date, a meal and a price, then tick who ate. The list replaces that day's list. A month summary shows the totals per person.
  - **Safety:**
    - Summary cards: days since the last lost-time injury, this month's incidents by kind, open incidents and days lost.
    - PPE due for replacement. Only the latest issue of each item counts.
    - The incident form. **Anyone** can report an incident through the API, but on screen the form is on this page (HR and managers). Reporting notifies HR. Only HR closes an incident.
    - PPE issue.
- **Pay:**
  - **New pay basis: Piece rate** (Employees form). A piece-rate worker is paid good pieces × rate, with no basic or HRA.
  - Workers on any other pay basis get the **production incentive**: (good pieces − daily target) × incentive rate, on each day above the target.
  - Both show as an earnings line on the payslip, in all three languages.
- **Canteen deduction:** meals are deducted in that month's payroll as *Canteen (N meals)*. The deduction counts toward the legal limit on total deductions (50%), so a worker with no pay that month has nothing deducted.
- **Employees form:** a **Production line** select appears once a line exists.
- **Fixed while testing:** the incident time is the site's local time, as typed on the form. The server used to compare it with UTC, so a time an hour ago in India was refused as "in the future".
- **Not built yet:** piece counts from machines or scanners (they are typed in), canteen meals from a kiosk or coupon scan, and a line-wise production report.
- **Test results (12 Nov):**

  | Suite | Result |
  |---|---|
  | Unit | 344 passed |
  | Integration (all roles) | 390 passed |
  | HR-only portal | 28 passed |
  | Playwright | 68 passed |

  - Migration roundtrip: OK.
  - Claude in Chrome: added an operation, entered production, reported an incident and closed it. No console errors.
  - Also fixed: a flaky overtime Playwright test. It chose from only 25 dates, and each run used one up.

#### 7D manual checklist
- [ ] **HR → Shop floor → Operations:** add *STITCH*, rate 2.5, target 300, incentive 1.5.
- [ ] **Lines:** add *Line A* with headcount 3 and *Welding level 3+ × 2*. In Employees, put two people on Line A. Set one of them to *Piece rate*.
- [ ] **Production:**
  - Enter 400 good and 10 rejected for the piece-rate worker.
  - Enter 360 for a monthly worker.
  - Compute payroll: the piece-rate worker gets 400 × 2.5 = ₹1,000 *Piece-rate pay*, and the monthly worker gets 60 × 1.5 = ₹90 *Production incentive*.
- [ ] **Sign in as Carol (a manager):** she sees only her own team on Production and has no Operations or Canteen tabs.
- [ ] **Skills:** give someone *Welding* level 3. The Line A card's gap changes.
  - Add a skill that needs a certificate.
  - Without a date, it is refused. With a date 10 days away, it shows under *expiring*.
- [ ] **Canteen:** tick 3 people for lunch at ₹30 and save. The month summary shows it, and their payroll shows *Canteen (1 meals)* ₹30.
- [ ] **Safety:**
  - Report a near miss. HR gets a notification.
  - Close it as HR.
  - Issue safety shoes with a replace-by date in the past. They show as overdue.
- [ ] **Hindi or Arabic:** the employee's payslip shows the piece-rate or incentive line in that language.

## Phase 8: go-live: client data and integrations (plan for approval, 12 Nov)

### Why this phase
A check of the code shows three gaps that stop a factory from going live:
- **Employees can only be added one at a time.** The only bulk import is for device punches (CSV).
- **Opening balances can't be loaded.** There is no way to bring in leave or loan balances.
- **Factory workers often have no email,** but login needs one and every employee must have one. There is no employee code either, and no rule that makes a new user change their password at first login.

The client's factories have hundreds to thousands of workers. Entering them one by one is not realistic, so this is the biggest blocker to go-live.

### 8A. Bulk registration and data import (first)
1. **Bulk employee registration (Excel):**
   - **Template:** Employees → *Bulk import* downloads it. The columns:
     - **Identity:** employee code, name, email (optional), phone, nationality, joining date
     - **Work:** site, department, designation, manager (by employee code), shift, line, skill grade
     - **Pay:** pay basis, salary or rate, agency
     - **IDs:** device user ID, statutory and bank IDs (PAN, UAN, ESIC, QID / Iqama / Civil ID, IBAN, bank code)
   - **Upload and check first.** Every row is validated before anything is saved. Errors show by row and column, for example "Row 14: site 'Plant 3' not found" or "duplicate code".
   - **Save:** either skip the rows with errors and save the rest, or save nothing until all rows are clean. Up to 5,000 rows a file.
   - **Re-upload updates.** People are matched by employee code: new ones are created and existing ones are updated.
2. **Login and passwords (proposed defaults):**
   - **Employee code:** a new field, unique. Login works with the email **or** the employee code.
   - **No email:** the employee signs in with their employee code. The system keeps an internal id for them, which is never shown on screen.
   - **Temporary passwords:** each new employee gets one. After the import, a *credentials sheet* (Excel) can be downloaded **once**, for HR to print and hand out.
   - **First login:** the password must be changed.
3. **Opening data import,** with templates in the same way:
   - leave opening balances
   - loan and advance balances still to be recovered
   - Gulf allowances (housing, transport, air ticket)
4. **Bulk face enrolment:**
   - HR uploads a ZIP of photos, each named by employee code (e.g. `E1023.jpg`).
   - Each photo is sent to the face model by URL.
   - A report shows who was enrolled and which photos failed (no face found, or the code doesn't match anyone).
   - Cameras (CCTV) are the main attendance source, so this is needed before they can mark attendance.

### 8B. Integrations
- **Accounting export:** the payroll journal for Tally (XML) and as a general-ledger CSV (for SAP or Zoho).
- **API keys and webhooks for the client's ERP.** Events: a punch, a leave approval, a final payroll.

### 8C. Factory dashboard (optional)
By site and line, on one screen: today's attendance, overtime cost, production and safety.

### Tests
The usual gate, plus a load test of 2,000 rows. Then the manual checklist for you.

### Decisions for you (proposed defaults)
1. **Workers without email sign in with their employee code.** (Recommended.)
2. **A temporary password each, given out on a one-time credentials sheet, changed at first login.** The alternative, one common default password (e.g. the joining date), is easy to guess, so it is not recommended.
3. **Order:** 8A first, then 8B, then 8C.

### 8A as built (12 Nov; you said "ok isse implement kro")
- **New page: Employees → *Bulk import*** (`/employees/import`, HR only). Its tabs are Employees, Leave balances, Loans, Allowances and Face photos.
  - **Template:** *Download template* gives an Excel file with the columns, an example row, and a *Help* sheet that says what goes in each column. A `.csv` with the same headers works too.
  - **Check file:** nothing is saved. The page shows:
    - a summary: rows, OK, with errors, will be added, will be updated
    - every problem by row and column (for example "Row 4, Email: Not a valid email address", "Row 7, Site: No active site called 'Plant 9'")
    - a preview of the first rows
  - **Import, in one of two modes:** *Import the good rows, skip rows with errors* (the default), or *Import nothing unless every row is correct*. Up to 5,000 rows in one file.
  - **Updates:** people are matched by **employee code**, otherwise by email. Someone added by hand earlier gets their code this way. On an update, a blank cell leaves that field as it is, and the password is never touched. A file of changes needs only the *Employee code* column plus the columns being changed.
  - **What an employee row can set:**
    - Identity: code, name, email, phone, nationality, joining date, language
    - Work: role (employee or manager; **not HR Head**), designation, department (created if new), site, division, manager (their employee code, which may be in the same file), shift (assigned from the joining date), production line
    - Pay: employment type, pay basis, salary or rate, agency
    - Other: skill grade, device user ID, outdoor / Ramadan hours / several sites, and all the statutory and bank IDs (UAN, PF, ESIC, PAN, bank, IFSC, payment mode, labour card / Iqama / QID / Civil ID / CPR, IBAN, bank code). These are checked by the same rules as the *Statutory & bank* form.
- **Signing in:**
  - **Employee code:** a new field (unique; letters, digits and `- _ / .`). Login takes the email **or** the employee code, and the code is not case-sensitive. The login page now says *Email or employee code*.
  - **No email:** the system keeps an internal id `<code>@no-email.hrms.internal`. `.internal` is reserved for private use, so no email can ever be delivered there, and the screens never show it: they show *No email*. Broadcast email copies skip these people.
  - **Temporary password:** each new person gets a random 12-character one, with no look-alike characters (0/O, 1/l/I).
  - **Login sheet:** after an import, *Download login sheet* gives an Excel with the code, name, what to sign in with, and the temporary password. **It can be downloaded once.** It is stored encrypted until then and wiped as it is downloaded. A second try says when it was taken. If someone loses theirs, HR resets their password on the Employees page.
  - **First sign-in:** the person sees only *Set your own password*. The server refuses everything else ("Change your password first") until they do.
- **Opening data** (same check-then-import flow):
  - **Leave balances:** the year's total, the days used and the days carried over. A re-upload replaces them.
  - **Loans and advances:** the balance left, the monthly instalment and the first recovery month.
  - **Allowances (Gulf):** housing, transport, food, other and the air ticket, each from a date.
  - **Codes first:** these match people by employee code, so the employees must be imported first.
- **Face photos:**
  - **The ZIP:** photos named by employee code: `E1023.jpg`, `E1023_2.jpg`, `E1023 (3).jpg`. Every photo of a person is sent to the face model together (3 or more recommended).
  - **The run:** it happens in the background, and the page shows progress and a result per person: *Enrolled*, *Failed* (no such code, photo over 8 MB, the model refused it) or *Skipped* (inactive).
- **History:** *Recent imports* lists each import: who ran it, when, the counts, and whether its login sheet is still waiting to be downloaded.
- **Speed:** 2,000 employees are checked and created in about 15 seconds. Temporary passwords use a lighter password-hash setting, because they are random and replaced at the first sign-in; your own passwords keep the normal setting.
- **Different from the plan / not built yet:**
  - **HR Heads** can't be created by import (on purpose). Add them on the Employees page.
  - **Single add:** the *Create user* form on the Employees page still needs an email. Workers without one come in through Bulk import.
  - **Shifts in the Gulf:** a shift from the import is not checked against the summer midday ban for outdoor staff. Assign those shifts on the Shifts page, which checks it.
  - **Bulk deactivation** isn't built (set people inactive on the Employees page).
- **Test results (12 Nov):** see *Latest automated results* at the top.

#### 8A manual checklist
- [ ] **Employees → Bulk import → Employees → Download template.** Fill 3 rows:
  - one with no email
  - one with an email, whose *Manager's employee code* is the first row's code
  - one with a mistake (e.g. Site "Plant 99", Monthly salary "abc")
- [ ] **Check file:** the summary says 2 OK and 1 with errors, and the errors table names the row and the columns. Nothing is added yet.
- [ ] **Import 2 rows.** The result says 2 new and 1 skipped. **Download login sheet**: it opens in Excel with both temporary passwords. Click it again under *Recent imports*: it is no longer offered.
- [ ] **Employees list:** the first person shows *#code* and *No email*. The second person's manager is the first.
- [ ] **Sign out, then sign in with the first person's employee code** (lower case works) and the temporary password. Only *Set your own password* shows. Set it, and the app opens. Sign out and in again with the new password.
- [ ] **Re-upload** a file with just *Employee code* and *Designation* for the first person: 1 updated, 0 new, no login sheet.
- [ ] **Leave balances:** import *earned, 2026, 15, used 2* for the first person. Their leave balance shows it.
- [ ] **Face photos:** a ZIP with `CODE.jpg` and `CODE_2.jpg` (real photos) → *Enrolled*. A photo named with an unknown code → *Failed: No employee with code …*.
- [ ] **Try *Import nothing unless every row is correct*** with the file that has an error: nothing is imported.

### 8B and 8C as built (13 Nov; you said "8B and 8C implement kro then test kro", while you test 8A)
**8B: a new page, *Integrations*** (Workforce menu; HR only). Its three tabs:
- **Accounting:** the month's **final** payroll as one journal per company (entity).
  - **Debits:** salaries and wages (basic, allowances, bonus, piece-rate pay) and overtime, both split by **department as the cost centre**, plus the employer's PF, social insurance and LWF.
  - **Credits:**
    - net salaries payable
    - PF, ESI, TDS, professional tax, LWF and social insurance payable
    - loan recoveries
    - other deductions (fines, canteen)
  - **Balance check:** the screen shows *Balanced* when debits equal credits. A difference of a few paise from rounding goes to *Rounding Off*; anything bigger shows as *Not balanced*.
  - **Ledger names:** each ledger can be renamed to match the client's chart of accounts, e.g. "5100 Wages".
  - **Tally XML:** a Journal voucher (`PAY-YYYY-MM-<entity>`) dated the last day of the month, to import in Tally. Each ledger is added up across departments; the cost centres are in the CSV.
  - **GL CSV:** date, journal number, account, cost centre, debit, credit and currency, for SAP, Zoho or any accounting software.
  - **Currencies:** KWD, OMR and BHD use 3 decimals.
  - **Drafts:** a month with only draft payroll says to finalise it first.
- **API keys:** a read-only API for the client's ERP.
  - **The key:** HR names the key and ticks what it may read: Employees, Attendance, Final payroll, Leaves. The key (`hrms_xxxxxxxx_…`) is **shown once**. Only its SHA-256 is stored. Each key can be revoked.
  - **Calling it:** the ERP sends the header `X-API-Key`:
    - `GET /api/v1/employees`: no salaries; no internal ids for workers without an email
    - `/api/v1/attendance?from&to`: at most 62 days
    - `/api/v1/payroll?year&month`: final payroll only
    - `/api/v1/leaves?from&to`
  - **Lists:** each one pages with `limit` (up to 500) and `offset`.
  - **Rules:** nothing in this API writes data, and no other route accepts an API key.
- **Webhooks:** the HRMS POSTs JSON to the client's address when something happens.
  - **Events:**
    - a punch (camera, machine, phone or kiosk)
    - a leave approved or rejected
    - payroll finalised
    - a new employee (from the form or bulk import)
  - **Signing:** each delivery carries `X-HRMS-Event`, `X-HRMS-Delivery`, `X-HRMS-Timestamp` and `X-HRMS-Signature: sha256=<HMAC of the body>`. The signing secret is shown once and stored encrypted.
  - **Sending:**
    - Deliveries happen in the background, so they never slow down or break the HR action.
    - Up to 3 tries are made. A receiver that refuses (4xx) isn't retried.
    - Each delivery is logged: when, the answer, and the number of tries.
    - *Send test* sends a "ping" straight away.
  - **Addresses:** http(s) only. This machine (localhost) and link-local / cloud-metadata addresses are refused, also when a name points there at send time. Private network addresses are allowed, because an ERP inside the factory lives there.

**8C: a new page, *Factory dashboard*** (Overview menu; HR for their scope, managers for their own team). It covers one day:
- **Attendance:** present (count and %), absent (including not in yet), late and on leave, by site; plus the late list (with times) and the absent list.
- **Overtime:** the hours today and this month, and the month's estimated cost (each person's hourly rate × their shift's overtime rate), shown per currency.
- **Lines:** for each line, present against headcount, the staffing gaps (skills), today's good and rejected pieces, and the reject %.
- **Safety:** days since the last lost-time injury, open incidents, and incidents this month.
- **Cameras and machines:** online against total for each site, with the offline ones named, and today's unmatched faces.
- **Filters and refresh:** the date and site can be changed (sites for HR only), and the page refreshes every 60 seconds.

**Testing alongside you:** the tests ran on a second test stack (`hrms-e2e2`: web 5195, API 8041 / 8042) so they wouldn't disturb your 8A testing on 5185. `docker-compose.e2e.yml` now takes its ports and image tag from environment variables; its header shows how. The webhook tests send only to the test stub's receiver.

**Not built yet:**
- Writing into the ERP through the API (it is read-only).
- Webhooks for other events (say which ones you want).
- Tally cost-centre allocation (the GL CSV has the cost centres).
- The dashboard's overtime cost is an estimate until payroll is computed.

#### 8B / 8C manual checklist
- [ ] **Integrations → Accounting:** pick a company and a month whose payroll is **final**. The journal shows *Balanced*, with salaries by department.
  - Rename *Salaries & Wages* to your ledger name, then **Save**.
  - Download **Tally XML** and import it into a Tally test company (the ledgers must exist there), or open the **GL CSV** in Excel.
- [ ] **API keys:** create a key with *Employees* ticked and copy it.
  - With Postman (or `curl -H "X-API-Key: <key>" http://localhost:8031/api/v1/employees`) you get the list.
  - `/api/v1/payroll` answers 403 (no scope).
  - Revoke the key: it now answers 401.
- [ ] **Webhooks:** for a test receiver, use https://webhook.site (it gives you a free address) or your ERP's test address.
  - Add it with *A new employee*, copy the secret, then **Send test**: the receiver shows a "ping".
  - Add an employee: the receiver gets `employee.created`. *Deliveries* lists both.
- [ ] **Factory dashboard:** pick today. The numbers match the Attendance page: present, late and absent.
  - Pick a site.
  - With cameras on the Devices page, stop one: it shows in red as offline.
  - Sign in as a manager: only their team is shown, and there is no site picker.

### 8D as built (13 Nov; plan OK'd: "ok"; pay is not changed from the ERP)
- **The ERP can write**, with an API key that has write permissions (Integrations → API keys):
  - **`PUT /api/v1/employees/{code}`** (*Add / update employees*):
    - **What it does:** creates or updates by employee code, with the same checks as Bulk import. It can also make someone inactive (`is_active: false`).
    - **What it refuses:** **pay, pay basis, agency and role**. A body that has them is refused (422), not quietly ignored.
    - **A new employee:** gets a temporary password, which **never** goes back to the ERP. It goes on a login sheet that HR downloads once (Employees → Bulk import → Recent imports, "API: <key>").
  - **`POST /api/v1/punches`** (*Send punches*): a punch from another system, such as a turnstile, access control or another camera vendor.
    - **The fields:** `employee_code`, `time` (with a time zone, or the site's local time), `direction` in/out (or by the shift's time windows), `device`.
    - **Duplicates:** a `client_uuid` makes a resend harmless.
    - **Limits:** at most 48 hours old and not in the future. The punch shows with the source "api".
  - **`POST /api/v1/leaves`** (*Send leave requests*): the request is checked by the same rules as the app (working days, overlaps, balance, comp-off). It arrives **pending**, and the manager or HR decides in the HRMS. Short (hours) leave is asked for in the app.
  - **Audit:** every write is in the audit log under the key's name.
  - **Rate limit:** 120 calls a minute per key (`API_KEY_RATE_PER_MIN`); above that the answer is 429.
- **New webhook events (14 in all):**
  - **People:** a new employee, an employee updated, an employee made inactive.
  - **Attendance:**
    - a punch, and a flagged punch (geofence, liveness, TimeGuard)
    - a correction decided, overtime decided, a month's timesheets signed off
    - a camera or machine offline / back online
  - **Leave:** a leave request made, and a leave decided.
  - **Other:** payroll finalised, a safety incident reported.
  - **Sending:** the device events go out only once their change is saved; a cancelled change sends nothing.
- **Tally cost centres** (Integrations → Accounting): *Split salaries and overtime by department as cost centres in the Tally file*, with the cost category name (default "Primary Cost Category"). The cost category and a cost centre per department must already exist in Tally, with the same names. Off by default.
- **Factory dashboard overtime cost:** for people whose month's payroll is computed (draft or final), the cost is the payroll's actual overtime pay; for the rest it is estimated. The card shows both, e.g. "₹12,400 from payroll + ₹3,150 estimated".

#### 8D manual checklist
- [ ] **API keys:** make a key with *Add / update employees*, *Send punches* and *Send leave requests*. Then, with Postman or curl and the header `X-API-Key`:
  - `PUT /api/v1/employees/E9001` with `{"name": "Test Worker", "department": "Stores"}`: *created: true*. The login sheet is under Bulk import → Recent imports.
  - The same with `{"monthly_salary": 50000}`: refused (422).
  - `POST /api/v1/punches` with `{"employee_code": "E9001", "time": "<now>", "direction": "in", "client_uuid": "abc12345"}`: the punch shows on Attendance. Sending it again: *duplicate*.
  - `POST /api/v1/leaves` for next week: the request is *pending* on the Leaves page.
- [ ] **Webhooks:** tick *An employee made inactive* and *A leave request made*. Make the test worker inactive and request a leave: both arrive at your receiver.
- [ ] **Accounting:** tick the Tally cost-centre option. The Tally XML now has a cost-centre allocation per department.
- [ ] **Factory dashboard:** compute payroll for one person this month. The overtime card now shows "… from payroll + … estimated".

## Phase 9: go-live items with researched data and simulators (13 Nov; you said "dummy daalo internet se R&D karke, then test it")
The five go-live items need the client's own accounts, devices or advisor. Until those exist, each now has **researched public data or a simulator**, and is tested against it. None of this replaces the real sign-off.

### 1. Statutory figures (public sources, checked 13 Nov 2026)
Changed in the product. All of these are data, to confirm with the advisor:
- **India:**
  - **EPF wage ceiling ₹25,000** (S.O. 5109(E), from 17 Sep 2026; secondary sources). PF is now on the basic **up to the ceiling**; an entity can choose *PF on the whole basic*. EPS stays at ₹15,000 (G.S.R. 890(E)).
  - **LWF:** West Bengal employer **₹30** (official notice of 19 Nov 2024); Tamil Nadu ₹20 / ₹40 a year; Telangana ₹2 / ₹5 (unconfirmed).
  - **Professional tax:** Telangana added.
  - **2026 minimum wages:** Maharashtra (shops, Zone I), Karnataka (shops, Zone I), West Bengal (Zone A), Gujarat (a day). Each row names its source.
- **Gulf:**
  - **Saudi GOSI:** Saudis who joined on or after 3 Jul 2024 pay the 2024 law's rising annuity: 9.5 % (Jul 2025), 10 % (Jul 2026), then up to 11 % (Jul 2028), each side.
  - **UAE GPSSA:** from AED 20,000 the employer also pays the government's 2.5 % (15 % in all; gpssa.gov.ae).
  - **Qatar:** the contribution wage is capped at QAR 100,000.
  - **Oman SPF** (Royal Decree 52/2023):
    - Omanis: 7.5 % employee, 11 % employer for old age; job security 0.5 % + 0.5 %; work injury 1 %.
    - Everyone: sick leave 1 % and maternity 1 % (employer).
    - Expats' work injury is postponed to 2028.
  - **Bahrain SIO 2026:** 18 % in all from the employer for Bahrainis (pension 14 + injury 3 + unemployment 1). The midday ban is now 15 Jun – 31 Aug.
- **Not confirmed (sources conflict):**
  - EPS after the new ceiling; the West Bengal PT February top-up; Tamil Nadu PT (half-yearly, not added).
  - Kuwait PIFSS components; Bahrain's split after 2026; Oman sick-leave rate (1 or 2 %).
  - Maharashtra women's PT exemption (needs a gender field; not added).
  - The Labour Codes' "50 % wages" rule (in force since 21 Nov 2025) is **not** applied to PF / ESI wages yet.

### 2. Salary file layouts (from the banks' published guides)
- **UAE SIF:**
  - An **EVP** row now follows each EDR with variable pay (overtime + other); banks require it.
  - The employer id is padded to 13 digits, and the SCR's EDR count leaves out the EVPs. The SCR stays the last row.
- **Qatar SIF** (QCB layout per Commercial Bank of Qatar):
  - Proper CSV quoting.
  - Record sequence `000001`.
  - QID or visa id (one of the two).
  - The four allowance columns, the deduction reason code (99 plus a note when there are deductions), and the two extra fields.
  - "Total Records" and SIF version 1.
- **Oman:** the file name is now the Ministry's `SIF_<CR>_<bank>_<YYYYMMDD>_<001>.csv`. The field order is **not** officially published; it follows the banks' guides.
- **Saudi Mudad:** the template is only inside the Mudad portal, so it is unconfirmed. The file we make is the commonly listed columns.
- **Kuwait / Bahrain:** no public layout (Bahrain's LMRA "Enhanced WPS" 2026 template is portal-only), so they keep the generic bank file.
- **Checks:** a test checks every field against the published formats (`tests/test_wps_formats.py`).

### 3. WhatsApp / Twilio (mock providers in the test stack)
- **The mocks:** the test stack points the HRMS at mock **WhatsApp Cloud API** and **Twilio** servers (`META_GRAPH_URL`, `TWILIO_API_URL`; never set in production). They behave like the real ones: token checks (Meta 190, Twilio 20003), approved templates `hrms_<event>` in en / hi / ar, parameter counts (132000), unknown templates (132001), number checks (21211 / 21614), and Content SIDs.
- **Found and fixed:**
  - The *test* message went to WhatsApp with **no template name**. It now uses `hrms_test`.
  - Saving Twilio settings with templates failed (500).
  - **Twilio WhatsApp needs an approved Content template** (`ContentSid`): a plain text message to WhatsApp fails outside the 24-hour window (error 63016, since Apr 2025). Messaging settings now take a Content SID per event and language (`payslip_ready:hi` → `HX…`). Without one, the text goes as before (fine for SMS).
- **Other changes:** errors now show the provider's code (e.g. "Meta 132001: …"). The default Graph API version is v26.0.
- **Still needed:** the client's real WhatsApp Business account, approved templates, and Twilio Content SIDs.

### 4. Hindi and Arabic PDF payslips
- **The decision:** **WeasyPrint was not used.** It needs system libraries (pango) that this Dockerfile avoids on purpose.
- **What it uses instead:** **fpdf2 + HarfBuzz text shaping (`uharfbuzz`)** with the **Noto Sans Devanagari** and **Noto Naskh Arabic** fonts (SIL Open Font Licence, in `backend/app/fonts`). Latin falls back to Bitstream Vera, which comes with reportlab.
- **The result:** Devanagari conjuncts join (क्ष, किराया), and Arabic letters join and run right to left.
- **New endpoint:** `GET /api/payroll/record/{id}/payslip.pdf?lang=en|hi|ar`. The default is the employee's language; employees get their own final payslips only.
- **New button:** *My Payroll* has a **Download PDF** button in the employee's language.
- **Still needed:** a native speaker should still read the Hindi and Arabic wording.

### 5. ZKTeco / eSSL machine and CCTV (simulators)
- **`backend/tools/simulators/zk_device.py`:** a machine on the ADMS push protocol (pushver 2.4.1). It covers the handshake, ATTLOG upload (tab-separated; LF or CRLF), heartbeat, ping, OPERLOG and command results.
  ```
  python tools/simulators/zk_device.py --server http://localhost:8031 --sn SIM0001 --punch 1001 --status in
  ```
  The server's options now include `ServerVer` / `PushProtVer` (needed by 2.4 firmware), and the backup `/iclock/ping` heartbeat is answered.
- **`backend/tools/simulators/cctv_face_model.py`:** a camera's face recognition, posted exactly like the face model's attendance client.
  ```
  python tools/simulators/cctv_face_model.py --server http://localhost:8031 --secret e2e-webhook-secret --camera <model camera id> --email alice@company.com
  ```
- **Still needed:** a real machine and the client's cameras. The machine needs the server address under Comm → Cloud Server / ADMS.

### Research and downloads
- Three research agents read the public sources: government notices, banks' WPS guides, Meta / Twilio documentation and open-source ADMS servers. Their notes are in this session.
- Downloaded with your permission: `uharfbuzz` (PyPI) and the 4 Noto font files (notofonts.github.io).

### Later (Phase 7): devices and languages
- **Biometric and card devices:** import punches from ZKTeco / eSSL machines (very common in both regions), and turnstiles.
- **WhatsApp / SMS:** payslips, shift changes and leave decisions. This needs the client's WhatsApp Business provider account.
- **Arabic (right-to-left) and Hindi:** first on the kiosk, the payslip and the worker's own screens.
- **Shop floor:** piece-rate and production incentives, a skills matrix and line staffing, canteen, safety (PPE and accidents). ✅ Built as 7D.

### Decisions (proposed defaults)
1. **Order:** **6A first**, then **6B (India)** and **6C (UAE + Saudi Arabia)**. Qatar, Kuwait, Oman and Bahrain come after.
2. **Hosting:** **one installation per region (India, and Gulf)**, because of data-protection laws (India's DPDP Act, and the UAE and Saudi PDPL). Entities live inside each installation. The alternative is one installation for everything.
3. **Scoped HR:** **yes**. HR Heads are limited to their entities, and a Group HR role sees all.
4. **Overtime in Indian factories:** **2× by default**, with limits, and **approval before overtime**.
5. **Statutory figures:** every rate, formula and form is set up as data per country and checked with **the client's compliance advisor** before go-live. They change, and they differ by state and country.
6. **Phase 7 (devices, WhatsApp, languages):** after Phase 6.

## Recordings (Claude in Chrome walkthroughs)
These are in Browser 1's Downloads folder:
- `phase1_shifts_walkthrough.gif`
- `phase2_punch_geofence_walkthrough.gif`
- `phase3_corrections_signoff_timeguard.gif`
- `phase4_offline_kiosk_liveness.gif`
- `phase5_leave_contractors_reports.gif`
- `phase6b_india_factory_compliance.gif`
- `phase6c_gulf_payroll.gif`
- `run_payroll.gif`
- `phase7d_shop_floor.gif`

## Reset the test data
`docker compose -f docker-compose.e2e.yml down -v`, then `up -d --build`. This deletes **all** test data, including yours.
