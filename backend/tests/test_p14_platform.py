"""§80 (Phase 14): the lead's small pieces: grade levels and "this level and above" steps (D9), the cash shortage
deduction (D10), and the parking pass and workspace asset categories (D8).

    pytest tests/test_p14_platform.py -v
"""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models.asset import AssetCategory
from app.models.compliance import DEDUCTION_KINDS, DEDUCTION_LABELS
from app.models.job import PayGrade
from app.routers import journeys as journeys_router
from app.routers.compliance import DeductionIn
from app.services import assets, job_changes, journeys, monthly_inputs
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def test_a_grade_has_a_level(db):
    hr = make_employee(db, "Hr", role="admin")
    g = job_changes.save_grade(db, hr, {"name": "AVP", "min_pay": 100, "mid_pay": 200, "max_pay": 300, "level": 7})
    assert g.level == 7 and job_changes.grade_view(g)["level"] == 7
    job_changes.save_grade(db, hr, {"level": None}, g)
    assert g.level is None
    with pytest.raises(HTTPException):
        job_changes.save_grade(db, hr, {"level": 120}, g)


def test_a_step_for_a_level_and_above(db):
    step = SimpleNamespace(config={"min_level": 7})
    assert journeys.fits_step(step, None, 1, 7) and journeys.fits_step(step, None, 1, 9)
    assert not journeys.fits_step(step, None, 1, 6) and not journeys.fits_step(step, None, None, None)
    assert journeys.fits_step(SimpleNamespace(config={}), None, None, None)          # no rule: everyone
    hr = make_employee(db, "Hr", role="admin")
    g = job_changes.save_grade(db, hr, {"name": "SVP", "min_pay": 100, "mid_pay": 200, "max_pay": 300, "level": 9})
    assert journeys.grade_level(db, g.id) == 9 and journeys.grade_level(db, None) is None
    assert db.get(PayGrade, g.id).level == 9


def test_the_step_rule_is_checked():
    ok = journeys_router.StepIn(title="Credit card", owner="finance", type="checklist", offset_days=0,
                                config={"min_level": 9})
    assert ok.config["min_level"] == 9
    with pytest.raises(ValidationError, match="0 to 99"):
        journeys_router.StepIn(title="Credit card", owner="finance", type="checklist", offset_days=0,
                               config={"min_level": 150})


def test_a_cash_shortage_is_a_deduction_kind():
    assert "shortage" in DEDUCTION_KINDS and DEDUCTION_LABELS["shortage"] == "Cash shortage"
    assert monthly_inputs.DED_COLS["shortage"] == "shortage"
    assert "shortage" in {c["key"] for c in monthly_inputs.COLUMNS}
    DeductionIn(employee_id=1, year=2027, month=1, kind="shortage", amount=2000, note="Till 3 short")


def test_parking_and_workspace_are_starter_categories(db):
    assets.ensure_defaults(db)
    names = {c.name for c in db.query(AssetCategory)}
    assert {"Parking pass", "Workspace"} <= names
    assert "parking pass" in assets.HANDS["admin"] and "workspace" in assets.HANDS["admin"]
