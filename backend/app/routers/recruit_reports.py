"""Roadmap 29 G: funnel, time to hire, sources, cost per hire, interviewer load, offer acceptance (HR only).

  GET /api/recruit/reports/{funnel|time-to-hire|sources|cost|interviewers|offers}
      ?vacancy_id=&entity_id=&from=&to=&format=json|csv
"""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.models.employee import Employee
from app.services import org_scope
from app.services import recruit_reports as svc

router = APIRouter(prefix="/recruit/reports", tags=["Hiring reports"])


def _run(name: str, db: Session, vacancy_id, entity_id, frm, to, fmt):
    if frm and to and frm > to:
        raise HTTPException(422, [{"loc": ["query", "from"], "msg": "From is after To", "type": "value_error"}])
    if entity_id is not None:
        seen = org_scope.visible_entity_ids(db)
        if seen is not None and entity_id not in seen:
            raise HTTPException(403, "That company is outside the ones you manage.")
    out = svc.REPORTS[name](db, vacancy_id=vacancy_id, entity_id=entity_id, frm=frm, to=to)
    if fmt == "csv":
        return Response(svc.csv_of(out["rows"], name).encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="hiring-{name}.csv"'})
    return {"report": name, "filters": {"vacancy_id": vacancy_id, "entity_id": entity_id,
                                        "from": frm.isoformat() if frm else None, "to": to.isoformat() if to else None},
            **out}


def _endpoint(name: str):
    def report(vacancy_id: Optional[int] = None, entity_id: Optional[int] = None,
               frm: Optional[date] = Query(None, alias="from"), to: Optional[date] = None,
               format: Literal["json", "csv"] = "json", db: Session = Depends(get_db),
               user: Employee = Depends(require_admin)):
        return _run(name, db, vacancy_id, entity_id, frm, to, format)
    report.__name__ = "report_" + name.replace("-", "_")
    report.__doc__ = (svc.REPORTS[name].__doc__ or name).strip().splitlines()[0]
    return report


for _name in svc.REPORTS:
    router.add_api_route(f"/{_name}", _endpoint(_name), methods=["GET"], name=f"hiring_report_{_name}")
