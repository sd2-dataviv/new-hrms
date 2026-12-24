# Plan: Phase 1 quick fixes (offer above band, e-mail to applicants, outside-link courses)

- **Date:** 2026-12-24
- **Status:** Done on branch `fix/phase1-quick-fixes` (OK 2026-12-24); see "As built" at the end
- **Related:** `docs/plans/2026-12-24-sop-gap-analysis.md` (Phase 1), `docs/requirements/recruitment-manager-and-panel.md`
  (criteria 8 and 11), `docs/requirements/learning-nudges.md` (criterion 1), roadmap §66

## Context
The gap analysis found three bugs where the app says or does something it should not:
1. An offer above the vacancy's pay band shows "the offer will need approval", but nothing asks for one.
2. Applicants without a phone number get no messages at all (stage changes, interview invites, rejections):
   `recruit_core.tell` records the message as "email" but sends nothing.
3. A course with no quiz is passed once every item is opened, so a link to an outside course counts as done on click.

Owner decisions (2026-12-24): above the band, **another authorised signatory approves by signing**; outside-link
courses are **marked complete by HR**; the Gulf WPS file moves to **Phase 7** (bank controls), not this phase.

## Scope
**In:** the three fixes above, their tests, the gap report and §66 updated for the Gulf move.
**Out:** e-mail for candidates after selection (a candidate always has a phone, `Candidate.phone` is required);
appointment letters (the band rule is for offer letters); course recommendations and reminder rules (Phase 9);
any change to courses already passed.

## Assumptions & open questions
- Assumption: "above the band" means above the vacancy's maximum (else its target, as `band_warning` does today).
- Assumption: the HR user who made the offer is the "maker" (`Offer.created_by`); any other active authorised
  signatory may approve.
- Assumption: candidate e-mails follow the e-sign pattern: the "test" messaging provider only logs them; otherwise
  SMTP from Central Settings; no SMTP means the message is kept and marked "not sent".

## User flows
1. **Offer above band:** HR selects an applicant (the warning now says another signatory must sign) → makes the
   offer → choosing themselves as signatory is refused with a clear message → they choose another signatory → that
   person sees "Pay above band" in their Inbox and on the letter → signs → HR sends it.
2. **Applicant without a phone:** HR moves, invites or rejects them → the text goes by e-mail → the thread shows
   "email"; if it could not be sent, "not sent".
3. **Outside-link course:** the learner opens every item → the course stays In Progress with "Finish the course on
   the linked site. HR marks it complete when you are done." → HR opens Learning Admin → Assignments → Mark
   Completed (note required) → the course is passed with a certificate as usual.

Error states: no other authorised signatory on the company's list → "Add another authorised signatory on
Organisation first"; applicant with neither phone nor e-mail → "not sent: no phone or e-mail".

## API contract
| Method | Path | Auth / who | Request | Response | Errors |
|---|---|---|---|---|---|
| POST | `/api/candidates/{id}/offer` (existing) | HR | unchanged | unchanged; `terms.above_band` text when above | 409 `band_needs_other_signatory` |
| POST | `/api/offers/{id}/signatory` (existing, `backend/app/routers/candidates.py` `ask_signatory`) | HR | unchanged | unchanged | 409 `band_needs_other_signatory` |
| POST | `/api/letters/{id}/sign` (existing) | the signatory | unchanged | unchanged | 409 when the signatory made the offer and it is above band |
| GET | `/api/letters/{id}` (existing) | signatory | — | adds `above_band` (text or null) | — |
| POST | `/api/learning/admin/assignments/{aid}/complete` (new) | HR (`require_admin`) | `{note: str (3-500)}` | the assignment row | 404; 409 not open; 409 course is not an outside-link course; 422 note |
| GET | `/api/learning/assignments/{aid}` (existing) | the learner | — | adds `hr_marks` (bool) | — |
| GET | `/api/learning/admin/assignments` (existing) | HR | — | each row adds `hr_marks` (bool) | — |

Applicant messages keep their routes; each message in the applicant view adds `delivery` (`sent`, `test`,
`failed`, `no_contact` or null).

## Data model & migration
No migration. The band result is kept in the offer's existing `terms` JSON (`above_band`); delivery status in the
message's existing `meta` JSON; `hr_marks` is computed from the course's items.

## Backend changes
- `backend/app/services/recruit_interviews.py`: split the amount logic of `band_warning` into `_band_amount`; add
  `above_band(v, d) -> str | None`; the above-band text becomes "...above this job's band (...): another authorised
  signatory must sign the offer."
