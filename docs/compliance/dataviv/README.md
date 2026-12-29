# Dataviv ISMS pack: ISO 27001 and SOC 2 for the HRMS vendor (roadmap 35 B8)

| | |
|---|---|
| Version | 1.0 (draft for Dataviv to edit) |
| Owner | `<Dataviv information security owner>` |
| Approved by | `<Dataviv director>` |
| Date | 2026-12-05 |
| Next review | every 12 months, and after a major change |

## What this is

The parent folder (`docs/compliance/`) is written for a **customer** that runs the HRMS. This folder is the same
kind of kit for **Dataviv**, the company that builds, releases, hosts (the client's server, cloud stacks) and supports the
HRMS. Dataviv uses it to get an **ISO/IEC 27001:2022 certificate** and a **SOC 2 report** in its own name.

It is a starting point, not a certificate. The certificate comes only from an accredited certification body after
its audit; the SOC 2 report comes only from a licensed CPA firm after its examination. The HRMS helps Dataviv keep
records and collect evidence. It does not certify anyone. See `../DATAVIV_CERTIFICATION_PLAN.md` for the steps.

Text in `<angle brackets>` is for Dataviv to fill in. Each document marks what is already true today and what
Dataviv still has to do. Do not sign a document until it says what Dataviv really does.

## The files

| File | What it is |
|---|---|
| `01_ISMS_SCOPE.md` | What the ISMS covers, what it doesn't, the shared-responsibility table, interested parties |
| `02_INFORMATION_SECURITY_POLICY.md` | Top-level policy, objectives, roles |
| `03_ACCESS_CONTROL_POLICY.md` | Accounts on GitHub, servers, cloud, e-mail; support access to customer systems |
| `04_ENCRYPTION_AND_KEYS.md` | Laptops, servers, backups, release signing keys, secrets in the repo and CI |
| `05_BACKUP_AND_RESTORE.md` | Source code, the client's server, cloud stacks, company documents |
| `06_CHANGE_MANAGEMENT.md` | Pull requests, releases, hotfixes, server changes, rollback |
| `07_SECURE_DEVELOPMENT.md` | Branch protection, review, tests, scans (`scripts/security_scan.sh`), SBOM, signing |
| `08_INCIDENT_RESPONSE.md` | Incidents at Dataviv, in the product, and telling customers |
| `09_BUSINESS_CONTINUITY.md` | Keeping development, releases, support and hosting going |
| `10_VENDOR_MANAGEMENT.md` | Cloud / VPS, GitHub, e-mail, domain / DNS, AI model hosting and the rest |
| `11_DATA_RETENTION_AND_DELETION.md` | What Dataviv keeps (including customer data seen in support) and for how long |
| `12_ACCEPTABLE_USE.md` | Rules for Dataviv staff and contractors, laptops and AI tools |
| `STATEMENT_OF_APPLICABILITY.csv` | All 93 Annex A controls: applies or not, why, how, evidence, owner |
| `RISK_REGISTER.csv` | Dataviv's risks as a vendor, scored, with treatment |
| `SOC2_CONTROL_MATRIX.csv` | SOC 2 criteria (CC1–CC9, A1, C1) mapped to Dataviv controls and evidence |

## Using the HRMS to run Dataviv's ISMS

Dataviv runs one HRMS instance for its own staff (`<which stack: a separate one, not the client's>`).
In that instance:

| Screen | Used for |
|---|---|
| Security controls (`/security/controls`) | about 40 live checks with ISO and SOC 2 ids; a daily, hash-chained record kept 13 months |
| Registers (`/security/registers`) | vendors, risks, corrective actions, internal audits, management reviews, pen tests, scans, exercises |
| HR Policies | the 12 policies below signed by every person, again every 12 months |
| Learning | the security awareness course and its completion records |
| Access review | the quarterly review of who has access to that instance |
| Evidence pack | a ZIP for a period with a SHA-256 manifest (includes the daily controls record and audit-log digests) |
| Privacy (HR) → Breaches | the incident list (security / privacy / both) |

Limits to keep in mind:

- The live checks look at **that HRMS instance** (its two-step, backups, settings). They say nothing about GitHub,
  CI, laptops or the cloud account. Evidence for those comes from the tools themselves (settings screenshots,
  exports, logs) and is recorded in the registers.
- The registers hold the records. They do not replace doing the work.

### Importing the risk register

Registers → Risks → Import CSV with `RISK_REGISTER.csv`. The header names are the same as the customer kit so the
importer reads them. For Dataviv two columns mean something slightly different:

| Column | In this file |
|---|---|
| `controls_in_the_hrms` | controls already in place at Dataviv (in the product, the repo, the tools) |
| `company_actions` | what Dataviv still has to do |

Ids start with `DV-` so they don't overwrite the customer kit's `R01`… rows if both are imported into one register
(a row whose id already exists is updated). Owners are imported as text in the description; set the owner person
in the register after import.

## Order of work

1. Read `../DATAVIV_CERTIFICATION_PLAN.md`. Name the security owner and get management's written commitment.
2. Fill in and agree the scope (`01`). Everything else follows from it.
3. Do the gap assessment: walk the SoA line by line and mark what is true today.
4. Fix the big gaps first (see the plan's checklist): first commit and a remote with branch protection, MFA
   everywhere, laptop encryption and MDM, off-site backups, release signing key, NDAs and background checks.
5. Approve the policies (`02`–`12`), load them into HR Policies, get everyone to sign; assign the course.
6. Import the risk register, review it with the team, get management to accept the residual risks.
7. Run the controls for at least 3 months, with records: access reviews, scans each release, restore tests,
   supplier reviews, a tabletop exercise, a third-party pen test.
8. Internal audit, then management review. Then the external audits.

## Known gaps today (2026-12-05)

- The repo is in git locally (`master`, no commits yet). No remote, no branch protection, no CI.
- The Android app has only a debug build; no release signing key or Play App Signing yet.
- The first scan run is in `docs/compliance/scans/2026-12-05/`; findings still need to be triaged and closed.
- No third-party penetration test yet.
- No named roles, signed NDAs, background-check records, MDM or written supplier reviews yet (as far as this
  repo shows). `<Confirm or correct.>`
