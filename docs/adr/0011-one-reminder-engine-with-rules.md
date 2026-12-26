# 0011. One reminder engine with HR's rules; the old fixed reminders become its Standard rule

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (plan OK, decisions 4 and 5, 2026-12-25); architecture review of the plan

## Context
Course reminders were fixed in code (3 days before, on the day, the day after and then weekly while overdue; app and
WhatsApp; the manager told once), guarded by `ApprovalReminder` rows. The client wants HR to set the cadence per course,
e-mail, escalation to HR, an opt-out for optional courses and a delivery report with "opened" (requirement L3, L4, L6).
The scheduler and HR's "Send Now" can run at the same time, and the message senders commit or roll back the session.

## Options considered
1. **Keep the fixed reminders and add a second engine for courses with a rule** — two code paths and two once-guards
   for the same messages.
2. **One engine; the old reminders become a built-in "Standard" rule** — every course follows its rule, else the
   default rule, else Standard.
3. **Count "opened" with an e-mail tracking pixel** — counts many opens, but mail apps preload images or block them,
   and it watches people more than the client asked.

## Decision
Option 2 for the engine. Steps: N days before, on the day, overdue reminder k on due + 1 + (k − 1) × every, and each
escalation (after N overdue reminders: one interval after the Nth, decision 5) once per assignment. A step is claimed
before anything is sent (its rows inserted as "sending" and committed; a unique key per assignment, step, recipient and
channel), then sent and saved; a row left "sending" for an hour becomes failed and is never re-sent. A learner step
counts as sent once any channel went, so a channel added to a rule starts at the next step; missed days send only the
latest step. From the scheduler a step waits for the rule's hour in the person's site time. The migration copies the
old once-guard rows of open assignments as `legacy` rows, so nothing is sent twice at the switch. "Opened" is counted
when the person opens the course from the message's link (a token per message), not by a pixel (decision 4).

## Consequences
- Positive: one place for all course reminders; HR changes cadence, channels and escalation without code; exactly one
  message per step even with Send Now; a report that reads the live message status (WhatsApp delivered / read).
- Negative / trade-offs accepted: Standard's weekly overdue days move by one day (due + 8, + 15 instead of + 7, + 14);
  reminders move from just after midnight to 09:00 site time; opens without a click are not counted; e-mail delivery is
  not known (SMTP gives no receipt).
- Follow-up actions: tell the testers (AGENTS.md); add a learner digest if people get several reminders a day.

## References
- `docs/plans/2026-12-25-p9-learning-nudges.md`, roadmap §75
- `backend/app/services/learning_nudges.py`, migration `85226480d5d7`
