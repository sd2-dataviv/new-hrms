"""Roadmap 43 B: disciplinary cases. HR (Employment Relations) runs them; a manager or the grievance committee
raises one and sees its status; the inquiry officer and the appeal authority do their part; the person replies,
signs for letters and appeals under My Cases."""
import json
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import custom_role_guard, get_current_user
from app.models.discipline import CATEGORIES, OUTCOMES, PENALTY_KINDS, STAGES, DisciplinePenalty
from app.models.employee import Employee
from app.services import discipline as svc
from app.services import filestore
from app.services.audit_service import log_action
from app.services.excel import XLSX

router = APIRouter(tags=["Employment relations"])


async def _files(files: Optional[list[UploadFile]]) -> list[tuple[str, bytes]]:
    out = []
    for f in files or []:
        if f is not None and getattr(f, "filename", None):
            out.append((f.filename, await f.read(svc.MAX_FILE + 1)))
    return out


def _json(data: str) -> dict:
    try:
        d = json.loads(data or "{}")
    except ValueError:
        raise HTTPException(422, "Bad form data") from None
    if not isinstance(d, dict):
        raise HTTPException(422, "Bad form data")
    return d


def _hr(request: Request, db: Session, user: Employee) -> None:
    if user.role == "admin":
        custom_role_guard(request, user, db)


def _staff(request: Request, db: Session, user: Employee, case_id: int, roles=svc.STAFF):
    _hr(request, db, user)
    return svc.get_case(db, user, case_id, request, roles)


def _handler(request: Request, db: Session, user: Employee, case_id: int):
    return _staff(request, db, user, case_id, ("handler",))[0]


def _out(db: Session, user: Employee, case_id: int):
    case, role = svc.get_case(db, user, case_id, None, (*svc.STAFF, "raiser"))
    return svc.status_view(db, case) if role == "raiser" else svc.case_view(db, case, role, user)


# ─────────────────────────────────────────────────────────────── set-up

