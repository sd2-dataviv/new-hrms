# Dataviv certification plan: ISO/IEC 27001:2022 and SOC 2 (roadmap 35 B8)

| | |
|---|---|
| Version | 1.0 (draft) |
| Owner | `<Dataviv information security owner>` |
| Approved by | `<Dataviv director>` |
| Date | 2026-12-05 |
| Next review | at each step below, and before choosing auditors |

## 1. What this plan is, and what it is not

This is the step-by-step route for **Dataviv**, the company that builds, releases, hosts and supports the HRMS, to
get an ISO/IEC 27001:2022 certificate and a SOC 2 report. The documents are in `docs/compliance/dataviv/`.
(The rest of `docs/compliance/` is for customers who run the HRMS themselves.)

- **The certificate is issued only by an accredited certification body**, after its own Stage 1 and Stage 2
  audits. **The SOC 2 report is issued only by a licensed CPA firm**, after its examination.
- **The HRMS does not produce a certificate or a report.** It helps Dataviv run controls and collect evidence: the
  security controls dashboard (`/security/controls`), the daily hash-chained controls record, tamper-evident
  audit-log digests, the registers (`/security/registers`), policy sign-off, the security course, the access review
  and the evidence pack. Auditors decide what they accept.
- Dataviv is audited as an organisation: its people, processes, suppliers and systems. Most of the work below is
  done by people at Dataviv, not by software.

**Scope** (see `dataviv/01_ISMS_SCOPE.md`): HRMS design, development, release, support and Dataviv-run hosting
(public test site, cloud client stacks when live). Customers' own servers are out of scope; the shared-responsibility
table there says who does what.

## 2. The steps

| # | Step | Who | Output |
|---|---|---|---|
| 1 | **Decide and commit.** Director agrees the goal, budget and scope; names the information security owner | Director | signed scope (01), named roles (02 §4) |
| 2 | **Gap assessment.** Walk `STATEMENT_OF_APPLICABILITY.csv` line by line; mark what is true today; list gaps with owners | Security owner + leads (optionally a consultant) | gap list in Registers → Actions |
| 3 | **Risk assessment.** Import `RISK_REGISTER.csv` (Registers → Risks → Import CSV), add Dataviv's own risks, score, choose treatment; director accepts residual risk | Security owner, director | risk register, risk treatment plan |
| 4 | **Implement.** Close the gaps (checklist in §6). Approve policies 02–12, load them into HR Policies, get everyone to sign; assign the course | All | policies signed, controls in place |
| 5 | **Run the ISMS for a period** (at least 2–3 months for ISO; the SOC 2 Type 2 window is longer). Keep records: access reviews, scans per release, restore tests, supplier reviews, incidents, a tabletop exercise, a third-party pen test | All | records in the registers and the daily controls record |
| 6 | **Internal audit** (ISO clause 9.2) of the whole ISMS by someone who did not do the work audited (an outside consultant if the team is too small) | Internal auditor | audit report; findings → corrective actions |
| 7 | **Management review** (clause 9.3): risks, objectives, audit results, incidents, supplier issues, resources; decisions recorded | Director, security owner | minutes in Registers → Reviews |
| 8 | **Choose the certification body** (§3) and, for SOC 2, the CPA firm (§4). Ask at least three for quotes | Director | signed engagement |
| 9 | **ISO Stage 1 audit:** the auditor reviews the documents, scope, risk assessment, SoA, internal audit and management review, and checks readiness. Often partly remote | Certification body | Stage 1 report with concerns to fix |
| 10 | **ISO Stage 2 audit** (usually a few weeks after Stage 1): the auditor tests that controls work, interviews people, samples records | Certification body | nonconformities (major / minor), if any |
| 11 | **Close nonconformities.** Majors must be fixed and accepted before certification; minors need an accepted correction plan | Security owner | corrective action evidence |
| 12 | **Certificate issued** after the body's internal technical review. Valid 3 years | Certification body | certificate (check it is listed in the body's register and on IAF CertSearch) |
| 13 | **Surveillance audits** every year (years 1 and 2), shorter than Stage 2, on a sample of controls plus internal audit, management review and corrective actions | Certification body | surveillance reports |
| 14 | **Recertification audit** before the 3-year certificate expires; then the cycle repeats | Certification body | new certificate |

## 3. Accreditation, and how to choose the certification body

**What accreditation means.** A certification body is itself checked by a national **accreditation body** against
international rules (ISO/IEC 17021-1 for certification bodies and ISO/IEC 27006-1 for ISMS audits, which also sets
the minimum audit days by the number of people in scope). Accreditation bodies that sign the IAF Multilateral
Recognition Arrangement (IAF MLA) recognise each other's accredited certificates. Examples:

