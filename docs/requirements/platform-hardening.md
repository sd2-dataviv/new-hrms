# Requirement: Platform hardening for the client's security and recovery targets

- **Status:** Built on branch `feat/platform-hardening` (2026-12-25, roadmap section 72); the open questions below are with the client
- **Owner:** HRMS owner (to confirm targets with the client's IT and Security)
- **Priority / target:** Phase 6 of `docs/plans/2026-12-24-sop-gap-analysis.md`

## Problem
The client's architecture draft asks for field-level encryption of bank and government IDs, append-only audit,
SAML or OIDC SSO, scope by department and location, point-in-time recovery with RPO 15 minutes and RTO 4 hours,
99.9 % availability and reliable integrations. new-hrms meets much of this, but tax IDs are stored plain, the
company bank account number is plain, unmasked views are not audited, the audit log can be edited at database
level, backups are nightly (about 24 h RPO), there is no SAML, HR scope stops at entity/division, and webhooks have
no dead-letter queue (gap report section 11).

## Goal & success metrics
- Goal: close the security gaps that hold sensitive data, and agree recovery targets that the deployment really meets.
- Metric: zero plain-text government IDs in the database; a restore drill meets the agreed RPO/RTO.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| HR with full-ID switch | See unmasked IDs (audited) | Change audit rows |
| HR without it | See masked IDs | Unmask |
| System root | Configure SSO (OIDC/SAML), backups, retention | Read decrypted IDs without an HR role |
| Auditor | Read audit, verify the audit chain | Edit anything |

## User stories
- As Security, I want PAN, UAN, ESIC, PF and WPS IDs and the company bank account encrypted at rest and masked by default.
- As an auditor, I want proof that audit rows were not changed.
- As the client's IT, I want SAML SSO and SCIM groups mapped to roles.
- As HR leadership, I want HR users limited to departments or locations.
- As operations, I want point-in-time recovery and a tested restore.

## Acceptance criteria
1. **Given** the migration has run, **then** `pan`, `uan`, `esic_ip`, `pf_number`, `wps_person_id` and the company `account_number` are stored sealed; searches that need them use a keyed hash.
2. **Given** an HR user opens an unmasked ID, **then** an audit entry records who, whose, which field and when.
3. **Given** audit rows, **when** someone updates or deletes one with the app's database user, **then** the database refuses; the daily chain verification reports any gap.
4. **Given** a SAML identity provider is configured, **then** users sign in through it, and SCIM groups map to HR roles.
5. **Given** an HR role scoped to "Location A", **then** lists, reports and exports show only Location A's people.
6. **Given** WAL archiving is on, **when** a restore to a time 10 minutes ago is run in a drill, **then** it completes within the agreed RTO and the drill result is written in `docs/RUNBOOK.md`.
7. **Given** a webhook delivery fails all quick retries, **then** it goes to a dead-letter list where HR/IT can see and replay it.

## Edge cases & error states
- Existing plain values: migrated in place with a rollback path; no downtime beyond the maintenance window.
- Key rotation: re-encrypt without data loss.

## Non-functional requirements
- No secret or decrypted value in logs.
- Changes tested on 5215/5205 before 5195, and 5185 only with the owner's go.

## Out of scope
- Multi-region failover until 99.9 % is confirmed as a firm requirement (it needs a standby host).

## Open questions
- [ ] Are RPO 15 min / RTO 4 h / 99.9 % firm requirements? (client IT)
- [ ] Which identity provider (Entra ID, Okta, other) and SAML or OIDC? (client IT)
- [ ] Data residency and hosting (cloud or on-premise)? (client IT / Legal)
