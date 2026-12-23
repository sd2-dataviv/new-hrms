"""59 C (47 D): the Payroll Agent. Each morning (07:30) and after a payroll run it reads the month's draft payslips and
leaves what a payroll checker would question in the Agent Inbox. It never computes, finalises or pays.

  net pay 25 % or more away from the last final month   a note (the evidence says why: days, arrears, bonus)
  pay with no paid day                                  Hold Salary (out of the bank file until HR releases)  approve
  paid by bank with no bank account                     a note: add it before the pay file
  joined or left in the month, paid more days than employed   a note
  a hold open 2 months or more                          a note: release it or keep it
  the month in short                                    one item (made last, so the Inbox shows it first)
"""
from __future__ import annotations

import calendar
from collections import Counter
from datetime import date

from app.services import agent_runtime as rt

KEY = "payroll_agent"
SWING = 0.25
HOLD_MONTHS = 2
ORDER = ("no_days", "swing", "no_bank", "pro_rata", "hold")


def _month_key(y: int, m: int) -> int:
    return y * 12 + m


def _draft_month(db) -> tuple[int, int] | None:
    from app.models.payroll import PayrollRecord
    row = (db.query(PayrollRecord.year, PayrollRecord.month).filter(PayrollRecord.status == "draft",
                                                                     PayrollRecord.run_kind == "regular")
           .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).first())
    return (row[0], row[1]) if row else None


def _money(cur: str | None, v) -> str:
    return f"{cur or 'INR'} {float(v or 0):,.2f}"


def _to_date(v):
    from app.services.india_compliance import to_date
    return to_date(v)


def _candidates(db, y: int, m: int) -> tuple[list[dict], int]:
    from app.models.compliance import EmployeeStatutory
    from app.models.employee import Employee
    from app.models.pay_inputs import SalaryHold
    from app.models.payroll import PayrollRecord
    drafts = (db.query(PayrollRecord).filter(PayrollRecord.year == y, PayrollRecord.month == m,
                                             PayrollRecord.status == "draft", PayrollRecord.run_kind == "regular").all())
    ids = [r.employee_id for r in drafts] or [-1]
    people = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids))}
    banks = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id.in_(ids))}
    last = {}
    for r in (db.query(PayrollRecord).filter(PayrollRecord.employee_id.in_(ids), PayrollRecord.status == "final",
                                             PayrollRecord.run_kind == "regular")
              .order_by(PayrollRecord.year, PayrollRecord.month)):
        if _month_key(r.year, r.month) < _month_key(y, m):
            last[r.employee_id] = r
    first, end = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    label = f"{first:%b %Y}"
    out = []
    for r in drafts:
        emp = people.get(r.employee_id)
        if emp is None:
            continue
        cur, net, held = r.currency, float(r.net_salary or 0), r.payment_status == "held"
        base = {"employee_id": emp.id, "day": first}
        why = [{"label": "Paid days", "value": f"{float(r.paid_days or 0):g} of {r.days_in_month or (end - first).days + 1}"},
               {"label": "Unpaid days", "value": f"{float(r.lop_days or 0):g}"}]
        if r.arrears:
            why.append({"label": "Pay-change arrears", "value": _money(cur, r.arrears)})
        if r.bonus:
            why.append({"label": "Bonus", "value": _money(cur, r.bonus)})
        extra = sum(float(i.get("amount") or 0) for i in (r.input_items or []))
        if extra:
            why.append({"label": "One-time inputs (incl. attendance arrears)", "value": _money(cur, extra)})
        prev = last.get(emp.id)
        if prev is not None and float(prev.net_salary or 0) > 0 and net > 0:
            change = (net - float(prev.net_salary)) / float(prev.net_salary)
            if abs(change) >= SWING:
                out.append({**base, "kind": "swing", "key": f"swing:{r.id}:{y}-{m}",
                            "title": f"{emp.name}, {label}: net pay {'up' if change > 0 else 'down'} {abs(change):.0%}",
                            "detail": f"Net pay {_money(cur, net)} against {_money(cur, prev.net_salary)} in "
                                      f"{date(prev.year, prev.month, 1):%b %Y}. Check the reason below before finalising.",
                            "evidence": [{"label": "This month", "value": _money(cur, net)},
                                         {"label": f"{date(prev.year, prev.month, 1):%b %Y}", "value": _money(cur, prev.net_salary)},
                                         *why]})
        if net > 0 and not float(r.paid_days or 0) and (r.pay_basis or "monthly") in ("monthly", "daily", "stipend") \
                and not held:
            out.append({**base, "kind": "no_days", "key": f"nodays:{r.id}:{y}-{m}", "action": "hold_salary",
                        "params": {"year": y, "month": m},
                        "title": f"{emp.name}, {label}: paid {_money(cur, net)} with no paid day",
                        "detail": "No day of the month is paid, yet the payslip pays something (arrears, inputs or "
                                  "allowances). Approving holds the salary: it stays out of the bank file until HR "
                                  "releases it under Payroll → Holds.", "evidence": why})
        st = banks.get(emp.id)
        if net > 0 and not held and (st is None or st.payment_mode != "cash") and \
                not (st and (st.bank_account or st.iban)):
            out.append({**base, "kind": "no_bank", "key": f"nobank:{emp.id}:{y}-{m}",
                        "title": f"{emp.name}, {label}: no bank account",
                        "detail": "Paid by bank, but no bank account or IBAN is saved: the bank file will leave them "
                                  "out. Add it on their profile (Statutory & Bank) or mark them paid in cash."})
        joined, left = _to_date(emp.join_date), _to_date(getattr(emp, "last_working_day", None))
        span_start = joined if joined and first <= joined <= end else first
        span_end = left if left and first <= left <= end else end
        if (span_start, span_end) != (first, end) and (r.pay_basis or "monthly") == "monthly":
            employed = (span_end - span_start).days + 1
            if float(r.paid_days or 0) > employed + 0.01:
                what = (f"joined {span_start:%d %b}" if span_start != first else "") + \
                       (" and " if span_start != first and span_end != end else "") + \
                       (f"left {span_end:%d %b}" if span_end != end else "")
                out.append({**base, "kind": "pro_rata", "key": f"prorata:{r.id}:{y}-{m}",
                            "title": f"{emp.name}, {label}: {what}, paid {float(r.paid_days):g} days",
                            "detail": f"Employed {employed} day(s) this month but paid {float(r.paid_days):g}. "
                                      "Check the joining date or last working day, then compute again.",
                            "evidence": why})
    for h in db.query(SalaryHold).filter(SalaryHold.kind == "hold", SalaryHold.released_at.is_(None),
                                         SalaryHold.employee_id.in_(ids)):
        if _month_key(y, m) - _month_key(h.from_year, h.from_month) >= HOLD_MONTHS:
            emp = people[h.employee_id]
            out.append({"employee_id": emp.id, "day": first, "kind": "hold", "key": f"hold:{h.id}:{y}-{m}",
                        "title": f"{emp.name}: salary on hold since {date(h.from_year, h.from_month, 1):%b %Y}",
                        "detail": f"Reason given: {h.reason}. Release it or keep it (Payroll → Holds)."})
    return out, len(drafts)


