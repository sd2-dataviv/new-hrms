"""Departments: names trimmed, no formulas, unique in any case (the employee form matches any case)."""
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models.department import Department
from app.routers.departments import DepartmentIn, DepartmentUpdate, create_department, update_department
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def test_names_are_trimmed_and_checked():
    assert DepartmentIn(name="  Paint   Shop ").name == "Paint Shop"
    for bad in ("   ", "=SUM(A1)", "+1"):
        with pytest.raises(ValidationError):
            DepartmentIn(name=bad)
    with pytest.raises(ValidationError):
        DepartmentUpdate(name="@x")
    with pytest.raises(ValidationError):
        DepartmentIn(name="Paint", code="X" * 21)


def test_a_name_is_unique_in_any_case(db):
    hr = make_employee(db, "HR Dept", role="admin")
    paint = create_department(DepartmentIn(name="Paint Shop"), None, db, hr)
    with pytest.raises(HTTPException) as e:
        create_department(DepartmentIn(name="paint shop"), None, db, hr)
    assert e.value.status_code == 400
    other = create_department(DepartmentIn(name="Assembly"), None, db, hr)
    with pytest.raises(HTTPException) as e:
        update_department(other["id"], DepartmentUpdate(name="PAINT SHOP"), None, db, hr)
    assert e.value.status_code == 400
    # a new case of its own name is a rename, not a clash
    assert update_department(paint["id"], DepartmentUpdate(name="Paint shop"), None, db, hr)["name"] == "Paint shop"


def test_an_inactive_one_comes_back_in_any_case(db):
    hr = make_employee(db, "HR Dept", role="admin")
    d = create_department(DepartmentIn(name="Stores"), None, db, hr)
    db.query(Department).get(d["id"]).is_active = False
    db.commit()
    back = create_department(DepartmentIn(name="STORES"), None, db, hr)
    assert back["id"] == d["id"] and back["is_active"]
