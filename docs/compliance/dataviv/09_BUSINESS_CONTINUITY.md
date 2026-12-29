# Business continuity (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Operations lead>` with `<Engineering lead>` |
| Approved by | `<Director>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>`; exercise once a year |

## 1. What matters most

| Activity | Can wait | Why it matters |
|---|---|---|
| Shipping a security fix | `<2 days>` | customers on their own servers depend on Dataviv for fixes |
| Cloud client stacks (when live) | `<4 hours>` | customers' HR, attendance and payroll run on them |
| Support (answering customers) | 1 working day | payroll-day problems need fast help |
| The client's company (its own server) | `<1 working day>` | the client's HR, attendance and payroll run on it |
| New features | weeks | no direct customer harm |

## 2. Scenarios

| Scenario | Response | Target |
|---|---|---|
| Git host account or service lost | work from the daily mirror and developer clones; move to `<second git host>`; restore protection rules | 1 day |
| CI down | build and scan on a clean, managed machine from a tagged commit; record why | same day |
| Image registry down or compromised | push to `<second registry>`; publish digests; tell customers where to pull | 1 day |
| Hosting server lost | new server; install with the same `.env` from the password manager; restore the last backup (RUNBOOK §3, §9) | `<1 working day>` |
| Hosting provider or region down | restore off-site backups at `<second provider / region>` | `<2 days>` |
| Ransomware on a laptop | wipe and rebuild from MDM; code is in git; rotate that person's keys | 1 day |
| Key person unavailable | two people for: git host owner, cloud admin, password manager, DNS, Play Console, signing key, release process | — |
| Signing key lost | Play App Signing: request an upload-key reset; images: new key, publish it | `<1 week>` |
| Domain or DNS hijacked | registrar lock on; recover via registrar support; MFA on registrar and DNS | `<1 day>` |

## 3. What is in place today

- `[Today]` The product's documented install, update, rollback and restore (`docs/RUNBOOK.md`); a full restore
  measured at 24 s for the test data; encrypted, watched backups with a monthly restore check on the client's server.
- `[Today]` Customers on their own servers keep running if Dataviv is down; they only lose updates and support.
- `[To do]` Mirror of the repo, second registry, written runbook for "release without the git host / CI".
- `[To do]` Second admin on every critical account (`03_...` §1).

## 4. Exercise

Once a year walk through one scenario (for example "git host account taken over" or "hosting server lost"), with a
restore where possible. Record date, people, what worked, what didn't, actions, in Registers → Reviews (kind:
exercise).
