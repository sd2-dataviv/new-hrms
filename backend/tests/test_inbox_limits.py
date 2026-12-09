"""Go-live Stage 4 (Stage 2 rec. 6): a manager's inbox items are found even when hundreds of other people's
requests are open company-wide. The team filter now runs in SQL before each source's limit.

    pytest tests/test_inbox_limits.py -v
"""
from datetime import date, datetime, timedelta

import pytest

import app.models  # noqa: F401  (every table, before the db fixture's create_all)
from app.models.employee import Employee
from app.models.exit import ExitCase
from app.models.expense import ExpenseClaim
from app.models.leave import LeaveRequest
from app.models.org import OvertimeApproval
from app.models.performance import Pip
from app.models.probation import ProbationReview
from app.models.timesheet import AttendanceCorrection
from app.services import inbox
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
EARLY = datetime.utcnow() - timedelta(days=30)        # the crowd asked first, so it fills the limits
LATE = datetime.utcnow() - timedelta(hours=1)


def crowd(db, who, n, make):
    db.add_all([make(who, i) for i in range(n)])
    db.commit()


@pytest.fixture
def people(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    other_boss = make_employee(db, "Otherboss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    stranger = make_employee(db, "Stranger", manager=other_boss)
    return hr, boss, other_boss, ravi, stranger


def kinds_for(db, user, emp):
    return {i["kind"] for i in inbox.items_for(db, user) if (i.get("employee") or {}).get("id") == emp.id}


def test_a_managers_items_are_not_lost_behind_other_peoples(db, people):
    hr, boss, other_boss, ravi, stranger = people
    leave = lambda e, i: LeaveRequest(employee_id=e.id, leave_type="casual_leave", start_date=TODAY, end_date=TODAY,  # noqa: E731
                                      days_requested=1, status="pending", created_at=EARLY)
    crowd(db, stranger, 520, leave)
    db.add(LeaveRequest(employee_id=ravi.id, leave_type="casual_leave", start_date=TODAY, end_date=TODAY,
                        days_requested=1, status="pending", created_at=LATE))
    crowd(db, stranger, 510, lambda e, i: OvertimeApproval(employee_id=e.id, date=TODAY - timedelta(days=1 + i % 20),
                                                           hours=2, status="pending", created_at=EARLY))
    db.add(OvertimeApproval(employee_id=ravi.id, date=TODAY, hours=1.5, status="pending", created_at=LATE))
    crowd(db, stranger, 510, lambda e, i: AttendanceCorrection(employee_id=e.id, date=TODAY, reason="forgot",
                                                               status="pending", created_at=EARLY))
    db.add(AttendanceCorrection(employee_id=ravi.id, date=TODAY, reason="forgot", status="pending", created_at=LATE))
    crowd(db, stranger, 310, lambda e, i: ExpenseClaim(employee_id=e.id, title="Taxi", status="submitted", total=10,
                                                       submitted_at=EARLY))
    db.add(ExpenseClaim(employee_id=ravi.id, title="Taxi", status="submitted", total=10, submitted_at=LATE))
    leavers = [stranger] + [Employee(name=f"Leaver {i}", email=f"leaver{i}@example.test", hashed_password="x",
                                     reporting_manager_id=other_boss.id) for i in range(209)]
    db.add_all(leavers[1:])
    db.commit()                                              # one open exit each (roadmap 41)
    crowd(db, stranger, 210, lambda e, i: ExitCase(employee_id=leavers[i].id, manager_id=other_boss.id, status="requested"))
    db.add(ExitCase(employee_id=ravi.id, manager_id=boss.id, status="requested"))
    pip = lambda e, i, m: Pip(employee_id=e.id, manager_id=m.id, reason="r", status="active",  # noqa: E731
                              start_date=TODAY - timedelta(days=60), end_date=TODAY - timedelta(days=1))
    crowd(db, stranger, 510, lambda e, i: pip(e, i, other_boss))
    db.add(pip(ravi, 0, boss))
    crowd(db, stranger, 310, lambda e, i: ProbationReview(employee_id=e.id, kind="decision", due_date=TODAY))
    db.add(ProbationReview(employee_id=ravi.id, kind="decision", due_date=TODAY + timedelta(days=1)))
    db.commit()

    mine = kinds_for(db, boss, ravi)
    assert mine == {"leave", "overtime", "correction", "expense", "exit", "pip", "probation_review"}
    assert kinds_for(db, boss, stranger) == set()                              # still only the team
    theirs = kinds_for(db, other_boss, stranger)
    assert {"leave", "overtime", "correction", "expense", "exit", "pip", "probation_review"} <= theirs
    counts = {}
    for i in inbox.items_for(db, other_boss):
        counts[i["kind"]] = counts.get(i["kind"], 0) + 1
    assert counts["leave"] == 500 and counts["exit"] == 200                    # the limits themselves stay
    hr_items = inbox.items_for(db, hr)                                         # HR: everyone, oldest first, as before
    assert sum(1 for i in hr_items if i["kind"] == "leave") == 500 and sum(1 for i in hr_items if i["kind"] == "exit") == 200


def test_nobody_decides_their_own(db, people):
    hr, boss, other_boss, ravi, stranger = people
    db.add(LeaveRequest(employee_id=hr.id, leave_type="casual_leave", start_date=TODAY, end_date=TODAY,
                        days_requested=1, status="pending", created_at=LATE))
    db.add(ExpenseClaim(employee_id=boss.id, title="Hotel", status="submitted", total=10, submitted_at=LATE))
    db.add(ExitCase(employee_id=boss.id, manager_id=boss.id, status="requested"))
    db.commit()
    assert kinds_for(db, hr, hr) == set() and kinds_for(db, boss, boss) == set()
    assert "exit" in kinds_for(db, hr, boss)
