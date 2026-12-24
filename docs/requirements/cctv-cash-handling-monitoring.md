# Requirement: AI monitoring of cash-handling and vault areas on CCTV (P0)

- **Status:** Draft (discovery needed before planning)
- **Owner:** HRMS owner with the client's Security leadership
- **Priority / target:** P0 (client); Phase 2 of `docs/plans/2026-12-24-sop-gap-analysis.md`, discovery first

## Problem
About 12 security staff watch about 200 cameras, and most cash-handling cases are found after the event. The
client wants AI to watch cash-handling and vault areas and raise alerts for people to review. new-hrms has a camera
stack for face attendance only: it registers cameras, checks their health and ingests face detections, but there
is no object or activity detection, no security alert, no monitoring queue and no evidence chain of custody
(gap report section 10).

## Goal & success metrics
- Goal: operators see prioritised, explainable alerts from chosen cash and vault zones within seconds, review them
  in a queue and keep evidence safely; AI never decides misconduct.
- Metrics (to be agreed with Security before any build): precision, recall, alert latency, false alerts per
  camera per day, acknowledgement time.

## Users & permissions
| Role | Can | Cannot |
|---|---|---|
| Security operator | See alerts and evidence for assigned zones; acknowledge, classify, escalate | See payroll, bank or HR documents; export evidence |
| Security investigator / supervisor | Review escalated cases, export evidence with watermark, close cases | Change detection rules without approval |
| Security admin | Register cameras, zones and rules; approve model versions and thresholds | — |
| HR | See case outcomes only when Security refers a case | See live alerts or raw evidence by default |
| System | Record every view, download, note and export | — |

## User stories
- As Security admin, I want to register cameras with zone, owner, purpose and retention class, linked to our VMS.
- As an operator, I want deduplicated alerts with severity, confidence, camera, time and a clip, in a queue.
- As an investigator, I want evidence with a hash and a full access history.
- As Security leadership, I want dashboards for camera uptime, alert volume, acknowledgement and review times, false-positive rate and outcomes.

## Acceptance criteria
1. **Given** a camera registered with zone "Vault 1" and purpose "cash handling", **then** it can have detection rules; a camera without an approved purpose cannot.
2. **Given** the detection service reports an event in an active rule's zone, **then** one alert is created (repeats within the dedupe window are merged) with severity, confidence, model version and a clip reference.
3. **Given** an alert, **when** an operator acknowledges, assigns, escalates, resolves or marks false positive, **then** the action, user and time are recorded and the alert's state changes accordingly.
4. **Given** an evidence item, **then** its SHA-256 hash is stored at capture; every view, download and export is logged; exports carry a watermark with the user and time.
5. **Given** a security operator, **when** they open payroll, bank or HR document pages or APIs, **then** they receive 403.
6. **Given** the AI service is down, **then** cameras keep recording in the VMS, operators see "AI offline", and no alert is fabricated.
7. **Given** a model version change, **then** it needs Security admin approval, can be rolled out to chosen cameras first, and can be rolled back; each alert records its version.
8. **Given** an alert outcome, **then** it is never written to the employee's record or discipline module automatically.
9. **Given** the dashboard, **then** uptime %, alert volume by zone/type, median acknowledgement and review times, false-positive rate and case outcomes are shown for a chosen period.

## Edge cases & error states
- Camera moved or replaced: rules follow the zone, not the camera id.
- Flood of alerts from one camera: rate limit and a "noisy camera" health alert.
- Evidence under legal hold: cannot be deleted by retention.

## Non-functional requirements
- Video stays in the VMS or the detection service; the HRMS stores alert data and evidence references only
  (today's live relay through the HRMS is not used for this).
- Privacy, employment and surveillance impact assessment approved before go-live; signage and notice in place.
- No face recognition, emotion or identity matching for this use case unless separately approved.
- Alert latency target set with Security (to be measured in a pilot on authorised footage).

## Out of scope
- Building the detection model inside this repo (it belongs to the separate model project or a vendor).
- Replacing the VMS.

## Open questions
- [ ] Which exact events are "cash-handling" alerts (e.g. cash left unattended, drawer open without a person, vault door open out of hours, two-person rule broken)? (client Security)
- [ ] Which cameras first, which VMS and version, how streams can be read? (client Security / IT)
- [ ] Acceptance thresholds and who reviews alerts at which hours? (client Security)
- [ ] Retention and export rules for evidence; privacy approval owner? (client Legal / Privacy)
- [ ] Build the detection model ourselves or buy from a vendor? (owner)
