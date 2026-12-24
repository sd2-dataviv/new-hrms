# Requirement: Payroll-to-bank controls and evidence

- **Status:** Draft
- **Owner:** HRMS owner (to confirm with the client's Payroll and Finance)
- **Priority / target:** Phase 7 of `docs/plans/2026-12-24-sop-gap-analysis.md` (the Gulf WPS file moved here
  from Phase 1, owner, 2026-12-24)

## Problem
The client wants approved payroll sent to the bank automatically, with validation, dual control, acknowledgements
and reconciliation. new-hrms has bank-file layouts, RazorpayX, maker/checker approval and safe retry in India, but
no file/batch hash, no import of the bank's response, value dates set to the download day, India-only
reconciliation, and the Gulf WPS file is built with no batch and no approval (gap report section 6).

## Goal & success metrics
- Goal: every bank file comes from an approved batch, is fingerprinted, and is reconciled from the bank's answer.
- Metric: 100 % of bank files (India and Gulf) tied to an approved batch; reconciliation shows no unexplained lines.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| Pay HR (maker) | Prepare a batch, download its file after approval | Approve their own batch |
| Pay HR (checker) / Finance | Approve with a 2-step code | Change lines |
| Auditor | Read batches, hashes, responses | Download files with full account numbers |

## User stories
- As the checker, I want the batch total checked against the payroll register before I approve.
- As Payroll, I want to upload the bank's response file and see each line marked paid or failed with the reason.
- As Finance, I want the Gulf WPS file to go through the same batch and approval as India.

## Acceptance criteria
1. **Given** a Gulf entity, **when** HR asks for the WPS file, **then** it comes only from an approved batch; the old direct download is removed.
2. **Given** a batch is approved, **when** the file is generated, **then** its SHA-256 hash, size, line count, total and generation time are stored and shown; downloading again gives the same hash.
3. **Given** the batch total differs from the payroll register total for the same people, **then** approval is blocked with the difference shown.
4. **Given** a pay date is set on the payroll month, **then** the file's value date is the pay date (not today), and a past pay date is refused.
5. **Given** a file with the same batch and lines was already generated, **when** a new batch would pay the same lines, **then** it is refused as a duplicate.
6. **Given** a bank response file in a supported layout, **when** uploaded, **then** each line is matched (by reference) and marked paid with UTR or failed with the reason; unmatched lines are listed.
7. **Given** off-cycle and Gulf batches, **then** they appear in reconciliation like India month batches.
8. **Given** the company's own account is shown, **then** it is masked unless the user has the full-bank switch.

## Edge cases & error states
- Bank rejects the whole file: batch status "Rejected by bank" with the reason; lines can be re-batched.
- Employee bank changed after approval: file generation refused (existing rule kept).

## Non-functional requirements
- Hashes and responses kept for the payroll retention period; downloads audited.

## Out of scope
- Host-to-host / SFTP and ISO 20022 pain.001 until the client names a bank that needs it.

## Open questions
- [ ] Which bank and response format does the client use? (client Finance)
- [ ] Should payroll finalisation also need a checker (see `incentive-plans.md`)? (client Payroll)
