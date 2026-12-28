# 0015. A person decides on knock-out answers

- **Status:** Accepted
- **Date:** 2026-12-26
- **Deciders:** HRMS owner (§66 phase 11, "HR reviews it"); architecture review

## Context
A vacancy's screening questions can carry a knock-out rule ("Can you work night shifts?" must be yes). Until now a
failed knock-out ended the application at once: Meera (the careers chat) and the careers form said a polite no and
the application was rejected with reason `knockout`, unless HR had switched `meera_knockout` off in Hiring Settings.
The client's Recruitment SOP has a person screen every applicant. India's DPDP Act and the Gulf's data laws expect a
person to be able to review a decision made by a machine about someone, and an applicant who misread one yes/no
question was lost for good.

## Options considered
1. **Keep automatic rejection by default** — the fastest for high-volume factory hiring; HR can already switch it off.
2. **HR review by default** — a failed knock-out goes to the HR review queue with the reason `knockout_review`; the
   applicant hears that HR will look at their answers; HR can still choose automatic rejection.
3. **Remove automatic rejection** — the safest, but some companies hire hundreds of helpers a month and asked for it.

## Decision
Option 2. `DEFAULTS["meera_knockout"]` in `recruit_core.py` is `False`: a failed knock-out on the careers form or in
Meera moves the application to `hr_review` with `knockout_review`, and the other answers are still asked. Installs
that already hire keep what they had: the §77 migration writes `meera_knockout: true` into the `recruit` setting
when the key was never saved and the install has a saved hiring setting or any vacancy. New installs get HR review.
Hiring Settings still offers "The assistant may end screening on a knock-out answer".

## Consequences
- Positive: no applicant is rejected by a rule alone unless HR chose it; the queue shows why each one is there.
- Negative / trade-offs accepted: more applications in HR's review queue on new installs; a downgrade removes a
  pinned `true` (the old default was automatic rejection, so nothing changes there).
- Follow-up actions: the client confirms the default; Reports can count knock-out reviews per vacancy.

## References
- `backend/app/services/careers.py` (`screen`), `backend/app/services/recruit_core.py` (`DEFAULTS`),
  `backend/alembic/versions/1a9a4798ecac_sop_leftovers_p11.py` (`_pin_knockout`),
  `docs/requirements/sop-leftovers-p11.md` (R3)
