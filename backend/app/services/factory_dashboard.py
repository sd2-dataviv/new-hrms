"""
Phase 8 C: the factory on one screen, for a day.

  dashboard(db, user, day, location_id) -> attendance by site (present, absent,
  late, on leave), overtime (today, the month so far, its estimated cost), the
  lines (staffing, today's good and rejected pieces), safety, and the cameras and
  machines (online / offline) with today's unmatched faces.

HR sees their scope (org_scope); a manager sees their direct reports. Cameras,
machines and safety are site-wide. Overtime money (actual and estimated pay) only
with the pay area; everyone else sees the hours.
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.attendance import AttendanceLog
from app.models.device import BiometricDevice, Camera, UnmatchedFace
from app.models.employee import Employee
from app.models.location import Location
from app.models.shopfloor import ProductionEntry, ProductionLine
from app.services import attendance_status, location_service, org_scope, shopfloor
from app.services.shift_service import ShiftResolver

OFF = ("weekly_off", "weekend", "holiday", "upcoming")


def _hourly(e: Employee, wages: float | None = None) -> float:
    basis = e.pay_basis or "monthly"
    if basis == "hourly":
        return float(e.pay_rate or 0)
    if basis == "daily":
        return float(e.pay_rate or 0) / 8
    if basis == "piece":
        return 0.0
    return float(wages if wages is not None else e.monthly_salary or 0) * 12 / 365 / 8


def dashboard(db: Session, user: Employee, day: date, location_id: int | None = None) -> dict:
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if user.role != "admin":
        q = q.filter(Employee.reporting_manager_id == user.id)
    staff = q.all()
    default = location_service.default_location(db)
    site_of = {e.id: (e.location_id or (default.id if default else None)) for e in staff}
    if location_id:
        staff = [e for e in staff if site_of[e.id] == location_id]
    sites = {l.id: l for l in db.query(Location).filter(Location.is_active == True)}  # noqa: E712
    statuses = attendance_status.statuses_for_day(db, staff, day)
    ids = [e.id for e in staff]
    logs = {l.employee_id: l for l in db.query(AttendanceLog).filter(AttendanceLog.employee_id.in_(ids or [-1]),
                                                                     AttendanceLog.date == day)}

    per_site = defaultdict(lambda: {"staff": 0, "present": 0, "absent": 0, "late": 0, "on_leave": 0, "off": 0,
                                    "not_started": 0})
    late_list, absent_list = [], []
    resolver = ShiftResolver(db).prefetch(ids) if ids else None

    def not_started(e: Employee) -> bool:
        """Their shift (e.g. the night shift) hasn't begun yet: not absent."""
        site = sites.get(site_of[e.id])
        now = location_service.now_in(site.timezone if site else location_service.FALLBACK_TIMEZONE)
        return now < resolver.policy(e.id, day).late_after(day)
    for e in staff:
        st = statuses.get(e.id)
        s = per_site[site_of[e.id]]
        s["staff"] += 1
        status = st.status if st else "absent"
        site_name = sites[site_of[e.id]].name if site_of[e.id] in sites else ""
        if status in attendance_status.PUNCH_STATUSES or status == attendance_status.WFH:
            s["present"] += 1
            if status == "late" or (logs.get(e.id) and logs[e.id].is_late):
                s["late"] += 1
                lg = logs.get(e.id)
                late_list.append({"employee_id": e.id, "name": e.name, "site": site_name,
                                  "login_time": lg.login_time.strftime("%H:%M") if lg and lg.login_time else None})
        elif attendance_status.is_leave_status(status) or (st and st.leave and status not in OFF):
            s["on_leave"] += 1
        elif status in OFF:
            s["off"] += 1
        elif status == "not_checked_in" and not_started(e):
            s["not_started"] += 1
        else:                                   # absent, or not checked in yet today
            s["absent"] += 1
            absent_list.append({"employee_id": e.id, "name": e.name, "site": site_name})

    def pct(p, total):
        return round(100 * p / total, 1) if total else 0.0

    # Overtime: today's and the month's so far; the cost estimated at each person's hourly x their shift's rate
    first = day.replace(day=1)
    month_logs = (db.query(AttendanceLog.employee_id, AttendanceLog.date, AttendanceLog.overtime_minutes)
                  .filter(AttendanceLog.employee_id.in_(ids or [-1]), AttendanceLog.date >= first,
                          AttendanceLog.date <= day, AttendanceLog.overtime_minutes > 0).all())
    from app.core.dependencies import hr_may
    sees_pay = hr_may(user, "pay")
    shifts = ShiftResolver(db).prefetch(ids) if ids else None
    by_id = {e.id: e for e in staff}
    cur_of = {}
    ents = {}
    for e in (staff if sees_pay else []):
        ent = org_scope.entity_of(db, e)
        cur_of[e.id] = ent.currency if ent else "INR"
        ents[e.id] = ent
    # Phase 8 D: where the month's payroll is computed (draft or final), its overtime pay is the
    # actual figure; the others are estimated
    from app.models.payroll import PayrollRecord
    paid = {r.employee_id: float(r.overtime_pay or 0) for r in db.query(PayrollRecord).filter(
        PayrollRecord.employee_id.in_(ids if sees_pay and ids else [-1]), PayrollRecord.year == day.year,
        PayrollRecord.month == day.month, PayrollRecord.run_kind == "regular")}
    actual, estimate = defaultdict(float), defaultdict(float)
    for emp_id, amount in paid.items():
        actual[cur_of[emp_id]] += amount
    ot_today = ot_month = 0
    from app.services import salary_structure
    wages_of: dict = {}
    for emp_id, d, minutes in month_logs:
        ot_month += minutes
        if d == day:
            ot_today += minutes
        if not sees_pay or emp_id in paid:
            continue
        mult = shifts.policy(emp_id, d).overtime_multiplier if shifts else 1.5
        if emp_id not in wages_of:                        # 26 D: overtime is on Basic + DA
            wages_of[emp_id] = salary_structure.wages_monthly(db, by_id[emp_id], day)
        estimate[cur_of[emp_id]] += minutes / 60 * _hourly(by_id[emp_id], wages_of[emp_id]) * float(mult or 1.5)

    # Sites: cameras, machines, unmatched faces today
    site_ids = sorted({s for s in per_site if s is not None} | ({location_id} if location_id else set()))
    now = datetime.utcnow()
    cams = defaultdict(list)
    for c in db.query(Camera).filter(Camera.is_active == True):  # noqa: E712
        cams[c.location_id].append(c)
    machines = defaultdict(list)
    for m in db.query(BiometricDevice).filter(BiometricDevice.is_active == True):  # noqa: E712
        machines[m.location_id].append(m)
    start = datetime.combine(day, time.min) - timedelta(hours=14)     # wide enough for any site's time zone
    unmatched = defaultdict(int)
    for loc, n in (db.query(UnmatchedFace.location_id, func.count(UnmatchedFace.id))
                   .filter(UnmatchedFace.seen_at >= start, UnmatchedFace.seen_at < start + timedelta(hours=38),
                           UnmatchedFace.status == "open").group_by(UnmatchedFace.location_id)):
        unmatched[loc] += n

    def cam_online(c):
        return c.offline_since is None and c.state not in ("error", "stopped", "missing")

    def machine_online(m):
        return m.offline_since is None and m.last_seen_at is not None and now - m.last_seen_at < timedelta(minutes=30)

    site_rows = []
    for sid in site_ids:
        s = per_site[sid]
        cs, ms = cams.get(sid, []), machines.get(sid, [])
        site_rows.append({"location_id": sid, "name": sites[sid].name if sid in sites else "—", **s,
                          "present_percent": pct(s["present"], s["staff"] - s["off"] - s["not_started"]),
                          "cameras": {"total": len(cs), "online": sum(1 for c in cs if cam_online(c)),
                                      "offline": [c.name for c in cs if not cam_online(c)]},
                          "machines": {"total": len(ms), "online": sum(1 for m in ms if machine_online(m)),
                                       "offline": [m.name or m.serial for m in ms if not machine_online(m)]},
                          "unmatched_today": unmatched.get(sid, 0)})

    # Lines: staffing (shop floor) and today's pieces
    lines = []
    made = defaultdict(lambda: [0.0, 0.0])
    for line_id, good, bad in (db.query(ProductionEntry.line_id, func.sum(ProductionEntry.quantity),
                                        func.sum(ProductionEntry.rejected))
                               .filter(ProductionEntry.date == day, ProductionEntry.employee_id.in_(ids or [-1]))
                               .group_by(ProductionEntry.line_id)):
        made[line_id] = [float(good or 0), float(bad or 0)]
    mine = {e.line_id for e in staff if e.line_id}
    for st in shopfloor.staffing(db, day, location_id):
        if user.role != "admin" and st["line_id"] not in mine:      # a manager: their people's lines
            continue
        good, bad = made.get(st["line_id"], [0.0, 0.0])
        lines.append({"line_id": st["line_id"], "name": st["line"],
                      "site": sites[st["location_id"]].name if st.get("location_id") in sites else "",
                      "headcount": st["headcount"], "members": st["members"], "present": st["present"],
                      "ok": st["ok"], "gaps": st["gaps"], "good": good, "rejected": bad,
                      "reject_percent": round(100 * bad / (good + bad), 1) if good + bad else 0.0})
    good = sum(v[0] for v in made.values())
    bad = sum(v[1] for v in made.values())
    safety = shopfloor.safety_summary(db, today=day)

    tot = {k: sum(r[k] for r in per_site.values())
           for k in ("staff", "present", "absent", "late", "on_leave", "off", "not_started")}
    return {"date": day.isoformat(), "generated_at": now.isoformat() + "Z",
            "totals": {**tot, "present_percent": pct(tot["present"], tot["staff"] - tot["off"] - tot["not_started"]),
                       "ot_hours_today": round(ot_today / 60, 1), "ot_hours_month": round(ot_month / 60, 1)},
            "ot_cost_month": [{"currency": c, "amount": round(actual[c] + estimate[c], 2),
                               "actual": round(actual[c], 2), "estimate": round(estimate[c], 2)}
                              for c in sorted(set(actual) | set(estimate)) if actual[c] or estimate[c]],
            "ot_cost_hidden": not sees_pay,
            "sites": site_rows, "lines": lines,
            "production": {"good": good, "rejected": bad,
                           "reject_percent": round(100 * bad / (good + bad), 1) if good + bad else 0.0},
            "safety": {"days_since_lost_time": safety.get("days_since_lost_time"), "open": safety.get("open", 0),
                       "this_month": sum((safety.get("this_month") or {}).values())},
            "late_list": sorted(late_list, key=lambda x: x["login_time"] or "")[:50],
            "absent_list": sorted(absent_list, key=lambda x: (x["site"], x["name"]))[:100]}
