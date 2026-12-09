"""
Roadmap 28 P, part 1: accounting apps (Integrations → Apps).

Full HR:  GET/POST /integrations/apps   PUT/DELETE /integrations/apps/{id}   POST /integrations/apps/{id}/connect -> {url}
          POST /integrations/apps/{id}/disconnect
Pay HR:   GET /integrations/apps/{id}/accounts   GET/PUT /integrations/apps/{id}/map
          POST /integrations/apps/{id}/post {entity_id, year, month, again?}   GET /integrations/apps/{id}/runs
          34 H, Xero: GET /integrations/apps/{id}/claims?entity_id&year&month   POST /integrations/apps/{id}/claims
The app's sign-in comes back to: GET /public/apps/callback?code&state[&realmId][&accounts-server]
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_full_hr, require_pay_hr
from app.models.employee import Employee
from app.models.integrations import Connector, ConnectorRun
from app.services import accounting_apps as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/integrations/apps", tags=["Accounting apps"])
public = APIRouter(prefix="/public/apps", tags=["Accounting apps"])


class AppIn(BaseModel):
    kind: Optional[str] = None
    name: Optional[str] = Field(None, max_length=100)
    entity_id: Optional[int] = None
    client_id: Optional[str] = Field(None, max_length=200)
    client_secret: Optional[str] = Field(None, max_length=300)
    data_centre: Optional[str] = None
    organization_id: Optional[str] = Field(None, max_length=30)
    sandbox: Optional[bool] = None
    tally_url: Optional[str] = Field(None, max_length=200)
    tally_company: Optional[str] = Field(None, max_length=120)
    tenant_id: Optional[str] = Field(None, max_length=60)


class PostIn(BaseModel):
    entity_id: int
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    again: bool = False


def _seen(db: Session, entity_id) -> bool:
    """Scoped HR: their companies' rows (and the ones for every company)."""
    from app.services.org_scope import visible_entity_ids
    ids = visible_entity_ids(db)
    return ids is None or entity_id is None or entity_id in ids


def _app(db: Session, aid: int) -> Connector:
    c = db.get(Connector, aid)
    if c is None or not _seen(db, c.entity_id):
        raise HTTPException(404, "App not found")
    return c


@router.get("")
def list_apps(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return [svc.view(c) for c in db.query(Connector).order_by(Connector.id) if _seen(db, c.entity_id)]


@router.post("", status_code=201)
def add_app(payload: AppIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_full_hr)):
    c = svc.save(db, current_user, payload.model_dump(exclude_unset=True))
    log_action(db, "accounting_app_added", current_user.id, {"app_id": c.id, "kind": c.kind}, request=request,
               resource_type="integration")
    return svc.view(c)


@router.put("/{aid}")
def edit_app(aid: int, payload: AppIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_full_hr)):
    c = svc.save(db, current_user, payload.model_dump(exclude_unset=True), _app(db, aid))
    log_action(db, "accounting_app_changed", current_user.id, {"app_id": c.id}, request=request,
               resource_type="integration")
    return svc.view(c)


@router.delete("/{aid}", status_code=204)
def delete_app(aid: int, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_full_hr)):
    c = _app(db, aid)
    db.delete(c)
    db.commit()
    log_action(db, "accounting_app_removed", current_user.id, {"app_id": aid}, request=request,
               resource_type="integration")
    return Response(status_code=204)


@router.post("/{aid}/connect")
def connect(aid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_full_hr)):
    c = _app(db, aid)
    log_action(db, "accounting_app_connect_started", current_user.id, {"app_id": c.id}, request=request,
               resource_type="integration")
    return {"url": svc.authorize_url(c), "redirect_uri": svc.redirect_uri()}


@router.post("/{aid}/disconnect")
def disconnect(aid: int, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_full_hr)):
    c = _app(db, aid)
    svc.disconnect(db, c)
    log_action(db, "accounting_app_disconnected", current_user.id, {"app_id": c.id}, request=request,
               resource_type="integration")
    return svc.view(c)


