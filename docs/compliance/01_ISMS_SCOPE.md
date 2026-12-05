# ISMS scope

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` |
| Approved by | `<Top management: name, role>` |
| Date | 2026-12-04 |
| Next review | `<date + 12 months>` |

## 1. The organisation

`<Company legal name>`, `<address>`, with `<N>` employees in `<countries / sites>` (India and / or the Gulf).

## 2. What is in scope

The **HR management service** of `<Company>`: the people, processes and technology used to run HR, attendance,
leave, payroll, hiring, documents and employee self-service with the HRMS, namely:

- **The HRMS application** (this product): the web app and API, the background jobs, the PostgreSQL 16 database,
  the stored documents, the nightly backup, as deployed with `docker-compose.prod.yml` on `<server name / IP>`.
- **Its data:** employee records, attendance and punches (cameras, biometric machines, phone, kiosk), leave,
  payroll and statutory data, bank details, ID documents, letters and signed agreements, candidates and applicants,
  expenses, assets, the audit log and sign-in history.
- **The people who run or use it:** HR (Group HR, entity HR, HR assistants, payroll officers, auditors), managers,
  employees (self-service, WhatsApp self-service), the IT person who runs the server, and the HRMS supplier when
  it gives support.
- **Connected devices and services:** IP cameras and the face model, biometric machines (ADMS), kiosks, the desktop
  attendance agent, the e-mail server, WhatsApp / SMS providers, the AI server (Ollama) if used, SSO / SCIM identity
  provider if used, accounting apps and bank payout connectors if used.
- **Locations:** `<server room / data centre>`, `<HR office>`, `<factory sites where devices are>`.

## 3. Out of scope (and why)

- The company's other IT systems (ERP, e-mail for other teams, general office network), except where they connect
  to the HRMS (listed above).
- The HRMS supplier's own development environment: covered as a supplier (see `10_VENDOR_MANAGEMENT.md`,
  ISO A.5.19–A.5.22 and A.8.30).
- `<anything else the company excludes, with the reason>`

## 4. Interfaces and dependencies

| Interface | Direction | Protection |
|---|---|---|
| Browsers and phones (HR, managers, employees) | in, HTTPS 443 | TLS at nginx or the company's proxy; HSTS |
| Biometric machines (`/iclock`) | in, HTTP 80 / HTTPS | `ICLOCK_ALLOW` network allow-list (company sets it) |
| Face model (cameras) | both | API key and webhook secret (`FACE_MODEL_API_KEY`, `ATTENDANCE_WEBHOOK_SECRET`) |
| Public API / ERP, SCIM | in | API keys (stored as SHA-256), scopes |
| Webhooks to the company's systems | out | HMAC-signed with a per-webhook secret |
| SMTP, WhatsApp / SMS, AI server | out | provider credentials sealed in the database or in `.env` |
| Backups | out, to `BACKUP_DIR` / `BACKUP_COPY_CMD` | gpg AES-256 with `BACKUP_KEY` |

## 5. Requirements that drive the ISMS

- India: Digital Personal Data Protection Act 2023 (and its Rules), IT Act 2000, labour and payroll laws
  (PF, ESI, TDS, PT, LWF record keeping).
- Gulf (if used): UAE PDPL (Federal Decree-Law 45/2021), Saudi PDPL, WPS / Mudad payroll rules.
- GDPR, if EU residents' data is processed.
- Customer / contract requirements: `<list>`.
- Certification target: ISO/IEC 27001:2022 and / or SOC 2 (Security, Availability, Confidentiality).
