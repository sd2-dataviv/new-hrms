# Information security policy

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` |
| Approved by | `<Top management: name, role, signature>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>` |

## 1. Purpose

`<Company>` keeps the personal and pay data of its employees, candidates and contractors confidential, correct and
available. This policy sets the rules for the HR management service (see `01_ISMS_SCOPE.md`) and is backed by the
other documents in this folder.

## 2. Objectives (measured every quarter)

1. No personal-data breach caused by a missing control. Measure: breach log (Privacy (HR) → Breaches).
2. Every HR account uses two-step sign-in. Measure: `two_step.csv` in the evidence pack: "meets_policy" all yes.
3. Access is reviewed every quarter and the review is signed off within 30 days. Measure: `access_reviews.csv`.
4. A good backup every day and a passing restore check every 30 days. Measure: `backups.json`, System health.
5. Payroll and attendance available in working hours, `<target, e.g. 99.5 %>` a month. Measure: `<uptime monitor>`.

## 3. Principles

- **Least privilege.** People get the role they need: employee, manager (their direct reports), HR with a narrower
  HR access (HR assistant, payroll officer, auditor read-only) or entity scope where possible.
- **Need to know.** Pay, bank and ID numbers are shown only to those allowed (field-level masking in the HRMS).
- **Protect at rest and in transit.** Stored files and sensitive columns are encrypted by the HRMS; HTTPS is required.
- **Record and review.** Changes and sign-ins are logged; logs are reviewed (`08_INCIDENT_RESPONSE.md`).
- **Plan for failure.** Backups are encrypted, watched and restore-tested (`05_BACKUP_AND_RESTORE.md`).
- **Privacy by default.** Consent notices, "my data" export, retention and anonymisation (`11_...`).

## 4. Roles and responsibilities

| Role | Who | Responsible for |
|---|---|---|
| Top management | `<CEO / director>` | Approves this policy, gives resources, holds the yearly management review |
| Information security owner | `<name>` | Runs the ISMS: risks, SoA, internal audit, this pack |
| Group HR (data owner) | `<name>` | Who gets HR access; signs off access reviews; retention settings; breach decisions |
| IT administrator | `<name>` | Server, network, HTTPS, `.env` secrets, backups off-site, updates, monitoring alerts |
| Managers | every manager | Confirm their team's access in each access review |
| Everyone with an account | all | `12_ACCEPTABLE_USE.md`; report incidents at once |
| HRMS supplier | `<supplier>` | Secure development, fixes, support access only when asked (`10_VENDOR_MANAGEMENT.md`) |
| Data Protection Officer / contact (DPDP) | `<name, email>` | Answers employees' and the Board's questions |

Segregation of duties in the HRMS: HR's own leave / overtime / corrections are decided by another HR person; only
full Group HR gives or removes HR access; the auditor HR access changes nothing.

## 5. Compliance and exceptions

Breaking this policy is handled under `<the disciplinary process>`. An exception needs the information security
owner's written OK, a reason, an end date, and goes in the risk register.

## 6. Review

This policy and the documents under it are reviewed every 12 months and after a major change or incident.
