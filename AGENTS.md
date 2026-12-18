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

## What Changed Since Your Report Of 17 December

See `docs/ENTERPRISE_HRMS_ROADMAP.md` §48 and §49. In short:

- **Fixed:** empty PF / ESIC / bank files (409 `nothing_to_file`); year-end carry for people with no leave balance row;
  leavers whose access never ended; the salary bank file failing for same-bank people; no signing code for
  email-only signers; Verify on a changed PDF; OpenSSL 3.5.10 in the backend image; HSTS, rate limit and its own
  `FILES_KEY` on 5195; phone header, inbox filters, one language choice on Punch, the long tab bars.
- **Your red browser specs:** the F&F total and two leave specs were out of date and are changed. Your retest of
  18 December: OPEN-01, 02, 04, 05, 06 and 08 failed because 5215 had the plain demo company (see `suite-data`
  above); OPEN-09 ran an old copy of the spec (it is now `>= 7`); OPEN-03 (two Add Camera buttons with no cameras)
  and OPEN-07 (no People count on an empty register) are fixed. Run them again after `suite-data`.
- **Not done yet:** `/system` behind Cloudflare Access (the owner's step), malware scan of uploads, refresh token in a
  cookie, a smaller main script.

## Running The Suites

- Unit: `cd backend && .venv/Scripts/python -m pytest -m unit -q -p no:cacheprovider`
- Everything with one gate: `scripts/test_all.sh` (it runs on 5205, so only when the developer isn't using it).
- Never pipe a test run: `cmd | tail` hides the exit code. Read the logs in `test-results/`.
