# 0010. Read the outside LMS by a pull connector with field mapping, and take completions only from it

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (plan OK and decision 2, 2026-12-25); architecture review of the plan

## Context
The client's LMS ("SV University") holds most of their courses. They want those courses assigned, reminded and tracked
in the HRMS, with completion coming only from the LMS (requirement `docs/requirements/learning-nudges.md`, L1 and L2).
Its API is not known yet: the client has not said whether it has a REST API, single sign-on or only an export. The
same code serves every customer, and an LMS may sit on the client's LAN. Since roadmap §67 a link course with no quiz
is not passed by opening it; HR marks it complete with a note.

## Options considered
1. **Wait for the client's API** — nothing for the client until they answer; the HR side (mapping, matching, keeping
   unmatched rows) would still have to be built then.
2. **A connector for one named product (Moodle, TalentLMS, ...)** — a guess that may be wrong for SV University.
3. **A general pull connector with field mapping, plus file import** — the system root sets the address, sign-in, key,
   paths and field names (dotted paths); the HRMS reads the catalogue and the completions page by page. An LMS without
   an API is fed by HR's CSV / Excel export through the same code.
4. **The LMS pushes to the HRMS (a webhook)** — needs the LMS to support it and a public HRMS address; no catalogue.

## Decision
Option 3. The connector pulls the catalogue in full each sync and the completions since a cursor: the LMS's
updated-since filter when it has one (cursor minus 1 hour), else the last good run's start minus 48 hours plus a daily
re-read of 30 days; completions are deduplicated by the LMS's id (or a hash of person, course and day). A run reads at
most 200 pages and saves where it stopped; the cursor moves only when the last page was read, so a failure loses
nothing. Retries back off 15 min, 30 min, 1 h, 2 h, then 6 h. One run at a time (a lease row). The key is the system
root's (Central Settings rules: sealed, never returned, a saved key never sent to another host, checked before it is
saved). A completion passes the open assignment (or makes a passed one, source "Outside LMS") and records how it came
(`completed_via = lms`, the completion row's source `api` or `file`); one older than the last pass is never applied (no
renewal passed by an old completion). An LMS-mapped course is never passed by opening its link. Unmatched completions
are kept with the reason and applied when the course is linked or group HR picks the person (with a note).

## Consequences
- Positive: works on day one by file; the API needs only settings when the client answers; nothing is lost when the
  LMS is down; every completion says where it came from; HR keeps its §67 note for exceptions.
- Negative / trade-offs accepted: the REST shape may still need code when SV University's API is known (paging styles
  other than a next link or a page number, other sign-ins); no enrolment call or single sign-on yet; a catalogue link
  moved to another host waits for HR (a safety check, one more click).
- Follow-up actions: ask the client the questions in the requirement file; add enrolment if the LMS needs it.

## References
- `docs/plans/2026-12-25-p9-learning-nudges.md`, roadmap §75
- `backend/app/services/lms.py`, `backend/app/services/lms_rest.py`, `backend/app/services/lms_files.py`
