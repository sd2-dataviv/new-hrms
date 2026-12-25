# Requirement: Offboarding playbooks by separation type

- **Status:** Built with defaults (roadmap §69); the open questions below are still for the client
- **Owner:** HRMS owner (to confirm with the client's HR, Payroll, Security and Legal)
- **Priority / target:** Phase 3 of `docs/plans/2026-12-24-sop-gap-analysis.md`

## Problem
The client's Offboarding SOP has six separation types with different steps, letters, payments, notices and benefit
rules. new-hrms has strong exit cases and full-and-final settlement, but every type gets the same checklist, there
is no redundancy type, a termination is messaged to the employee the moment it is approved, the deceased receive
"Exit approved", abandonment is never detected, and there is no retirement-age rule or benefit extension after exit
(gap report section 4).

## Goal & success metrics
- Goal: each separation type runs its own checklist, letters, payments and notices, with confidential and urgent
  handling where needed.
- Metric: every exit closes with all type-specific tasks done; zero messages sent to a deceased employee or to an
  employee before a confidential termination is released.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| HR | Start and run any case; choose type; release confidential cases | Approve their own settlement |
| Manager | Start resignation acknowledgement; confirm abandonment absence | See a confidential termination before release |
| Security / IT / Finance | Close their notice and access tasks | See the reason or settlement |
| Payroll | Compute and approve settlement lines | — |
| Employee | Resign, see their case after release, download final documents | See a confidential case before release |
| Next of kin (death) | Receive documents and payments as a payee | Sign in |

## User stories
- As HR, I want to choose "redundancy" and get its steps: notice pay, redundancy pay, labour-office letter, longer health cover.
- As HR, I want a termination kept confidential until I release it, with Security told first.
- As HR, I want one "urgent" action that cuts every access and tells IT, Security and Finance.
- As HR, I want to be alerted when someone is absent more than N days with no contact.
- As HR, I want retirement due dates by a configurable age.
- As HR, I want death cases to address the next of kin, not the employee.

## Acceptance criteria
1. **Given** HR picks kind "redundancy", **when** the case is saved, **then** the redundancy checklist starts and the settlement offers notice pay in lieu and a redundancy pay line.
2. **Given** exit checklists conditioned on kind, **when** cases of two kinds start, **then** each gets its own steps (kind is a journey condition).
3. **Given** a termination marked confidential, **when** HR approves it, **then** the employee and managers are not told or shown the case until HR releases it, and a Security task is created first.
4. **Given** HR presses "End Access Now", **then** login, tokens and face are removed, and IT, Security and Finance each get a task in one step; the action is audited.
5. **Given** an abandonment rule of 3 working days, **when** an active employee has no attendance and no leave for 4 working days, **then** HR and the manager get an alert to confirm, with the next of kin's contact shown.
6. **Given** a case of kind "absconding", **when** HR asks for letters, **then** relieving and experience letters are refused; a "documents posted" step records date and address.
7. **Given** a case of kind "death", **then** no message goes to the employee; the next of kin is the contact and payee; an all-staff notice draft and a welfare/funeral benefit request are created.
8. **Given** a retirement age set per entity, **when** an employee is 90 days from it, **then** HR gets a task to start the retirement case.
9. **Given** a benefit-extension rule "redundancy → health 3 months", **when** the case closes, **then** health cover ends 3 months after the last day, not on it.
10. **Given** a resignation, **when** HR acknowledges it, **then** an acknowledgement letter lists final documents, items to return and any open loan.
11. **Given** settlement is approved, **then** a final letter lists each payment and deduction, and the exit meeting can be sent as a calendar invite.

## Edge cases & error states
- Employee on leave when terminated: confidentiality still holds; leave is cancelled at release.
- Abandonment alert, then the employee returns: alert closes with a reason.
- Death of an employee with an open loan: HR decides waive or recover; no automatic recovery.

## Non-functional requirements
- Security & privacy: confidential cases visible to HR with the exits switch only; every view audited.
- No AI or camera data feeds termination decisions.

## Out of scope
- Country-specific statutory leaving certificates beyond India/Gulf (Jamaica is reference only).
- Pension/insurer APIs (notices as files and tasks first).

## Open questions
- [ ] Are the SOP's benefit extensions (3 months redundancy, 6 months retirement) still current? (client HR)
- [ ] Abandonment threshold: 3 days as in the SOP? Working or calendar days? (client HR / Legal)
- [ ] Retirement ages per entity (client HR / Legal).
- [ ] Who may release a confidential termination? (client HR)