@router.get("/{aid}/accounts")
def their_accounts(aid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.accounts(db, _app(db, aid))


@router.get("/{aid}/map")
def get_map(aid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    from app.services import accounting
    c = _app(db, aid)
    return {"map": svc.get_map(db, c), "ledgers": accounting.ledgers(db), "labels": accounting.LABELS}


@router.put("/{aid}/map")
def put_map(aid: int, payload: dict, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    c = _app(db, aid)
    out = svc.save_map(db, c, payload.get("map") or {})
    log_action(db, "accounting_app_mapped", current_user.id, {"app_id": c.id, "ledgers": len(out)}, request=request,
               resource_type="integration")
    return {"map": out}


@router.post("/{aid}/post")
def post_month(aid: int, payload: PostIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_pay_hr)):
    from app.models.org import LegalEntity
    c = _app(db, aid)
    ent = db.get(LegalEntity, payload.entity_id)
    if ent is None or not _seen(db, ent.id):
        raise HTTPException(404, "Company not found")
    if c.entity_id and c.entity_id != ent.id:
        raise HTTPException(409, "This app is connected for another company")
    run = svc.post_month(db, current_user, c, ent, payload.year, payload.month, payload.again)
    log_action(db, "journal_posted", current_user.id, {"app_id": c.id, "entity": ent.name, "year": payload.year,
                                                       "month": payload.month, "ref": run.their_ref}, request=request,
               resource_type="payroll")
    return svc.run_view(run)


def _entity(db: Session, c: Connector, entity_id: int):
    from app.models.org import LegalEntity
    ent = db.get(LegalEntity, entity_id)
    if ent is None or not _seen(db, ent.id):
        raise HTTPException(404, "Company not found")
    if c.entity_id and c.entity_id != ent.id:
        raise HTTPException(409, "This app is connected for another company")
    return ent


@router.get("/{aid}/claims")
def claims_to_bill(aid: int, entity_id: int, year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12), db: Session = Depends(get_db),
                   _: Employee = Depends(require_pay_hr)):
    c = _app(db, aid)
    ent = _entity(db, c, entity_id)
    return [{"id": x.id, "title": x.title, "employee": x.employee.name, "amount": x.payable, "currency": x.currency}
            for x in svc.claims_to_bill(db, c, ent, year, month)]


@router.post("/{aid}/claims")
def post_claims(aid: int, payload: PostIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    c = _app(db, aid)
    ent = _entity(db, c, payload.entity_id)
    run = svc.post_claims(db, current_user, c, ent, payload.year, payload.month)
    log_action(db, "claims_billed", current_user.id, {"app_id": c.id, "entity": ent.name, "year": payload.year,
                                                      "month": payload.month, "bills": len(run.totals["bills"])},
               request=request, resource_type="payroll")
    return svc.run_view(run)


@router.get("/{aid}/runs")
def runs(aid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    _app(db, aid)
    return [svc.run_view(r) for r in db.query(ConnectorRun).filter(ConnectorRun.connector_id == aid)
            .order_by(ConnectorRun.id.desc()).limit(100) if _seen(db, r.entity_id)]


@public.get("/callback")
def callback(request: Request, state: str = "", code: str = "", db: Session = Depends(get_db)):
    """The accounting app sends the person back here after they allowed the connection."""
    from app.core.config import settings
    q = request.query_params
    base = (settings.PUBLIC_APP_URL or "").rstrip("/")
    if q.get("error") or not code:
        return RedirectResponse(f"{base}/integrations?tab=apps&connected=0", status_code=303)
    try:
        c = svc.finish(db, state, code, q.get("realmId"), q.get("accounts-server"))
    except HTTPException as e:
        from urllib.parse import quote
        return RedirectResponse(f"{base}/integrations?tab=apps&connected=0&why={quote(str(e.detail)[:200])}",
                                status_code=303)
    return RedirectResponse(f"{base}/integrations?tab=apps&connected={c.id}", status_code=303)
