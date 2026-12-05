# Data retention and deletion (DPDP Act 2023, GDPR)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Group HR>` (data owner) with `<DPO / data protection contact>` |
| Approved by | `<Information security owner>`, `<Legal>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>`, and when a law changes |

## 1. How long (Privacy (HR) → Retention; defaults shown, Group full HR changes them)

| Data | Kept for | Then | Basis |
|---|---|---|---|
| Rejected / dropped candidates | 12 months after the decision | deleted with their files | consent / legitimate interest; `<check local law>` |
| Unmatched face snapshots (cameras) | 30 days | deleted | not needed once unmatched |
| Punch photos (selfie, camera, kiosk) | 90 days | deleted | proof of attendance for the pay cycle |
| People who left: personal data | 3 years after the last working day | anonymised: name to initials, e-mail internal; phone, address, emergency contact, date of birth, bank details, custom fields, ID documents, letters' files, profile requests, pre-boarding files and face aliases removed | limitation period for claims |
| People who left: pay, PF / ESI, tax records | 8 years after the last working day | payslips, statutory row, loans, deductions, settlements, allowances, tax declarations deleted | Income Tax Act, EPF / ESI record rules (`<check>`); Gulf labour law |
| Audit log | 7 years | rows older trimmed (rows about people on legal hold kept) | evidence |
| Field-staff location trail (if used) | 90 days (company setting) | deleted | consented purpose only |
| AI traces | 30 days (`AI_TRACE_DAYS`) | deleted | troubleshooting |
| Backups | 30 days (`BACKUP_KEEP_DAYS`) | the oldest set deleted | recovery |

- `[HRMS]` The retention job runs daily. Each person is done once and every run is audit-logged with counts only,
  never the removed values (`retention_run`; also `retention_runs.csv` in the evidence pack).
- `[HRMS]` A legal hold stops every rule for that person until released.
- `[HRMS]` A preview shows what the next 30 days will remove, so HR can place holds first.
- `[Company]` Set each period to what your lawyers say for each country; record the reason here.

## 2. People's rights

| Right | DPDP Act 2023 | GDPR | How, in the HRMS |
|---|---|---|---|
| Be told | notice in clear language, in the person's language | Art. 13 / 14 | `[HRMS]` consent notice per version, in English, Hindi and Arabic (HR writes it); asked again on a new version |
| Consent and withdraw | yes | Art. 7 | `[HRMS]` "I agree" kept with date and version; withdrawing WhatsApp, directory phone, face / location attendance (HR is told to offer another way); employment and payroll can't be withdrawn while employed |
| Access / copy | summary and copy | Art. 15, 20 | `[HRMS]` My data → a ZIP of everything held (JSON + own files), 3 a day, audit-logged |
| Correct | yes | Art. 16 | `[HRMS]` My profile → Ask to change (HR approves) |
| Erase | when the purpose is over | Art. 17 | `[HRMS]` the retention rules above; `[Company]` a request before then is decided by HR / DPO (legal duties to keep pay records win) and done by HR |
| Nominate (DPDP) | yes | — | `[Company]` record the nominee on request |
| Complain | to the Data Protection Board | to the authority | `[Company]` the DPO contact in the notice |

## 3. Deleting media and equipment

- `[Company]` Disks, backup drives and old servers are wiped (or destroyed) before reuse or disposal, with a record.
  Encrypted backups and files can't be read without the keys, but are wiped anyway.
- `[HRMS]` Deleted files are removed from the store; backups keep them until the set expires (30 days).
