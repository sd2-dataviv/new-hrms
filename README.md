# AI HR Management System

A full-stack HR Management System with Indian payroll compliance, leave management, AI-generated performance reviews, and a multi-level AI agent — built with FastAPI, React, and an Ollama server whose model is chosen at runtime.

---

## Quick Start

The stack (PostgreSQL, FastAPI backend, nginx-served frontend) runs with Docker Compose.

### Step 1 — Have an Ollama server
The AI features use an [Ollama](https://ollama.com) server with at least one model that can
chat and use tools (for example `qwen3.5:9b` or `llama3.1:8b`). No model name is configured:
the HRMS reads the server's model list.

### Step 2 — Configure the backend
```bash
cp backend/.env.example backend/.env
```
Open `backend/.env` and set the server (an HR Head can change it later on the AI settings window):
```
OLLAMA_URL=https://ollama.example.com
OLLAMA_API_KEY=            # only if the server needs one
```
Keep `DATABASE_URL` pointing at the compose service `db`. Choose `DEMO_MODE`
(sample company) or set `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` for a real one —
see [Environment Variables](#environment-variables).

### Step 3 — Start the stack
```bash
docker compose up -d --build
```
On start the backend runs `alembic upgrade head`, then `seed.py` (skipped if the database
already has data), then serves the API.

| Service | URL |
|---------|-----|
| Web app | **http://localhost:5175** (`/api` is proxied to the backend) |
| Backend API docs | http://localhost:8020/docs |
| PostgreSQL | `localhost:5450` (user `hr_user`, db `hr_manager`) |

Stop with `docker compose down`; data stays in the `hrms_*` volumes.

### Step 4 — Login
With `DEMO_MODE=true`, use the [demo accounts](#default-credentials-after-seed).
With `DEMO_MODE=false`, sign in with `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD`.

<details>
<summary>Running without Docker (development)</summary>

Point `DATABASE_URL` at a reachable database (e.g. `postgresql://hr_user:hr_password@localhost:5450/hr_manager`
with only `docker compose up -d db` running), then:

```bash
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1          # Mac / Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python seed.py
python main.py                      # http://localhost:8020
```

In a second terminal:
```bash
cd frontend
npm install
npm run dev                         # http://localhost:5175, proxies /api to :8020
```
</details>

### Step 5 — (Optional) Desktop attendance agent
```bash
cd backend/desktop_agent
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Copy `backend/desktop_agent/.env.example` to `.env` (next to `agent.py`) and set `API_URL`
(the HRMS web address + `/api`, e.g. `https://hrms.client-company.com/api`) and your employee
email + password, then:
```bash
python agent.py
```

### Step 6 — (Optional) Face-recognition attendance
A camera kiosk that recognises employees and fills their check-in / lunch / check-out
automatically. It runs separately from the HRMS, on the machine with the camera
(NVIDIA GPU, falls back to CPU). It is a **separate project**, `../Attendence` next to this
folder, deployed on its own as a custom model on the AI Ecosystem; the HRMS reaches it at
`FACE_MODEL_URL`. Locally: `cd ../Attendence/face && docker compose up -d --build`. Open **http://localhost:5091**, use the laptop webcam or an
RTSP IP camera, and register faces from the *Register face* tab with an HR Head login.
See `../Attendence/face/README.md`.

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | FastAPI, SQLAlchemy (sync), PostgreSQL 16, Alembic |
| Frontend | React 18, Vite, Tailwind CSS v3, TanStack Query v5 |
| AI | An Ollama server (OpenAI-compatible API); the model is chosen at runtime |
| Auth | JWT (python-jose), bcrypt |
| PDF | xhtml2pdf (full CSS + HTML template support) |
| Scheduler | APScheduler (BackgroundScheduler, IST timezone) |
| Desktop Agent | Python, pynput, psutil |

---

## Features

### Employee Management
- Create, view, update employees with full validation
- Role-based access: **Admin** (full access) and **Employee** (own data only)
- Fields: name, email, phone, department, designation, salary, employment type (full-time/part-time/contract/intern), reporting manager
- `profile_complete` flag — green checkmark when name + dept + designation + phone all filled
- Duplicate email and invalid phone number validation with clear error messages
- Edit employee modal with all fields (email is immutable after creation)

### Attendance Tracking
- Desktop agent auto-tracks keyboard/mouse activity every second
- Marks active vs idle (idle threshold: 5 min of inactivity)
- Syncs attendance log to backend every 30 minutes
- Admin can view today's attendance and per-employee monthly summary
- Late arrival and half-day detection
- Overtime tracking (daily work > 9 hours)

### Payroll — Indian Statutory Compliance
- Salary by day (see below); the currency is the entity's (Phase 6 A)
- **HRA**: 40% of basic salary
- **Overtime Pay**: the shift's overtime rate (1.5× by default) beyond the shift's overtime threshold; at least 2× in a factory entity
- **Employee PF**: 12% of basic salary
- **Employer PF**: 12% of basic salary (company cost, not deducted from take-home)
- **ESI**: 0.75% of gross salary (applicable only if gross ≤ ₹21,000/month)
- **TDS / Income Tax**: Auto-calculated — New Tax Regime 2024-25
  - ₹75,000 standard deduction
  - Slab rates: 0% / 5% / 10% / 15% / 20% / 30%
  - 4% Health & Education Cess
- **Professional Tax and LWF**: by the site's state (Compliance → PT & LWF; seeded for Maharashtra, Karnataka, Gujarat and West Bengal, to confirm with your compliance advisor)
- **Deductions**: fines, canteen, uniform, damage and loan / advance instalments (Compliance → Loans & deductions), within 3 % (fines) and 50 % (all) of wages
- Net take-home = Gross − Employee PF − ESI − TDS − Professional Tax − LWF − deductions − loan instalment
- Full salary breakdown shown in UI and on payslip PDF

**Monthly pay is by day.** Basic = monthly salary × paid days ÷ days in the month. A day is worth
1 (present, weekly off, holiday, paid leave), 1 − 2 h ÷ shift hours when late
(`LATE_DEDUCTION_HOURS`; the month's first 3 late days are allowed, `LATE_ALLOWED_PER_MONTH`), ½ for a half day or a half-day leave not worked, and 0 when absent or
on unpaid leave. Overtime is paid by the hour at the shift's rate. Employees can take **half-day
leave** (first or second half of one day, 0.5 from the balance).

### India factory compliance (Phase 6 B)
Compliance page (Workforce menu); every rate and limit is data, per state or per entity.
- **Factory entities** (Organisation → entity → Factory rules): overtime at least 2×, paid only when
  approved before it is worked (Attendance → My overtime; managers approve), and the Factories Act
  limits (hours a day / week, spread-over, overtime a quarter) flagged in payroll and TimeGuard.
- **Minimum wages** by state and skill grade (basic + VDA, from a date): pay below it is flagged.
- **Monthly files** from the computed payroll: PF ECR (EPFO), ESIC, bulk NEFT, cash register, and the
  registers (muster roll, overtime, wages, fines and deductions) as Excel.
- **Contractors**: PF / ESI challans uploaded per agency and month (missing ones flagged), and the
  contract labour licence with its expiry.
- **Statutory bonus** (April–March) and **full & final** (last salary, leave encashment, gratuity,
  notice and loan recoveries; draft, then approved).
- Staff UAN, ESIC IP, PAN and bank details are on the employee page (Statutory & bank).

### Gulf payroll: UAE and Saudi Arabia (Phase 6 C)
Each UAE / Saudi entity has **Country rules** (Organisation), seeded from the public rules and kept as data.
- Allowances (housing, transport, food, other) paid by day like the basic; the annual air ticket accrues 1/12 a month.
- No income tax. Social insurance: **GOSI** (Saudi Arabia) and **GPSSA** (UAE nationals).
- Overtime by country: UAE 1.25× (1.5× at night and on the rest day, at most 2 h a day); Saudi Arabia
  the wage hourly + 50 % of the basic hourly.
- Ramadan hours (UAE: everyone; Saudi Arabia: staff marked), and the summer **midday ban**: outdoor
  staff can't be rostered through the banned hours.
- Files: the UAE **WPS SIF**, the Saudi **Mudad** payroll and **GOSI** report (check the layouts with the bank).
- End-of-service benefit by country in full & final; annual leave by country; the Emiratisation /
  Nitaqat dashboard (Organisation → Nationals); Hijri dates where the entity turns them on.

### Leave Management
- Employees can request Earned / Casual / Sick leave
- Auto-calculates working days (excludes weekends) in the requested range
- Auto-detects LOP: if requested days > remaining balance, excess days become Loss of Pay
- Admin can approve or reject requests from a Pending Approvals panel
- Leave balance cards with used / remaining / LOP breakdown per type
- Approved LOP automatically deducted in payroll for that month
- Default entitlements: Earned 15d / Casual 12d / Sick 12d per year

**More leave (Phase 5):** half-day leave; hourly **short leave** from a monthly allowance;
**comp-off** for a worked holiday or weekly off (claimed, approved, expires after 60 days);
**carry-forward** at the new year; **HR approves too** after the manager for a leave over 3 days
or an unpaid one; and a **weekly-off scheduler** on the Roster (one person's day made off or working).

**Contractors:** **Agencies** (contact, GSTIN, default shift); a person can be agency staff and paid
**monthly**, **daily** (rate × days worked) or **hourly** (rate × hours). Agency staff get a
*contractor statement* (no PF / ESI / TDS) and each agency has a month summary with an Excel file.

**Reports:** scheduled **daily / weekly / monthly timesheet e-mails** with an Excel file (Summary,
Daily, Exceptions), *Send now*, a history to download again, a download for any range, and
**Broadcast** messages to everyone, a department or a site.

### Document Generation — 7 Types
PDF generation via xhtml2pdf (full CSS support):

| Document | Key Fields |
|----------|-----------|
| `offer_letter` | Position, start date, salary |
| `payslip` | Full Indian payroll breakdown |
| `warning_letter` | Subject, message, manager |
| `experience_letter` | Join date, last working day, tenure |
| `promotion_letter` | New position, effective date |
| `appraisal_letter` | Revised salary, effective date, leave balance table |
| `relieving_letter` | Last working day, clearance confirmation |

- All documents include reporting manager's name and designation
- Documents stored in `stored_documents/` and retrievable from employee profile
- Edit-and-regenerate: fetch HTML, edit in browser, regenerate PDF

### AI Performance Reviews
- AI-generated reviews, based entirely on real attendance and payroll data
- Periods: Q1, Q2, Q3, Q4, Annual
- Three tones: **Positive** (strengths-focused), **Constructive** (balanced), **Neutral** (data-driven)
- Sections: Overview, Attendance & Punctuality, Productivity & Engagement, Compensation Highlights, Summary & Recommendations
- Stats strip: Attendance Days, Late Arrivals, Avg Utilization
- No fabricated details — strict prompt instruction enforced
- Copy to clipboard support

### HR Policies
- Admins can add, edit, and delete company policies
- Categories: Leave, Attendance, Payroll, Code of Conduct, Benefits, Other
- AI agent fetches policies from DB when asked (e.g. "What is the leave carry-forward policy?")
- Effective date tracked per policy

### Analytics & Attrition
- HR dashboard: headcount, avg salary, attendance rate, active today
- Productivity report per employee
- Anomaly detection: flags employees with unusually low activity
- Attrition risk score per employee (0–100) based on attendance, tenure, productivity

### Audit Logs
- Every admin action logged (create/update employee, compute payroll, generate document, approve leave, etc.)
- Filterable by action type and date

### Role-based Access Control
- JWT token issued on login
- Admin-only routes protected via `require_admin` dependency
- Employees can only access their own payroll, attendance, leaves, and profile

---

## AI Implementation

The AI layer uses an **Ollama server** through its OpenAI-compatible API, with tool use and streaming.

### Which model (no model is hard-coded)
`services/ai_model.py` reads the server's model list (`/api/tags`, cached for a minute) and keeps only
models that can chat **and** call tools (embedding models are skipped). **Auto** uses the largest of
them; an HR Head can pin one on **AI Assistant → AI settings**, which also changes the server address
and key, shows the live list, and has a *Test connection* button. Changes apply at once. A pinned
model that disappears from the server falls back to Auto, with a warning. Models that "think" are
asked not to (`reasoning_effort: none`), which keeps replies fast.

### Tool Use
The LLM can call backend tools to fetch and act on real data:

| Tool | What it does |
|------|-------------|
| `get_employee_info` | Fetch employee by name or ID |
| `get_attendance_summary` | Monthly active/idle/overtime hours |
| `compute_payroll` | Calculate full Indian payroll for a month |
| `generate_document` | Create any of the 7 document types as PDF |
| `get_attrition_report` | Attrition risk score and flags |
| `get_hr_policy` | Fetch policies from DB by keyword |

### Agentic Loop
Runs up to 10 iterations — calls a tool, gets the result, decides if it needs another tool, repeats until it can answer. Handles multi-step requests like *"Compute Rahul's payroll for May and generate his payslip."*

### Conversation Memory
Full chat history passed with every request. Context is maintained across messages — *"What about Bob?"* works after asking about Alice.

### Streaming (SSE)
Responses stream token by token via Server-Sent Events:
- Words appear in real time with a blinking cursor
- Status messages shown when a tool is called (*"Fetching attendance data..."*)

### When the AI fails
- A request the server rejects (e.g. a malformed tool call) is retried once without tools, so the
  person still gets an answer
- An unreachable server, a timeout or a missing model is reported in plain words; the TimeGuard
  summary falls back to its rule-based version

### Proactive Alerts
APScheduler runs a daily job at 9:30 AM IST that checks:
- Employees absent today
- High attrition risk (score ≥ 60)
- Payroll not computed (last 3 days of month)
- Low productivity (< 30% utilization)

Alerts sent via email (SMTP) if configured, otherwise logged to console.

---

## Project Structure

```
├── backend/
│   ├── app/
│   │   ├── core/          # config, database, dependencies, security
│   │   ├── models/        # SQLAlchemy models (employee, attendance, payroll, leave, hr_policy, document)
│   │   ├── routers/       # FastAPI route handlers
│   │   ├── schemas/       # Pydantic request/response schemas
│   │   ├── services/      # Business logic (payroll, LLM, alerts, audit, documents)
│   │   └── templates/     # Jinja2 HTML templates for PDF generation
│   ├── stored_documents/  # Generated PDFs
│   ├── alembic/           # DB migrations
│   ├── seed.py            # Sample data loader
│   ├── requirements.txt
│   └── desktop_agent/
│       ├── agent.py       # Activity tracker
│       └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/         # Employees, Attendance, Payroll, Documents, Leaves, Reviews, HRPolicies, LLMQuery, Analytics
│   │   ├── components/    # Sidebar, LoadingSpinner, DocumentCard
│   │   ├── context/       # AuthContext (JWT)
│   │   └── services/      # Axios API client
│   └── package.json
└── README.md
```

---

## Environment Variables

### backend/.env

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes | `postgresql://hr_user:hr_password@db:5432/hr_manager` (compose service `db`) |
| `SECRET_KEY` | Yes | Random secret for JWT signing |
| `OLLAMA_URL` | For AI | The Ollama server, e.g. `https://ollama.example.com`. Starting value: HR can change it on the AI settings window |
| `OLLAMA_API_KEY` | No | Bearer key, if the server needs one |
| `EXPECTED_MONTHLY_HOURS` | No | Default: `160` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | Default: `1440` (24 hr) |
| `SMTP_USER` | No | Gmail address for alert emails |
| `SMTP_PASSWORD` | No | Gmail app password |
| `HR_ALERT_EMAIL` | No | Admin email to receive alerts |
| `ALERT_HOUR` | No | Daily alert time hour (IST), default `9` |
| `ALERT_MINUTE` | No | Daily alert time minute (IST), default `30` |
| `DEMO_MODE` | No | Default `true`: first start creates a sample company (HR Head, manager, two employees, attendance) and the login page lists those demo logins. `false`: creates **only** the HR Head below, and no demo logins are shown. |
| `INITIAL_ADMIN_NAME` / `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` | When `DEMO_MODE=false` | The first HR Head account. Everyone else is added from **Employees → Create user**. |
| `PORTAL_MODE` | No | Default `hr_only`: **only the HR team signs in**. Employees and managers are records HR manages (payroll, attendance, documents) and are refused at sign-in; their desktop attendance agent still uploads attendance, but its token reaches nothing else. `all_roles`: HR Head, Manager and Employee each sign in to their own view. |
| `LATE_DEDUCTION_HOURS` | No | Default `2`: a late day is paid this many hours less (per-day salary ÷ shift hours × this); `0` = no late cut |
| `LATE_ALLOWED_PER_MONTH` | No | Default `3`: late days a month allowed with no cut (company policy); the cut applies from the next one |
| `SHORT_LEAVE_HOURS_PER_MONTH` | No | Default `4`: hours of short leave (coming late / leaving early) a month |
| `COMP_OFF_EXPIRY_DAYS` | No | Default `60`: a comp-off credit expires this long after the holiday / weekly off worked |
| `LEAVE_HR_APPROVAL_DAYS` | No | Default `3`: a longer (or unpaid) leave also needs HR after the manager |
| `LEAVE_CARRY_FORWARD` | No | Default `earned:30,casual:0,sick:0`: most days carried into the new year per type (1 January, or *Run year-end*) |
| `OFFLINE_PUNCH_HOURS` | No | Default `48`: how long after it was taken an offline punch (phone or kiosk) is still accepted |
| `ALLOW_SIGNUP` | No | Default `true`. In `hr_only` the login page offers **Request access**: the request waits until an HR Head approves it on the Employees page, and approval makes the person an HR Head. In `all_roles` it offers **Create account** (always as Employee). `false`: only the HR Head creates accounts. |

### backend/desktop_agent/.env

| Variable | Default | Description |
|----------|---------|-------------|
| `API_URL` | `http://192.168.0.84:5175/api` | The HRMS web address + `/api`, e.g. `https://hrms.client-company.com/api` (through nginx; port 8020 is closed in production). An old value without `/api` still works |
| `API_CA_BUNDLE` | — | Optional `.pem` of the company's own CA, if the HRMS certificate is from an internal CA |
| `EMPLOYEE_EMAIL` | — | Employee login email |
| `EMPLOYEE_PASSWORD` | — | Employee login password |
| `IDLE_THRESHOLD_SECONDS` | `300` | Seconds of inactivity = idle |
| `SYNC_INTERVAL_SECONDS` | `1800` | Sync every 30 min |

---

### frontend (build time)

| Variable | Default | Description |
|----------|---------|-------------|
| `VITE_API_URL` | *(empty)* | Leave empty: the browser calls port `8020` on the same host that served the page, so one build works via `localhost`, the LAN IP or a hostname. Set it only when the backend is on a different host. |

The backend's CORS policy accepts any `localhost` / private-LAN origin (`CORS_ORIGIN_REGEX` in `backend/app/core/config.py`).

---

## Testing

The backend tests are integration tests against a **running** stack (`docker compose up -d`).
Each test runs against the portal mode it was written for; a mismatch is reported as a skip with the reason.

```bash
cd backend
pip install -r requirements-dev.txt

# HR-only portal checks, against the real backend (PORTAL_MODE=hr_only):
pytest

# The role-based suite (employees and managers signing in) needs a backend in
# PORTAL_MODE=all_roles. A test-only twin on port 8021 shares the image and DB:
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d hr-backend-test
HR_API_URL=http://localhost:8021 pytest
docker compose -f docker-compose.yml -f docker-compose.test.yml stop hr-backend-test   # don't leave it running: it would double-send daily alerts

pytest -m "not llm"            # skip tests that call the live AI model (only if the server is down)
```

`tests/test_ai_features.py` covers the streaming AI assistant (incremental SSE, tool use on real data, conversation history, employee data scoping), AI performance reviews (completeness, access control, validation) and CORS for LAN origins.

> The suite writes to the database it runs against (departments, leave requests, tasks). Run it against a disposable database, not production data.

### Disposable end-to-end stack (recommended)

`docker-compose.e2e.yml` with `docker-compose.runs.yml` is a separate project (`hrms-runs`, through `scripts/e2e_stack.sh`) with its own database volume, demo
data, `PORTAL_MODE=all_roles` and a stub face model (`backend/tests/face_stub/`), so tests never
touch the real `hrms_*` volumes or the live face model. It uses no `backend/.env`.

```bash
bash scripts/e2e_stack.sh up                               # web :5205, API :8051 (all roles) / :8052 (HR only), stub :9051
cd backend
pytest -m unit                                              # in-process, no stack needed
HR_API_URL=http://localhost:8051 HR_BACKEND_CONTAINER=hrms-runs-backend-1 pytest -m "not llm"
HR_API_URL=http://localhost:8052 pytest -m hr_only           # same API in PORTAL_MODE=hr_only
cd ../frontend
npx playwright install chromium                             # once
npm run e2e                                                 # Playwright specs in e2e/
docker compose -f docker-compose.e2e.yml down -v            # throw the test data away
```

### Mobile app (PWA), punching and geofences

The frontend is an installable web app. In Chrome, Edge or Android, use the **Install app** button
in the header. On an iPhone, use Safari's Share menu, then **Add to Home Screen**. The installed app
opens on **/punch**:
- A live selfie, and your GPS position checked against your office's geofence.
- **Punch in**, **Start break**, **End break** and **Punch out** buttons, any number of times a day.
- Today's timeline of punches.

The camera and GPS only work on a secure origin: `https://…` in production, or `localhost`. A plain
`http://<LAN-IP>` falls back to taking a photo and gives no location.

HR draws each location's geofence under **Attendance**, then **Locations**, then the pin button.
- **Area:** a circle around a centre, or an outline drawn on the map. The map uses OpenStreetMap
  tiles; a heavily used production site should use its own tile provider.
- **Mode:**
  - **Off** records the GPS position only.
  - **Lenient** accepts a punch from outside the area, flags it, and notifies the manager, or HR
    when the employee has no manager.
  - **Strict** refuses a punch from outside the area.
- **Which punches are checked:** check-in, check-out, or both. Breaks are never checked.

**Offline punching.** Without a connection, the Punch page saves the punch on the phone (with
its photo, GPS and the time it was taken) and sends it when the connection is back, or the
next time the app is opened. The server records it at the time it was taken, corrected for
a wrong phone clock (more than 5 minutes off is flagged), if it is no older than
`OFFLINE_PUNCH_HOURS` (48), the month is not signed off and it still fits the day's punches.
A refused one stays on the phone under **Couldn't send**, with **Request a correction**.

**Tablet kiosks** (works in both portal modes: nobody signs in). HR adds a kiosk under
**Attendance → Kiosks** and gets a 6-digit code (once, 10 minutes); the tablet opens
**/kiosk** and enters it. Staff look at the camera, see their name, and tap Punch in / Start
break / End break / Punch out. The tablet's own GPS is checked against its site's geofence;
staff of another site are recorded but flagged; one punch a minute per person. Offline, a tap
saves the photo, recognised when the kiosk is back online. **Unpair** stops a tablet at once.

**Liveness (anti-spoofing).** With `LIVENESS=1` in the face model's `.env`, every face it
recognises for the Punch page and the kiosks gets a "real person" score. **Face Attendance →
Liveness**: **Off**, **Flag** (default: recorded, flagged, HR alerted) or **Block** (refused, HR
alerted), threshold 0.80. A model without the check gives no score and nothing changes.

---

## Default Credentials (after seed)

Created only when `DEMO_MODE=true`. With `DEMO_MODE=false` the only login is
`INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD`. In `PORTAL_MODE=hr_only` only the
admin can sign in to the web portal.

| Role | Email | Password |
|------|-------|----------|
| Admin (HR Head) | admin@company.com | admin123 |
| Manager | carol@company.com | employee123 |
| Employee | alice@company.com | employee123 |
| Employee | bob@company.com | employee123 |

---

## API Endpoints

### Auth
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/auth/login` | Login → JWT token. An existing account is checked against its HR password only; WorkflowHub is tried only for an email with no HR account yet |
| POST | `/api/auth/change-password` | Change your own password (signs out your other sessions) |
| PUT | `/api/employees/{id}/password` | Reset someone's password (HR Head; signs them out everywhere) |

### Employees
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/employees` | List all (admin) |
| POST | `/api/employees` | Create employee (admin) |
| GET | `/api/employees/{id}` | Get employee |
| PUT | `/api/employees/{id}` | Update employee |
| DELETE | `/api/employees/{id}` | Delete employee (admin) |

### Attendance
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/attendance/log` | Log attendance block |
| GET | `/api/attendance/today` | Today's attendance (admin) |
| GET | `/api/attendance/summary/{id}` | Monthly summary |

### Payroll
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/payroll/compute/{id}/{month}/{year}` | Compute Indian payroll with LOP |
| GET | `/api/payroll/{employee_id}` | Payroll history |
| GET | `/api/payroll/record/{id}` | Single record |

### Leaves
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/leaves/request` | Submit leave request |
| PUT | `/api/leaves/{id}/approve` | Approve leave (admin) |
| PUT | `/api/leaves/{id}/reject` | Reject leave (admin) |
| GET | `/api/leaves/balance/{employee_id}` | Leave balances |
| GET | `/api/leaves/history/{employee_id}` | Leave history |
| GET | `/api/leaves/pending` | All pending requests (admin) |

### Documents
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/documents/generate` | Generate PDF (7 types) |
| GET | `/api/documents/list/{employee_id}` | Document history |
| GET | `/api/documents/download/{filename}` | Download PDF |
| GET | `/api/documents/html/{filename}` | Get HTML for editing |
| POST | `/api/documents/from-html` | Regenerate PDF from edited HTML |

### Reviews
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/reviews/generate` | Generate AI performance review |

### HR Policies
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/hr-policies` | List all policies |
| POST | `/api/hr-policies` | Create policy (admin) |
| PUT | `/api/hr-policies/{id}` | Update policy (admin) |
| DELETE | `/api/hr-policies/{id}` | Delete policy (admin) |

### Analytics
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/analytics/dashboard` | HR dashboard stats |
| GET | `/api/analytics/productivity` | Productivity report |
| GET | `/api/analytics/anomalies` | Anomaly detection |
| GET | `/api/analytics/attrition` | Attrition risk scores |

### AI Agent
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/llm/query` | Natural language HR query |
| POST | `/api/llm/query/stream` | Streaming response (SSE) |

### Alerts
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/alerts/preview` | Preview alerts without sending (admin) |
| POST | `/api/alerts/run` | Trigger all alerts now (admin) |

### Audit
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/audit` | Audit log (admin) |
