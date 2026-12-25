"""Phase 7 D: the shop floor.

Piece-rate pay and the production incentive in payroll, canteen meals deducted
with payroll, line staffing gaps (headcount and skills), expiring certificates,
and the safety summary (days since a lost-time injury, PPE due).

    pytest tests/test_shopfloor.py -v
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.models.attendance import AttendanceLog
from app.models.shopfloor import (CanteenMeal, EmployeeSkill, PieceRate, PPEIssue, ProductionEntry, ProductionLine,
                                  SafetyIncident, Skill)
from app.services import location_service, payroll_service, shopfloor
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
WORKDAYS = [date(2026, 10, d) for d in range(1, 32) if date(2026, 10, d).weekday() != 6]


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def worker(db, name="Ravi", basis="monthly", salary=26000):
    e = make_employee(db, name)
    e.pay_basis, e.monthly_salary = basis, salary
    db.commit()
    return e


def present(db, e, days=WORKDAYS):
    for d in days:
        db.add(AttendanceLog(employee_id=e.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19)), overtime_minutes=0))
    db.commit()


def op(db, code="STITCH", rate=2.5, target=None, incentive=None):
    r = PieceRate(code=code, name=code.title(), rate=rate, target_per_day=target, incentive_rate=incentive)
    db.add(r)
    db.commit()
    return r


def pieces(db, e, r, d, good, rejected=0):
    db.add(ProductionEntry(employee_id=e.id, date=d, piece_rate_id=r.id, quantity=good, rejected=rejected))
    db.commit()


def test_piece_rate_workers_are_paid_for_good_pieces(db):
    e = worker(db, basis="piece", salary=0)
    present(db, e, WORKDAYS[:2])
    stitch, pack = op(db), op(db, "PACK", rate=1.0)
    pieces(db, e, stitch, WORKDAYS[0], 400, rejected=12)
    pieces(db, e, stitch, WORKDAYS[1], 380)
    pieces(db, e, pack, WORKDAYS[1], 100)
    r = payroll_service.compute_payroll(db, e.id, 10, 2026)
    assert r.basic_salary == 0 and r.hra == 0
    assert r.production_pay == 780 * 2.5 + 100 * 1.0
    assert {i["code"]: i["good"] for i in r.production_items} == {"STITCH": 780, "PACK": 100}
    assert r.gross_salary == r.production_pay


def test_others_get_the_incentive_above_the_days_target(db):
    e = worker(db)
    present(db, e)
    stitch = op(db, target=300, incentive=1.5)
    pieces(db, e, stitch, WORKDAYS[0], 360)                    # 60 above target
    pieces(db, e, stitch, WORKDAYS[1], 250)                    # below: nothing
    from app.models.app_setting import AppSetting
    from app.services import incentives, shopfloor
    db.add(AppSetting(key=incentives.SWITCH_KEY, value="2026-11-01"))        # Phase 7: from November, by runs
    db.commit()
    r = payroll_service.compute_payroll(db, e.id, 10, 2026)
    assert r.production_pay == 60 * 1.5
    assert r.gross_salary == round(r.basic_salary + r.hra + 90, 2)
    assert shopfloor.above_target(db, e, WORKDAYS[0], WORKDAYS[-1]) == (90.0, 60.0)
    db.get(AppSetting, incentives.SWITCH_KEY).value = "2026-10-01"
    db.commit()
    r = payroll_service.compute_payroll(db, e.id, 10, 2026)
    assert not r.production_pay and any("Production Incentive run" in w for w in r.warnings)
    no_target = worker(db, "Asha")
    present(db, no_target)
    pieces(db, no_target, op(db, "CUT", rate=3), WORKDAYS[0], 500)      # no target: no incentive
    assert not payroll_service.compute_payroll(db, no_target.id, 10, 2026).production_pay


def test_canteen_meals_are_deducted_with_payroll(db):
    e = worker(db)
    present(db, e)
    for d in WORKDAYS[:10]:
        db.add(CanteenMeal(employee_id=e.id, date=d, meal="lunch", price=30))
    db.add(CanteenMeal(employee_id=e.id, date=date(2026, 11, 2), meal="lunch", price=30))   # next month
    db.commit()
    r = payroll_service.compute_payroll(db, e.id, 10, 2026)
    canteen = [i for i in r.deduction_items if i["kind"] == "canteen"]
    assert canteen == [{"kind": "canteen", "label": "Canteen (10 meals)", "amount": 300.0}]
    assert r.deductions == 300


def test_line_staffing_gaps(db):
    weld = Skill(name="Welding")
    fork = Skill(name="Forklift", needs_certificate=True)
    db.add_all([weld, fork])
    db.commit()
    line = ProductionLine(name="Line A", headcount=3, requirements=[{"skill_id": weld.id, "min_level": 3, "count": 2},
                                                                    {"skill_id": fork.id, "min_level": 2, "count": 1}])
    db.add(line)
    db.commit()
    a, b, c = worker(db, "A"), worker(db, "B"), worker(db, "C")
    for e in (a, b, c):
        e.line_id = line.id
    db.add_all([EmployeeSkill(employee_id=a.id, skill_id=weld.id, level=3),
                EmployeeSkill(employee_id=b.id, skill_id=weld.id, level=2),
                EmployeeSkill(employee_id=b.id, skill_id=fork.id, level=3, certified_until=date(2026, 10, 1))])
    db.commit()
    day = date(2026, 11, 9)
    present(db, a, [day])
    present(db, b, [day])                                     # C is absent
    s = shopfloor.staffing(db, day)[0]
    assert (s["present"], s["headcount"], s["members"]) == (2, 3, 3) and s["absent_names"] == ["C"]
    assert not s["ok"]
    gaps = " | ".join(s["gaps"])
    assert "1 short of 3" in gaps and "Welding (level 3+): 1 of 2" in gaps
    assert "Forklift (level 2+): 0 of 1" in gaps              # B's forklift certificate expired


def test_expiring_certificates(db):
    fork = Skill(name="Forklift", needs_certificate=True)
    db.add(fork)
    db.commit()
    e = worker(db)
    db.add(EmployeeSkill(employee_id=e.id, skill_id=fork.id, level=3, certified_until=date(2026, 11, 25)))
    db.commit()
    out = shopfloor.expiring_skills(db, 30, today=date(2026, 11, 10))
    assert out == [{"employee_id": e.id, "name": "Ravi", "skill": "Forklift", "certified_until": "2026-11-25",
                    "days_left": 15}]
    assert shopfloor.expiring_skills(db, 7, today=date(2026, 11, 10)) == []


def test_safety_summary(db):
    e = worker(db)
    today = date(2026, 11, 20)
    db.add_all([SafetyIncident(occurred_at=datetime(2026, 10, 1, 11), kind="lost_time", description="Hand injury",
                               days_lost=4, status="closed"),
                SafetyIncident(occurred_at=datetime(2026, 11, 5, 9), kind="near_miss", description="Forklift near miss"),
                SafetyIncident(occurred_at=datetime(2026, 11, 6, 9), kind="first_aid", description="Cut", days_lost=0)])
    db.add_all([PPEIssue(employee_id=e.id, item="Safety shoes", issued_on=date(2026, 5, 1), replace_by=date(2026, 11, 1)),
                PPEIssue(employee_id=e.id, item="Helmet", issued_on=date(2025, 11, 1), replace_by=date(2026, 11, 1)),
                PPEIssue(employee_id=e.id, item="Helmet", issued_on=date(2026, 11, 2), replace_by=date(2027, 11, 2))])
    db.commit()
    s = shopfloor.safety_summary(db, today=today)
    assert s["days_since_lost_time"] == 50 and s["open"] == 2
    assert s["this_month"]["near_miss"] == 1 and s["this_month"]["first_aid"] == 1 and s["this_month"]["lost_time"] == 0
    assert [(p["item"], p["overdue"]) for p in s["ppe_due"]] == [("Safety shoes", True)]   # the helmet was replaced
