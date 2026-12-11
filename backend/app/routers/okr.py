"""
Phase 15 C: OKRs, check-ins, 1:1s and feedback (the rules are in services/okr.py).

OKRs
  GET    /okrs/meta                         levels, periods, who may own what, the company values
  GET    /okrs?scope=mine|team|company|all&period=Q4 2026
  GET    /okrs/tree?period=                 company → department → team → personal (what I may see)
  POST   /okrs                              {title, level, owner_id, department_id, parent_id, period, key_results[]}
  GET    /okrs/{id}                         with key results, check-ins and aligned objectives
  PUT    /okrs/{id}                         owner, their manager or HR
  DELETE /okrs/{id}                         a draft, or one without check-ins
  POST   /okrs/{id}/key-results             a key result (a row of goals)
  PUT    /okrs/key-results/{goal_id}
  DELETE /okrs/key-results/{goal_id}        removed (no progress) or cancelled
  POST   /okrs/{id}/checkins                {updates: [{goal_id, current_value}], confidence, note}
1:1s
  GET    /one-on-ones                       upcoming, past, my reports
  POST   /one-on-ones                       the manager: {report_id, scheduled_at, duration_minutes, cadence, agenda[]}
  GET    /one-on-ones/{id}                  private notes only for the manager
  PUT    /one-on-ones/{id}                  {scheduled_at, duration_minutes, cadence, shared_notes}
  PUT    /one-on-ones/{id}/private-notes    the manager
  POST   /one-on-ones/{id}/complete         the manager; a cadence books the next
  POST   /one-on-ones/{id}/cancel           {reason, end_series}
  POST   /one-on-ones/{id}/items            {kind: agenda|action, text, owner_id}
  PATCH  /one-on-ones/items/{item_id}       {done, text, owner_id}
  DELETE /one-on-ones/items/{item_id}
Feedback
  GET    /feedback/settings  PUT (HR)       {values: [...]} the company values to tag with
  GET    /feedback/people?q=                who I can send feedback to
  GET    /feedback/feed                     public praise
  GET    /feedback/received   /feedback/given
  GET    /feedback/employee/{id}            what I may see of someone's (their manager and HR: all)
  POST   /feedback                          {to_id, kind, text, value_tag, is_public, objective_id}
  PUT    /feedback/{id}/visibility          {is_public} the sender, praise only
  GET    /feedback/requests                 {to_answer, asked}
  POST   /feedback/requests                 {asked_id, objective_id, message}
  POST   /feedback/requests/{id}/answer     {kind, text, value_tag, is_public}
  POST   /feedback/requests/{id}/decline
  DELETE /feedback/requests/{id}            withdraw my pending request
"""
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.services import okr as svc

router = APIRouter(tags=["OKRs and feedback"])


