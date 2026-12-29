# Incident response, including telling customers (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` |
| Approved by | `<Director>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>`; tabletop exercise once a year |

## 1. What counts

| Kind | Examples |
|---|---|
| Dataviv-side incident | stolen laptop, phished git host or cloud account, leaked token or signing key, malware on a laptop, the client's server or a cloud stack breached, support files sent to the wrong person |
| Product vulnerability | a flaw in the HRMS that lets someone see or change data they shouldn't, reported by staff, a scan, a customer or a researcher |
| Supply-chain incident | a compromised dependency, base image, CI runner, git host or AI provider |
| Hosting outage | the client's server or cloud stacks down, backups failing |
| Personal-data breach | any of the above that touches personal data (Dataviv staff, customer contacts, or customer HR data Dataviv holds or hosts) |

## 2. How we notice

- Alerts from the product on hosted stacks (lockouts, unusual sign-ins, failed jobs, backups, disk) and the
  controls dashboard turning red.
- Git host, cloud and e-mail security alerts; MDM alerts; scan findings; uptime monitor.
- Reports from customers (support), researchers (`security@<domain>`) and staff (everyone reports at once to
  `<contact>`).

## 3. Steps

1. **Log.** The security owner opens a record in Privacy (HR) → Breaches in Dataviv's HRMS (kind: security,
   privacy or both) with time found, reporter, what.
2. **Assess (within 4 hours).** Severity (low / medium / high / critical). Which customers, versions, data and
   people? Is it still happening?
3. **Contain.** Revoke tokens and sessions; remove a person's access; rotate keys (`04_...`); block an address;
   take a stack offline; pull a bad release from the registry and the download page.
4. **Keep evidence.** Git host audit log, CI logs, cloud and server logs, the HRMS evidence pack for hosted stacks
   (its SHA-256 manifest and audit-log digests show nothing was changed afterwards). Copy logs early: they rotate.
5. **Fix and recover.** For a product flaw: fix, test, release (`06_...` hotfix path); for hosted stacks: patch and
   restore if needed (`05_...`).
6. **Tell people** (see §4).
7. **Learn.** Within 2 weeks: cause, what changes (a risk, a control, a test, training). Corrective actions go in
   Registers → Actions. Close the record.

## 4. Telling customers and authorities

| Situation | Who Dataviv tells | When |
|---|---|---|
| Product vulnerability, critical / high | all customers on affected versions: what, severity, fixed version, workaround | when a fix or workaround is ready, and within `<72 hours>` of confirming it if exploited in the wild |
| Dataviv-side incident affecting a customer (e.g. support data leaked, hosted stack breached) | the customer's named security / HR contact | within `<48 hours>` of confirming it, or sooner if the contract says so |
| Hosted stack: personal-data breach | the customer (the data fiduciary / controller), with the facts it needs for its own notices | without undue delay, `<within 24 hours>` |
| Dataviv's own personal data (staff, customer contacts) | India: Data Protection Board and the people (DPDP Act 2023 and Rules); GDPR / UAE / Saudi PDPL if they apply | as the law says `<check current Rules, e.g. detailed report within 72 hours>` |
| Cyber incident under CERT-In directions | CERT-In | `<within 6 hours, check the current direction>` |

- The customer decides on notices to its employees and regulators for its own data; Dataviv helps.
- Customer contacts for security notices are kept in `<CRM / contract register>` and checked yearly.
- Messages are factual: what happened, what data, what Dataviv did, what the customer should do.

## 5. Vulnerability reports from outside

Acknowledge within `<3 working days>`; give the reporter a reference; fix per the times in `07_...`; credit them if
they want, after customers have had time to update.

## 6. Contacts

| Role | Name | Phone | E-mail |
|---|---|---|---|
| Information security owner | | | |
| Engineering lead | | | |
| Operations lead | | | |
| Support lead | | | |
| Director | | | |
| Legal counsel | | | |
| Cloud / hosting provider support | | | |
| Git host support | | | |
