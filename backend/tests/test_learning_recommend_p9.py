"""§75 (§66 phase 9): up to 5 recommended courses with their reasons, from the role, the department, the person's own
development goals, a PIP they can see and what people in the same role passed; never review ratings, never mandatory,
open, passed, hidden or switched-off courses. Start works only on a recommended course; Not Interested hides one.

    pytest tests/test_learning_recommend_p9.py -v
"""
from datetime import date, timedelta

import pytest

from app.core.errors import AppError
from app.models.department import Department
from app.models.goal import Goal
from app.models.learning import CourseAssignment
from app.models.performance import Pip
from app.services import learning, learning_nudges as nudges, learning_recommend as rec
from test_learning import emp, hr  # noqa: F401  (fixture)
from test_punches import db  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit
TODAY = date.today()
TEXT = [{"kind": "text", "body": "Read the guide."}]


def make(db, hr, title, category="skill", **recommend):
    return learning.save_course(db, hr, None, {"title": title, "category": category, "items": TEXT,
                                               "recommend": recommend})


def reasons(items, title):
    return next([(r["kind"], r["value"]) for r in x["reasons"]] for x in items if x["title"] == title)


def test_role_department_goal_and_peers_each_give_a_reason(db, hr):
    qa = Department(name="Quality")
    db.add(qa)
    db.commit()
    e = emp(db, "Meena", designation="Machine Operator", department_id=qa.id)
    role = make(db, hr, "CNC Setup", designations=["machine operator"])
    dept = make(db, hr, "Measuring Tools", department_ids=[qa.id])
    goal = make(db, hr, "Spreadsheets for the Shop Floor", keywords=["excel"])
    peers = make(db, hr, "Lean Basics")
    make(db, hr, "Unrelated Course")
    db.add(Goal(employee_id=e.id, title="Learn Excel formulas", category="development", status="active"))
    db.commit()
    for i in range(3):
        p = emp(db, f"Op{i}", designation="Machine Operator")
        learning.assign(db, hr, peers, [p.id], TODAY + timedelta(days=3))
        a = db.query(CourseAssignment).filter_by(employee_id=p.id, course_id=peers.id).one()
        learning.pass_assignment(db, a, None, via="items")
    db.commit()
    got = rec.for_employee(db, e)
    assert [x["title"] for x in got] == ["CNC Setup", "Spreadsheets for the Shop Floor", "Measuring Tools",
                                         "Lean Basics"]
    assert reasons(got, "CNC Setup") == [("role", "Machine Operator")]
    assert reasons(got, "Measuring Tools") == [("department", "Quality")]
    assert reasons(got, "Spreadsheets for the Shop Floor") == [("goal", "Learn Excel formulas")]
    assert reasons(got, "Lean Basics") == [("peers", 3)]
    assert role.id and dept.id and goal.id


def test_never_mandatory_open_passed_hidden_or_switched_off_and_at_most_five(db, hr):
    e = emp(db, "Kiran", designation="Analyst")
    made = [make(db, hr, f"Course {i}", designations=["Analyst"]) for i in range(8)]
    make(db, hr, "Mandatory One", category="compliance", designations=["Analyst"])
    off = make(db, hr, "Switched Off", designations=["Analyst"])
    off.is_active = False
    db.commit()
    learning.assign(db, hr, made[0], [e.id], TODAY + timedelta(days=3))           # open
    learning.assign(db, hr, made[1], [e.id], TODAY + timedelta(days=3))
    a = db.query(CourseAssignment).filter_by(employee_id=e.id, course_id=made[1].id).one()
    learning.pass_assignment(db, a, None, via="items")                            # passed
    db.commit()
    rec.hide(db, e, made[2].id)
    got = [x["title"] for x in rec.for_employee(db, e)]
    assert len(got) == 5 and not {"Course 0", "Course 1", "Course 2", "Mandatory One", "Switched Off"} & set(got)


def test_a_pip_waiting_for_hr_is_not_used_an_active_one_is(db, hr):
    e = emp(db, "Arun")
    make(db, hr, "Customer Calls Handbook", keywords=["calls"])
    pip = Pip(employee_id=e.id, manager_id=hr.id, status="pending_hr", reason="Calls",
              goals=[{"text": "Handle customer calls well"}],
              start_date=TODAY, end_date=TODAY + timedelta(days=60))
    db.add(pip)
    db.commit()
    assert rec.for_employee(db, e) == []
    pip.status = "active"
    db.commit()
    assert reasons(rec.for_employee(db, e), "Customer Calls Handbook") == [("goal", "Handle customer calls well")]


def test_start_only_a_recommended_course_and_it_has_no_reminders(db, hr):
    e = emp(db, "Divya", designation="Clerk")
    c = make(db, hr, "Filing Basics", designations=["Clerk"])
    other = make(db, hr, "Not For You")
    with pytest.raises(AppError) as err:
        rec.start(db, e, other.id)
    assert err.value.status_code == 409 and err.value.code == "not_recommended"
    row = rec.start(db, e, c.id)
    a = db.get(CourseAssignment, row["id"])
    assert (a.source, a.due_on, a.status) == ("self", None, "assigned")
    assert rec.for_employee(db, e) == []                                          # open now
    assert nudges.run(db, TODAY)["reminders"] == 0
    with pytest.raises(AppError):
        rec.start(db, e, c.id)


def test_recommend_for_is_cleaned(db, hr):
    got = rec.clean({"designations": ["  Welder", "welder ", "", "Fitter"], "department_ids": ["3", "x", 3],
                     "keywords": ["Excel ", "excel", "SAP"]})
    assert got == {"designations": ["Fitter", "Welder"], "department_ids": [3], "keywords": ["excel", "sap"]}
    assert rec.clean(None) == {"designations": [], "department_ids": [], "keywords": []}
