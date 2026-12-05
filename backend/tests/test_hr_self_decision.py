"""Go-live Stage 3 (the user's decision): HR's own requests are decided by another HR person; a company with a
single HR Head may decide their own, recorded in the audit log. An auditor doesn't count as another HR person.

    pytest tests/test_hr_self_decision.py -v
"""
import pytest
from fastapi import HTTPException

from app.core.dependencies import ensure_hr_not_deciding_own
from app.models.audit_log import AuditLog
from app.services import timesheet_service
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def test_with_another_hr_person_hr_cannot_decide_their_own(db):
    hema = make_employee(db, "Hema", role="admin")
    make_employee(db, "Ravi", role="admin")
    with pytest.raises(HTTPException) as e:
        ensure_hr_not_deciding_own(db, hema, hema.id, "leave request")
    assert e.value.status_code == 403 and "Another HR person" in e.value.detail
    with pytest.raises(HTTPException):
        timesheet_service.ensure_can_decide(hema, hema.id, db, "overtime request")
    alice = make_employee(db, "Alice")
    ensure_hr_not_deciding_own(db, hema, alice.id, "leave request")            # someone else's: fine


def test_a_single_hr_head_may_decide_their_own_and_it_is_recorded(db):
    hema = make_employee(db, "Hema", role="admin")
    auditor = make_employee(db, "Audrey", role="admin")
    auditor.hr_role = "auditor"                                                  # read-only: not "another HR"
    db.commit()
    ensure_hr_not_deciding_own(db, hema, hema.id, "leave request")
    timesheet_service.ensure_can_decide(hema, hema.id, db, "correction request")
    rows = db.query(AuditLog).filter(AuditLog.action == "own_request_decided_sole_hr").all()
    assert len(rows) == 2
