# Gap list: what the HRMS covers, and what the company must do

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` |
| Date | 2026-12-04 |
| Next review | before the audit, then every 6 months |

## 1. What the HRMS covers (evidence comes from the app)

| Area | In the product | Evidence |
|---|---|---|
| Access control | roles, HR sub-roles, entity scope, field masking, server-side checks | `people_and_roles.csv`, `admin_accounts.csv` |
| Access review | quarterly review, managers + HR, removal through the employee edit, signed result, reminders | `access_reviews.csv`, `access_review_<id>.json`, Excel / PDF |
| Authentication | password rules, bcrypt, two-step (app / code), lockout, rate limits, unusual sign-in alerts, SSO / SCIM | `two_step.csv`, `password_session_policy.json`, `sign_ins.csv` |
| Sessions | 30-minute tokens, revocable sessions, sign out everywhere, trusted devices | `password_session_policy.json` |
| Logging | audit log of changes, downloads and refusals; sign-in history; tokens masked in server logs | `audit_log.csv`, `security_events.csv` |
| Monitoring | alerts for jobs, errors, disk, backups, lockouts; `/api/health` | System health; `backups.json` |
| Encryption | files AES-256-GCM, sensitive columns, sealed secrets, hashed tokens, encrypted backups | `encryption.json` |
| Backups | nightly, encrypted, watched, monthly automatic restore check | `backups.json` |
| Privacy | consent notices, my-data export, corrections, retention / anonymisation, legal holds, breach log | `retention.json`, `retention_runs.csv`, `incidents.csv` |
| Secure configuration | production refuses unsafe settings; only nginx published | RUNBOOK; `docker-compose.prod.yml` |
| Evidence | evidence pack ZIP with SHA-256 manifest, audit-logged | `manifest.json` |

## 2. What the company must do itself (the audit checks these)

### Before the audit (must)

1. **Fill in and approve the documents** in this folder: names, dates, contacts, `<placeholders>`; top management
   signs the policy and the scope.
2. **Risk assessment and treatment:** review `RISK_REGISTER.csv` with the people who know the business; add your own
   risks; decide treatment; top management accepts the residual risk.
3. **Statement of Applicability:** confirm each "applies" and the one exclusion (A.8.23) for your scope.
4. **HR and security training:** yearly awareness training for everyone with HRMS access (phishing, passwords,
   two-step, reporting), with records. The HRMS Learning module can hold the course and the completion records;
   the content and the schedule are yours.
5. **Background checks** for people given HR or IT access, as the law allows; records in HR files.
6. **Confidentiality / NDA** signed by staff and contractors with access (can be done with HRMS e-sign).
7. **Physical security:** locked server room or a certified data centre, entry list, CCTV, UPS, fire protection;
   locked HR office and cabinets; clear desk.
8. **Server and network:** HTTPS with a real certificate (`TLS_MODE`), firewall (only 80 / 443 in), `ICLOCK_ALLOW`
   set to the factory networks, `SYSTEM_ALLOW_IPS` for `/system`, OS patching, antivirus / EDR, SSH with keys,
   full-disk encryption, NTP time sync, admin access logged.
9. **Backups off the server:** an off-site or offline copy; `BACKUP_KEY` in the password safe apart from the
   server; a **quarterly full restore test** recorded (date, set, who, time, result).
10. **Vendor contracts / DPAs** with the HRMS supplier, hosting, e-mail, WhatsApp / SMS, identity provider, AI and
    payout / accounting connectors; a supplier register with risk ratings; yearly review.
11. **Run the controls:** at least one quarterly access review signed off; two-step on for every HR account
    (`two_step.csv` all "yes"); the production grace period short.
12. **Incident response:** contacts filled in; an incident log; one table-top exercise a year; breach reporting
    duties checked with your lawyers (DPDP Rules, CERT-In, GDPR / PDPL as they apply).
13. **Internal audit** of the ISMS by someone independent of the work, and a **management review** (ISO 27001
    clauses 9.2, 9.3); a log of findings and corrective actions (clause 10).
14. **Choose the auditor:** an accredited ISO 27001 certification body, or a licensed CPA firm for SOC 2. The
    certificate / report is theirs to give.

### Soon after (should)

15. An independent **penetration test** of your deployment once a year and after big changes.
16. An **uptime monitor** on `https://<domain>/api/health` and a record of availability (SOC 2 Availability).
17. **Device management** for HR laptops and phones (screen lock, encryption, remote wipe).
18. **Data-protection basics:** a DPO / contact named in the privacy notice; a record of processing; legal advice on
    retention periods per country; a process for erasure requests made before the retention period ends.
19. A **change log** for server changes and HRMS updates (who, when, what, checks, result).
20. Keep each quarter's **evidence pack** apart from the server (it is the audit trail over the period).

## 3. Known limits of the product (tell the auditor; plan around them)

- **No antivirus scan of uploads.** Uploads are checked by type and size only: run antivirus / EDR on the server.
- **Content-Security-Policy is report-only** (except `frame-ancestors`, `object-src`, `base-uri`).
- **HR signing in by SSO** relies on the identity provider's MFA (a decision at go-live): require MFA there.
- **The audit log is in the same database** the IT administrator can reach; it is not write-once. Limit database
  access and keep quarterly evidence packs (with their SHA-256 manifest) elsewhere.
- **Backups seen by the app** are the backup container's runs: the last run, the last good backup and the last
  restore check (not a full history; the container's log and `BACKUP_DIR` hold the rest). Backups made by other
  tools are not seen.
- **Dependency scanning** was done at go-live; it is not yet automatic in the supplier's release process.
- **Not every export by full HR is audit-logged** (the auditor role's downloads all are; key ones such as the
  evidence pack, my-data, letters and access-review exports are). Decide if that is enough for your risk.
- **The server disk and database files** are not encrypted by the app (stored files and sensitive columns are).