def run(ctx: rt.Context) -> None:
    from app.models.agent import OPEN_STATUSES, AgentItem
    month = _draft_month(ctx.db)
    if month is None:
        ctx.summary = "No draft payslips to check"
        return
    y, m = month
    cands, n = _candidates(ctx.db, y, m)
    keys = [c["key"] for c in cands]
    seen = {k for (k,) in ctx.db.query(AgentItem.dedupe_key).filter(AgentItem.agent == KEY,
                                                                      AgentItem.dedupe_key.in_(keys or ["-"]))}
    new = sorted((c for c in cands if c["key"] not in seen), key=lambda c: ORDER.index(c["kind"]))
    room = max(0, rt.MAX_ITEMS - ctx.made - 1)
    for c in new[:room]:
        ctx.suggest(employee_id=c["employee_id"], day=c["day"], key=c["key"], title=c["title"],
                    detail=c.get("detail"), evidence=c.get("evidence"), action=c.get("action"), params=c.get("params"))
    count = Counter(c["kind"] for c in new)
    summary = dict(
                title=f"Payroll check, {date(y, m, 1):%b %Y}: {n} draft payslip(s), {len(new)} to look at",
                detail="The draft payslips were checked against last month and the setup. Nothing was paid or "
                       "finalised; finalise in Payroll → Run Payroll after looking at these.",
                evidence=[{"label": "Big changes in net pay", "value": str(count["swing"])},
                          {"label": "Paid with no paid day", "value": str(count["no_days"])},
                          {"label": "No bank account", "value": str(count["no_bank"])},
                          {"label": "Joiners and leavers to check", "value": str(count["pro_rata"])},
                          {"label": "Long holds", "value": str(count["hold"])},
                          *([{"label": "Left for the next run", "value": str(len(new) - room)}] if len(new) > room else [])])
    skey = f"month:{y}-{m}:{ctx.today}"
    # a second run the same day (e.g. after a payroll run) refreshes today's open check instead of keeping old numbers
    same = ctx.db.query(AgentItem).filter(AgentItem.agent == KEY, AgentItem.dedupe_key == skey,
                                          AgentItem.status.in_(OPEN_STATUSES)).first()
    if same is not None:
        same.run_id, same.title, same.detail, same.evidence = ctx.run.id, summary["title"][:200], summary["detail"], summary["evidence"]
    else:
        ctx.suggest(key=skey, day=date(y, m, 1), **summary)
    ctx.summary = f"{date(y, m, 1):%b %Y}: {n} draft payslip(s), {len(new)} new item(s)"


def hold_salary(db, item, actor) -> str:
    from app.models.employee import Employee
    from app.services import salary_holds
    emp = db.get(Employee, item.employee_id) if item.employee_id else None
    if emp is None:
        raise rt.ActionSkipped("The person is no longer here: no change made")
    p = item.params or {}
    y, m = int(p["year"]), int(p["month"])
    if salary_holds.hold_for(db, emp.id, y, m) is not None:
        raise rt.ActionSkipped("Already on hold: no change made")
    salary_holds.create(db, actor, emp, "hold", f"{y}-{m:02d}", f"{y}-{m:02d}",
                        "Paid with no paid day (Payroll Agent)", source="agent")
    return f"{emp.name}'s {date(y, m, 1):%b %Y} salary is on hold until HR releases it"


ACTIONS = {"hold_salary": rt.ActionSpec(hold_salary, "Hold Salary", max_level=1)}

rt.register(rt.AgentSpec(
    key=KEY, name="Payroll Agent",
    description="Checks the month's draft payslips each morning and after a payroll run: big changes in net pay, pay "
                "with no paid day, missing bank accounts, joiners and leavers, long holds. Never pays or finalises.",
    run=run, actions=ACTIONS, schedule="Daily 07:30 and after each payroll run", default_level=1))
