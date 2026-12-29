# Vendor (supplier) management (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Information security owner>` |
| Approved by | `<Director>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

## 1. Supplier types

Fill in the names; keep the list in Registers → Vendors (DPA, certificate expiry, risk, owner, review date).

| Type | Example use | Data they can see | Risk | Must have |
|---|---|---|---|---|
| Cloud / VPS hosting `<name>` | the client's server `<if hosted here>`, cloud client stacks, control plane | everything on the servers, incl. hosted customer HR data | high | ISO 27001 and / or SOC 2 report, data location (India / Gulf as customers need), encrypted volumes, DPA |
| Git host `<GitHub>` | source code, pull requests, issues | all source code, possibly secrets if leaked | high | SOC 2 report, org-wide MFA, audit log |
| CI and image registry `<name>` | builds, tests, scans, image storage | source code, CI secrets, images | high | SOC 2 / ISO report, secret store, scoped tokens |
| E-mail and office suite `<name>` | staff e-mail, documents, ISMS records | contracts, customer contacts, support mail | high | ISO / SOC 2 report, MFA, DPA |
| Domain registrar and DNS / proxy `<registrar>`, `<Cloudflare>` | domains, DNS, TLS at the edge | traffic through the proxy (if proxied) | high | MFA, registrar lock, DPA if proxying |
| AI model hosting (face model, vision / OCR, assistant) `<where hosted>` | face matching, resume and bill OCR, Meera | face photos, documents and prompts with HR data | high | prefer self-hosted (Ollama); else DPA, no training on data, data location |
| AI coding assistants `<names>` | help writing code | source code sent as prompts | medium | business terms with no training on inputs; no customer data or secrets in prompts |
| Messaging (WhatsApp via Meta / Twilio, SMS / DLT `<name>`) | codes and notices on test and hosted stacks | phone numbers, message text | medium | DPA, data location |
| Payments (Razorpay) | subscriptions for cloud clients | billing contacts, payment status (no card data at Dataviv) | medium | PCI DSS by the provider, DPA |
| Password manager `<name>` | all work secrets | encrypted vaults | high | independent audit report, MFA |
| MDM / endpoint security `<name>` | laptop policy, encryption, wipe | device inventory, some activity data | medium | ISO / SOC 2 report |
| Off-site backup storage `<name>` | encrypted backup copies | encrypted backups only | low (encrypted) | location, versioning / delete protection |
| Penetration testers, auditors, contractors | testing, audit, development | what they are given | medium–high | NDA, scope letter, data return / deletion |

## 2. In every contract or DPA

Purpose and data allowed; confidentiality; security measures; sub-processors listed and changes told; breach
notice within `<24–72 h>`; help with data-subject requests; deletion or return at the end; the right to audit or a
yearly ISO 27001 / SOC 2 report; data location and transfer rules (DPDP, GDPR, UAE / Saudi PDPL). Large providers
offer standard terms: download and file them, check the points above.

## 3. The process

1. **Before use:** collect their certificate or SOC 2 report (check scope and dates) or a security questionnaire;
   rate the risk; the security owner approves.
2. **Contract / DPA** with §2. Record it in Registers → Vendors with the files and the review date.
3. **Review:** high-risk suppliers every 12 months (new report, incidents, changes, sub-processors), medium every
   24 months. The controls dashboard flags vendors past their review date.
4. **Customer-facing list:** keep a sub-processor list for customers whose data Dataviv hosts; tell them before
   adding one `<N days>`.
5. **Ending:** revoke accounts and tokens, get data deleted or returned, record it.

## 4. Supply chain of the software

Open-source dependencies and base images are suppliers too. They are handled in `07_SECURE_DEVELOPMENT.md` §6:
pinned versions, scans, SBOM per release, monthly updates.