class KeyResultIn(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    target_value: Optional[float] = None
    current_value: Optional[float] = None
    lower_is_better: Optional[bool] = None
    start_value: Optional[float] = None
    unit: Optional[str] = Field(None, max_length=30)
    weight: Optional[float] = None
    due_date: Optional[date] = None
    status: Optional[str] = None


class ObjectiveIn(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = Field(None, max_length=4000)
    level: Optional[str] = None
    owner_id: Optional[int] = None
    department_id: Optional[int] = None
    parent_id: Optional[int] = None
    period: Optional[str] = Field(None, max_length=20)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    status: Optional[str] = None
    key_results: Optional[list[KeyResultIn]] = None


class KrUpdate(BaseModel):
    goal_id: int
    current_value: float


class CheckinIn(BaseModel):
    updates: list[KrUpdate] = []
    confidence: Optional[str] = None
    note: Optional[str] = None


class OneOnOneIn(BaseModel):
    report_id: Optional[int] = None
    scheduled_at: Optional[datetime] = None
    duration_minutes: Optional[int] = None
    cadence: Optional[str] = None
    agenda: Optional[list[str]] = None
    shared_notes: Optional[str] = None


class NotesIn(BaseModel):
    private_notes: Optional[str] = None


class CancelIn(BaseModel):
    end_series: bool = False
    reason: Optional[str] = Field(None, max_length=2000)


class ItemIn(BaseModel):
    kind: str = "agenda"
    text: Optional[str] = None
    owner_id: Optional[int] = None


class ItemUpdate(BaseModel):
    done: Optional[bool] = None
    text: Optional[str] = None
    owner_id: Optional[int] = None


class FeedbackIn(BaseModel):
    to_id: Optional[int] = None
    kind: Optional[str] = None
    text: Optional[str] = None
    value_tag: Optional[str] = None
    is_public: Optional[bool] = None
    objective_id: Optional[int] = None


class VisibilityIn(BaseModel):
    is_public: bool


class RequestIn(BaseModel):
    asked_id: Optional[int] = None
    objective_id: Optional[int] = None
    message: Optional[str] = None


class ValuesIn(BaseModel):
    values: list[str]


def _dump(m: BaseModel) -> dict:
    return m.model_dump(exclude_unset=True)


# ─────────────────────────────────────────────────────────────── OKRs (static paths first)

@router.get("/okrs/meta")
def okr_meta(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.meta(db, current_user)


@router.get("/okrs/tree")
def okr_tree(period: Optional[str] = None, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    return svc.tree(db, current_user, period)


@router.get("/okrs")
def okr_list(scope: str = "mine", period: Optional[str] = None, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    return svc.list_objectives(db, current_user, scope, period)


@router.post("/okrs", status_code=201)
def okr_create(body: ObjectiveIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(get_current_user)):
    data = _dump(body)
    if body.key_results is not None:
        data["key_results"] = [_dump(k) for k in body.key_results]
    o = svc.create_objective(db, current_user, data, request=request)
    return svc.objective_detail(db, current_user, o)


@router.put("/okrs/key-results/{gid}")
def kr_update(gid: int, body: KeyResultIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    return svc.kr_view(svc.update_key_result(db, current_user, gid, _dump(body), request=request))


@router.delete("/okrs/key-results/{gid}")
def kr_delete(gid: int, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    return svc.remove_key_result(db, current_user, gid, request=request)


@router.get("/okrs/{oid}")
def okr_get(oid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.objective_detail(db, current_user, svc.get_objective(db, current_user, oid))


@router.put("/okrs/{oid}")
def okr_update(oid: int, body: ObjectiveIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(get_current_user)):
    o = svc.get_objective(db, current_user, oid)
    data = _dump(body)
    data.pop("key_results", None)
    data.pop("owner_id", None)
    data.pop("department_id", None)
    svc.update_objective(db, current_user, o, data, request=request)
    return svc.objective_detail(db, current_user, o)


@router.delete("/okrs/{oid}")
def okr_delete(oid: int, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(get_current_user)):
    svc.delete_objective(db, current_user, svc.get_objective(db, current_user, oid), request=request)
    return {"id": oid, "deleted": True}


@router.post("/okrs/{oid}/key-results", status_code=201)
def kr_add(oid: int, body: KeyResultIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    o = svc.get_objective(db, current_user, oid)
    return svc.kr_view(svc.add_key_result(db, current_user, o, _dump(body), request=request))


@router.post("/okrs/{oid}/checkins", status_code=201)
def okr_checkin(oid: int, body: CheckinIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    o = svc.get_objective(db, current_user, oid)
    svc.checkin(db, current_user, o, [u.model_dump() for u in body.updates], body.confidence, body.note, request=request)
    return svc.objective_detail(db, current_user, o)


# ─────────────────────────────────────────────────────────────── 1:1s

@router.get("/one-on-ones")
def o3_list(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.list_one_on_ones(db, current_user)


@router.post("/one-on-ones", status_code=201)
def o3_create(body: OneOnOneIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    o = svc.create_one_on_one(db, current_user, _dump(body), request=request)
    return svc.one_on_one_view(o, current_user, detail=True)


@router.patch("/one-on-ones/items/{item_id}")
def o3_item_update(item_id: int, body: ItemUpdate, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    i = svc.update_item(db, current_user, item_id, _dump(body))
    o = svc.get_one_on_one(db, current_user, i.one_on_one_id)
    return svc.one_on_one_view(o, current_user, detail=True)


@router.delete("/one-on-ones/items/{item_id}")
def o3_item_delete(item_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    svc.delete_item(db, current_user, item_id)
    return {"id": item_id, "deleted": True}


@router.get("/one-on-ones/{oid}")
def o3_get(oid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.one_on_one_view(svc.get_one_on_one(db, current_user, oid), current_user, detail=True)


@router.put("/one-on-ones/{oid}")
def o3_update(oid: int, body: OneOnOneIn, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    data = _dump(body)
    for k in ("report_id", "agenda"):
        data.pop(k, None)
    o = svc.update_one_on_one(db, current_user, svc.get_one_on_one(db, current_user, oid), data)
    return svc.one_on_one_view(o, current_user, detail=True)


@router.put("/one-on-ones/{oid}/private-notes")
def o3_private(oid: int, body: NotesIn, db: Session = Depends(get_db),
               current_user: Employee = Depends(get_current_user)):
    o = svc.set_private_notes(db, current_user, svc.get_one_on_one(db, current_user, oid), body.private_notes)
    return svc.one_on_one_view(o, current_user, detail=True)


@router.post("/one-on-ones/{oid}/complete")
def o3_complete(oid: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    o, nxt = svc.complete_one_on_one(db, current_user, svc.get_one_on_one(db, current_user, oid), request=request)
    return {**svc.one_on_one_view(o, current_user, detail=True), "next_id": nxt.id if nxt else None}


@router.post("/one-on-ones/{oid}/cancel")
def o3_cancel(oid: int, request: Request, body: Optional[CancelIn] = Body(None), db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    o, nxt = svc.cancel_one_on_one(db, current_user, svc.get_one_on_one(db, current_user, oid),
                                   end_series=bool(body and body.end_series), request=request,
                                   reason=body.reason if body else None)
    return {**svc.one_on_one_view(o, current_user, detail=True), "next_id": nxt.id if nxt else None}


@router.post("/one-on-ones/{oid}/items", status_code=201)
def o3_item_add(oid: int, body: ItemIn, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    o = svc.get_one_on_one(db, current_user, oid)
    svc.add_item(db, current_user, o, body.kind, body.text, body.owner_id)
    db.refresh(o)
    return svc.one_on_one_view(o, current_user, detail=True)


# ─────────────────────────────────────────────────────────────── feedback

@router.get("/feedback/settings")
def fb_settings(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.settings(db)


@router.put("/feedback/settings")
def fb_settings_save(body: ValuesIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    out = svc.save_settings(db, body.values)
    svc._audit(db, "feedback_values_saved", current_user.id, out, "app_setting", 0, request)
    return out


@router.get("/feedback/people")
def fb_people(q: Optional[str] = None, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.people(db, current_user, q)


@router.get("/feedback/feed")
def fb_feed(limit: int = 50, before_id: Optional[int] = None, db: Session = Depends(get_db),
            current_user: Employee = Depends(get_current_user)):
    return svc.feed(db, current_user, limit, before_id)


@router.get("/feedback/received")
def fb_received(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.received(db, current_user)


@router.get("/feedback/given")
def fb_given(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.given(db, current_user)


@router.get("/feedback/employee/{emp_id}")
def fb_about(emp_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.about(db, current_user, emp_id)


@router.get("/feedback/requests")
def fb_requests(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.requests_of(db, current_user)


@router.post("/feedback/requests", status_code=201)
def fb_request(body: RequestIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(get_current_user)):
    r = svc.request_feedback(db, current_user, _dump(body), request=request)
    return svc.request_view(r, current_user)


@router.post("/feedback/requests/{rid}/answer", status_code=201)
def fb_answer(rid: int, body: FeedbackIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    data = _dump(body)
    data.pop("to_id", None)
    f = svc.answer_request(db, current_user, rid, data, request=request)
    return svc._feedback_views(db, current_user, [f])[0]


@router.post("/feedback/requests/{rid}/decline")
def fb_decline(rid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.request_view(svc.decline_request(db, current_user, rid), current_user)


@router.delete("/feedback/requests/{rid}")
def fb_withdraw(rid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    svc.cancel_request(db, current_user, rid)
    return {"id": rid, "deleted": True}


@router.post("/feedback", status_code=201)
def fb_give(body: FeedbackIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(get_current_user)):
    f = svc.give_feedback(db, current_user, _dump(body), request=request)
    return svc._feedback_views(db, current_user, [f])[0]


@router.put("/feedback/{fid}/visibility")
def fb_visibility(fid: int, body: VisibilityIn, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    f = svc.set_feedback_visibility(db, current_user, fid, body.is_public)
    return svc._feedback_views(db, current_user, [f])[0]
