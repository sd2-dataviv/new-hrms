"""34 B: manpower planning and the headcount budget (HR; approvers see the plans they decide).

  GET        /manpower/lookups                         companies, their sites, departments, approvers
  GET/PUT    /manpower/settings                        approval levels; the extra level for over-plan requisitions
  GET/POST   /manpower/plans                           ?entity_id&fy_start
  GET/PUT/DELETE /manpower/plans/{id}                  a draft changes; an approved plan is locked
  POST       /manpower/plans/{id}/submit|recall|revise|approve|reject
  GET        /manpower/plans/{id}/export.xlsx, POST /manpower/plans/{id}/import
  GET        /manpower/plans/{id}/vs-actual?as_of&by=line|department|site|entity
  GET        /manpower/current?entity_id&day&by        the approved plan in force, with plan vs actual (MCP)
"""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.database import get_db
from app.core.dependencies import get_current_user, hr_may, hr_role, require_admin
from app.models.department import Department
from app.models.employee import Employee
from app.models.location import Location
from app.models.manpower import HeadcountPlan
from app.models.org import LegalEntity
from app.services import excel, org_scope
from app.services import manpower as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/manpower", tags=["Manpower planning"])
MAX_FILE = 5 * 1024 * 1024


class LevelIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=40)
    who: Literal["hr", "group_hr", "finance", "department_head", "people"] = "hr"
    people: list[int] = Field(default_factory=list, max_length=50)


class SettingsIn(BaseModel):
    levels: Optional[list[LevelIn]] = Field(None, min_length=1, max_length=5)
    over_plan: Optional[LevelIn] = None
    every_requisition: Optional[bool] = None


class LineIn(BaseModel):
    department_id: Optional[int] = None
    location_id: Optional[int] = None
    designation: Optional[str] = Field(None, max_length=100)
    headcount: list[int] = Field(..., min_length=4, max_length=12)
    ctc_monthly: float = Field(0, ge=0, le=100_000_000)
    note: Optional[str] = Field(None, max_length=200)


class PlanIn(BaseModel):
    entity_id: Optional[int] = None
    fy_start: Optional[int] = Field(None, ge=2000, le=2100)
    start_month: Optional[int] = Field(None, ge=1, le=12)
    granularity: Optional[Literal["month", "quarter"]] = None
    name: Optional[str] = Field(None, max_length=120)
    note: Optional[str] = Field(None, max_length=4000)
    lines: Optional[list[LineIn]] = Field(None, max_length=2000)


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


def _dump(body: BaseModel) -> dict:
    return body.model_dump(exclude_unset=True)


def _plan_for(db: Session, user: Employee, pid: int) -> HeadcountPlan:
    """HR: plans of their companies. Others: a plan they may decide now, or decided before."""
    if user.role == "admin":
        return svc.get_plan(db, pid)
    p = db.query(HeadcountPlan).execution_options(skip_scope=True).filter(HeadcountPlan.id == pid).first()
    if p is None or not (svc.can_decide(db, user, p)
                         or any(h.get("by") == user.id for h in (p.approval or {}).get("history") or [])):
        raise HTTPException(404, "Plan not found")
    return p


@router.get("/lookups")
def lookups(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    ents = db.query(LegalEntity).filter(LegalEntity.is_active == True).order_by(LegalEntity.name).all()  # noqa: E712
    vis = org_scope.visible_entity_ids(db)
    ents = [e for e in ents if vis is None or e.id in vis]
    sites = (db.query(Location).filter(Location.is_active == True).order_by(Location.name).all())  # noqa: E712
    default = org_scope.default_entity(db)
    people = (db.query(Employee).execution_options(skip_scope=True)
              .filter(Employee.is_active == True, Employee.role.in_(("admin", "manager")))  # noqa: E712
              .order_by(Employee.name).limit(500).all())
    return {"entities": [{"id": e.id, "name": e.name, "currency": e.currency, "country": e.country,
                          "start_month": svc.start_month_of(e)} for e in ents],
            "sites": [{"id": s.id, "name": s.name, "entity_id": s.entity_id or (default.id if default else None)}
                      for s in sites],
            "departments": [{"id": d.id, "name": d.name} for d in
                            db.query(Department).filter(Department.is_active == True).order_by(Department.name)],  # noqa: E712
            "approvers": [{"id": e.id, "name": e.name, "role": e.role} for e in people],
            "who": [{"value": k, "label": v} for k, v in svc.WHO_LABELS.items()]}


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return svc.settings_of(db)


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(require_admin)):
    if hr_role(user) != "full" or not org_scope.is_group_hr(db, user):
        raise HTTPException(403, "Only full Group HR sets the approval levels")
    out = svc.save_settings(db, body.model_dump(exclude_unset=True, exclude_none=True))
    log_action(db, "manpower_settings", user.id, out, request=request, resource_type="settings")
    return out


