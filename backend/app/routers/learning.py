"""
Roadmap 34 J: learning (LMS). The rules are in services/learning.py.

Everyone:
  GET  /learning/me                          my courses (due: overdue first; done), sessions I train
  GET  /learning/me/summary                  the dashboard card and the Punch nudge (open, overdue, induction)
  GET  /learning/assignments/{id}            the course player (questions without their answers)
  POST /learning/assignments/{id}/seen       {item_id}: an item opened (no quiz: all seen = passed)
  POST /learning/assignments/{id}/quiz       {answers: {item id: [index]}}: scored here
  GET  /learning/assignments/{id}/certificate.pdf   the certificate (mine; HR; my manager)
  GET  /learning/items/{id}/file?lang=       an item's PDF / image / video (people with the course, HR)
Managers:
  GET  /learning/team                        my team's courses
  POST /learning/assign                      {course_id, employee_ids, due_on}: my team (HR: anyone)
  POST /learning/assignments/{id}/retry      one more attempt after the last
  GET  /learning/courses                     active courses to assign
Trainers (and HR):
  POST /learning/sessions/{id}/mark          {marks: [{employee_id, present, score}]}: present = passed
  GET  /learning/sessions/{id}/sheet.pdf     the attendance sheet
Public:
  GET  /public/learning/certificates/{number}?k=   the QR check
HR (role admin): /learning/admin/...  courses, items, files, AI questions, rules, assignments, sessions, report,
  settings (the induction-before-work rule per company, off by default)
"""
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, require_admin
from app.models.employee import Employee
from app.models.learning import Course, CourseAssignment, CourseItem, CourseRule, TrainingSession
from app.services import learning as svc

router = APIRouter(prefix="/learning", tags=["Learning"])
public = APIRouter(prefix="/public/learning", tags=["Learning (public)"])


class CourseIn(BaseModel):
    title: Optional[str] = Field(None, max_length=160)
    description: Optional[str] = Field(None, max_length=5000)
    category: Optional[str] = None
    est_minutes: Optional[int] = None
    pass_mark: Optional[int] = None
    max_attempts: Optional[int] = None
    validity_months: Optional[int] = None
    skill_id: Optional[int] = None
    skill_level: Optional[int] = None
    required_before_work: Optional[bool] = None
    is_active: Optional[bool] = None
    tr: Optional[dict] = None
    items: Optional[list[dict]] = None
    mandatory: Optional[bool] = None             # §75
    nudge_rule_id: Optional[int] = None
    recommend: Optional[dict] = None


class RuleIn(BaseModel):
    course_id: Optional[int] = None
    who: Optional[str] = None
    entity_ids: Optional[list[int]] = None
    location_ids: Optional[list[int]] = None
    department_ids: Optional[list[int]] = None
    designations: Optional[list[str]] = None
    worker_types: Optional[list[str]] = None
    due_days: Optional[int] = None
    starts_on: Optional[date] = None
    repeat: Optional[bool] = None
    is_active: Optional[bool] = None


class AssignIn(BaseModel):
    course_id: int
    employee_ids: list[int] = Field(..., min_length=1)
    due_on: Optional[date] = None


class CompleteIn(BaseModel):
    note: str = Field(..., min_length=3, max_length=500)


class SessionIn(BaseModel):
    course_id: Optional[int] = None
    trainer_id: Optional[int] = None
    trainer_name: Optional[str] = Field(None, max_length=120)
    location_id: Optional[int] = None
    venue: Optional[str] = Field(None, max_length=160)
    starts_at: Optional[str] = None
    minutes: Optional[int] = None
    notes: Optional[str] = Field(None, max_length=500)
    employee_ids: Optional[list[int]] = None


class MarkIn(BaseModel):
    marks: list[dict] = Field(..., min_length=1, max_length=2000)


class SeenIn(BaseModel):
    item_id: int


class QuizIn(BaseModel):
    answers: dict[str, Any] = {}


class DraftIn(BaseModel):
    text: str = Field(..., max_length=20000)
    count: int = 5
    lang: str = "en"


class SettingsIn(BaseModel):
    induction_before_work: Optional[bool] = None
    induction_entity_ids: Optional[list[int]] = None


def _course(db: Session, cid: int) -> Course:
    c = db.get(Course, cid)
    if c is None:
        raise HTTPException(404, "Course not found")
    return c


def _assignment(db: Session, aid: int) -> CourseAssignment:
    a = db.get(CourseAssignment, aid)
    if a is None:
        raise HTTPException(404, "Course not found")
    return a


def _session(db: Session, sid: int) -> TrainingSession:
    s = db.get(TrainingSession, sid)
    if s is None:
        raise HTTPException(404, "Session not found")
    return s


