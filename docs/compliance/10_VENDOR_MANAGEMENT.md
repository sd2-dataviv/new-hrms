# Vendor (supplier) management

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` with `<Procurement>` |
| Approved by | `<Top management>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>` |

## 1. Suppliers of the HR service

Fill in the ones used; delete the rest.

| Supplier | What they do | Data they can see | Risk | Must have |
|---|---|---|---|---|
| HRMS supplier `<name>` | builds and supports the HRMS | none, unless given support access | high | contract (§2), security fixes, breach notice |
| Hosting / data centre `<name>` (if not the company's own server) | runs the server | everything on the server | high | ISO 27001 / SOC 2 report, data location, encryption at rest |
| E-mail (SMTP) `<name>` | invitations, codes, alerts, letters | names, e-mails, codes, letter contents | medium | DPA, TLS |
| WhatsApp (Meta / Twilio) and SMS (DLT, `<name>`) | self-service, notifications, codes | names, phone numbers, message text, payslip files if sent | medium | DPA, data location |
| Identity provider (Entra ID / Okta / Google) if SSO / SCIM | sign-in, user provisioning | names, e-mails | medium | MFA on, admin access reviewed |
| AI server (Ollama) and face model, if run by someone else | assistant, OCR, face matching | prompts with HR data; face photos (biometric) | high | on the company's own hardware preferred; else DPA, no training on data |
| Accounting (Zoho Books, QuickBooks, Tally, Xero), bank payouts (RazorpayX), ClearTax | journals, bills, payouts, tax files | pay totals, bank details for payouts | high | DPA, API keys rotated, least scopes |
| Biometric / camera vendors | devices on site | faces, fingerprints stay on the device or the face model | medium | firmware updates, default passwords changed |
| Backup storage / off-site `<name>` | keeps backup copies | encrypted backups only | low (encrypted) | location, access list |

## 2. In every contract (or data processing agreement)

Purpose and the data allowed; confidentiality; security measures; sub-processors listed and changes told; breach
notice within `<24 h>`; help with data-subject requests; deletion or return at the end; the right to audit or a
yearly ISO 27001 / SOC 2 report; data location and transfer rules (DPDP, GDPR, UAE / Saudi PDPL).

## 3. The process

1. Before signing: security questionnaire or their certificate / report; risk rated (high / medium / low).
2. Contract with §2. Record in the asset inventory and this table.
3. Yearly: review high-risk suppliers (new report, incidents, changes); medium every 2 years.
4. Ending: revoke keys and accounts (API keys, SSO, WhatsApp tokens), get data deleted, record it.

## 4. What the HRMS does to help

- `[HRMS]` Supplier credentials (WhatsApp / Twilio tokens, SSO secrets, webhook secrets) are sealed in the database;
  API keys are stored hashed and can be revoked at once; the evidence pack lists API keys and SSO providers.
- `[HRMS]` The AI and the face model are reached at addresses the company sets; the HRMS works without them.
- `[Company]` Everything else in this document.
