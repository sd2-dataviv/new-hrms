"""Roadmap 33: the gate (gate passes, visitors, material passes). Logic in services/gate.py."""
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.rate_limit import limiter
from app.models.employee import Employee
from app.models.gate import GatePass, MaterialPass, Visitor
from app.models.location import Location
from app.services import gate as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/gate", tags=["Gate"])


class PassIn(BaseModel):
    kind: str
    day: Optional[str] = None
    out_time: str
    back_time: str
    reason: Optional[str] = Field(None, max_length=300)


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


class InviteIn(BaseModel):
    name: str = Field(..., max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    company: Optional[str] = Field(None, max_length=120)
    purpose: Optional[str] = Field(None, max_length=200)
    people: Optional[int] = 1
    vehicle: Optional[str] = Field(None, max_length=20)
    location_id: Optional[int] = None
    expected_on: Optional[str] = None
    language: Optional[str] = Field(None, max_length=5)


class CodeIn(BaseModel):
    location_id: int
    code: str = Field(..., max_length=10)


class LetInIn(BaseModel):
    badge: Optional[str] = Field(None, max_length=20)
    safety_ok: bool = False
    phone_ok: bool = False
    code: Optional[str] = Field(None, max_length=10)


class ItemIn(BaseModel):
    description: str = Field(..., max_length=200)
    qty: float = 1
    unit: str = "nos"
    asset_id: Optional[int] = None


class MaterialIn(BaseModel):
    kind: str
    purpose: str = Field(..., max_length=300)
    party: Optional[str] = Field(None, max_length=150)
    carrier: Optional[str] = Field(None, max_length=100)
    vehicle: Optional[str] = Field(None, max_length=20)
    expected_back: Optional[str] = None
    location_id: Optional[int] = None
    items: list[ItemIn] = Field(default_factory=list, max_length=50)


class BackIn(BaseModel):
    items: dict[str, float]


class StaffIn(BaseModel):
    location_id: Optional[int] = None


def _get(db: Session, model, id_: int):
    row = db.get(model, id_)
    if row is None:
        raise HTTPException(404, "Not found")
    return row


def _hr(user: Employee) -> None:
    if user.role != "admin":
        raise HTTPException(403, "HR only")


def _sites(db: Session) -> list[dict]:
    return [{"id": l.id, "name": l.name} for l in
            db.query(Location).filter(Location.is_active == True).order_by(Location.name)]  # noqa: E712


# ─────────────────────────────────────────────── the employee

@router.get("/me")
def me(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.services.leave_policy import short_allowance
    loc = svc.site_of(db, user)
    today = svc.local_now(loc).date()
    since = today - timedelta(days=60)
    passes = (db.query(GatePass).filter(GatePass.employee_id == user.id, GatePass.day >= since)
              .order_by(GatePass.day.desc(), GatePass.id.desc()).limit(100).all())
    visitors = (db.query(Visitor).filter(Visitor.host_id == user.id, or_(
        Visitor.status.in_(("expected", "waiting", "allowed", "in")),
        Visitor.created_at >= svc._now() - timedelta(days=30))).order_by(Visitor.id.desc()).limit(100).all())
    material = (db.query(MaterialPass).filter(MaterialPass.requested_by == user.id)
                .order_by(MaterialPass.id.desc()).limit(50).all())
    desk = svc.desk_site_ids(db, user)
    return {"today": today.isoformat(), "now": svc.local_now(loc).strftime("%H:%M"),
            "site": {"id": loc.id, "name": loc.name} if loc else None,
            "allowance": {**short_allowance(db, user.id, today.year, today.month),
                          "gate_hours": svc.personal_hours(db, user.id, today.year, today.month)},
            "passes": [svc.pass_view(db, p) for p in passes],
            "visitors": [svc.visitor_view(db, v) for v in visitors],
            "material": [svc.material_view(db, m) for m in material],
            "sites": _sites(db), "desk_sites": [s for s in _sites(db) if s["id"] in desk],
            "is_hr": user.role == "admin", "counts": svc.counts(db, user)}


@router.post("/passes", status_code=201)
def request_pass(body: PassIn, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(get_current_user)):
    p = svc.request_pass(db, user, body.model_dump())
    log_action(db, "gate_pass_requested", user.id, {"kind": p.kind, "day": p.day.isoformat()}, request=request,
               resource_type="gate_pass", resource_id=p.id)
    return svc.pass_view(db, p)


@router.post("/passes/{pass_id}/cancel")
def cancel_pass(pass_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.pass_view(db, svc.cancel_pass(db, user, _get(db, GatePass, pass_id)))


def _decide(pass_id: int, approve: bool, body: NoteIn, request: Request, db: Session, user: Employee):
    p = svc.decide_pass(db, user, _get(db, GatePass, pass_id), approve, body.note)
    log_action(db, "gate_pass_" + ("approved" if approve else "rejected"), user.id, {"employee_id": p.employee_id},
               request=request, resource_type="gate_pass", resource_id=p.id)
    return svc.pass_view(db, p)


@router.post("/passes/{pass_id}/approve")
def approve_pass(pass_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                 user: Employee = Depends(get_current_user)):
    return _decide(pass_id, True, body, request, db, user)


@router.post("/passes/{pass_id}/reject")
def reject_pass(pass_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    return _decide(pass_id, False, body, request, db, user)


@router.post("/passes/{pass_id}/out")
def pass_out(pass_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.pass_view(db, svc.mark_out(db, user, _get(db, GatePass, pass_id)))


@router.post("/passes/{pass_id}/in")
def pass_in(pass_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.pass_view(db, svc.mark_in(db, user, _get(db, GatePass, pass_id)))


@router.get("/approvals")
def approvals(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    a = svc.approvals_for(db, user)
    return {"passes": [svc.pass_view(db, p) for p in a["passes"]],
            "material": [svc.material_view(db, m) for m in a["material"]],
            "visitors": [svc.visitor_view(db, v) for v in a["visitors"]]}


# ─────────────────────────────────────────────── the gate desk

@router.get("/desk")
def desk(location_id: Optional[int] = None, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    sites = svc.desk_site_ids(db, user)
    if not sites:
        raise HTTPException(403, "You don't keep a gate")
    return svc.desk(db, user, location_id or sites[0])


@router.get("/hosts")
def hosts(q: str = "", db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """People a visitor can meet (name search), for the gate desk and invitations."""
    if not svc.desk_site_ids(db, user) and user.role != "admin":
        raise HTTPException(403, "You don't keep a gate")
    qq = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if q.strip():
        like = f"%{q.strip()[:50]}%"
        qq = qq.filter(or_(Employee.name.ilike(like), Employee.employee_code.ilike(like)))
    return [{"id": e.id, "name": e.name, "designation": e.designation, "department": e.department}
            for e in qq.order_by(Employee.name).limit(30)]


@router.post("/visitors", status_code=201)
async def register_visitor(request: Request, location_id: int = Form(...), name: str = Form(...),
                           host_id: int = Form(...), phone: str = Form(""), company: str = Form(""),
                           purpose: str = Form(""), people: int = Form(1), id_kind: str = Form(""),
                           id_last4: str = Form(""), vehicle: str = Form(""), photo: Optional[UploadFile] = File(None),
                           db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    pic = None
    if photo is not None and photo.filename:
        pic = (photo.filename, await photo.read(5 * 1024 * 1024 + 1))
    v = svc.register_visitor(db, user, location_id, {"name": name, "host_id": host_id, "phone": phone,
                                                     "company": company, "purpose": purpose, "people": people,
                                                     "id_kind": id_kind, "id_last4": id_last4, "vehicle": vehicle}, pic)
    log_action(db, "visitor_registered", user.id, {"host_id": v.host_id}, request=request, resource_type="visitor",
               resource_id=v.id)
    return svc.visitor_view(db, v)


@router.post("/visitors/invite", status_code=201)
@limiter.limit("20/minute")
def invite(body: InviteIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    v, code = svc.invite_visitor(db, user, body.model_dump())
    log_action(db, "visitor_invited", user.id, {"expected_on": v.expected_on.isoformat()}, request=request,
               resource_type="visitor", resource_id=v.id)
    return {**svc.visitor_view(db, v), "code": code}


@router.post("/visitors/code")
def by_code(body: CodeIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.visitor_view(db, svc.find_by_code(db, user, body.location_id, body.code))


@router.post("/visitors/{visitor_id}/allow")
def allow(visitor_id: int, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
          user: Employee = Depends(get_current_user)):
    return svc.visitor_view(db, svc.host_decide(db, user, _get(db, Visitor, visitor_id), True, body.note))


@router.post("/visitors/{visitor_id}/decline")
def decline(visitor_id: int, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
            user: Employee = Depends(get_current_user)):
    return svc.visitor_view(db, svc.host_decide(db, user, _get(db, Visitor, visitor_id), False, body.note))


@router.post("/visitors/{visitor_id}/in")
def visitor_in(visitor_id: int, body: LetInIn, db: Session = Depends(get_db),
               user: Employee = Depends(get_current_user)):
    v = svc.let_in(db, user, _get(db, Visitor, visitor_id), body.badge, body.safety_ok, body.phone_ok, body.code)
    return svc.visitor_view(db, v)


@router.post("/visitors/{visitor_id}/out")
def visitor_out(visitor_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.visitor_view(db, svc.let_out(db, user, _get(db, Visitor, visitor_id)))


@router.post("/visitors/{visitor_id}/cancel")
def visitor_cancel(visitor_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.visitor_view(db, svc.cancel_visitor(db, user, _get(db, Visitor, visitor_id)))


@router.get("/visitors/{visitor_id}/photo")
def visitor_photo(visitor_id: int, request: Request, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    from app.services import filestore
    from app.services.audit_service import log_view_once
    v = _get(db, Visitor, visitor_id)
    if user.id != v.host_id and v.location_id not in svc.desk_site_ids(db, user):
        raise HTTPException(403, "Not your visitor")
    path = svc.photo_path(v)
    if not path:
        raise HTTPException(404, "No photo")
    log_view_once(db, "visitor_photo_viewed", user.id, f"visitor:{v.id}", details={"visitor_id": v.id},
                  request=request, resource_type="visitor", resource_id=v.id)       # §77
    return filestore.send(path, headers={"Cache-Control": "private, no-store"})


@router.get("/inside")
def inside(location_id: Optional[int] = None, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    sites = svc.desk_site_ids(db, user)
    if not sites:
        raise HTTPException(403, "You don't keep a gate")
    return svc.inside(db, [location_id] if location_id in sites else sites)


# ─────────────────────────────────────────────── material passes

@router.post("/material", status_code=201)
def create_material(body: MaterialIn, request: Request, db: Session = Depends(get_db),
                    user: Employee = Depends(get_current_user)):
    mp = svc.create_material(db, user, body.model_dump())
    log_action(db, "material_pass_created", user.id, {"number": mp.number, "kind": mp.kind}, request=request,
               resource_type="material_pass", resource_id=mp.id)
    return svc.material_view(db, mp)


def _mdecide(mp_id: int, approve: bool, body: NoteIn, request: Request, db: Session, user: Employee):
    mp = svc.decide_material(db, user, _get(db, MaterialPass, mp_id), approve, body.note)
    log_action(db, "material_pass_" + ("approved" if approve else "rejected"), user.id, {"number": mp.number},
               request=request, resource_type="material_pass", resource_id=mp.id)
    return svc.material_view(db, mp)


@router.post("/material/{mp_id}/approve")
def approve_material(mp_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                     user: Employee = Depends(get_current_user)):
    return _mdecide(mp_id, True, body, request, db, user)


@router.post("/material/{mp_id}/reject")
def reject_material(mp_id: int, request: Request, body: NoteIn = NoteIn(), db: Session = Depends(get_db),
                    user: Employee = Depends(get_current_user)):
    return _mdecide(mp_id, False, body, request, db, user)


@router.post("/material/{mp_id}/out")
def material_out(mp_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.material_view(db, svc.material_out(db, user, _get(db, MaterialPass, mp_id)))


@router.post("/material/{mp_id}/back")
def material_back(mp_id: int, body: BackIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.material_view(db, svc.material_back(db, user, _get(db, MaterialPass, mp_id), body.items))


@router.post("/material/{mp_id}/cancel")
def material_cancel(mp_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.material_view(db, svc.cancel_material(db, user, _get(db, MaterialPass, mp_id)))


# ─────────────────────────────────────────────── records (HR; managers see their team's passes)

RECORDS_CAP = 2000


def _capped(response: Response, q, order, view, *load) -> list[dict]:
    """The newest RECORDS_CAP rows; X-Total-Count says how many matched."""
    response.headers["X-Total-Count"] = str(q.order_by(None).count())
    return [view(r) for r in q.options(*load).order_by(*order).limit(RECORDS_CAP)]


@router.get("/records")
def records(response: Response, kind: str = "passes", start: Optional[date] = None, end: Optional[date] = None,
            location_id: Optional[int] = None, status: Optional[str] = Query(None, max_length=12), over: bool = False,
            db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    end = end or date.today()
    start = start or end - timedelta(days=30)
    if start > end:
        raise HTTPException(422, [{"loc": ["query", "start"], "msg": "On or before the To date", "type": "value_error"}])
    hr = user.role == "admin"
    if kind == "passes":
        q = db.query(GatePass).filter(GatePass.day >= start, GatePass.day <= end)
        if not hr:
            team = [i for (i,) in db.query(Employee.id).filter(Employee.reporting_manager_id == user.id)]
            if not team:
                raise HTTPException(403, "HR and managers only")
            q = q.filter(GatePass.employee_id.in_(team))
        if location_id:
            q = q.filter(GatePass.location_id == location_id)
        if status:
            q = q.filter(GatePass.status == status)
        if over:
            q = q.filter(GatePass.over_allowance == True)  # noqa: E712
        return _capped(response, q, (GatePass.day.desc(), GatePass.out_time), lambda p: svc.pass_view(db, p),
                       selectinload(GatePass.employee), selectinload(GatePass.approver), selectinload(GatePass.location))
    _hr(user)
    if kind == "visitors":
        from datetime import datetime, time
        q = db.query(Visitor).filter(Visitor.created_at >= datetime.combine(start, time(0)) - timedelta(days=1),
                                     Visitor.created_at < datetime.combine(end, time(0)) + timedelta(days=2))
        if location_id:
            q = q.filter(Visitor.location_id == location_id)
        if status:
            q = q.filter(Visitor.status == status)
        return _capped(response, q, (Visitor.id.desc(),), lambda v: svc.visitor_view(db, v),
                       selectinload(Visitor.host), selectinload(Visitor.location))
    if kind == "material":
        q = db.query(MaterialPass)
        if location_id:
            q = q.filter(MaterialPass.location_id == location_id)
        if status:
            q = q.filter(MaterialPass.status == status)
        load = (selectinload(MaterialPass.items), selectinload(MaterialPass.requester), selectinload(MaterialPass.location))
        if over:
            # a day's margin for site time; is_overdue is exact
            q = q.filter(MaterialPass.kind == "returnable", MaterialPass.status.in_(("out", "part_back")),
                         MaterialPass.expected_back < date.today() + timedelta(days=1))
            late = [m for m in q.options(*load).order_by(MaterialPass.id.desc()) if svc.is_overdue(m)]
            response.headers["X-Total-Count"] = str(len(late))
            return [svc.material_view(db, m) for m in late[:RECORDS_CAP]]
        return _capped(response, q, (MaterialPass.id.desc(),), lambda m: svc.material_view(db, m), *load)
    raise HTTPException(422, "kind: passes, visitors or material")


@router.get("/report")
def report(year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12),
           location_id: Optional[int] = None, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    _hr(user)
    return svc.month_report(db, year, month, location_id)


@router.get("/staff")
def staff(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _hr(user)
    return {"staff": svc.staff(db), "sites": _sites(db)}


@router.put("/staff/{employee_id}")
def set_staff(employee_id: int, body: StaffIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(get_current_user)):
    _hr(user)
    emp = _get(db, Employee, employee_id)
    svc.set_staff(db, emp, body.location_id)
    log_action(db, "gate_staff_set", user.id, {"employee_id": emp.id, "location_id": body.location_id},
               request=request, resource_type="employee", resource_id=emp.id)
    return {"staff": svc.staff(db), "sites": _sites(db)}