def _pdf(data: bytes, name: str, inline: bool = False) -> Response:
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}"',
                             "Cache-Control": "private, no-store"})


# ─────────────────────────────────────────────────────────────── the learner

@router.get("/me")
def my_courses(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.my_page(db, current_user)


@router.get("/me/summary")
def my_summary(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.my_summary(db, current_user)


@router.get("/assignments/{aid}")
def open_course(aid: int, lang: Optional[str] = None, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    return svc.player(db, current_user, _assignment(db, aid), lang)


@router.post("/assignments/{aid}/seen")
def seen(aid: int, body: SeenIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.mark_seen(db, current_user, _assignment(db, aid), body.item_id)


@router.post("/assignments/{aid}/quiz")
def quiz(aid: int, body: QuizIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.submit_quiz(db, current_user, _assignment(db, aid), body.answers)


@router.get("/assignments/{aid}/certificate.pdf")
def certificate(aid: int, lang: Optional[str] = None, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    a = _assignment(db, aid)
    if not (a.employee_id == current_user.id or svc.is_hr(current_user) or is_manager_of(current_user, a.employee_id, db, stand_in=False)):
        raise HTTPException(404, "Course not found")
    return _pdf(svc.certificate_pdf(db, a, lang), f"certificate-{a.certificate_no}.pdf")


@router.get("/items/{iid}/file")
def item_file(iid: int, lang: Optional[str] = None, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    from app.services import filestore
    it = db.get(CourseItem, iid)
    if it is None or not svc.may_open_course(db, current_user, it.course_id):
        raise HTTPException(404, "File not found")
    f = svc.file_for(it, lang)
    if f is None:
        raise HTTPException(404, "File not found")
    return filestore.send(svc.file_path(f), f["type"], f["name"], inline=True)


# ─────────────────────────────────────────────────────────────── managers and trainers

@router.get("/team")
def team(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return {"people": svc.team_view(db, current_user)}


@router.get("/courses")
def courses_to_assign(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if current_user.role not in ("manager", "admin"):
        raise HTTPException(403, "Managers and HR only")
    return [{"id": c.id, "title": c.title, "category": c.category}
            for c in db.query(Course).filter(Course.is_active == True).order_by(Course.title)]  # noqa: E712


@router.post("/assign")
def assign(body: AssignIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    if current_user.role not in ("manager", "admin"):
        raise HTTPException(403, "Managers and HR only")
    return svc.assign(db, current_user, _course(db, body.course_id), body.employee_ids, body.due_on, request=request)


@router.post("/assignments/{aid}/retry")
def retry(aid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    a = svc.allow_retry(db, current_user, _assignment(db, aid), request=request)
    return svc.assignment_row(a)


@router.get("/sessions/{sid}")
def session_get(sid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    s = _session(db, sid)
    if not svc.may_mark(db, current_user, s):
        raise HTTPException(404, "Session not found")
    return svc.session_view(db, s)


@router.post("/sessions/{sid}/mark")
def session_mark(sid: int, body: MarkIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    s = _session(db, sid)
    out = svc.mark_session(db, current_user, s, body.marks, request=request)
    return {**out, "session": svc.session_view(db, s)}


@router.get("/sessions/{sid}/sheet.pdf")
def session_sheet(sid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    s = _session(db, sid)
    if not svc.may_mark(db, current_user, s):
        raise HTTPException(404, "Session not found")
    return _pdf(svc.attendance_sheet_pdf(db, s), f"training-attendance-{s.id}.pdf")


# ─────────────────────────────────────────────────────────────── HR

@router.get("/admin/meta")
def admin_meta(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.meta(db)


@router.put("/admin/settings")
def admin_settings(body: SettingsIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    out = svc.save_settings(db, body.model_dump(exclude_none=True))
    svc._audit(db, "learning_settings_saved", current_user.id, out, request=request, kind="learning")
    return out


@router.get("/admin/courses")
def admin_courses(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.admin_courses(db)


@router.post("/admin/courses", status_code=201)
def admin_create(body: CourseIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    c = svc.save_course(db, current_user, None, body.model_dump(exclude_unset=True), request=request)
    return svc.course_admin_view(db, c)


@router.get("/admin/courses/{cid}")
def admin_course(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.course_admin_view(db, _course(db, cid))


@router.put("/admin/courses/{cid}")
def admin_update(cid: int, body: CourseIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    c = svc.save_course(db, current_user, _course(db, cid), body.model_dump(exclude_unset=True), request=request)
    return svc.course_admin_view(db, c)


@router.delete("/admin/courses/{cid}")
def admin_delete(cid: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    return svc.delete_course(db, current_user, _course(db, cid), request=request)


@router.post("/admin/items/{iid}/file")
async def admin_item_file(iid: int, request: Request, lang: Optional[str] = Query(None), file: UploadFile = File(...),
                          db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    it = db.get(CourseItem, iid)
    if it is None:
        raise HTTPException(404, "Item not found")
    data = await file.read(svc.MAX_FILE + 1)
    svc.add_file(db, it, file.filename or "file", data, lang)
    svc._audit(db, "course_file_added", current_user.id, {"item_id": it.id, "lang": lang, "size": len(data)},
               request=request, rid=it.course_id)
    return svc.item_view(it, True)


@router.post("/admin/ai-questions")
def admin_ai_questions(body: DraftIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return {"questions": svc.draft_questions(db, body.text, body.count, body.lang)}


@router.get("/admin/rules")
def admin_rules(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return [svc.rule_view(db, r) for r in db.query(CourseRule).order_by(CourseRule.id.desc())]


@router.post("/admin/rules", status_code=201)
def admin_rule_create(body: RuleIn, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_admin)):
    r = svc.save_rule(db, current_user, None, body.model_dump(exclude_unset=True), request=request)
    n = svc.apply_rules(db, rule=r)
    return {**svc.rule_view(db, r), "assigned_now": n}


@router.put("/admin/rules/{rid}")
def admin_rule_update(rid: int, body: RuleIn, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_admin)):
    r = db.get(CourseRule, rid)
    if r is None:
        raise HTTPException(404, "Rule not found")
    r = svc.save_rule(db, current_user, r, body.model_dump(exclude_unset=True), request=request)
    n = svc.apply_rules(db, rule=r)
    return {**svc.rule_view(db, r), "assigned_now": n}


@router.delete("/admin/rules/{rid}", status_code=204)
def admin_rule_delete(rid: int, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_admin)):
    r = db.get(CourseRule, rid)
    if r is None:
        raise HTTPException(404, "Rule not found")
    cid = r.course_id
    db.delete(r)
    db.commit()
    svc._audit(db, "course_rule_deleted", current_user.id, {"rule_id": rid}, request=request, rid=cid)
    return Response(status_code=204)


@router.get("/admin/assignments")
def admin_assignments(course_id: Optional[int] = None, status: Optional[str] = None, location_id: Optional[int] = None,
                      q: Optional[str] = None, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_admin)):
    return svc.assignments_list(db, course_id, status, location_id, q)


@router.post("/admin/assignments/{aid}/cancel")
def admin_cancel(aid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.assignment_row(svc.cancel(db, current_user, _assignment(db, aid), request=request))


@router.post("/admin/assignments/{aid}/complete")
def admin_complete(aid: int, payload: CompleteIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    """§66 phase 1: an outside-link course marked complete by HR, with a note."""
    a = svc.mark_completed(db, current_user, _assignment(db, aid), payload.note.strip(), request=request)
    return svc.assignment_row(a)


@router.get("/admin/certificates/{number}")
def admin_check(number: str, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.check_certificate(db, number, hr=True)


@router.get("/admin/sessions")
def admin_sessions(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return [svc.session_view(db, s) for s in db.query(TrainingSession).order_by(TrainingSession.starts_at.desc()).limit(300)]


@router.post("/admin/sessions", status_code=201)
def admin_session_create(body: SessionIn, request: Request, db: Session = Depends(get_db),
                         current_user: Employee = Depends(require_admin)):
    s = svc.save_session(db, current_user, None, body.model_dump(exclude_unset=True), request=request)
    return svc.session_view(db, s)


@router.put("/admin/sessions/{sid}")
def admin_session_update(sid: int, body: SessionIn, request: Request, db: Session = Depends(get_db),
                         current_user: Employee = Depends(require_admin)):
    s = svc.save_session(db, current_user, _session(db, sid), body.model_dump(exclude_unset=True), request=request)
    return svc.session_view(db, s)


@router.post("/admin/sessions/{sid}/cancel")
def admin_session_cancel(sid: int, request: Request, db: Session = Depends(get_db),
                         current_user: Employee = Depends(require_admin)):
    return svc.session_view(db, svc.cancel_session(db, current_user, _session(db, sid), request=request))


@router.get("/admin/report")
def admin_report(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.report(db)


@router.get("/admin/report/export")
def admin_export(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return Response(svc.export(db), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="training_compliance.xlsx"'})


# ─────────────────────────────────────────────────────────────── the QR check (no sign-in)

@public.get("/certificates/{number}")
def public_check(number: str, k: str = Query("", max_length=40), db: Session = Depends(get_db)):
    return svc.check_certificate(db, number, k)
