"""
§75 (§66 phase 9): learning nudges and the outside LMS. The rules are in services/learning_nudges.py,
services/learning_recommend.py, services/lms.py and services/lms_files.py.

Everyone:
  GET  /learning/me/recommendations                  up to 5 courses with their reasons
  POST /learning/me/recommendations/{course_id}/start | hide
  PUT  /learning/courses/{course_id}/reminders       {on}: a non-mandatory course's reminders off / on
  POST /learning/nudges/opened                       {token}: the reminder's link was opened
HR (Learning area):
  GET  /learning/admin/nudge-rules; POST, PUT/DELETE .../{id} (group HR: rules are for every company)
  POST /learning/admin/nudges/run (202), GET .../run  send due reminders now for the HR's people; the run's state
  GET  /learning/admin/nudges/report, .../report/export, .../people
  GET  /learning/admin/lms, .../courses, .../completions, .../template.xlsx
  POST /learning/admin/lms/sync, courses/{id}/map | unmap | apply-change, completions/{id}/apply, import (group HR)
"""
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.errors import AppError
from app.models.employee import Employee
from app.models.learning_nudges import LearningNudgeRule
from app.models.lms import LmsCompletion, LmsCourse
from app.services import learning_nudges as nudges
from app.services import learning_recommend, lms, lms_files

