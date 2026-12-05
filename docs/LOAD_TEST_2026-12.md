# Load test, 5,000 employees (34 L), December 2026

## Setup

- A throwaway stack, compose project `hrms-load`, on the same Docker VM as the other stacks (16 CPUs, 7.6 GB shared). The API had one uvicorn worker with the scheduler and the live camera link on, as in the e2e stacks. Postgres 16 ran with default settings.
- The seed (`backend/scripts/loadtest/seed.py`):
  - 5,004 people in 3 entities: India (Pune, Chennai), UAE (Jebel Ali) and KSA (Dammam)
  - 40 departments
  - salary structures, plus Gulf allowances, IBANs and WPS routing codes
  - one month of attendance: 117k attendance days and 253k punches
  - 6.3k leave requests and 1.2k expense claims
- Users: 20 at once (5 HR sessions and 20 employee sessions), driven by async httpx (`backend/scripts/loadtest/measure.py`). Each page was called 5 times per user.
- Pay month: 11/2026.

## Results (p50 / p95 in seconds)

| Measure | Target | Before | After | 4 workers (after) |
|---|---|---|---|---|
| Sign-in | < 1 | 0.34 / 0.65 | 0.34 / 0.67 | 0.35 / 0.57 |
| HR dashboard: analytics/dashboard | < 1 | 0.13 / 0.20 | 0.15 / 0.21 | 0.09 / 0.24 |
| HR dashboard: analytics/productivity | < 1 | 2.49 / 4.26 | **0.62 / 0.87** | 0.24 / 0.69 |
| Employee dashboard: me/summary | < 1 | 0.13 / 0.22 | 0.14 / 0.21 | 0.06 / 0.18 |
| Today: daily-punches, everyone (4.5 MB) | < 1 | 14.7 / 25.4 | 11.2 / 18.6 | 3.9 / 12.8 |
| Today: attendance/today, everyone (1.2 MB) | < 1 | 2.25 / 3.10 | 1.34 / 2.28 | 0.52 / 1.04 |
| Monthly report, one person | < 1 | 0.27 / 0.41 | 0.22 / 0.30 | 0.12 / 0.26 |
| Monthly: org attendance analytics | < 1 | 56.2 / 81.1, 37 % errors | **0.78 / 1.03**, 0 errors | 0.42 / 0.78 |
| Monthly: timesheets, everyone (5 users x 1) | < 1 | 24.1 / 24.5 | 23.5 / 23.9 | 31.5 / 32.1 |
| Employee list, all 5,000 (5 MB) | < 1 | 7.40 / 11.5 | 5.43 / 8.99 | 1.88 / 2.83 |
| Search (top bar) | < 1 | 0.16 / 0.27 | 0.20 / 0.34 | 0.07 / 0.34 |
| Payroll run, 5,004 people | < 300 s | 259 s | **235 s** | not measured |
| Finalise 5,002 (5 calls of 1,000) | | 35 s | 34 s | not measured |
| Payslip PDFs, all 5,002 (20 at once) | | 199 s, 0.74 / 1.26 each | 174 s, 0.67 / 1.00 each | not measured |
| India NEFT bank file | < 1 | 1.09 / 1.25 | 0.20 / 0.24 | not measured |
| UAE WPS SIF | < 1 | 0.85 / 0.95 | 0.09 / 0.09 | not measured |
| KSA Mudad (xlsx) | < 1 | 0.66 / 1.03 | 0.13 / 0.14 | not measured |
| Camera webhook, 50/s for 60 s | no backlog | 50/s, p95 0.357 | 50/s, p95 0.046 | not measured |
| Camera live link, 50/s for 60 s | no backlog | **39.3/s, backlog 656** | 49.9/s, peak backlog 5, 0 at end | not measured |

Notes on the table:

- "4 workers" is the same image run as in production (`WEB_CONCURRENCY=4`, `RUN_SCHEDULER=false`), with pages only.
- The payroll counts were 2,899 ok, 2,103 warned and 2 failed. The warnings come from realistic data: missing check-outs, joiners paid pro rata, and overtime over the legal limit. The 2 failures are seed admins with no attendance.

## What was slow and what was fixed

1. **Live camera link fell behind (39/s).** It handled one event per session and commit, at about 35 SQL and 2 roster loads each.
   - `model_link.py` now reads waiting detections in groups of up to 200 and handles each group in one session. The cursor is saved once per group. If something fails, the group rolls back and the cursor is saved up to the last event that was done.
   - `attendance_punch.py` and `attendance_status.py` reuse the punch's shift resolver, so the roster loads once per punch.
