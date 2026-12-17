"""48: a document or photo address copied from the browser opens nothing on its own.

    pytest tests/test_file_links_48.py -v
"""
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core import errors
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.services import filestore
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

# Open to anyone by design: the rest of the app needs a sign-in. A link here checks its own token, code or PAN.
OPEN = ("/api/auth/", "/api/sso/", "/api/scim/", "/api/system/auth/", "/api/iclock/", "/iclock/", "/api/public/",
        "/api/cloud/", "/cloud/", "/.well-known/", "/oauth/")
OPEN_EXACT = {"/", "/health", "/api/health", "/api/attendance/detected", "/api/payouts/razorpayx/webhook",
              "/api/field/points/bg", "/api/kiosk/pair"}
OPEN_MESSAGING = ("/api/messaging/whatsapp/", "/api/messaging/sms-report/")


def _calls(dep, out):
    for d in dep.dependencies:
        out.add(getattr(d.call, "__qualname__", type(d.call).__name__))
        _calls(d, out)
    return out


def _routes(items, prefix=""):
    for r in items:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r
        elif hasattr(r, "original_router"):
            ctx = getattr(r, "include_context", None)
            yield from _routes(r.original_router.routes, prefix + (getattr(ctx, "prefix", "") or ""))


def test_every_route_needs_a_sign_in_unless_listed():
    from app.main import app
    found = dict()
    for path, r in _routes(app.routes):
        calls = _calls(r.dependant, set())
        if not calls - {"get_db"}:
            found[path] = r
    assert len(found) > 20                                                      # the walk sees the routes
    loose = sorted(p for p in found if not p.startswith(OPEN + OPEN_MESSAGING) and p not in OPEN_EXACT)
    assert loose == []


def _api(db, *routers):
    api = FastAPI()
    for r in routers:
        api.include_router(r, prefix="/api")
    api.state.limiter = limiter
    errors.install(api)
    api.add_middleware(errors.RequestIdMiddleware)
    api.dependency_overrides[get_db] = lambda: db
    return api


def test_a_copied_photo_address_needs_the_sign_in_and_is_not_kept(db, tmp_path, monkeypatch):
    from app.core.dependencies import get_current_user
    from app.routers import profile
    from app.services import profile_photo
    e = make_employee(db, "Asha")
    p = tmp_path / "a.jpg"
    filestore.write(str(p), b"\xff\xd8photo")
    monkeypatch.setattr(profile_photo, "path", lambda emp: str(p))
    api = _api(db, profile.router)
    url = f"/api/profile/photo/{e.id}?v=1"
    r = TestClient(api).get(url)                                                # pasted in another browser
    assert r.status_code in (401, 403) and b"\xd8photo" not in r.content
    api.dependency_overrides[get_current_user] = lambda: e
    r = TestClient(api).get(url)
    assert r.content == b"\xff\xd8photo" and "no-store" in r.headers["cache-control"]
    assert b"photo" not in p.read_bytes()                                       # encrypted on disk


def test_every_api_answer_says_no_store(db):
    api = _api(db)

    @api.get("/api/plain")
    def plain():
        return {"ok": True}

    assert "no-store" in TestClient(api).get("/api/plain").headers["cache-control"]


def test_the_certificate_link_asks_for_the_pan(db, tmp_path):
    from app.models.dues import TdsCertificate
    from app.models.payee import Payee
    from app.routers import payees
    from app.services import payee_certificates as certs
    hr = make_employee(db, "Hr", role="admin")
    p = Payee(name="Asha Sharma", pan="ABCPS1234K", kind="contractor", payee_type="individual", created_by=hr.id)
    db.add(p)
    db.flush()
    f = tmp_path / "c.pdf"
    filestore.write(str(f), b"%PDF-1.4 secret")
    c = TdsCertificate(payee_id=p.id, quarter=3, tax_year=2026, form="131", file_name="c.pdf", file_path=str(f),
                       sha256="a" * 64, status="published", uploaded_by=hr.id)
    db.add(c)
    db.commit()
    cl = TestClient(_api(db, payees.public))
    url = f"/api/public/payee-certificates/{certs.link_token(c)}"
    r = cl.get(url)
    assert r.status_code == 200 and "Your PAN" in r.text and "secret" not in r.text and "Asha" not in r.text
    bad = cl.post(url, data={"pan": "ABCPS1234X"})
    assert bad.status_code == 403 and "secret" not in bad.text and "not the PAN" in bad.text
    ok = cl.post(url, data={"pan": "abcps1234k"})
    assert ok.content == b"%PDF-1.4 secret" and "no-store" in ok.headers["cache-control"]
    assert cl.get(url[:-3] + "xxx").status_code == 404


def test_another_companys_contractor_files_are_hidden(db, tmp_path):
    from fastapi import HTTPException

    from app.models.agency import Agency
    from app.models.compliance import ContractorChallan
    from app.models.dues import TdsCertificate
    from app.routers import compliance, payees
    from app.services import org_scope
    from test_sweep_money import companies, scoped_hr
    ind, uae, dubai = companies(db)
    hr = make_employee(db, "Hr", role="admin")
    ag = Agency(name="Dubai Manpower")
    db.add(ag)
    db.flush()
    w = make_employee(db, "Worker")
    w.agency_id, w.location_id = ag.id, dubai.id
    f = tmp_path / "x.pdf"
    f.write_bytes(b"%PDF-1.4")
    ch = ContractorChallan(agency_id=ag.id, year=2026, month=10, kind="pf", file_path=str(f), uploaded_by=hr.id)
    cert = TdsCertificate(quarter=3, tax_year=2026, form="131", file_name="c.pdf", file_path=str(f), sha256="b" * 64,
                          status="uploaded", uploaded_by=hr.id, entity_id=uae.id)
    db.add_all([ch, cert])
    db.commit()
    org_scope.apply(db, scoped_hr(db, "IndiaHr", ind))
    for call in (lambda: compliance.challan_file(ch.id, db, hr), lambda: payees.certificate_file(cert.id, db, hr)):
        with pytest.raises(HTTPException) as e:
            call()
        assert e.value.status_code == 404
    assert [r["agency"] for r in compliance.list_challans(2026, 10, db, hr)["rows"]] == []
    assert payees.list_certificates(2026, 3, db, hr)["certificates"] == []
    org_scope.apply(db, hr)
    assert compliance.challan_file(ch.id, db, hr).body == b"%PDF-1.4"
    assert payees.certificate_file(cert.id, db, hr).body == b"%PDF-1.4"
