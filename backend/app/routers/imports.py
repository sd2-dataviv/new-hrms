"""
Phase 8 A: bulk registration and opening data (HR).

  GET  /imports/kinds                          the imports and their columns
  GET  /imports/{kind}/template.xlsx           the template to fill in
  POST /imports/{kind}/check                   check a file: errors by row and column (nothing saved)
  POST /imports/{kind}                         import it: mode valid_only (skip bad rows) or all_or_nothing
  POST /imports/faces                          a ZIP of photos named by employee code (in the background)
  GET  /imports/batches, /imports/batches/{id} what was imported, a face batch's progress
  GET  /imports/batches/{id}/credentials.xlsx  the new accounts' temporary passwords, ONCE
"""
import json
import threading
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, ensure_may_manage_hr_access, hr_role, require_admin
from app.models.employee import Employee
from app.models.imports import ImportBatch
from app.services import bulk_import, excel, org_scope, secretbox
from app.services.audit_service import log_action

router = APIRouter(prefix="/imports", tags=["Bulk import"])
DATA_KINDS = tuple(bulk_import.KINDS)


def _kind(kind: str) -> str:
    if kind not in DATA_KINDS:
        raise HTTPException(404, f"Unknown import: one of {', '.join(DATA_KINDS)}")
    return kind


