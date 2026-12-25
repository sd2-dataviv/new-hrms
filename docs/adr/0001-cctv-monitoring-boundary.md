# 0001. Keep CCTV alerts a separate, opt-in module with its own non-HR role and a signed event API

- **Status:** Accepted
- **Date:** 2026-12-24
- **Deciders:** HRMS owner (plan and decisions of 2026-12-24); architecture review (claude-framework `architecture-reviewer`)

## Context
The client's P0 asks for AI monitoring of cash-handling and vault areas on CCTV, with alerts reviewed by about 12
security staff who are not HR and must not see HR or pay data. The detection model is not in this repo and the
events are not defined yet. The HRMS already has a face-attendance camera stack (`Camera`, `FaceServer`, health checks
that notify HR) and an access model built for HR. Video is heavy and sensitive; evidence must be trustworthy.

## Options considered
1. **Reuse the attendance cameras and HR roles** — security cameras in `Camera`, alerts in the attendance area.
   - Pros: less new code.
   - Cons: security cameras would show to HR and feed HR's offline notices; operators would need HR accounts; the
     face server's bare shared secret has no replay protection.
2. **A separate module with its own tables, a non-HR role per site and a signed vendor-neutral event API**
   - Pros: clear boundary; HR sets up but never sees alerts or pictures; any detector (own model or vendor) can call it;
     video stays in the VMS; evidence hashed at receipt.
   - Cons: more tables and screens; a second camera list.
3. **A separate service (microservice) for alerts**
   - Cons: a new deployable, auth and database for about 12 users; premature.

## Decision
Option 2. `cctv_*` tables, `/api/cctv`, a `cctv_staff` role per site (operator / supervisor), HMAC-signed events with
a timestamp and idempotent `event_id`, snapshots up to 3 per alert encrypted with SHA-256 and watermarked on view, and
a module that is off until switched on (ADR 0002). Setup is done by HR (the requirement named a "Security admin");
HR cannot give itself a CCTV role. On HR-only installs CCTV staff may sign in, limited to the CCTV pages.

## Consequences
- Positive: no HR or pay data reaches operators; alerts never feed discipline; the vendor contract is documented
  (`docs/integrations/cctv-event-api.md`); the simulator makes it testable without a model.
- Negative / trade-offs accepted: a second camera list; snapshots stored in the HRMS (capped, retained per zone).
- Follow-up actions: client discovery (`docs/plans/2026-12-24-p0-discovery-checklist.md`); choose the detection model or
  vendor; privacy sign-off before switching it on at the client.

## References
- `docs/plans/2026-12-24-p0-cctv-security-monitoring.md`, `docs/requirements/cctv-cash-handling-monitoring.md`