@router.get("/plans")
def list_plans(entity_id: Optional[int] = None, fy_start: Optional[int] = None, db: Session = Depends(get_db),
               user: Employee = Depends(require_admin)):
    return [svc.plan_view(db, p, lines=False, user=user) for p in svc.list_plans(db, entity_id, fy_start)]


@router.post("/plans")
def create_plan(body: PlanIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    data = _dump(body)
    if not data.get("fy_start"):
        raise svc.err("fy_start", "The year the financial year starts in")
    return svc.plan_view(db, svc.plan_create(db, user, data), user=user)


@router.get("/plans/{pid}")
def get_plan(pid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.plan_view(db, _plan_for(db, user, pid), user=user)


@router.put("/plans/{pid}")
def update_plan(pid: int, body: PlanIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    data = {k: v for k, v in _dump(body).items() if k in ("granularity", "name", "note", "lines")}
    return svc.plan_view(db, svc.plan_update(db, user, svc.get_plan(db, pid), data), user=user)


@router.delete("/plans/{pid}")
def delete_plan(pid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    svc.plan_delete(db, user, svc.get_plan(db, pid))
    return {"ok": True}


@router.post("/plans/{pid}/import")         # before /{action}, which would take "import"
async def import_plan(pid: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                      user: Employee = Depends(require_admin)):
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is over 5 MB")
    if not data.startswith(b"PK\x03\x04"):          # an .xlsx is a zip
        raise svc.err("file", "Not an Excel file (.xlsx)")
    def run():                                         # off the event loop: a big sheet doesn't stop everyone
        p = svc.get_plan(db, pid)
        out = svc.import_xlsx(db, user, p, data)
        return {**out, "plan": svc.plan_view(db, p, user=user)}
    return await run_in_threadpool(run)


@router.post("/plans/{pid}/{action}")
def act_plan(pid: int, action: Literal["submit", "recall", "revise", "approve", "reject"],
             body: Optional[NoteIn] = None, db: Session = Depends(get_db),
             user: Employee = Depends(get_current_user)):
    if action in ("approve", "reject"):
        p = _plan_for(db, user, pid)
        return svc.plan_view(db, svc.plan_decide(db, user, p, action == "approve", body.note if body else None),
                             user=user)
    if user.role != "admin":
        raise HTTPException(403, "Admin access required")
    p = svc.get_plan(db, pid)
    fn = {"submit": svc.plan_submit, "recall": svc.plan_recall, "revise": svc.plan_revise}[action]
    return svc.plan_view(db, fn(db, user, p), user=user)


@router.get("/plans/{pid}/export.xlsx")
def export_plan(pid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    p = svc.get_plan(db, pid)
    name = f"headcount_plan_{p.fy_start}_v{p.version}.xlsx"
    return Response(svc.export_xlsx(db, p), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _no_pay(out: dict) -> dict:
    """HR without pay access sees heads and budget, not the payroll cost."""
    for r in out["rows"] + [out["total"]]:
        r["actual_cost"] = r["cost_variance"] = r["budget_used_pct"] = None
    for s in out["series"]:
        s["actual_cost"] = None
    out["cost_hidden"] = True
    return out


@router.get("/plans/{pid}/vs-actual")
def vs_actual(pid: int, as_of: Optional[date] = None, by: Literal["line", "department", "site", "entity"] = "line",
              db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    out = svc.plan_vs_actual(db, svc.get_plan(db, pid), as_of, by)
    return out if hr_may(user, "pay") else _no_pay(out)


@router.get("/current")
def current(entity_id: Optional[int] = None, day: Optional[date] = None,
            by: Literal["line", "department", "site", "entity"] = "department",
            db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    entity_id = org_scope.ensure_entity(db, entity_id)
    if entity_id is None:
        ent = org_scope.default_entity(db)
        entity_id = ent.id if ent else None
    p = svc.current_plan(db, entity_id, day)
    if p is None:
        drafts = [svc.plan_view(db, x, lines=False) for x in svc.list_plans(db, entity_id)[:5]]
        return {"plan": None, "vs_actual": None, "other_versions": drafts}
    out = svc.plan_vs_actual(db, p, day, by)
    return {"plan": svc.plan_view(db, p, lines=False), "vs_actual": out if hr_may(user, "pay") else _no_pay(out),
            "other_versions": [svc.plan_view(db, x, lines=False) for x in svc.list_plans(db, entity_id, p.fy_start)
                               if x.id != p.id]}
