# 0014. Supplies forecast: past use scaled by people, safety stock from lead time, position-based reorder

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** HRMS owner (§66 phase 10, decision 6); architecture review

## Context
The requirement asks for next month's expected use from 6 months of issues and the headcount plan, and a suggested
order of forecast − stock + safety stock rounded to the pack size, with the reorder point as the fallback for an item
with no history, and a suggestion when an issue takes stock below the reorder point. People data is partial:
employees carry only their current site and joining and last working dates; plan lines may have no site; office
presets switch the headcount plan off, so many companies have none.

## Options considered
1. **A statistical model** (seasonality, exponential smoothing) — more accurate with long, clean histories; hard
   to explain, and the client has months, not years, of data.
2. **Average use of the last full months, scaled by people**, every input shown on the row.

## Decision
Option 2, per store and item:
- use per month = issues less returns in each of the last 6 full months (company time zone); months before the
  item's first movement in that store are left out; under one full month of history the item has no history;
- people factor = expected heads at the store's site next month ÷ the average heads there over the months used, kept
  between 0.5 and 2; a site with no people (a central store) gives 1;
- expected heads = today's heads × the plan's heads for the site next month ÷ this month, when the approved
  headcount plan has lines for that site in both months; else today's heads + joiners whose joining date is next
  month − people whose last working day is before next month ends;
- forecast = average use × people factor; no history: the reorder point (0 when none is set);
- safety stock = the store's own figure, else forecast ÷ 30 × lead time days (the item's, its supplier's, or the
  company default of 7);
- position = on hand + on order (approved, not received) − back-ordered (approved request lines waiting);
- suggested order = forecast − position + safety stock, at least enough to bring the position back to the reorder
  point, rounded up to the pack size.
A suggestion is made when the position goes below the reorder point (checked after every movement, request and order
decision, and daily); one open suggestion per store and item; a rejected one is not made again for 7 days. With
nothing on order and nothing waiting the position is the stock on hand, so "an issue brings stock to 19 below a
point of 20" makes a suggestion; an approved request already lowers the position, so the suggestion can come at
approval, before the issue.

## Consequences
- Positive: explainable (each row shows its inputs); works without a plan; never orders twice for stock on its way.
- Negative / trade-offs accepted: past heads count people at their current site; stock-outs lower the measured use
  (back-orders are not added back); no seasonality.
- Follow-up actions: revisit with a year of data (seasonal factor, or demand from approved requests).

## References
- `backend/app/services/supplies_forecast.py`, `backend/app/services/supplies_orders.py` (`check_reorder`),
  `docs/requirements/supplies-forecasting.md`