@router.get("/discipline/setup")
def setup(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """The lists a form needs, the settings (HR), and the people this user may raise a case about."""
    from app.core.permissions import hr_area_allowed
    from app.models.hr_policy import HRPolicy
    from app.services import kpi_updates
    hr = user.role == "admin" and hr_area_allowed(user, "relations")
    if hr:
        _hr(request, db, user)
        people = [e for e in db.query(Employee).filter(Employee.is_active == True).order_by(Employee.name)  # noqa: E712
                  if e.id != user.id]
    else:
        ids = kpi_updates.under(db, user)
        people = db.query(Employee).filter(Employee.id.in_(ids or [-1]), Employee.is_active == True)\
            .order_by(Employee.name).all()  # noqa: E712
    pick = [{"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department}
            for e in people]
    out = {"categories": [{"key": k, "label": v} for k, v in CATEGORIES.items()],
           "stages": [{"key": k, "label": v} for k, v in STAGES.items()],
           "outcomes": [{"key": k, "label": v} for k, v in OUTCOMES.items()],
           "penalties": {c: [{"key": k, "label": PENALTY_KINDS[k], "minor": k in svc.MINOR} for k in ks]
                         for c, ks in svc.PENALTY_LISTS.items()},
           "people": pick, "is_hr": hr, "can_raise": bool(pick)}
    if hr:
        out["settings"] = svc.settings(db)
        out["policies"] = [{"id": p.id, "name": p.policy_name, "version": p.version, "category": p.category}
                           for p in db.query(HRPolicy).filter(HRPolicy.is_active == True)  # noqa: E712
                           .order_by(HRPolicy.policy_name)]
    return out


@router.put("/discipline/settings")
def save_settings(payload: dict, request: Request, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    from app.core.permissions import hr_area_allowed, hr_role_of
    _hr(request, db, user)
    if not (user.role == "admin" and hr_area_allowed(user, "relations") and hr_role_of(user) in ("full", "custom")):
        raise HTTPException(403, "HR with Employment Relations changes these")
    return svc.save_settings(db, user, payload, request)


# ─────────────────────────────────────────────────────────────── the register

@router.get("/discipline/cases")
def cases(request: Request, stage: Optional[str] = None, category: Optional[str] = None, q: Optional[str] = None,
          location_id: Optional[int] = None, open_only: bool = False, db: Session = Depends(get_db),
          user: Employee = Depends(get_current_user)):
    _hr(request, db, user)
    return svc.register(db, user, stage=stage, category=category, q=(q or "").strip()[:80] or None,
                        location_id=location_id, open_only=open_only)


@router.get("/discipline/cases.xlsx")
def cases_xlsx(request: Request, stage: Optional[str] = None, category: Optional[str] = None,
               open_only: bool = False, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _hr(request, db, user)
    rows = svc.register(db, user, stage=stage, category=category, open_only=open_only)
    log_action(db, "discipline_register_exported", user.id, {"rows": len(rows)}, request=request,
               resource_type="discipline_case")
    return Response(svc.workbook(rows), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="disciplinary_cases.xlsx"'})


@router.get("/discipline/raised")
def raised(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.raised_by_me(db, user)


@router.post("/discipline/cases", status_code=201)
async def create(request: Request, data: str = Form("{}"), files: Optional[list[UploadFile]] = File(None),
                 db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.core.permissions import hr_area_allowed
    if user.role == "admin" and hr_area_allowed(user, "relations"):
        _hr(request, db, user)
    case = svc.create(db, user, _json(data), await _files(files), request)
    return _out(db, user, case.id)


@router.get("/discipline/cases/{case_id}")
def get_case(case_id: int, request: Request, db: Session = Depends(get_db),
             user: Employee = Depends(get_current_user)):
    case, role = svc.get_case(db, user, case_id, request, (*svc.STAFF, "raiser"))
    if role == "raiser":
        return svc.status_view(db, case)
    _hr(request, db, user)
    return svc.case_view(db, case, role, user)


@router.get("/discipline/cases/{case_id}/files/{where}/{index}")
def case_file(case_id: int, where: str, index: int, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(get_current_user)):
    case, role = _staff(request, db, user, case_id)
    f = svc.file_of(case, role, where, index)
    return filestore.send(svc.file_path(f["stored"]), media_type=f.get("type") or "application/octet-stream",
                          filename=f.get("name") or "file")


@router.post("/discipline/cases/{case_id}/evidence")
async def evidence(case_id: int, request: Request, files: Optional[list[UploadFile]] = File(None),
                   db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    case = _handler(request, db, user, case_id)
    svc.add_evidence(db, user, case, await _files(files), request)
    return _out(db, user, case_id)


_STEPS = {"review": svc.review, "show-cause": svc.show_cause, "statement": svc.statement, "decide": svc.decide,
          "suspend": svc.suspend, "suspension-end": svc.end_suspension, "penalty": svc.give_penalty,
          "close": svc.close}


@router.post("/discipline/cases/{case_id}/{step}")
def step(case_id: int, step: str, request: Request, payload: Optional[dict] = None, db: Session = Depends(get_db),
         user: Employee = Depends(get_current_user)):
    payload = payload or {}
    if step in _STEPS:
        case = _handler(request, db, user, case_id)
        _STEPS[step](db, user, case, payload, request)
    elif step == "suspension-approve":
        svc.approve_suspension(db, user, _handler(request, db, user, case_id), request)
    elif step == "delay":
        svc.delay(db, user, _handler(request, db, user, case_id), payload)
    elif step == "hearing":
        case, _ = _staff(request, db, user, case_id, ("handler", "officer"))
        svc.hearing(db, user, case, payload, request)
    elif step == "appeal-decision":
        case, _ = _staff(request, db, user, case_id, ("handler", "authority"))
        svc.decide_appeal(db, user, case, payload, request)
    else:
        raise HTTPException(404, "Not found")
    return _out(db, user, case_id)


@router.post("/discipline/cases/{case_id}/{kind}/files")
async def with_files(case_id: int, kind: str, request: Request, data: str = Form("{}"),
                     files: Optional[list[UploadFile]] = File(None), db: Session = Depends(get_db),
                     user: Employee = Depends(get_current_user)):
    """Minutes, findings (the officer or HR) and notes (anyone working on it), each with files."""
    if kind not in ("minutes", "findings", "note"):
        raise HTTPException(404, "Not found")
    case, _ = _staff(request, db, user, case_id, svc.STAFF if kind == "note" else ("handler", "officer"))
    if kind == "note":
        svc.note(db, user, case, _json(data), await _files(files))
    else:
        svc.minutes(db, user, case, _json(data), await _files(files), kind, request)
    return _out(db, user, case_id)


@router.post("/discipline/penalties/{penalty_id}/{action}")
def decide_penalty(penalty_id: int, action: str, request: Request, payload: Optional[dict] = None,
                   db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if action not in ("approve", "refuse"):
        raise HTTPException(404, "Not found")
    p = db.get(DisciplinePenalty, penalty_id)
    if p is None:
        raise HTTPException(404, "Not found")
    _handler(request, db, user, p.case_id)
    svc.decide_penalty(db, user, p, action == "approve", payload or {}, request)
    return _out(db, user, p.case_id)


# ─────────────────────────────────────────────────────────────── My Cases

@router.get("/discipline/mine")
def mine(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.mine(db, user)


@router.get("/discipline/mine/count")
def mine_count(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"count": len(svc.mine(db, user))}


def _my_case(db: Session, user: Employee, case_id: int):
    return svc.get_case(db, user, case_id, None, ("subject",))[0]


@router.post("/discipline/mine/{case_id}/reply")
async def my_reply(case_id: int, request: Request, data: str = Form("{}"), files: Optional[list[UploadFile]] = File(None),
                   db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    case = svc.reply(db, user, _my_case(db, user, case_id), _json(data), await _files(files), request)
    return svc.mine_view(db, case)


@router.post("/discipline/mine/{case_id}/appeal")
async def my_appeal(case_id: int, request: Request, data: str = Form("{}"), files: Optional[list[UploadFile]] = File(None),
                    db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    case = svc.appeal(db, user, _my_case(db, user, case_id), _json(data), await _files(files), request)
    return svc.mine_view(db, case)


@router.post("/discipline/mine/{case_id}/ack/{event_id}")
def my_ack(case_id: int, event_id: int, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    case = svc.acknowledge(db, user, _my_case(db, user, case_id), event_id, request)
    return svc.mine_view(db, case)


@router.get("/discipline/mine/{case_id}/files/{where}/{index}")
def my_file(case_id: int, where: str, index: int, db: Session = Depends(get_db),
            user: Employee = Depends(get_current_user)):
    case = _my_case(db, user, case_id)
    f = svc.file_of(case, "subject", where, index)
    return filestore.send(svc.file_path(f["stored"]), media_type=f.get("type") or "application/octet-stream",
                          filename=f.get("name") or "file")
