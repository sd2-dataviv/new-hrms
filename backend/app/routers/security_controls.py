"""Roadmap 35 B: the security controls dashboard and the ISMS registers. Logic in services/controls.py and
services/sec_registers.py. Group HR edits; the auditor HR role reads."""
import csv
import io
from datetime import date, timedelta
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.services import controls
from app.services import sec_registers as reg
from app.services.audit_service import log_action

router = APIRouter(prefix="/security-controls", tags=["Security controls"])
Kind = Literal["vendors", "risks", "actions", "reviews"]


class AttestIn(BaseModel):
    note: str = Field(..., min_length=5, max_length=500)


@router.get("")
def dashboard(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return controls.view(db, current_user)


@router.post("/snapshot")
def snapshot_now(request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    """Seal finished audit days and record today's snapshot now (the nightly job does the same)."""
    controls.ensure_edit(db, current_user)
    sealed = controls.digest_days(db)
    s = controls.snapshot(db)
    log_action(db, "controls_snapshot", current_user.id, {"day": s.day.isoformat(), "sealed_days": sealed},
               request=request, resource_type="control_snapshot", resource_id=s.id)
    return {"day": s.day.isoformat(), "sealed_days": sealed, "hash": s.hash}


@router.get("/verify")
def verify(request: Request, full: bool = False, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    controls.ensure_view(db, current_user)
    a = controls.verify_audit(db) if full else controls.quick_verify_audit(db)
    s = controls.verify_snapshots(db)
    log_action(db, "controls_verified", current_user.id, {"audit": a["intact"], "snapshots": s["intact"]},
               request=request, resource_type="control_snapshot")
    return {"audit_chain": a, "snapshot_chain": s}


@router.get("/audit-chain")
def audit_chain_status(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """§78 H: the audit row hash chain: its head, where it began, the last check, the trims."""
    from app.services import audit_chain
    controls.ensure_view(db, current_user)
    return audit_chain.status(db)


@router.get("/audit-chain/verify")
def audit_chain_verify(request: Request, full: bool = False, db: Session = Depends(get_db),
                       current_user: Employee = Depends(get_current_user)):
    """§78 H: Verify Now (since the last check; `full`: every row). A GET, so the auditor may run it too."""
    from app.services import audit_chain
    controls.ensure_view(db, current_user)
    r = audit_chain.check(db, full)
    log_action(db, "audit_chain_verified", current_user.id,
               {"ok": r["ok"], "full": r["full"], "checked": r["checked"], "bad": (r["bad"] or {}).get("id")},
               request=request, resource_type="control_snapshot")
    return audit_chain.status(db)


@router.post("/attest/{key}")
def attest(key: str, body: AttestIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    a = controls.attest(db, current_user, key, body.note)
    log_action(db, "control_attested", current_user.id, {"key": key, "valid_until": a.valid_until.isoformat()},
               request=request, resource_type="control_attestation", resource_id=a.id)
    return {"key": key, "at": controls._iso(a.confirmed_at), "until": a.valid_until.isoformat(), "note": a.note}


@router.get("/record.csv")
def record_csv(request: Request, start: Optional[date] = None, end: Optional[date] = None,
               db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """The daily record: one row per day per check, with the day's chain hash."""
    controls.ensure_view(db, current_user)
    end = end or date.today()
    start = start or end - timedelta(days=90)
    if start > end or (end - start).days > 400:
        raise HTTPException(422, "Pick up to 400 days")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["day", "check", "status", "value", "day_hash"])
    w.writerows(controls.export_rows(db, start, end))
    log_action(db, "controls_record_exported", current_user.id, {"start": start.isoformat(), "end": end.isoformat()},
               request=request, resource_type="control_snapshot")
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="controls-{start:%Y%m%d}-{end:%Y%m%d}.csv"',
                             "Cache-Control": "no-store"})


@router.get("/starter-pack")
def starter_status(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    controls.ensure_view(db, current_user)
    from app.services import security_pack
    return security_pack.status(db)


@router.post("/starter-pack")
def starter_install(request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """The 12 security policies (drafts), the yearly awareness course and the starter risk register."""
    from app.services import security_pack
    out = security_pack.install(db, current_user)
    log_action(db, "security_pack_added", current_user.id, out, request=request, resource_type="security_pack")
    return out


# ─────────────────────────────────────────────────────────────── registers

@router.get("/registers/{kind}")
def list_register(kind: Kind, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return {"rows": reg.listing(db, current_user, kind), "can_edit": controls.can_edit(db, current_user)}


@router.post("/registers/{kind}", status_code=201)
def add(kind: Kind, body: dict[str, Any], request: Request, db: Session = Depends(get_db),
        current_user: Employee = Depends(get_current_user)):
    row = reg.save(db, current_user, kind, body)
    log_action(db, f"sec_{kind[:-1]}_added", current_user.id, {"id": row.id}, request=request,
               resource_type=f"sec_{kind[:-1]}", resource_id=row.id)
    return reg.view(db, kind, row, reg._who(db, [row.owner_id] if hasattr(row, "owner_id") else []))


@router.patch("/registers/{kind}/{rid}")
def change(kind: Kind, rid: int, body: dict[str, Any], request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    row = reg.save(db, current_user, kind, body, reg.get(db, kind, rid))
    log_action(db, f"sec_{kind[:-1]}_changed", current_user.id, {"id": row.id, "fields": sorted(body)[:20]},
               request=request, resource_type=f"sec_{kind[:-1]}", resource_id=row.id)
    return reg.view(db, kind, row, reg._who(db, [getattr(row, f, None) for f in
                                                 ("owner_id", "accepted_by", "closed_by", "created_by")]))


@router.post("/registers/{kind}/{rid}/file")
async def upload(kind: Literal["vendors", "reviews"], rid: int, request: Request, file: UploadFile = File(...),
                 db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    controls.ensure_edit(db, current_user)
    data = await file.read(reg.MAX_FILE + 1)
    row = reg.attach(db, current_user, kind, reg.get(db, kind, rid), file.filename or "file", data)
    log_action(db, f"sec_{kind[:-1]}_file", current_user.id, {"id": row.id, "name": row.file_name, "bytes": len(data)},
               request=request, resource_type=f"sec_{kind[:-1]}", resource_id=row.id)
    return {"file": row.file_name}


@router.get("/registers/{kind}/{rid}/file")
def download(kind: Literal["vendors", "reviews"], rid: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    controls.ensure_view(db, current_user)
    row = reg.get(db, kind, rid)
    path = reg.file_path(row)
    log_action(db, f"sec_{kind[:-1]}_file_opened", current_user.id, {"id": row.id}, request=request,
               resource_type=f"sec_{kind[:-1]}", resource_id=row.id)
    from app.services import filestore
    return filestore.send(path, filename=row.file_name)


@router.post("/registers/risks/import")
async def import_risks(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                       current_user: Employee = Depends(get_current_user)):
    controls.ensure_edit(db, current_user)
    data = await file.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(413, "Up to 2 MB")
    out = reg.import_risks(db, current_user, data)
    log_action(db, "sec_risks_imported", current_user.id, {k: out[k] for k in ("added", "changed")} |
               {"errors": len(out["errors"])}, request=request, resource_type="sec_risk")
    return out
