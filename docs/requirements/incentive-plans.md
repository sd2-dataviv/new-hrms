# Requirement: Incentive plans with approval before payroll

- **Status:** Built with defaults (roadmap §73); the open questions below are still for the client
- **Owner:** HRMS owner (to confirm with the client's HR and Finance)
- **Priority / target:** Phase 7 of `docs/plans/2026-12-24-sop-gap-analysis.md`

## Problem
The client's use case says performance and incentive calculations are manual and error-prone. new-hrms has full
review cycles but no incentive plan: production incentive is read straight into payroll, with no eligibility rules,
formula versions or approval, and payroll finalisation has no second person (gap report section 5).

## Goal & success metrics
- Goal: incentives are calculated from configured plans, reviewed, approved and only then sent to payroll.
- Metric: zero incentive amounts reach a payslip without an approved incentive run.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| HR / Compensation | Create plans (eligibility, measures, formula), run calculations, raise exceptions | Approve their own run |
| Finance / approver | Approve or return a run | Change a formula inside an approved run |
| Payroll | Receive approved results as pay inputs; finalise payroll with a checker | Edit approved incentive amounts |
| Employee | See their own approved incentive and how it was worked out | See others' |

## User stories
- As HR, I want plans with eligibility (grade, department, tenure), measures (sales, production, review rating) and a formula with versions.
- As an approver, I want exceptions highlighted (above cap, new joiners, leavers) before I approve.
- As Payroll, I want approved incentives to arrive as pay inputs, and payroll finalisation to need a second person.

## Acceptance criteria
1. **Given** a plan with version 2 effective from 1 April, **when** March is calculated, **then** version 1 is used and the run records which version.
2. **Given** an employee outside the eligibility rules, **then** they get no line and the run lists why.
3. **Given** a calculated run, **when** an amount is above the plan cap, **then** it is flagged as an exception that needs a note before approval.
4. **Given** the maker approves their own run, **then** it is refused.
5. **Given** an approved run, **then** its lines become pay inputs for the month; nothing reaches payroll from an unapproved run (production incentive included).
6. **Given** a payroll run, **when** the same person who calculated it tries to finalise it, **then** a second pay HR person is required (company setting, on by default for new companies).
7. **Given** an employee opens their payslip, **then** the incentive shows the plan, measures and result.

## Edge cases & error states
- Measure data arrives late: the run can be recalculated until approved; after approval only a correction run.
- Joiner or leaver mid-period: pro-rata per plan setting.

## Non-functional requirements
- Amounts in fixed-precision decimals with currency; every calculation reproducible from stored inputs.
- Audit for plan changes, runs, approvals.

## Out of scope
- Sales system connectors (measures by import first).

## Open questions
- [ ] Which incentive schemes exist today, with formulas and cadence? (client HR / Finance)
- [ ] Who approves, and is there a budget cap? (client Finance) Built: another pay HR person approves (a custom role
  needs the Approve switch); a version may set a budget, and a run above it needs a note before it is sent.
- [ ] Are the defaults right: periods from the plan's year start (April in India, January in the Gulf), joiners and
  leavers pro-rata by days employed, payment in the month after the period? (client HR / Finance)
- [ ] Factories: is the above-target production incentive still paid as today (now the "Production Incentive" plan,
  approved each month before payroll), or by another formula? (client Operations / Finance)