| Country | Accreditation body |
|---|---|
| India | NABCB (National Accreditation Board for Certification Bodies, under the Quality Council of India) |
| United Kingdom | UKAS |
| United States | ANAB |
| UAE | EIAC |
| Saudi Arabia | SAAC |

A certificate from a body that is **not** accredited for ISO/IEC 27001 is not recognised by most customers and
regulators. Before signing:

- Check the body's accreditation certificate names **ISO/IEC 27001** in its scope, and that it is current (on the
  accreditation body's website). Ask which accreditation mark will be on Dataviv's certificate.
- Prefer a body that customers in India and the Gulf recognise; ask two customers which they trust.
- Ask for the number of audit days for Stage 1, Stage 2 and each surveillance year (they must follow ISO/IEC
  27006-1), whether audits are remote or on site, travel costs, and whether surveillance and recertification
  prices are fixed in the quote.
- Ask for auditors with software / SaaS experience.
- **Independence:** a firm (or its sister company) that writes Dataviv's ISMS or runs its internal audit cannot also
  certify it. Use a different firm for consulting and for certification.

## 4. SOC 2

SOC 2 is an attestation report under AICPA standards, against the Trust Services Criteria (Security is required;
Availability, Confidentiality, Processing Integrity and Privacy are optional). It is done by a **licensed CPA firm**
(in India, usually a firm with US-licensed CPA partners or an affiliate that is). It is not a certificate and does
not pass or fail: the report gives the auditor's opinion, Dataviv's system description and management assertion,
and, for Type 2, each control tested and any exceptions found.

| Stage | What it is | Typical length |
|---|---|---|
| Readiness assessment (optional) | a consultant or the CPA firm's advisory team reviews controls against the criteria and lists gaps. The same firm should not both design controls and audit them | 2–6 weeks |
| **Type 1** | opinion on whether controls are **designed** suitably **at a point in time** (one date) | fieldwork a few weeks; report 2–6 weeks after |
| **Type 2** | opinion on design **and operating effectiveness over a period** (the observation window), with samples taken across it | window usually **3–12 months** (first one often 3–6); report 1–2 months after the window ends |
| Yearly renewal | a new Type 2 covering the next 12 months; a "bridge letter" from Dataviv covers gaps between periods | every year |

- Criteria to choose: **Security** (CC1–CC9) at least; add **Availability** if Dataviv hosts client stacks, and
  **Confidentiality** since customers' HR data is involved. The mapping is in `dataviv/SOC2_CONTROL_MATRIX.csv`.
- The report is restricted use: shared with customers under NDA. A short SOC 3 report can be published if wanted.
- Many firms do SOC 2 and ISO 27001 audits together (shared evidence, fewer interviews), but an ISO certificate
  still needs an accredited certification body, which a CPA firm may or may not also be.
