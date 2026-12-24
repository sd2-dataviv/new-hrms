# Requirement: <feature name>

> Copy to `docs/requirements/<feature-slug>.md`. Written by the product owner (or with Claude interviewing them)
> **before** planning. The `plan-feature` skill turns this into a technical plan; tests are derived from the
> acceptance criteria. Keep it about *what* and *why*, not *how*.

- **Status:** Draft | Ready for planning | Planned | Shipped
- **Owner:** <name>
- **Priority / target:** <P0–P3, milestone or date>

## Problem
<Who has the problem, what it is, and what it costs them today. Evidence if available.>

## Goal & success metrics
- Goal: <outcome in one sentence>
- Metric: <measurable signal, e.g. "70% of new teams invite a teammate within 7 days">

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| <role> | <actions> | <restricted actions> |

## User stories
- As a <role>, I want <capability>, so that <benefit>.

## Acceptance criteria
Each criterion must be testable. Use Given / When / Then.

1. **Given** <context>, **when** <action>, **then** <observable result>.
2. **Given** a user without permission, **when** they <action>, **then** they receive an error and no data is changed.
3. ...

## Edge cases & error states
- <empty states, limits, duplicates, concurrent edits, network failure, expired sessions>

## Non-functional requirements
- Performance: <e.g. list loads in < 1 s for 1,000 items>
- Security & privacy: <PII involved? audit logging? retention?>
- Accessibility: WCAG 2.1 AA
- Other: <localisation, browser support, compliance>

## Out of scope
- <explicitly excluded>

## Open questions
- [ ] <question> — owner, due
