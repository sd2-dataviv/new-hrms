# SOC 2 / ISO 27001 readiness pack (roadmap 34 K)

| | |
|---|---|
| Version | 1.0 (draft for the company to edit) |
| Owner | `<Information security owner, e.g. the IT head>` |
| Date | 2026-12-04 |
| Next review | every 12 months, and after a major change |

## What this is

A starting set of documents and evidence for a company that runs this HRMS and wants a **SOC 2 Type I / II report**
or an **ISO/IEC 27001:2022 certificate**. It is not a certificate. The certificate or the SOC 2 report comes from an
independent audit firm (ISO: an accredited certification body; SOC 2: a licensed CPA firm). The company is audited,
not the software.

Every document says what the HRMS does (with the screen or setting), and what the company must do itself. Nothing
in here claims more than the code does. Text in `<angle brackets>` is for the company to fill in.

## The files

| File | What it is |
|---|---|
| `01_ISMS_SCOPE.md` | What the ISMS covers (the HRMS service) and what it doesn't |
| `02_INFORMATION_SECURITY_POLICY.md` | The top-level policy, roles, how the rest fits |
| `03_ACCESS_CONTROL_POLICY.md` | Accounts, roles, least privilege, passwords, two-step sign-in, the quarterly access review |
| `04_ENCRYPTION_AND_KEYS.md` | What is encrypted, with which key, and how keys are kept and rotated |
| `05_BACKUP_AND_RESTORE.md` | Backups, encryption, watching them, restore checks and the quarterly full restore test |
| `06_CHANGE_MANAGEMENT.md` | How a new HRMS version or a setting change reaches production, and rollback |
| `07_SECURE_DEVELOPMENT.md` | How the HRMS is built and tested (the supplier's process), and what the company checks |
| `08_INCIDENT_RESPONSE.md` | Spotting, handling and learning from security incidents and personal-data breaches |
| `09_BUSINESS_CONTINUITY.md` | Keeping HR, attendance and payroll going when the server or site is down |
| `10_VENDOR_MANAGEMENT.md` | Suppliers (HRMS supplier, hosting, email, WhatsApp / SMS, AI and face model) |
| `11_DATA_RETENTION_AND_DELETION.md` | How long each kind of data is kept and how it is deleted (DPDP Act 2023, GDPR) |
| `12_ACCEPTABLE_USE.md` | Rules for people who use the HRMS |
| `RISK_REGISTER.csv` | Risks to the HRMS service, scored, with the controls |
| `ASSET_INVENTORY.csv` | Information, software, hardware and services in scope |
| `STATEMENT_OF_APPLICABILITY.csv` | All 93 ISO/IEC 27001:2022 Annex A controls: applies or not, how, where, evidence |
| `SOC2_CONTROL_MATRIX.csv` | SOC 2 Trust Services Criteria (Security CC1–CC9, Availability A1, Confidentiality C1), mapped to the SoA |
| `GAP_LIST.md` | What the product covers, and what the company must still do before an audit |

## Evidence from the HRMS itself

Group HR (an HR Head with access to every entity) opens **Access review** in the menu:

- **Access reviews (quarterly).** Group HR starts one. Every manager gets an inbox item and a reminder and confirms or
  removes each direct report's access; HR confirms the HR accounts and people without a manager. A removal changes
  the account at once (the same path as editing the employee: deactivate, lower the role, or narrow the HR access) and
  is written to the audit log. Group HR signs the review off; the result (who decided what, when) is stored with its
  SHA-256 and a server signature, and can be downloaded as Excel or PDF (the PDF carries the company's digital seal).
- **Evidence pack.** A ZIP for a chosen period (up to 400 days): people and roles, two-step sign-in, HR and
  system-root accounts with last sign-in, the access reviews (and each signed result), the audit log and security
  events, sign-ins, backup and restore-check status, encryption status, the password / session policy, retention
  settings and runs, API keys, SSO set-up and the breach log, plus a manifest with each file's SHA-256. It never holds
  passwords, password hashes, two-step secrets, keys or tokens. Each download is audit-logged.

APIs (for the record): `POST /api/access-reviews`, `GET /api/access-reviews/mine`,
`POST /api/access-reviews/items/{id}/decide`, `POST /api/access-reviews/{id}/close`,
`GET /api/access-reviews/{id}/export.xlsx|pdf`, `GET /api/evidence-pack?start=&end=`.

## How to use it with an auditor

1. **Decide the target.** ISO 27001 (certificate, 3-year cycle with yearly surveillance) or SOC 2 Type I (design at a
   date) then Type II (operating over 3–12 months). Many companies in India and the Gulf start with ISO 27001.
2. **Own the documents.** Put the company name, owners and approvers in every header. Read each "Company" line and
   make it true (or change the text to what you really do). Have top management approve the policy (02).
3. **Close the gaps** in `GAP_LIST.md`. The audit fails on things the company does not do, not on the software.
4. **Run the controls for a while.** At least one quarterly access review signed off, the backup restore check
   passing, a restore test done by hand, the risk register reviewed, an internal audit and a management review held
   (ISO clauses 9.2 and 9.3). For SOC 2 Type II the auditor samples across the whole period.
5. **Give the auditor:** these documents (as PDFs, signed), the SoA, the risk register, and an evidence pack for the
   audit period. Download a fresh pack for each request rather than editing one. The manifest's SHA-256 lets the
   auditor check that nothing was changed after download.
6. **During the audit:** the auditor may ask to see live screens (Sign-in security, Audit Logs, Privacy (HR), System
   health → Backups, Access review). Give them an HR account with the **Auditor (read only)** HR access: it can read
   everything, changes nothing, and every file it downloads is logged.

## Who keeps this up to date

The owner above reviews the pack every 12 months and after a major change (a new HRMS version with new data, a new
supplier, a new site or country, an incident). Keep old versions: auditors look at the change history.
