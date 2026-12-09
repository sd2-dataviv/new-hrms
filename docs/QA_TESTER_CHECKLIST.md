# Test Strategy And Pre-Tester Checklist

How a professional QA team (manual, automation, UI, API, security, performance testers and test case writers) would test this HRMS. Every new or changed feature goes through it before it reaches the testers. Sections 1–10 come from the round 1 and round 2 reports (§37, §39); sections 11–20 are the wider industry practice.

## Part A: Input And Business Rules

### 1. Numbers (Boundary Values, Equivalence Classes)
- min-1, min, min+1, max-1, max, max+1; 0, negative, decimals where a whole number is meant, many decimal places, huge (over 1 crore, 1e9), text, blank.
- A bad value is refused with a field message, never silently turned into a default (0 attempts into 3, 0 minutes into 30).

### 2. Dates And Times
- Far past (1950, 2019) and far future (2030, 2099); past dates where only today or later make sense.
- End before start, the same start and end, 0 minutes, check-out before check-in, night shifts over midnight.
- Before joining, after the last working day, across the new year, 29 Feb, months of 28–31 days, month end.
- Time zones: India +5:30, UAE +4, Saudi +3; the local date at 00:30 and 23:30; the server in UTC.
- Overlaps: a second leave, 1:1, delegation, shift, overtime or travel on the same time.

### 3. Duplicates And One-Only Records
- The same name in another case or with extra spaces; a second spouse; a second open job change; duplicate expense lines; two holidays on one day.

### 4. Text And Injection
- Blank, spaces only, over the max length, emoji, Hindi and Arabic text, `<script>`, `<`, quotes and backslashes.
- Names starting with `= + - @` (CSV formula); `=HYPERLINK(...)` in imports and exports.
- Unknown fields in a JSON body, unknown enum values, wrong types (string for number, array for object), null for required fields.
- URLs to private networks (10.x, 127.x, 169.254.x, localhost) wherever the server fetches.

### 5. Formats
- Email, phone (letters, short, with country code), PAN, GSTIN, IFSC, PIN, Aadhaar last 4, UAN, IBAN, Emirates ID: checked on the form under the field and again on the server.

### 6. Who Can See And Do What
- Every role (system root, admin, HR, custom HR role, manager, employee, contract worker, agency, public) against every page and API.
- An employee calling HR APIs directly; reaching another person's record by changing the id in the URL or body (IDOR).
- Drafts hidden from employees, in lists, by direct link, in search, exports, notifications, WhatsApp and the AI assistant.
- No API gives out a colleague's phone, salary, bank, ID numbers or address. A manager sees direct reports only; scoped HR sees only their entity or site.

### 7. State And Workflow (State Transition Testing)
- Draw each object's states (draft, pending, approved, rejected, cancelled, closed) and try every move, including the ones that should be impossible: approve twice, edit after publish, delete after launch, withdraw after start, act on a closed parent.
- Requester approving their own request; a stand-in acting after the delegation ended.

### 8. Imports And Exports
- Bad rows are row errors and nothing half-saves; reporting loops; an email or code of someone else; far-future dates; formula text; an empty file, a 10,000-row file, a wrong file type, the wrong columns, extra columns, a BOM, Excel dates.
- Exports open correctly in Excel with Hindi and Arabic text, and no cell starts with a formula.

### 9. Money And Statutory Sums
- PF ceiling, ESI limit, PT by state (codes like MH), TDS thresholds counting pending bills, LOP, proration for mid-month joiners and leavers, rounding, negative net pay not finalised, deductions over half the wages capped, Gulf gratuity and WPS, currency per entity.
- The same numbers on the payslip, the register, the bank file, the report and the dashboard.

### 10. Screens
- Empty submit marks the required fields, focuses the first, sends nothing; server errors appear under their field.
- Typed changes ask before the dialog closes; empty lists say so and offer the next step; loading and error states exist.
- Title Case labels, headers and tabs; no console errors; bad input gives a 4xx with a clear message, never a 500. Every change is in the audit log.

## Part B: Wider Practice

### 11. Navigation And Browser Behaviour
- Back, forward and refresh on every step of a form or wizard; a deep link opened while signed out returns there after sign-in.
- The same record open in two tabs (stale edit refused); double click and Enter twice do not create two records.
- Session expiry in the middle of a form keeps the typed data or warns; sign-out in one tab signs out the others.

### 12. Network And Failure
- Slow 3G, offline, a request that times out, a 500 from the server: the screen shows a message and a retry, never a blank page or a spinner forever.
- Uploads interrupted halfway; the face, WhatsApp, e-mail or AI service down.

### 13. Responsive And Cross-Browser
- 390 px phone, 768 px tablet, 1366 px laptop, 1920 px; portrait and landscape; zoom at 200%.
- Chrome, Edge, Firefox and Safari (WebKit); Android Chrome; the installed app.

### 14. Accessibility (WCAG 2.1 AA)
- axe-core clean on every page; keyboard only (Tab order, focus visible, Esc closes dialogs, focus returns); screen reader labels on icons and inputs; colour contrast; errors announced.

### 15. Language
- Every label in all 10 languages; Arabic right-to-left layout; long German-length words do not break the layout; numbers, dates and currency in the right local format.

### 16. Security (OWASP Top 10 And ASVS)
- Broken access control and IDOR (section 6), injection (SQL in report or query builders, HTML, CSV), weak sign-in (brute force, lockout, reset token reuse and expiry, user enumeration), session handling (expiry, sign-out, token theft), SSRF, file uploads (type sniffing, size, path names, SVG/HTML served inline), secrets or hashes in responses, stack traces in errors, rate limits on public pages, CORS, CSP, open redirects, outdated libraries (pip-audit, npm audit).

### 17. Performance
- Lists with 10,000 employees load in under 2 s with paging; no unbounded queries; payroll for 5,000 people finishes; 50 people punching in the same minute; reports with a year of data.

### 18. Data Integrity
- Deleting or switching off a master (department, site, leave type, shift) that is in use; cascades; orphan records; totals that match across screens; the audit log has who, what and when.

### 19. Notifications
- The right person gets each e-mail, WhatsApp and in-app message once, in their language, with a working link; nobody gets someone else's data.

### 20. Upgrade And Recovery
- Migrations run on a copy of real data; the old data still shows; a backup restores; downgrade works where promised.

## Part C: How We Run It
- **Test cases first:** for each feature write the cases (id, precondition, steps, expected result) from sections 1–20 before calling it done; each case becomes a unit test or a Playwright test.
- **Code sweep:** read every endpoint and form in the change against this list.
- **Automation:** unit tests; Playwright per feature; a crawl of every route for every role on desktop and 390 px (console errors, failed requests, sideways scroll, axe); API fuzzing from the OpenAPI schema for 500s on a throwaway copy; dependency audits; a load test before a release.
- **Regression:** the full unit and Playwright suites pass before a deploy.
