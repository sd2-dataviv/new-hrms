# Plan: Phase 15, the client gaps left after phase 14

## Context

Owner, 2026-12-29: "we have to fullfill client requirements to use our application", after the list of what is
left from the client's four files. Three small code gaps from phase 14 are built here; what needs the client's own
information is put to them as questions (`docs/client-questions-2026-12-29.md`). Roadmap **§81**; no migration; branch
**`feat/p15-client-gaps`** stacked on §80 (`dc42c1e`) in `../new-hrms-jm`.

## Built

1. **Regret-letter signatory outside HR.** Hiring Settings may name anyone working here (an SVP, say); they get a
   notice and save their own drawn signature in My Profile (`GET/PUT/DELETE /api/recruit/regret-signature/mine`,
   `mine.png`); the card shows only to the signatory (10 languages). HR's own signatory still saves in Hiring Settings.
2. **Redundancy meetings in the calendar feed.** The person's "My calendar" feed has their redundancy meetings once
   the invite is sent; the manager and HR who hold them see theirs (`exit_playbooks.redundancy_meetings_for`,
   `calendar_feeds._redundancy_meetings`). A cancelled or confidential (not released) exit shows nothing to the person.
3. **The exit's kind in the person's language on My Exit** (9 kinds × 10 languages; the API's names stay English).

## Not built (and why)

- The SOP exit interview form's statements stay English: the client works in English; the screen is translated.
- Digital signage and Digicel's own transfer form: no system named, and the carrier's form is theirs (a phone
  transfer step exists). Question 14 asks the client about signage.

## Checks

`tests/test_p15_client_gaps.py` (3) with the p14 recruitment and calendar tests (20 passed); the full unit suite;
vite build, i18n, contrast, app map; e2e `frontend/e2e/p15_client_gaps.spec.js` with the related specs on 5205
(22 passed); My Profile's card looked at in 1440 and 390 px.