- `backend/app/services/candidates.py` `make_offer`: for `kind == "offer"`, find the vacancy through
  `Application.candidate_id`, store `terms["above_band"]` (snapshot of the letter's pay).
- `backend/app/services/signatories.py`: one helper `_maker_may_not_sign(o, person_id)` used by `ask`, `sign` and
  `ensure_signed` (old drafts are caught at send time); `band_text(o)`; Inbox subtitle adds "pay above band";
  `sign` keeps `above_band_seen` like `override_seen`.
- `backend/app/routers/letters.py`: the letter view adds `above_band`.
- `backend/app/services/messaging.py`: new `notify_email(db, to, event, subject, text, *, candidate_id=None,
  employee_id=None, lang="en", code=None)`, moved from `esign._email`; `backend/app/services/esign.py` `_email`
  becomes a call to it (no duplicate code).
- `backend/app/services/recruit_core.py` `tell`: phone → as today; else e-mail → `notify_email`; record
  `meta.delivery`; neither → `meta.delivery = "no_contact"`. Subject from `recruit_texts` key `email_subject`
  ("A message from {company}", en / hi / ar).
- `backend/app/services/recruit_applicants.py`: message view adds `delivery`.
- `backend/app/services/learning.py`: `hr_marks(course)` = has a `link` item and no `question`; `mark_seen` does not
  pass such a course; new `mark_completed(db, actor, a, note, request)` → `pass_assignment(..., by=actor)` + audit
  `course_marked_completed`; `run_daily` sends no learner reminder once every item is seen and the course waits
  for HR; assignment views add `hr_marks`.
- `backend/app/routers/learning.py`: `POST /admin/assignments/{aid}/complete`.

## Frontend changes
- `frontend/src/pages/LetterToSign.jsx`: an amber note for `above_band`, like the background-check note.
- `frontend/src/pages/hiring/ApplicantPage.jsx`: " · not sent" after the channel when `delivery` is `failed` or
  `no_contact`.
- `frontend/src/pages/LearningPlayer.jsx`: when `hr_marks`, the end text is `learning.hr_marks` instead of
  `learning.no_quiz_done`; key added in all 10 languages in `frontend/src/i18n/messages/learning.js`.
- `frontend/src/pages/LearningAdmin.jsx`: "Mark Completed" on open rows with `hr_marks` (dialog with a required
  note, the shared Modal), next to Remove; the course editor shows a hint when a course has a link and no question.

## Security considerations
- Self-approval above band → refused at ask, sign and send (three places, one helper).
- Mark Completed bypassing a quiz → only allowed for outside-link courses with no question; HR only; note and
  audit entry required.
- E-mail content → plain text escaped into HTML; codes masked in the log as in e-sign.

## Observability
Audit: `course_marked_completed`; the existing offer and letter audits carry `above_band`; candidate e-mails are in
the Messaging log (channel "email").

## Tasks
- [ ] 1. Band helpers + `make_offer` snapshot + signatory rule (`recruit_interviews.py`, `candidates.py`,
  `signatories.py`, `letters.py`) — verify with unit tests below.
- [ ] 2. `messaging.notify_email` (moved from e-sign) + `tell` fallback + `delivery` in the view — unit tests.
- [ ] 3. Learning `hr_marks`, `mark_seen`, `mark_completed`, reminder skip, route — unit tests.
- [ ] 4. Frontend: letter note, "not sent", player text (10 languages), Mark Completed + editor hint.
- [ ] 5. Docs: gap report and §66 (Gulf WPS to Phase 7); roadmap §67 "as built" after the work.

## Test plan
| Behaviour | Level | Cases |
|---|---|---|
| Offer above band | unit (`backend/tests/test_signatories_48.py`) | maker picks self → 409; another signatory → ok and Inbox says "pay above band"; maker signs an old draft → 409 at sign and at send; within band → maker may sign as today; joiner with no vacancy → no rule |
| Band text | unit (`backend/tests/test_recruit_core.py` or a recruit test) | select above max returns the new text; below min unchanged |
| Applicant e-mail | unit (`backend/tests/test_recruit_core.py`) | phone → WhatsApp/SMS as today; no phone + e-mail → one MessageLog channel "email" (test provider) and `delivery` "test"; SMTP off → "failed"; neither → "no_contact"; e-sign e-mails still logged the same |
| Outside-link course | unit (`backend/tests/test_learning.py`) | all items seen → not passed, `hr_marks` true; HR completes with note → passed + certificate + audit; note missing → 422; course with a quiz → 409; non-HR → 403; no learner reminder while waiting; plain text course still auto-passes |
| UI | Playwright (`frontend/e2e/learning.spec.js`) on 5215, one worker | player text and Mark Completed; letter page note (existing joiners spec) |

Checks: backend unit suite (log file, not `tail`), `vite build`, `check-i18n.mjs`, `check-contrast.mjs`; the
changed pages looked at in Chrome on 5215.

## Risks & rollout
- An HR user who is the only authorised signatory can no longer send above-band offers → the error says to add
  another signatory; this is the intended control.
- Existing above-band drafts already signed by their maker are blocked at send → HR makes the offer again or asks
  another signatory; mention in the 5195 tester notes.
- Rollback: revert the commit; no migration.

## ADRs needed
None.

## As built (2026-12-24)

- All three fixes as planned; no migration. Differences from the plan:
  - Tests are in a new file, `backend/tests/test_phase1_66.py` (14), not spread over the existing files.
    `test_no_quiz_course_passes_when_everything_is_seen` in `backend/tests/test_learning.py` now uses a "video" item
    (a YouTube link is a video; an outside "link" item is now marked by HR).
  - `learning.mark_completed` also refuses an HR person's own course (another HR person marks it).
  - The offer view for the candidate (`candidates.candidate_view`) hides `above_band`.
  - Drafts made before the rule get their band checked when sent (`send_offer`).
  - New Playwright spec `frontend/e2e/learning_link_66.spec.js`.
- Checks:
  - Backend unit: the 14 new tests and the related files pass (82 tests). The full unit suite on this machine:
    2741 passed, 34 failed; the same 34 fail on unchanged `main` (sign-in codes, SSO, privacy and others answer
    403 here: this machine's `backend/.env` is the 5185 secrets file), so none comes from this change.
  - `vite build` passes; `check-contrast.mjs` passes; `check-i18n.mjs` passes (run from a path without spaces:
    the script fails in a folder whose name has a space, a separate small bug).
  - Playwright on 5215, one worker: `learning_link_66.spec.js` (2) and `learning.spec.js` (5) pass.
  - Looked at in Chrome on 5215: the learner's text on a phone, the editor hint, Mark Completed (dialog, error,
    Passed with a certificate), "not sent: no phone or e-mail" on an applicant, the signatory's letter note and
    Inbox "pay above band"; an HR person choosing themselves for an above-band offer is refused.
