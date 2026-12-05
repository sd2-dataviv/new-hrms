"""
Phase 17 B: SCIM 2.0 for Microsoft Entra ID, Okta and other identity providers.

Mounted under /api like every router, so the SCIM base URL to give the provider is
    https://<your HR host>/api/scim/v2
with the secret token = an API key with the scope "scim" (Integrations → API keys).

  GET    /scim/v2/ServiceProviderConfig, /ResourceTypes, /Schemas
  GET    /scim/v2/Users?filter=userName eq "a@b.com"&startIndex=1&count=100
  GET    /scim/v2/Users/{id}
  POST   /scim/v2/Users                   create (HR is told)
  PUT    /scim/v2/Users/{id}              replace the attributes sent
  PATCH  /scim/v2/Users/{id}              add / replace / remove (Entra's "False" strings too)
  DELETE /scim/v2/Users/{id}              = deactivate: sign-in blocked, HR told; never an exit

Every answer is application/scim+json; errors are SCIM errors ({schemas: [Error], status, scimType,
detail}), not the app's problem format, so the handlers return their own responses.
"""
import json

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services import scim as svc

router = APIRouter(prefix="/scim/v2", tags=["SCIM 2.0 (identity provider)"])


def _base(request: Request) -> str:
    from app.core.config import settings
    public = (getattr(settings, "PUBLIC_APP_URL", "") or "").strip().rstrip("/")
    if public:
        return f"{public}/api/scim/v2"
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}/api/scim/v2"


def _guard(db: Session, request: Request, work, write: str | None = None):
    """Run `work(key)` after the SCIM token check; any ScimError becomes a SCIM error answer."""
    key = None
    try:
        key = svc.authenticate(db, request)
        return work(key)
    except svc.ScimError as e:
        if key is not None and write and e.status < 500 and e.status != 404:
            svc.audit(db, "scim_write_refused", key, None, {"operation": write, "status": e.status,
                                                            "scim_type": e.scim_type, "detail": e.detail[:200],
                                                            "path": request.url.path}, request, failure=True)
        return e.response()


async def _body(request: Request) -> dict:
    raw = await request.body()
    try:
        data = json.loads(raw or b"{}")
    except (ValueError, UnicodeDecodeError):
        raise svc.ScimError(400, "The body is not valid JSON", "invalidSyntax")
    if not isinstance(data, dict):
        raise svc.ScimError(400, "The body must be a JSON object", "invalidSyntax")
    return data


@router.get("/ServiceProviderConfig")
def service_provider_config(request: Request, db: Session = Depends(get_db)):
    return _guard(db, request, lambda key: svc.respond(svc.service_provider_config(_base(request))))


@router.get("/ResourceTypes")
def resource_types(request: Request, db: Session = Depends(get_db)):
    def work(key):
        items = svc.resource_types(_base(request))
        return svc.respond({"schemas": [svc.LIST], "totalResults": len(items), "startIndex": 1,
                            "itemsPerPage": len(items), "Resources": items})
    return _guard(db, request, work)


@router.get("/ResourceTypes/User")
def resource_type_user(request: Request, db: Session = Depends(get_db)):
    return _guard(db, request, lambda key: svc.respond(svc.resource_types(_base(request))[0]))


@router.get("/Schemas")
def schemas(request: Request, db: Session = Depends(get_db)):
    def work(key):
        items = svc.schemas(_base(request))
        return svc.respond({"schemas": [svc.LIST], "totalResults": len(items), "startIndex": 1,
                            "itemsPerPage": len(items), "Resources": items})
    return _guard(db, request, work)


@router.get("/Schemas/{schema_id}")
def schema(schema_id: str, request: Request, db: Session = Depends(get_db)):
    def work(key):
        found = next((s for s in svc.schemas(_base(request)) if s["id"] == schema_id), None)
        if found is None:
            raise svc.ScimError(404, f"Schema {schema_id} not found")
        return svc.respond(found)
    return _guard(db, request, work)


@router.get("/Users")
def list_users(request: Request, db: Session = Depends(get_db)):
    def work(key):
        qp = request.query_params
        try:
            start = int(qp["startIndex"]) if qp.get("startIndex") else None
            count = int(qp["count"]) if qp.get("count") else None
        except ValueError:
            raise svc.ScimError(400, "startIndex and count are whole numbers", "invalidValue")
        return svc.respond(svc.list_users(db, _base(request), qp.get("filter"), start, count))
    return _guard(db, request, work)


@router.get("/Users/{user_id}")
def get_user(user_id: str, request: Request, db: Session = Depends(get_db)):
    return _guard(db, request, lambda key: svc.respond(svc.to_resource(db, svc.get_employee(db, user_id),
                                                                       _base(request))))


@router.post("/Users")
async def create_user(request: Request, db: Session = Depends(get_db)):
    try:
        body = await _body(request)
    except svc.ScimError as e:
        body = e

    def work(key):
        if isinstance(body, svc.ScimError):
            raise body
        r = svc.create_user(db, key, body, _base(request), request)
        return svc.respond(r, 201, {"Location": r["meta"]["location"]})
    return await run_in_threadpool(_guard, db, request, work, "create")


@router.put("/Users/{user_id}")
async def replace_user(user_id: str, request: Request, db: Session = Depends(get_db)):
    try:
        body = await _body(request)
    except svc.ScimError as e:
        body = e

    def work(key):
        if isinstance(body, svc.ScimError):
            raise body
        emp = svc.get_employee(db, user_id)
        return svc.respond(svc.update_user(db, key, emp, svc.from_resource(body), _base(request), request, "put"))
    return await run_in_threadpool(_guard, db, request, work, "replace")


@router.patch("/Users/{user_id}")
async def patch_user(user_id: str, request: Request, db: Session = Depends(get_db)):
    try:
        body = await _body(request)
    except svc.ScimError as e:
        body = e

    def work(key):
        if isinstance(body, svc.ScimError):
            raise body
        emp = svc.get_employee(db, user_id)
        return svc.respond(svc.update_user(db, key, emp, svc.from_patch(body), _base(request), request, "patch"))
    return await run_in_threadpool(_guard, db, request, work, "patch")


@router.delete("/Users/{user_id}")
def delete_user(user_id: str, request: Request, db: Session = Depends(get_db)):
    def work(key):
        svc.delete_user(db, key, svc.get_employee(db, user_id), request)
        return Response(status_code=204)
    return _guard(db, request, work, "delete")
