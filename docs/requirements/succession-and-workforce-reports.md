# Requirement: Succession planning and workforce history reports

- **Status:** Draft
- **Owner:** HRMS owner (to confirm with the client's HR leadership)
- **Priority / target:** Phase 8 of `docs/plans/2026-12-24-sop-gap-analysis.md`

## Problem
The client says weak HR reports cause serious problems for succession planning. new-hrms has a strong report
library, but no succession model (only the 9-box in review calibration), no staff movement report, no time per
recruitment stage, and no way to rebuild the workforce as of a past date because employment type and status
changes are not kept (gap report sections 3 and 9).

## Goal & success metrics
- Goal: HR leadership can see critical roles, their successors and readiness, and reliable movement reports.
- Metric: every critical role has at least one named successor with readiness; monthly movement report used by HR.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| HR leadership | Mark critical roles, name successors, set readiness, run talent reviews | — |
| Manager | Propose successors for roles they lead | See other departments' slates |
| HR | Run movement and history reports | Edit past history except through an audited correction |
| Employee | — (succession data is not shown to them) | See their own successor status |

## User stories
- As HR leadership, I want critical roles with successor slates (ready now, 1-2 years, 3+ years) and risk of loss.
- As HR, I want a staff movement report per period: opening headcount, joiners, leavers, transfers in/out, promotions, closing.
- As HR, I want average days per recruitment stage.
- As HR, I want any report as of a past date.

## Acceptance criteria
1. **Given** a position marked critical, **when** HR adds successors with readiness, **then** the succession view lists the role, incumbent, successors, readiness and gaps.
2. **Given** a talent review session, **then** the 9-box placement from the latest released review cycle is shown as input, not copied as a decision.
3. **Given** a period, **then** the movement report balances: opening + joiners + transfers in − leavers − transfers out = closing, per department.
4. **Given** an applicant moves through stages, **then** each stage change is stored with its time and the report shows average days per stage.
5. **Given** employment type or status changes, **then** they are kept as effective-dated history, and the headcount report "as of" a past date matches that date's records.
6. **Given** a manager of another department, **when** they open a succession slate, **then** they receive 403.

## Edge cases & error states
- Successor leaves the company: slate shows the gap.
- Back-dated job change: reports for affected periods update; an audit entry explains.

## Non-functional requirements
- Succession data is restricted (own access switch); views audited.
- Readiness must not be inferred from age, gender or other sensitive attributes.

## Out of scope
- Automatic successor suggestions by AI (could come later, human-decided).

## Open questions
- [ ] Which roles are critical, and who owns the talent review? (client HR leadership)
- [ ] Readiness scale (client HR).
