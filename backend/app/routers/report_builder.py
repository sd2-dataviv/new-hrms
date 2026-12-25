"""
Phase 17 D: the report builder (services/report_builder.py has the catalogue, the rules and the runs).

  GET    /report-builder/catalogue               datasets, their fields (type, sensitive, filters), limits (HR)
  GET    /report-builder/templates               the ready-made reports to start from (HR)
  POST   /report-builder/preview                 {definition} (HR) or {report_id} (anyone it is shared with):
                                                 the first 50 rows and the total
  POST   /report-builder/run                     the same + {format: xlsx / csv}: the whole file (logged, audited)
  GET    /report-builder/reports                 mine and shared with me
  POST   /report-builder/reports                 save {name, description, definition, template_key} (HR, not auditors)
  GET    /report-builder/reports/{id}
  PUT    /report-builder/reports/{id}            the owner changes it
  DELETE /report-builder/reports/{id}
  PUT    /report-builder/reports/{id}/share      {employee_ids, all_hr}
  PUT    /report-builder/reports/{id}/schedule   {frequency none/daily/weekly/monthly, time, recipients, format}
  GET    /report-builder/share-targets           HR users and managers to share with
  GET    /report-builder/runs?report_id          the run log
  GET    /report-builder/runs/{id}/download      a scheduled run's file again
  35 A:
  GET    /report-builder/library                 ready-made reports, report pages, pay checks, favourites (HR)
  POST   /report-builder/favourites/{key}        DELETE too
  POST   /report-builder/reports/{id}/pin        on my dashboard (DELETE too); GET /report-builder/pins
  GET    /report-builder/builtin/{key}/components  the pay lines for a statement {from, to}
  POST   /report-builder/builtin/{key}/preview   {params}; /builtin/{key}/run {params, format}: the file
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.models.report_builder import ReportBuilderRun
from app.services import location_service
from app.services import report_builder as svc
from app.services import report_home, report_reconcile
from app.services.audit_service import log_action

router = APIRouter(prefix="/report-builder", tags=["Report builder"])


class RunIn(BaseModel):
    definition: Optional[dict] = None
    report_id: Optional[int] = None
    name: Optional[str] = Field(None, max_length=120)


class ExportIn(RunIn):
    format: Literal["xlsx", "csv", "pdf"] = "xlsx"


class ReportIn(BaseModel):
    name: str = Field(..., max_length=200)
    description: Optional[str] = Field(None, max_length=1000)
    definition: dict
    template_key: Optional[str] = Field(None, max_length=40)


class ReportUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = Field(None, max_length=1000)
    definition: Optional[dict] = None


class ShareIn(BaseModel):
    employee_ids: list = []
    all_hr: bool = False


class ScheduleIn(BaseModel):
    frequency: Literal["none", "daily", "weekly", "monthly"]
    time: Optional[str] = Field(None, max_length=5)
    recipients: list = []
    recipient_ids: list = []
    format: Literal["xlsx", "csv", "pdf"] = "xlsx"


def _hr(user: Employee) -> None:
    if not svc.can_run_any(user):
        raise HTTPException(403, "Only HR builds reports. A manager can run a report HR has shared with them.")


def _what(db: Session, user: Employee, body: RunIn):
    """(the definition to run, the saved report or None, whether it is the saved report as it is)."""
    report = svc.get_report(db, user, body.report_id) if body.report_id is not None else None
    if body.definition is not None:
        if not svc.can_run_any(user):
            raise HTTPException(403, "Only HR changes a report: run it as it was saved.")
        return body.definition, report, False
    if report is None:
        raise svc._err(["definition"], "The report definition is missing")
    return report.definition, report, True


def _today():
    return location_service.now_in(location_service.FALLBACK_TIMEZONE).date()


@router.get("/catalogue")
def catalogue(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _hr(user)
    return svc.catalogue_view(db, user)


@router.get("/templates")
def templates(user: Employee = Depends(get_current_user)):
    _hr(user)
    return svc.templates_view(user)


@router.post("/preview")
def preview(body: RunIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    definition, report, as_saved = _what(db, user, body)
    res = svc.execute(db, user, definition, report=report, preview=True, today=_today())
    ids = svc.mask_ids_on_screen(res, definition)          # §66 phase 6
    if as_saved:      # a saved report opened (by someone it is shared with, or its owner): a run
        svc.log_run(db, viewer_id=user.id, report=report, dataset=res.dataset, fmt="view", res=res)
    return {**svc.result_view(res, preview=True), "masked_ids": ids}


@router.post("/run")
def run(body: ExportIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    definition, report, _ = _what(db, user, body)
    today = _today()
    res = svc.execute(db, user, definition, report=report, today=today)
    hidden_ids = svc.mask_ids_on_screen(res, definition, db, user)
    name = (report.name if report else (body.name or "").strip()) or "Report"
    content, filename, media = svc.to_file(res, body.format, name, definition, today)
    r = svc.log_run(db, viewer_id=user.id, report=report, dataset=res.dataset, fmt=body.format, res=res,
                    filename=filename, name=name)
    log_action(db, "report_builder_export", user.id,
               {"report_id": report.id if report else None, "name": name, "dataset": res.dataset,
                "format": body.format, "rows": res.total, "capped": res.capped, "masked": res.masked,
                "id_columns": [res.columns[i].key for i, _ in svc.id_columns(res, definition)
                               if res.columns[i].key not in res.masked and res.columns[i].key not in hidden_ids],
                "team_only": not svc.can_run_any(user)},
               request=request, resource_type="report_builder_run", resource_id=r.id)
    return Response(content, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Report-Rows": str(res.total), "X-Report-Capped": "1" if res.capped else "0",
        "Access-Control-Expose-Headers": "Content-Disposition, X-Report-Rows, X-Report-Capped"})


@router.get("/reports")
def list_reports(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    rows = [svc.report_view(db, r, user) for r in svc.visible_reports(db, user)]
    return {"mine": [r for r in rows if r["mine"]], "shared": [r for r in rows if not r["mine"]],
            "can_build": svc.can_build(user), "can_run": svc.can_run_any(user)}


@router.post("/reports", status_code=201)
def create(body: ReportIn, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    r = svc.create_report(db, user, name=body.name, description=body.description, definition=body.definition,
                          template_key=body.template_key)
    log_action(db, "report_builder_saved", user.id, {"name": r.name, "dataset": r.definition["dataset"]},
               request=request, resource_type="saved_report", resource_id=r.id)
    return svc.report_view(db, r, user)


@router.get("/reports/{report_id}")
def get_one(report_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    r = svc.get_report(db, user, report_id)
    out = svc.report_view(db, r, user)
    try:
        out["summary"] = svc.describe(svc.validate(r.definition))
        out["problem"] = None
    except HTTPException as err:          # a field removed from the catalogue since it was saved
        out["summary"] = None
        out["problem"] = err.detail if isinstance(err.detail, str) else "; ".join(x["msg"] for x in err.detail)
    return out


@router.put("/reports/{report_id}")
def update(report_id: int, body: ReportUpdate, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    r = svc.get_report(db, user, report_id)
    changes = body.model_dump(exclude_unset=True)
    r = svc.update_report(db, user, r, changes)
    log_action(db, "report_builder_updated", user.id, {"name": r.name, "changed": sorted(changes)},
               request=request, resource_type="saved_report", resource_id=r.id)
    return svc.report_view(db, r, user)


@router.delete("/reports/{report_id}", status_code=204)
def delete(report_id: int, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    r = svc.get_report(db, user, report_id)
    name = r.name
    svc.delete_report(db, user, r)
    log_action(db, "report_builder_deleted", user.id, {"name": name}, request=request,
               resource_type="saved_report", resource_id=report_id)
    return Response(status_code=204)


@router.put("/reports/{report_id}/share")
def share(report_id: int, body: ShareIn, request: Request, db: Session = Depends(get_db),
          user: Employee = Depends(get_current_user)):
    r = svc.get_report(db, user, report_id)
    r = svc.share_report(db, user, r, body.employee_ids, body.all_hr)
    log_action(db, "report_builder_shared", user.id, {"name": r.name, "with": r.shared_with, "all_hr": r.share_all_hr},
               request=request, resource_type="saved_report", resource_id=r.id)
    return svc.report_view(db, r, user)


@router.put("/reports/{report_id}/schedule")
def schedule(report_id: int, body: ScheduleIn, request: Request, db: Session = Depends(get_db),
             user: Employee = Depends(get_current_user)):
    r = svc.get_report(db, user, report_id)
    r = svc.schedule_report(db, user, r, frequency=body.frequency, at=body.time, recipients=body.recipients,
                            fmt=body.format, recipient_ids=body.recipient_ids)
    log_action(db, "report_builder_scheduled", user.id,
               {"name": r.name, "frequency": r.schedule, "time": r.schedule_time, "recipients": len(r.recipients or [])},
               request=request, resource_type="saved_report", resource_id=r.id)
    return svc.report_view(db, r, user)


@router.get("/share-targets")
def share_targets(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _hr(user)
    people = (db.query(Employee).filter(Employee.is_active == True, Employee.role.in_(("admin", "manager")),  # noqa: E712
                                        Employee.id != user.id)
              .order_by(Employee.name).limit(500).all())
    return [{"id": p.id, "name": p.name, "role": p.role, "department": p.department, "designation": p.designation}
            for p in people]


@router.get("/runs")
def runs(report_id: Optional[int] = None, limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
         user: Employee = Depends(get_current_user)):
    if report_id is not None:
        svc.get_report(db, user, report_id)
    elif not svc.can_run_any(user):
        raise HTTPException(403, "Only HR sees the run log.")
    return [svc.run_view(db, r) for r in svc.runs_for(db, user, report_id, limit)]


@router.get("/runs/{run_id}/download")
def download(run_id: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    r = db.get(ReportBuilderRun, run_id)
    report = db.get(svc.SavedReport, r.report_id) if r is not None and r.report_id else None
    # the file was made as the report's owner: only they, or Group HR / an auditor with no entity limit, take it again
    if r is None or r.content is None:
        raise HTTPException(404, "File not found")
    if not ((report is not None and report.owner_id == user.id) or r.run_by == user.id):   # 35 A: run as them
        from app.services import org_scope
        if svc.hr_role_of(user) not in ("full", "auditor") or org_scope.compute(db, user) is not None:
            raise HTTPException(404, "File not found")
    log_action(db, "report_builder_downloaded", user.id, {"run_id": r.id, "name": r.name}, request=request,
               resource_type="report_builder_run", resource_id=r.id)
    fn = r.filename or ""
    media = ("text/csv; charset=utf-8" if fn.endswith(".csv") else "application/pdf" if fn.endswith(".pdf")
             else svc.excel.XLSX)
    return Response(r.content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{r.filename or "report.xlsx"}"'})


# ─────────────────────────────────────────────────────────────── 35 A: library, favourites, pins, pay checks

@router.get("/library")
def library(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return report_home.library_view(db, user)


@router.post("/favourites/{key:path}")
def favourite(key: str, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"favourites": sorted(report_home.add_favourite(db, user, key))}


@router.delete("/favourites/{key:path}")
def unfavourite(key: str, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"favourites": sorted(report_home.remove_favourite(db, user, key))}


@router.post("/reports/{report_id}/pin")
def pin(report_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    report_home.pin(db, user, svc.get_report(db, user, report_id))
    return {"pinned": report_home.pinned_ids(db, user)}


@router.delete("/reports/{report_id}/pin")
def unpin(report_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    report_home.unpin(db, user, report_id)
    return {"pinned": report_home.pinned_ids(db, user)}


@router.get("/pins")
def pins(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"pins": report_home.pins_view(db, user, today=_today())}


class BuiltinIn(BaseModel):
    params: dict = {}


class BuiltinExportIn(BuiltinIn):
    format: Literal["xlsx", "csv", "pdf"] = "xlsx"


@router.get("/builtin/{key}/components")
def builtin_components(key: str, from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None,
                       db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if key != "payroll_statement":
        raise HTTPException(404, "No such report.")
    return {"components": report_reconcile.components(db, user, {"from": from_, "to": to}, today=_today())}


@router.post("/builtin/{key}/preview")
def builtin_preview(key: str, body: BuiltinIn, db: Session = Depends(get_db),
                    user: Employee = Depends(get_current_user)):
    res = report_reconcile.run(db, user, key, body.params, preview=True, today=_today())
    view = svc.result_view(res, preview=True)
    view["summary"] = getattr(res, "summary", None)
    return view


@router.post("/builtin/{key}/run")
def builtin_run(key: str, body: BuiltinExportIn, request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    today = _today()
    res = report_reconcile.run(db, user, key, body.params, today=today)
    name = report_reconcile.BUILTINS[key].name
    content, filename, media = svc.to_file(res, body.format, name, None, today,
                                           about=report_reconcile.describe(key, body.params))
    r = svc.log_run(db, viewer_id=user.id, report=None, dataset=res.dataset, fmt=body.format, res=res,
                    filename=filename, name=name)
    log_action(db, "report_builder_export", user.id,
               {"builtin": key, "name": name, "params": body.params, "format": body.format, "rows": res.total,
                "masked": res.masked}, request=request, resource_type="report_builder_run", resource_id=r.id)
    return Response(content, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "X-Report-Rows": str(res.total),
        "Access-Control-Expose-Headers": "Content-Disposition, X-Report-Rows"})
