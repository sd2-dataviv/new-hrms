# ISMS scope (Dataviv)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Dataviv information security owner>` |
| Approved by | `<Director: name, signature>` |
| Date | 2026-12-05 |
| Next review | `<date + 12 months>` |

## 1. The organisation

`<Dataviv legal name>`, `<registered address>`, `<N>` staff and `<N>` contractors, working from `<office / home
offices>` in `<countries>`. Dataviv builds and sells the HRMS (web app, API, background jobs, Android app) to
companies in India and the Gulf, supports it, and runs test and hosted environments.

## 2. Scope statement (for the certificate)

> The information security management system of `<Dataviv legal name>` for the design, development, release,
> support and hosting of the HRMS software product, in line with the Statement of Applicability version
> `<1.0, date>`.

## 3. What is in scope

| Area | What is included |
|---|---|
| Source code and repo | the HRMS repo (backend, frontend, mobile, controlplane, deploy, docs), its history, branches and tags; the git host `<GitHub organisation / other>` |
| Development process | planning (roadmap), coding (including AI coding assistants), code review, tests, CI, security scans (`scripts/security_scan.sh`), SBOM |
| Releases | Docker images (`hr-backend`, `hr-frontend`, control plane), the image registry `<name>`, Android APK / AAB and its signing key, release notes, version tags |
| Environments Dataviv runs | local test stacks on a developer PC (5205 for the automated suites, 5215 for the tester; made-up data only); the client's company on its own server (`hrms-test.instavivai.com`) and its backups; the control plane and cloud client stacks (`hrms-c-<slug>`) when live; the push relay when live |
| Support | tickets, remote sessions and any support access to customer systems; customer files received for support |
| People | Dataviv staff, contractors and interns who touch the above |
| Devices | Dataviv laptops and phones, and personal devices allowed under `12_ACCEPTABLE_USE.md` |
| Suppliers | cloud / VPS, git host, e-mail, domain / DNS / proxy, AI model hosting, messaging (WhatsApp / SMS), payment (Razorpay), password manager, MDM, backup storage |
| Dataviv's own records | its HRMS instance (staff, policy sign-offs, training, registers), contracts, finance records holding customer contact data |
| Locations | `<office address>`, staff home offices (remote work), provider data centres `<names / regions>` |

## 4. Out of scope (and why)

- **Customers' own servers (on-premises or customer-owned cloud).** The customer installs, runs, patches, backs up
  and controls access to its own HRMS deployment. Dataviv has no standing access. This is the customer's ISMS (the
  parent folder is written for it). Dataviv's part is the software and the support it gives; see §5.
- **WorkflowHub** and other Dataviv products, unless they host something the HRMS depends on (then they are a
  supplier service, `10_VENDOR_MANAGEMENT.md`). `<Confirm: the face model is linked by URL only.>`
- `<Any other Dataviv business line, with the reason>`.

## 5. Shared responsibility

| Area | Dataviv | Customer (own server) | Customer on Dataviv cloud (when live) |
|---|---|---|---|
| Secure design and code of the HRMS | Dataviv | — | Dataviv |
| Fixing product vulnerabilities, security releases | Dataviv | applies the release within its own window | Dataviv applies it |
| Integrity of release images and the app | Dataviv (tags, digests, signing) | pulls only from the official source | Dataviv |
| Server OS, patching, firewall, TLS certificate | — | customer | Dataviv |
| `.env` secrets and keys (`SECRET_KEY`, `FILES_KEY`, `BACKUP_KEY`) | gives safe defaults and refuses weak ones | customer | Dataviv (sealed per client) |
| Backups and restore tests | product makes, encrypts and checks backups | off-site copy, restore tests | Dataviv |
| HRMS user accounts, roles, access reviews, two-step | product features | customer | customer |
| HR data (employees, pay, IDs, faces) | none, except what the customer gives in support | customer is the data fiduciary / controller | customer is controller; Dataviv is processor |
| Physical security of servers and devices on site | — | customer | provider data centre, checked by Dataviv |
| Monitoring and incident handling of the deployment | product alerts | customer | Dataviv, tells the customer |
| Breach notice to regulators and employees | tells the customer of product flaws and Dataviv-side incidents | customer | customer, with Dataviv's help |
| Support access | only with the customer's approval, time-limited, logged | approves, watches, revokes | as in the contract |
| Connected services (cameras, biometric machines, SMS, WhatsApp, SSO) | product side | customer's accounts and devices | customer's accounts |

## 6. Interested parties

| Party | What they need from Dataviv's security |
|---|---|
| Customers (HR and IT) | safe product, timely fixes, honest release notes, breach notice, controlled support access, a certificate or report to show their own auditors |
| Customers' employees | their personal data protected in the product and in support |
| Regulators | India: DPDP Act 2023 and Rules, IT Act 2000, CERT-In directions; Gulf: UAE PDPL, Saudi PDPL; GDPR if EU data |
| Dataviv staff and contractors | clear rules, safe devices, fair handling of their own data |
| Suppliers | clear agreements, prompt payment, notice of incidents that involve them |
| Investors / management | the business protected from breach, outage and lost code |
| Certification body / CPA firm | evidence that the ISMS runs as written |

## 7. Interfaces and boundaries

| Boundary | What crosses it | Protection |
|---|---|---|
| Developer laptops → git host | code, branches, tags | MFA, SSH or token keys, branch protection |
| Git host → CI → image registry | build jobs, images | least-privilege CI tokens, secrets in CI vault, scans |
| Image registry / download → customers | release images, APK | version tags, image digests, signed APK / AAB |
| Dataviv → customer servers | support sessions | customer approval per ticket, named account, time limit, logs on both sides |
| Customers → Dataviv | support files, logs, sometimes data | encrypted transfer, restricted folder, deleted on a schedule (`11_...`) |
| Dataviv → AI model hosting | model calls (OCR, assistant, face) | addresses set per install; no customer data to providers that train on it |
| Internet → the client's company, control plane | browsers, sign-up | HTTPS, rate limits, two-step, encryption at rest; test data only on the local test stacks |

## 8. Requirements that drive the ISMS

- Laws in §6 for the data Dataviv itself holds and processes (staff, customer contacts, hosted clients' data).
- Contracts with customers: security clauses, DPAs, breach notice times, `<list>`.
- Certification targets: ISO/IEC 27001:2022; SOC 2 (Security; Availability and Confidentiality if customers ask).