router = APIRouter(prefix="/learning", tags=["Learning nudges"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class RemindersIn(BaseModel):
    on: bool


class OpenedIn(BaseModel):
    token: str = Field(..., min_length=8, max_length=40)


class RuleIn(BaseModel):
    name: Optional[str] = Field(None, max_length=80)
    before_days: Optional[list[int]] = None
    on_due: Optional[bool] = None
    overdue_every: Optional[int] = None
    overdue_max: Optional[int] = None
    channels: Optional[list[str]] = None
    escalations: Optional[list[dict]] = Field(None, max_length=3)
    note: Optional[str] = Field(None, max_length=300)
    send_hour: Optional[int] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None


class MapIn(BaseModel):
    course_id: Optional[int] = None
    create: Optional[dict] = None


class ChangeIn(BaseModel):
    field: Literal["title", "url"]


class ApplyIn(BaseModel):
    employee_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=300)


def _group(db: Session, user: Employee) -> None:
    from app.services import org_scope
    if not org_scope.is_group_hr(db, user):
        raise AppError(403, "Only HR for all companies changes this: it is shared by every company", "group_hr_only")


def _period(start: Optional[date], end: Optional[date]) -> tuple[date, date]:
    end = end or date.today()
    start = start or end - timedelta(days=30)
    if start > end or (end - start).days > 400:
        raise AppError(422, "Pick a period of up to 400 days", "bad_period")
    return start, end


def _rule(db: Session, rid: int) -> LearningNudgeRule:
    r = db.get(LearningNudgeRule, rid)
    if r is None:
        raise AppError(404, "Rule not found", "not_found")
    return r


def _lms_course(db: Session, lid: int) -> LmsCourse:
    lc = db.get(LmsCourse, lid)
    if lc is None:
        raise AppError(404, "LMS course not found", "not_found")
    return lc


# ─────────────────────────────────────────────────────────────── the learner

@router.get("/me/recommendations")
def my_recommendations(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"items": learning_recommend.for_employee(db, user)}


@router.post("/me/recommendations/{course_id}/start", status_code=201)
def start_recommended(course_id: int, request: Request, db: Session = Depends(get_db),
                      user: Employee = Depends(get_current_user)):
    return learning_recommend.start(db, user, course_id, request=request)


@router.post("/me/recommendations/{course_id}/hide")
def hide_recommended(course_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return learning_recommend.hide(db, user, course_id)


@router.put("/courses/{course_id}/reminders")
def my_reminders(course_id: int, body: RemindersIn, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(get_current_user)):
    return nudges.set_reminders(db, user, course_id, body.on, request=request)


@router.post("/nudges/opened")
def opened(body: OpenedIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return nudges.mark_opened(db, user, body.token)


# ─────────────────────────────────────────────────────────────── HR: reminder rules, Run Now, the report

@router.get("/admin/nudge-rules")
def rules(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from app.services import org_scope
    return {**nudges.rules_view(db), "group_hr": org_scope.is_group_hr(db, user)}


@router.post("/admin/nudge-rules", status_code=201)
def rule_create(body: RuleIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    _group(db, user)
    return nudges.rule_dict(nudges.save_rule(db, user, None, body.model_dump(exclude_unset=True), request=request))


@router.put("/admin/nudge-rules/{rid}")
def rule_update(rid: int, body: RuleIn, request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(require_admin)):
    _group(db, user)
    return nudges.rule_dict(nudges.save_rule(db, user, _rule(db, rid), body.model_dump(exclude_unset=True),
                                             request=request))


@router.delete("/admin/nudge-rules/{rid}", status_code=204)
def rule_delete(rid: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    _group(db, user)
    nudges.delete_rule(db, user, _rule(db, rid), request=request)
    return Response(status_code=204)


@router.post("/admin/nudges/run", status_code=202)
def run_now(request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from app.services import org_scope
    scope = org_scope.current(db)
    return nudges.start_run(db, user, sorted(scope.employee_ids) if scope is not None else None, request=request)


@router.get("/admin/nudges/run")
def run_state(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return nudges.lease_state(db, "nudges_run")


@router.get("/admin/nudges/report")
def report(start: Optional[date] = Query(None, alias="from"), end: Optional[date] = Query(None, alias="to"),
           course_id: Optional[int] = None, channel: Optional[str] = None, db: Session = Depends(get_db),
           user: Employee = Depends(require_admin)):
    s, e = _period(start, end)
    return nudges.report(db, s, e, course_id, channel)


@router.get("/admin/nudges/report/export")
def report_export(start: Optional[date] = Query(None, alias="from"), end: Optional[date] = Query(None, alias="to"),
                  course_id: Optional[int] = None, channel: Optional[str] = None, db: Session = Depends(get_db),
                  user: Employee = Depends(require_admin)):
    s, e = _period(start, end)
    return Response(nudges.export(db, s, e, course_id, channel), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="training_reminders_{s}_{e}.xlsx"'})


@router.get("/admin/nudges/people")
def report_people(start: Optional[date] = Query(None, alias="from"), end: Optional[date] = Query(None, alias="to"),
                  course_id: Optional[int] = None, channel: Optional[str] = None, status: Optional[str] = None,
                  kind: Optional[Literal["reminder", "escalation"]] = None, db: Session = Depends(get_db),
                  user: Employee = Depends(require_admin)):
    s, e = _period(start, end)
    return nudges.report_people(db, s, e, course_id, channel, status, kind)


# ─────────────────────────────────────────────────────────────── HR: the outside LMS

@router.get("/admin/lms")
def lms_state(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return lms.hr_view(db, user)


@router.post("/admin/lms/sync", status_code=202)
def lms_sync(request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    _group(db, user)
    return lms.start_sync(db, user, request=request)


@router.get("/admin/lms/courses")
def lms_courses(state: Optional[Literal["unmapped", "mapped", "changed", "gone"]] = None,
                db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return lms.courses_view(db, state)


@router.post("/admin/lms/courses/{lid}/map")
def lms_map(lid: int, body: MapIn, request: Request, db: Session = Depends(get_db),
            user: Employee = Depends(require_admin)):
    _group(db, user)
    if not body.course_id and body.create is None:
        raise AppError(422, "Pick a course, or make a new one", "invalid")
    return lms.map_course(db, user, _lms_course(db, lid), body.course_id, body.create, request=request)


@router.post("/admin/lms/courses/{lid}/unmap", status_code=204)
def lms_unmap(lid: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    _group(db, user)
    lms.unmap(db, user, _lms_course(db, lid), request=request)
    return Response(status_code=204)


@router.post("/admin/lms/courses/{lid}/apply-change")
def lms_apply_change(lid: int, body: ChangeIn, request: Request, db: Session = Depends(get_db),
                     user: Employee = Depends(require_admin)):
    _group(db, user)
    return lms.apply_change(db, user, _lms_course(db, lid), body.field, request=request)


@router.get("/admin/lms/completions")
def lms_completions(status: Optional[str] = None, db: Session = Depends(get_db),
                    user: Employee = Depends(require_admin)):
    return lms.completions_view(db, status)


@router.post("/admin/lms/completions/{cid}/apply")
def lms_apply(cid: int, body: ApplyIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    _group(db, user)
    row = db.get(LmsCompletion, cid)
    if row is None:
        raise AppError(404, "Completion not found", "not_found")
    return lms.apply_one(db, user, row, body.employee_id, body.note, request=request)


@router.get("/admin/lms/template.xlsx")
def lms_template(kind: Literal["completions", "catalogue"] = "completions", user: Employee = Depends(require_admin)):
    return Response(lms_files.template(kind), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="lms_{kind}_template.xlsx"'})


@router.post("/admin/lms/import")
async def lms_import(request: Request, kind: Literal["completions", "catalogue"] = Query("completions"),
                     check: bool = Query(False), file: UploadFile = File(...), note: str = Form(""),
                     db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    _group(db, user)
    data = await file.read(bulk_limit() + 1)
    if check:
        return lms_files.check(db, kind, file.filename or "file.xlsx", data)
    return lms_files.import_file(db, user, kind, file.filename or "file.xlsx", data, note, request=request)


def bulk_limit() -> int:
    from app.services.bulk_import import MAX_FILE_BYTES
    return MAX_FILE_BYTES