2. **Org attendance analytics hit 81 s and used up the DB pool (500 errors).**
   - The audit commit expired 3,000 loaded employees, so each one was loaded again. That and the per-person Python loops are now replaced by SQL counts and GROUP BYs in `analytics_org.py`.
   - The output was checked against the old one and is the same.
3. **Productivity** now loads only the id, name and department of each person (`analytics.py`).
4. **Python GC took about 30 % of the CPU on the 5,000-row pages.**
   - `main.py` freezes the objects loaded at startup and raises the gen-0 threshold to 50,000.
5. **Large ORM pages:**
   - The employee list skips the per-row field masking when the viewer sees every field. It serialises in one pass with a pydantic TypeAdapter, and the output is byte-identical.
   - daily-punches and attendance/today load fewer columns.
   - The JSON `apps_used` column is no longer read on attendance queries that don't use it (`attendance_status.py`, `timeguard.py`).
6. **Payroll** rewrote the whole results JSON of the run every 10 people, which grows as O(n²).
   - `payroll_run.py` now writes it every 500 people and at the end. The counts are still saved every 10.
7. **Bank files** loaded every record of the month and then filtered by entity in Python.
   - `statutory_files.month_rows` now leaves out other entities' sites in SQL, which serves NEFT, WPS SIF and Mudad.
   - A new index on `payroll_records (year, month)` helps too. Migration `d9b3f5a7c1e4`.
   - The outputs are the same apart from timestamps.

## Still over target, and why

- **Whole-company pages:** daily-punches (4.5 MB), the employee list (5 MB), attendance/today (1.2 MB) and the timesheets month view.
  - Each call costs 0.3–0.6 s of CPU, or 6–8 s for timesheets. One Python worker is shared by 20 users, so these pages queue behind each other.
  - With 4 workers, attendance/today is at the line and the employee list is about 3 s.
  - Fixes, not done here:
    - frontend paging, or a default site filter (people rarely need all 5,000 rows)
    - a cached day summary for daily-punches
    - for timesheets, a set-based `timeguard.find_exceptions` and `statuses_for_range_many` (about 3.5 s each for 5,000 people in a month)
- **Org analytics:** p95 is 1.03 s on one worker, just over the target. It is 0.78 s with 4 workers.
- **DB pool:** the pool is 5 + 10 overflow against 40 worker threads. A slow page can still exhaust it, so run 2 or more workers in production (`docker-compose.prod.yml` already does).
- **Payroll:** compute is about 60 SQL per person across many features, with no single hotspot. It is under target at 235 s for 5,004 people. If it gets close to the limit, run it in parallel per entity.
- None of the slow spots needed changes to the files that other agents are editing. The Gulf bank files got faster through the shared `statutory_files.month_rows`.

## 34 S: slow lists, December 2026

The same stack, seed and 20 users, now with **2 API workers** (`WEB_CONCURRENCY=2`). The scheduler runs in one of them (the advisory lock; the other logs "Standing by"). Each worker's DB pool is 10 + 20 overflow, and Postgres allows 200 connections.

The screens no longer load the whole company:
- The employee list pages on the server (50 a page) with search and filters.
- Dropdowns use `GET /api/employees/pick`, which searches as you type.
- Today's attendance shows 100 a page, defaults to HR's own site on a big company, and gets its counts from the server.
- Timesheets show 50 people a page.

The old whole-company calls still answer the same way when no `page` is given. They are measured below for comparison.

