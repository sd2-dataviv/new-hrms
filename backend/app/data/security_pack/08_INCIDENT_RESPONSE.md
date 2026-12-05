# Incident response (including personal-data breaches)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` |
| Approved by | `<Top management>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>`; test once a year (a table-top exercise) |

## 1. What counts

A security event is anything odd (a locked account, an unusual sign-in alert, a failed backup). An incident is an
event that harmed or could harm confidentiality, integrity or availability: a lost phone with HR signed in, a wrong
person seeing payslips, a leaked key, ransomware on the server, the HRMS down on payroll day. A **personal-data
breach** is an incident that touches personal data.

## 2. How we notice (what the HRMS gives)

- `[HRMS]` Alerts in the app and by e-mail (`HR_ALERT_EMAIL`, `IT_ALERT_EMAIL`): account lockouts, unusual sign-ins
  (new device or country), failed background jobs, server errors, low disk, failed / missing backups and restore
  checks, unencrypted backups.
- `[HRMS]` Audit Logs (all HR) and Security events (failed sign-ins and refused actions); sign-in history per person.
- `[HRMS]` `/api/health` for an outside uptime monitor.
- `[Company]` Everyone reports to `<security@company / phone>` at once (`12_ACCEPTABLE_USE.md`).

## 3. Steps

1. **Report and log.** Whoever notices tells `<contact>`. The information security owner opens a record
   (`<incident log>`) with time, who, what.
2. **Assess (within 4 hours).** Severity: low / medium / high. Is personal data involved? How many people? Which data?
3. **Contain.** Use what the HRMS gives:
   - sign a person out everywhere and reset their two-step (Employees → person → Sign-in security);
   - deactivate an account, or remove HR access (the employee edit, or the access review);
   - revoke an API key or SCIM token (Integrations → API keys); turn a webhook or SSO provider off;
   - rotate a leaked key (`04_ENCRYPTION_AND_KEYS.md`, RUNBOOK §11);
   - place a legal hold so the retention job keeps a person's data (Privacy (HR) → Legal holds);
   - IT: isolate the server, block an address at the firewall.
4. **Keep evidence.** Download the evidence pack for the period at once (audit log, sign-ins, security events; the
   manifest's SHA-256 shows it wasn't changed), keep server logs (`./deploy/hrms.sh logs`, rotated after 100 MB a
   container: copy them early) and the backup sets.
5. **Recover.** Fix, restore from backup if needed (`05_BACKUP_AND_RESTORE.md`), check, watch closely for a week.
6. **Tell people (breach).** Record it in Privacy (HR) → Breaches: data affected, people count, severity, when found,
   when the Data Protection Board and the people were told.
   - India, DPDP Act 2023 and Rules: tell the Data Protection Board and each affected person without delay
     (`<check the current Rules: a detailed report within 72 hours>`).
   - GDPR (if it applies): the supervisory authority within 72 hours; people without undue delay if high risk.
   - UAE / Saudi PDPL (if they apply): the regulator and people as their rules say.
   - Customers / contracts: `<as agreed>`. CERT-In (India): `<cyber incidents within 6 hours, check the current
     direction>`.
7. **Learn.** Within 2 weeks: what happened, why, what changes (a new risk in the register, a control, training).
   Close the record.

## 4. Contacts

| Who | Name | Phone | E-mail |
|---|---|---|---|
| Information security owner | | | |
| IT administrator | | | |
| Group HR | | | |
| DPO / data protection contact | | | |
| HRMS supplier support | | | |
| Legal counsel | | | |