async def _read(file: UploadFile, limit: int) -> bytes:
    data = await file.read(limit + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > limit:
        raise HTTPException(413, f"The file is larger than {limit // (1024 * 1024)} MB")
    return data


def _plan(db: Session, kind: str, file: UploadFile, data: bytes):
    try:
        rows = bulk_import.read_rows(kind, file.filename or "", data, extra=bulk_import.custom_columns(db, kind))
    except bulk_import.ImportError_ as e:
        raise HTTPException(400, str(e))
    if not rows:
        raise HTTPException(400, "No rows to import below the header")
    return bulk_import.check(db, kind, rows)


def _iso(d):
    return d.isoformat() + "Z" if d else None


def _batch_view(b: ImportBatch, names: dict, full: bool = False) -> dict:
    out = {"id": b.id, "kind": b.kind, "file_name": b.file_name, "status": b.status, "mode": b.mode,
           "created": b.created_count, "updated": b.updated_count, "skipped": b.skipped_count,
           "error_count": len(b.errors or []), "created_at": _iso(b.created_at), "finished_at": _iso(b.finished_at),
           "by": names.get(b.created_by), "entity_id": b.entity_id, "credentials_available": b.credentials is not None,
           "credentials_downloaded_at": _iso(b.credentials_downloaded_at),
           "progress": {"done": b.progress_done or 0, "total": b.progress_total or 0} if b.kind == "faces" else None}
    if full:
        out["errors"] = b.errors or []
        out["results"] = b.results or []
    return out


def _names(db: Session, ids) -> dict:
    ids = [i for i in ids if i]
    return {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}


@router.get("/kinds")
def kinds(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return [{"kind": k, **v, "columns": v["columns"] + bulk_import.custom_columns(db, k)}
            for k, v in bulk_import.KINDS.items()]


def _batch_entity(db: Session) -> int | None:
    """The company a batch belongs to: the scoped HR's (their first when several); Group HR's: none (group-wide)."""
    s = org_scope.current(db)
    return min(s.entity_ids) if s is not None and s.entity_ids else None


def _mine(db: Session, user: Employee, b: ImportBatch | None) -> bool:
    """The importer, HR of the batch's company, or Group HR."""
    if b is None:
        return False
    if b.created_by == user.id or org_scope.is_group_hr(db, user):
        return True
    ents = org_scope.visible_entity_ids(db)
    return b.entity_id is not None and ents is not None and b.entity_id in ents


@router.get("/batches")
def batches(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    q = db.query(ImportBatch)
    if not org_scope.is_group_hr(db, user):
        ents = org_scope.visible_entity_ids(db)
        q = q.filter(or_(ImportBatch.created_by == user.id, ImportBatch.entity_id.in_(ents)) if ents
                     else ImportBatch.created_by == user.id)
    rows = q.order_by(ImportBatch.created_at.desc()).limit(50).all()
    names = _names(db, {b.created_by for b in rows})
    return [_batch_view(b, names) for b in rows]


@router.get("/batches/{batch_id}")
def batch(batch_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    b = db.get(ImportBatch, batch_id)
    if not _mine(db, user, b):
        raise HTTPException(404, "Import not found")
    return _batch_view(b, _names(db, [b.created_by]), full=True)


@router.get("/batches/{batch_id}/credentials.xlsx")
def credentials(batch_id: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    """The temporary passwords, once: the sheet is wiped as it is downloaded."""
    if hr_role(current_user) == "auditor":
        raise HTTPException(403, "An auditor can't download the login sheet")
    b = db.query(ImportBatch).filter(ImportBatch.id == batch_id).with_for_update().first()
    if not _mine(db, current_user, b):
        raise HTTPException(404, "Import not found")
    if b.credentials is None:
        when = f" on {b.credentials_downloaded_at:%d %b %Y %H:%M} UTC" if b.credentials_downloaded_at else ""
        raise HTTPException(410, f"The login sheet was already downloaded{when}. "
                                 "Reset a person's password on their Employees page if they lost it.")
    rows = json.loads(secretbox.open_(b.credentials) or "[]")
    b.credentials, b.credentials_downloaded_at = None, datetime.utcnow()
    db.commit()
    log_action(db, "import_credentials_downloaded", current_user.id, {"batch": b.id, "accounts": len(rows)},
               request=request, resource_type="import", resource_id=b.id)
    return Response(bulk_import.credentials_sheet(rows), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Logins_import_{b.id}.xlsx"',
                             "Cache-Control": "no-store"})


@router.post("/faces", status_code=202)
async def faces(request: Request, file: UploadFile = File(...), replace: bool = Form(False),
                db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    data = await _read(file, bulk_import.MAX_ZIP_BYTES)
    try:
        groups = bulk_import.zip_photos(data)
    except bulk_import.ImportError_ as e:
        raise HTTPException(400, str(e))
    b = ImportBatch(kind="faces", file_name=(file.filename or "")[:200], status="running", progress_done=0,
                    progress_total=len(groups), created_by=current_user.id, entity_id=_batch_entity(db))
    db.add(b)
    db.commit()
    log_action(db, "import_faces_started", current_user.id, {"batch": b.id, "people": len(groups), "replace": replace},
               request=request, resource_type="import", resource_id=b.id)
    threading.Thread(target=bulk_import.run_face_batch, args=(b.id, groups, replace), daemon=True).start()
    return {"batch_id": b.id, "people": len(groups)}


@router.get("/{kind}/template.xlsx")
def template(kind: str, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    _kind(kind)
    return Response(bulk_import.template(kind, bulk_import.custom_columns(db, kind)), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Import_{kind}.xlsx"'})


@router.post("/{kind}/check")
async def check(kind: str, file: UploadFile = File(...), db: Session = Depends(get_db),
                _: Employee = Depends(require_admin)):
    _kind(kind)
    data = await _read(file, bulk_import.MAX_FILE_BYTES)
    return _plan(db, kind, file, data).view(file.filename or "")


_PAY_KEYS = ("monthly_salary", "pay_rate", "pay_basis", "agency", "statutory")


def _guard_import(db: Session, kind: str, plan, user: Employee, request: Request) -> None:
    """Stage 3: an import may do only what its maker may do by hand: pay, bank and statutory columns,
    loans and allowances need pay access; changing an HR account's role or sign-in email needs full Group HR."""
    if kind in ("loans", "allowances", "ytd", "ytd_jm"):    # 28 P, §83: the year so far is pay data
        ensure_hr_area(user, "pay", db, request)
    if kind != "employees":
        return
    for _n, action, d in plan.items:
        if any(d.get(k) not in (None, "", {}) for k in _PAY_KEYS):
            ensure_hr_area(user, "pay", db, request)
        e = d.get("existing") if action == "update" else None
        if e is not None and e.role == "admin" and e.id != user.id and (
                (d.get("role") and d["role"] != "admin")
                or (d.get("email") and d["email"].lower() != (e.email or "").lower())):
            ensure_may_manage_hr_access(user, db, request, reason="hr_account_import")


@router.post("/{kind}")
async def run_import(kind: str, request: Request, file: UploadFile = File(...),
                     mode: Literal["valid_only", "all_or_nothing"] = Form("valid_only"),
                     db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    _kind(kind)
    data = await _read(file, bulk_import.MAX_FILE_BYTES)
    plan = _plan(db, kind, file, data)
    view = plan.view(file.filename or "")
    if plan.errors and mode == "all_or_nothing":
        raise HTTPException(400, {"message": f"{view['error_rows']} row(s) have errors: nothing was imported", **view})
    if not plan.items:
        raise HTTPException(400, {"message": "No row can be imported", **view})
    _guard_import(db, kind, plan, current_user, request)
    try:
        result = bulk_import.apply(db, plan, current_user.id)
        b = ImportBatch(kind=kind, file_name=(file.filename or "")[:200], status="done", mode=mode,
                        created_count=result["created"], updated_count=result["updated"],
                        skipped_count=len(plan.error_rows), errors=view["errors"], created_by=current_user.id,
                        entity_id=_batch_entity(db),
                        finished_at=datetime.utcnow(),
                        credentials=secretbox.seal(json.dumps(result["credentials"])) if result["credentials"] else None)
        db.add(b)
        db.commit()
    except Exception:
        db.rollback()
        raise
    if kind == "employees" and result.get("new_ids"):          # Phase 8 B: to the client's webhooks
        from app.services import webhooks
        for e in db.query(Employee).filter(Employee.id.in_(result["new_ids"])):
            webhooks.emit(db, "employee.created", webhooks.employee_data(e))
    if kind == "employees" and result.get("updated_ids"):
        from app.services import webhooks
        for e in db.query(Employee).filter(Employee.id.in_(result["updated_ids"])):
            webhooks.emit(db, "employee.updated", webhooks.employee_data(e))
    log_action(db, "bulk_import", current_user.id,
               {"kind": kind, "file": file.filename, "created": result["created"], "updated": result["updated"],
                "skipped": len(plan.error_rows), "batch": b.id}, request=request, resource_type="import",
               resource_id=b.id)
    for c in result.get("changes") or []:
        log_action(db, "employee_updated", current_user.id,
                   {"name": c["name"], "changes": c["changes"], "import_batch": b.id},
                   request=request, resource_type="employee", resource_id=c["id"])
    return {"batch_id": b.id, "created": result["created"], "updated": result["updated"],
            "skipped": len(plan.error_rows), "errors": view["errors"], "credentials": bool(result["credentials"])}