| Measure | Target | Before (34 L after, 1 worker) | 34 S, 2 workers |
|---|---|---|---|
| Sign-in | < 1 | 0.34 / 0.67 | 0.25 / 0.97 |
| HR dashboard: analytics/dashboard | < 1 | 0.15 / 0.21 | 0.04 / 0.42 |
| HR dashboard: analytics/productivity | < 1 | 0.62 / 0.87 | 0.25 / 0.50 |
| Employee dashboard: me/summary | < 1 | 0.14 / 0.21 | 0.06 / 0.12 |
| Monthly report, one person | < 1 | 0.22 / 0.30 | 0.08 / 0.20 |
| Monthly: org attendance analytics | < 1 | 0.78 / 1.03 | 0.31 / 0.72 |
| Search (top bar) | < 1 | 0.20 / 0.34 | 0.10 / 0.33 |
| **Today, the page:** daily-punches, one site, page 1 of 100 | < 1 | 11.2 / 18.6 (everyone) | **0.26 / 0.50** |
| **Today, the page:** daily-punches, all sites, page 1 of 100 | < 1 | 11.2 / 18.6 (everyone) | **0.26 / 0.58** |
| **Today, the page:** attendance/today, one site, page 1 | < 1 | 1.34 / 2.28 (everyone) | **0.05 / 0.08** |
| **Timesheets, the page:** page 1 of 50 | < 1 | 23.5 / 23.9 (everyone) | **0.59 / 0.81** |
| **Timesheets, the page:** one site, page 1 of 50 | < 1 | 23.5 / 23.9 (everyone) | **0.57 / 0.76** |
| **Employee list, the page:** page 1 of 50 | < 1 | 5.43 / 8.99 (all) | **0.10 / 0.14** |
| **Employee list, the page:** a search | < 1 | 5.43 / 8.99 (all) | **0.12 / 0.18** |
| Picker, search as you type (20 people) | < 1 | the 5 MB list | **0.06 / 0.12** |
| Picker, light list of everyone (1.3 MB, cached 60 s in the browser) | < 1 | the 5 MB list | **0.44 / 0.68** |
| Old call: daily-punches, everyone (2 MB) | | 11.2 / 18.6 | 1.79 / 3.83 |
| Old call: attendance/today, everyone | | 1.34 / 2.28 | 0.01 / 0.09 (no rows yet today) |
| Old call: employee list, all (5 MB) | | 5.43 / 8.99 | 2.52 / 3.51 |
| Old call: timesheets, everyone (5 users x 1) | | 23.5 / 23.9 | 11.3 / 11.8 |

Every page the screens now call is under 1 s at p95. The old whole-company calls are not used by the screens any more.

What changed:
- **Set-based statuses and TimeGuard** (`attendance_status.statuses_for_range_many`, `timeguard.find_exceptions`):
  - holidays are worked out once per day and site
  - the shift is resolved once per person when it doesn't change by day (no roster, no Ramadan hours)
  - entity rules are looked up once per site
  - the results are identical: unit tests compare them with copies of the old code
  - the whole month for everyone went from 23.5 s to 11.3 s
- **The day view's counts:**
  - On a big company (500+ people in the filter), each worker keeps the day's statuses for up to 20 s.
  - It works them out again as soon as anything they depend on changes: the day's rows, approved leaves, holidays, rosters, weekly offs, shifts or staff (a few SQL aggregates on every call).
  - HR who see the same people share one copy.
  - Only one request works the day out; the others that come in at the same time wait for it.
- **Paged timesheets** share one shift resolver among the statuses, TimeGuard and overtime. The count is a plain `count(id)`.
- **The picker** reads plain rows, not ORM objects, and renders with `fast_json`.

Notes:
- The load image was built from a copy of `backend/` with a no-op `b2e5d8a1c4f7` migration. The 34 B migration `e1c4a7d9f2b6` names it as its parent, and 34 S needs no migration. The real tree is unchanged.
- The final run is the image plus the 34 S tuning, copied into the container.
- Rate limits use in-memory storage, so with 2 workers each worker counts on its own.
- The MCP endpoint runs stateless when `WEB_CONCURRENCY` > 1, because a session kept in one process is unknown to the other.

## Run it again

```sh
# throwaway stack (never the 5185/5195 projects)
E2E_TAG=load E2E_DB_PORT=5480 E2E_FACE_PORT=9051 E2E_API_PORT=8051 E2E_HR_API_PORT=8052 E2E_WEB_PORT=5175 \
  docker compose -p hrms-load -f docker-compose.e2e.yml up -d
# seed 5,000 people (about 25 s)
docker cp backend/scripts/loadtest hrms-load-backend-1:/app/scripts/
MSYS_NO_PATHCONV=1 docker exec -e LOAD_SEED_CONFIRM=yes -w /app hrms-load-backend-1 \
  python scripts/loadtest/seed.py --employees 5000 --months 1
# measure.py reads the ids the seed wrote
MSYS_NO_PATHCONV=1 docker cp hrms-load-backend-1:/app/scripts/loadtest/seed_out.json backend/scripts/loadtest/
# measure (about 15 min); --part camera,pages,payroll,payslips,bank, --only <page words>
cd backend && .venv/Scripts/python -u scripts/loadtest/measure.py --label run1 --out run1.json
# profile one call inside the container: SQL count + cProfile
MSYS_NO_PATHCONV=1 docker exec -w /app hrms-load-backend-1 python scripts/loadtest/profiler.py get /api/employees
# clean up
docker compose -p hrms-load -f docker-compose.e2e.yml down -v
```

- Before a payroll re-run, delete the month's records (`delete from payroll_records where year=2026 and month=11`). A re-run over drafts is slower, about 350 s.
- Restarting the face stub clears its detections. measure.py lines the link cursor up again by itself.