- The HRMS keeps its daily controls record for 13 months, enough to cover a 12-month Type 2 window. Start it early
  (it runs on Dataviv's HRMS instance from the day the feature is deployed there).

## 5. Timeline (typical for a small company; real dates depend on the gaps and the auditors' availability)

| Month | ISO 27001 | SOC 2 |
|---|---|---|
| 0–1 | commit, scope, roles, gap assessment, risk assessment | choose criteria; readiness (optional) |
| 1–3 | implement gaps; policies signed; course done; git remote + branch protection + CI; MDM; MFA everywhere | same controls (one set serves both) |
| 2–4 | run the ISMS; tabletop exercise; pen test; restore test; supplier reviews | Type 1 date when controls are in place (around month 3–4) |
| 3–4 | internal audit; management review | Type 2 window starts (often the day after the Type 1 date) |
| 4–5 | Stage 1 audit; fix concerns | window running; keep every record |
| 5–6 | Stage 2 audit; close nonconformities; certificate | — |
| 7–12 | first surveillance audit within 12 months of certification | window ends (3–12 months after start); report 1–2 months later |

So: **ISO 27001 is typically 3–6 months to Stage 2** for a small, prepared company; longer if the gaps are big.
**SOC 2: Type 1 around month 3–4, Type 2 report roughly 6–14 months from the start**, depending on the window.

## 6. What Dataviv must do itself (the auditors check these; the software can't)

**Leadership and ISMS**
- [ ] Director signs the scope (01) and the policy (02); names the security owner and the other roles in writing.
- [ ] Policies 02–12 completed (every `<placeholder>`), approved, loaded into HR Policies, signed by everyone,
      re-signed every 12 months.
- [ ] Risk register reviewed with the team; residual risk accepted by the director; SoA confirmed.
- [ ] Measurable objectives (02 §2) reported each quarter.

**People**
- [ ] Background checks before access (as the law allows), recorded.
- [ ] NDAs / confidentiality clauses signed by staff, contractors, pen testers and consultants.
- [ ] Security course finished by everyone each year; secure coding training for developers.
- [ ] Joiner / leaver checklists used, with same-day removal of access.

**Devices and accounts**
- [ ] Every laptop encrypted and enrolled in MDM (screen lock, updates, EDR, remote wipe); compliance report monthly.
- [ ] MFA on every system: git host (enforced for the organisation), cloud, e-mail, DNS / registrar, registry,
      password manager, Play Console, Dataviv's HRMS.
- [ ] Password manager for all shared secrets; two admins on every critical account.
- [ ] Quarterly access review of every system, with records.

**Development and releases**
- [ ] First commit; private remote; branch protection on `master` (PR, 1+ approval, status checks, admins included).
- [ ] CI running tests and scans on pull requests; `scripts/security_scan.sh` before every release; findings
      triaged in Registers → Actions.
- [ ] Release notes with security fixes; image digests recorded; Android release key with Play App Signing.
- [ ] A **penetration test by an independent third party** every year and after major changes.

**Operations**
- [ ] Hosting provider with its own ISO 27001 / SOC 2 report; data location suits customers.
- [ ] **Off-site backups** (another provider or region, one copy delete-protected); quarterly full restore test.
- [ ] Repo mirror; uptime monitor; patching; firewall; change log.
- [ ] Support access only with customer approval, logged (03 §4); support data deleted on schedule (11).

**Incidents and continuity**
- [ ] Incident contacts filled in; customer notice list; security@ address and security.txt.
- [ ] A **tabletop exercise** each year (e.g. "git host account taken over"), recorded.

**Suppliers**
- [ ] Vendor register complete; DPAs and supplier reports on file; **supplier reviews** yearly for high-risk ones.

**Audit cycle**
- [ ] **Internal audit** by someone independent of the work; findings closed.
- [ ] **Management review** held and minuted.
- [ ] Certification body and CPA firm chosen, engaged and paid by Dataviv.

## 7. Costs

**Rough, varies a lot by size and firm — get at least three quotes.** The figures below are only a broad sense of
scale for a company of about 5–25 people in scope. They are not quotes and not market data, and can be wrong by a
wide margin either way.

| Item | Rough range |
|---|---|
| ISO 27001 initial certification (Stage 1 + Stage 2), accredited body | roughly INR 1.5–6 lakh with an Indian body; roughly USD 8,000–25,000 with an international one |
| ISO surveillance audit, each of years 1 and 2 | often about a third to a half of the initial fee |
| SOC 2 Type 1 | roughly USD 8,000–30,000 (Indian firms often at the lower end) |
| SOC 2 Type 2 (each year) | roughly USD 12,000–50,000 or more |
| Third-party penetration test of the product | roughly INR 1–5 lakh / USD 3,000–15,000 |
| Optional: consultant for gap assessment / internal audit | roughly INR 1–5 lakh |
| Optional: compliance automation platform | roughly USD 5,000–25,000 a year |
| Tools: MDM / EDR, password manager, background checks | per person per month / per check; small for a small team |

**What drives the cost:**
- number of people and locations in scope (this sets the audit days under ISO/IEC 27006-1);
- what is in scope (hosting and support add audit work);
- which body or firm (brand, accreditation, international recognition) and on-site vs remote audits, travel;
- for SOC 2: which criteria (Security only, or plus Availability / Confidentiality), and the window length;
- how ready Dataviv is (more gaps mean more consultant time and possibly a failed first attempt);
- doing ISO and SOC 2 together with one firm can lower the combined cost;
- internal staff time, often the largest hidden cost.

## 8. Where the HRMS helps (evidence, not certification)

| Need | In the HRMS (Dataviv's own instance) |
|---|---|
| Controls running every day, with history | Security controls dashboard; daily controls record, hash-chained, kept 13 months; `controls_daily.csv` in the evidence pack |
| Logs that can't be quietly changed | audit-log daily digests (hash chain), verified nightly; `audit_digests.csv` |
| ISMS records | Registers: vendors, risks, corrective actions, internal audits, management reviews, pen tests, scans, exercises |
| Policy acceptance | HR Policies sign-off, every 12 months, with the % per policy |
| Training | the security course in Learning, completion records |
| Access reviews | Access review (signed result, Excel / PDF) |
| Handing evidence to auditors | evidence pack ZIP with a SHA-256 manifest; the Auditor (read only) HR access for live screens |

What it does not cover: git host, CI, laptops, cloud consoles, DNS, supplier contracts. Evidence for those comes
from those systems (exports, screenshots, reports), filed in the registers.
