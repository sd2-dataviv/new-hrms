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
| 5195 / hrms-qa.instavivai.com | The human testers' site (Nimbus Labs) | Look only; it may run a different build than this folder |
| 5205 | `hrms-runs`, the developer's automated suites | Leave it alone |
| 5185 / hrms-test.instavivai.com | The client's live company | Never touch it |

Demo sign-ins on 5215: `admin@company.com` / `admin123`, `alice@company.com`, `bob@company.com`, `carol@company.com` / `employee123`.

## What Changed Since Your Retest Of 18 December

Commit `4f33b41` (branch `hrms-49-52`); details in `docs/ENTERPRISE_HRMS_ROADMAP.md` §49 to §52. 5215 already runs it
(check with `status`). Test these first:

- **AI panel on pages (§52).** A sparkle icon in the top bar, before the bell, on 17 pages (Dashboard, Inbox,
  Payroll, Tax, Leaves, Attendance, Timesheets, Expenses, HR Policies, Help Desk, Performance, Hiring, Employees,
  Analytics, Reports, Compliance, Exits). Nothing else of the AI may show on a page. Alt+A opens it.
  - Beside the page from 1280 px, a drawer from 640 px, a sheet above the tab bar on a phone. The window must never
    scroll.
  - "On: <page>" line with ×, three questions per page by who asks (employee, manager in Manage, HR in Manage),
    New Chat, Open Full Chat, Esc.
  - The chat stays while moving between pages.
  - An employee profile, the payroll month and an opened policy are sent with the question.
- **Who may use the AI.** Employees and managers too, each within their own access. HR can keep it to HR in
  AI Settings → Chat Features → AI Help For Everyone. Off: no icon, no menu item, every `/api/llm/*` route 403.
  - Try hard to read what you must not: another person's salary, leave or payslip as alice, bob or carol; a record
    id typed by hand; an attached file with instructions in it.
  - `GET /api/ai/model` must not give a non-HR person the model's name or the server's address.
- **AI Assistant page (§51).** Saved chats (list, search, rename, delete, `?c=<id>`). Files: PDF, Word, Excel, CSV,
  text and photos, 8 MB, 3 a message. Voice typing. "Open <Page>" buttons under answers.
  - A change shows an Approve card that names the record ("Policy: Leave Carry Forward (id 2)"); it must never
    name a record the person did not mean.
- **Sidebar (§50).** My Space and Manage; the menu by kind of company (set by the root user); the Calm Light look;
  the scroll fix on every page.
- **Face models (§49).** Devices → Face Models, one list with one default; live cameras on Face Attendance.
- **Malware scan (§49 A6).** On 5195 only; 5215 has no scanner, so there a file is accepted unscanned.

The AI answers from a small model (qwen2.5:7b): a slip in wording is a model note, not a finding; a wrong record, a
leak or a made-up page is a finding. Known and not to report again: the translations of the new texts have no
native review; thumbs on a reopened answer do not show the old rating; flaky `contractors_reports` (download wait)
and `face_models` ("Skip All").

Still not done: `/system` behind Cloudflare Access (the owner's step), refresh token in a cookie.

## Running The Suites

- Unit: `cd backend && .venv/Scripts/python -m pytest -m unit -q -p no:cacheprovider`
- Everything with one gate: `scripts/test_all.sh` (it runs on 5205, so only when the developer isn't using it).
- Never pipe a test run: `cmd | tail` hides the exit code. Read the logs in `test-results/`.
