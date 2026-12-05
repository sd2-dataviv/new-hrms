"""Roadmap 28 P, part 1: the journal pushed to Zoho Books, QuickBooks Online and Tally Prime (fakes of each): the
sign-in URL and its return (state checked, tokens sealed, QuickBooks' realmId), the token refreshed when old, the
chart of accounts, the ledger map (missing ledgers refused), the journal posted balanced, the same month refused,
changed figures replacing the old journal (Zoho delete, QuickBooks delete with its SyncToken), Tally's answer
(created / LINEERROR / posted already), the routes (full HR sets up, pay HR posts).

    pytest tests/test_accounting_apps.py -v
"""
import json
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.payee  # noqa: F401
from app.models.integrations import Connector, ConnectorRun
from app.services import accounting_apps as svc
from app.services import location_service, secretbox
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


class Resp:
    def __init__(self, status, body=None, text=None):
        self.status_code, self._body, self.text = status, body, text if text is not None else json.dumps(body or {})

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class Fake:
    calls: list = []
    tally_answer = "<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS><LASTVCHID>77</LASTVCHID></RESPONSE>"

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, **k):
        return self.request("POST", url, **k)

    def request(self, method, url, params=None, json=None, data=None, content=None, headers=None, **k):
        Fake.calls.append({"method": method, "url": url, "params": params or {}, "json": json, "data": data,
                           "content": content, "headers": headers or {}})
        if "oauth/v2/token" in url:
            return Resp(200, {"access_token": "zoho-at", "refresh_token": "zoho-rt", "expires_in": 3600,
                              "api_domain": "https://www.zohoapis.in"})
        if "tokens/bearer" in url:
            return Resp(200, {"access_token": "qbo-at", "refresh_token": f"qbo-rt-{len(Fake.calls)}", "expires_in": 3600,
                              "x_refresh_token_expires_in": 8640000})
        if url.endswith("/chartofaccounts"):
            return Resp(200, {"code": 0, "chartofaccounts": [{"account_id": "460000001", "account_name": "Contract labour",
                                                               "account_type": "expense", "is_active": True}]})
        if url.endswith("/journals") and method == "POST":
            return Resp(201, {"code": 0, "message": "The journal entry has been created.",
                              "journal": {"journal_id": f"Z{len(Fake.calls)}"}})
        if "/journals/" in url and method == "DELETE":
            return Resp(200, {"code": 0, "message": "The selected journal entry has been deleted."})
        if url.endswith("/query"):
            return Resp(200, {"QueryResponse": {"Account": [{"Id": "84", "Name": "Payroll Expenses", "AccountType": "Expense",
                                                             "Active": True}]}})
        if url.endswith("/journalentry"):
            if (params or {}).get("operation") == "delete":
                return Resp(200, {"JournalEntry": {"status": "Deleted", "Id": json["Id"]}})
            return Resp(200, {"JournalEntry": {"Id": f"Q{len(Fake.calls)}", "SyncToken": "3"}})
        if ":9000" in url:
            return Resp(200, None, text=Fake.tally_answer)
        return Resp(404, {})


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    Fake.calls = []
    Fake.tally_answer = "<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS><LASTVCHID>77</LASTVCHID></RESPONSE>"
    monkeypatch.setattr(svc, "client_factory", Fake)
    from app.core.config import settings
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", "https://hr.example", raising=False)
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def month_with_a_bill(db, amount=40_000.0, number="B1"):
    from test_payees import bill, payee, two
    from test_statutory_dues import company
    ent = db.query(__import__("app.models.org", fromlist=["LegalEntity"]).LegalEntity).first() or company(db)
    maker, checker = two(db) if not db.query(Connector).first() and number == "B1" else (
        make_employee(db, f"M{number}", role="admin"), make_employee(db, f"C{number}", role="admin"))
    p = payee(db, maker, name=f"Payee {number}", pan=None if number != "B1" else "ABCPS1234K")
    bill(db, maker, checker, p, amount, date(2026, 10, 5), number=number)
    return ent, maker


def mapped(db, c):
    from app.services import accounting
    svc.save_map(db, c, {k: {"id": f"ACC-{k}", "name": k} for k in accounting.DEFAULT_LEDGERS})


def test_zoho_books_sign_in_map_post_and_replace(db):
    ent, hr = month_with_a_bill(db)
    with pytest.raises(HTTPException):
        svc.save(db, hr, {"kind": "zoho_books", "data_centre": "in"})              # no client id / secret
    c = svc.save(db, hr, {"kind": "zoho_books", "data_centre": "in", "client_id": "1000.ABC", "client_secret": "s3",
                          "organization_id": "60012345", "entity_id": ent.id})
    assert c.client_secret_sealed != "s3" and secretbox.open_(c.client_secret_sealed) == "s3"
    url = svc.authorize_url(c)
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://accounts.zoho.in/oauth/v2/auth") and "ZohoBooks.accountants.CREATE" in q["scope"][0]
    assert q["redirect_uri"][0] == "https://hr.example/api/public/apps/callback" and q["access_type"][0] == "offline"
    with pytest.raises(HTTPException):
        svc.finish(db, "forged", "code")
    svc.finish(db, q["state"][0], "the-code", accounts_server="https://accounts.zoho.in")
    assert c.status == "connected" and secretbox.open_(c.refresh_token_sealed) == "zoho-rt"
    assert svc.accounts(db, c)[0]["name"] == "Contract labour"
    get = next(x for x in Fake.calls if x["url"].endswith("/chartofaccounts"))
    assert get["headers"]["Authorization"] == "Zoho-oauthtoken zoho-at" and get["params"]["organization_id"] == "60012345"
    with pytest.raises(HTTPException) as e:
        svc.post_month(db, hr, c, ent, 2026, 10)
    assert "Map these ledgers" in e.value.detail
    mapped(db, c)
    run = svc.post_month(db, hr, c, ent, 2026, 10)
    body = next(x for x in Fake.calls if x["url"].endswith("/journals"))["json"]
    dr = sum(l["amount"] for l in body["line_items"] if l["debit_or_credit"] == "debit")
    cr = sum(l["amount"] for l in body["line_items"] if l["debit_or_credit"] == "credit")
    assert round(dr, 2) == round(cr, 2) == 40_000 and body["journal_date"] == "2026-10-31"
    assert body["reference_number"] == f"PAY-2026-10-{ent.id}" and run.status == "posted" and run.their_ref.startswith("Z")
    with pytest.raises(HTTPException) as e:                                        # the same month again
        svc.post_month(db, hr, c, ent, 2026, 10)
    assert "posted already" in e.value.detail
    month_with_a_bill(db, 10_000.0, "B2")                                         # the month changed
    first = run.their_ref
    run2 = svc.post_month(db, hr, c, ent, 2026, 10)
    assert any(x["method"] == "DELETE" and x["url"].endswith(f"/journals/{first}") for x in Fake.calls)
    assert db.get(ConnectorRun, run.id).status == "replaced" and run2.status == "posted"
    c.access_expires_at = datetime.utcnow() - timedelta(minutes=1)                # an old token: refreshed
    db.commit()
    n = len([x for x in Fake.calls if "oauth/v2/token" in x["url"]])
    svc.accounts(db, c)
    refresh = [x for x in Fake.calls if "oauth/v2/token" in x["url"]][n:]
    assert refresh and refresh[0]["params"]["grant_type"] == "refresh_token" and "redirect_uri" not in refresh[0]["params"]


def test_quickbooks_realm_post_and_delete_with_sync_token(db):
    ent, hr = month_with_a_bill(db)
    c = svc.save(db, hr, {"kind": "quickbooks", "client_id": "ABq", "client_secret": "sec", "sandbox": True})
    q = parse_qs(urlparse(svc.authorize_url(c)).query)
    with pytest.raises(HTTPException):
        svc.finish(db, q["state"][0], "code")                                     # no realmId
    q = parse_qs(urlparse(svc.authorize_url(c)).query)
    svc.finish(db, q["state"][0], "code", realm_id="9130355")
    tok = next(x for x in Fake.calls if "tokens/bearer" in x["url"])
    assert tok["headers"]["Authorization"].startswith("Basic ") and tok["data"]["grant_type"] == "authorization_code"
    assert c.settings["realm_id"] == "9130355" and c.refresh_expires_at is not None
    assert svc.accounts(db, c)[0]["id"] == "84"
    mapped(db, c)
    run = svc.post_month(db, hr, c, ent, 2026, 10)
    post = next(x for x in Fake.calls if x["url"].endswith("/journalentry"))
    assert post["url"].startswith("https://sandbox-quickbooks.api.intuit.com/v3/company/9130355/")
    assert post["params"]["minorversion"] == 75 and post["json"]["GlobalTaxCalculation"] == "NotApplicable"
    lines = post["json"]["Line"]
    assert all(l["DetailType"] == "JournalEntryLineDetail" and l["Amount"] > 0 for l in lines)
    assert round(sum(l["Amount"] for l in lines if l["JournalEntryLineDetail"]["PostingType"] == "Debit"), 2) == \
        round(sum(l["Amount"] for l in lines if l["JournalEntryLineDetail"]["PostingType"] == "Credit"), 2)
    assert run.their_token == "3"
    svc.post_month(db, hr, c, ent, 2026, 10, again=True)
    dele = next(x for x in Fake.calls if x["params"].get("operation") == "delete")
    assert dele["json"] == {"Id": run.their_ref, "SyncToken": "3"}


def test_tally_push_answers(db):
    ent, hr = month_with_a_bill(db)
    with pytest.raises(HTTPException):
        svc.save(db, hr, {"kind": "tally", "tally_url": "ftp://x", "tally_company": "ABC"})
    c = svc.save(db, hr, {"kind": "tally", "tally_url": "http://192.168.1.20:9000", "tally_company": "ABC Industries"})
    run = svc.post_month(db, hr, c, ent, 2026, 10)
    xml = next(x for x in Fake.calls if ":9000" in x["url"])["content"].decode()
    assert "<SVCURRENTCOMPANY>ABC Industries</SVCURRENTCOMPANY>" in xml and 'VCHTYPE="Journal"' in xml
    assert run.their_ref == "Tally voucher 77"
    with pytest.raises(HTTPException) as e:                                        # posted already: delete it in Tally
        svc.post_month(db, hr, c, ent, 2026, 10)
    assert "posted" in e.value.detail
    Fake.tally_answer = "<RESPONSE><LINEERROR>Ledger 'Input GST' does not exist!</LINEERROR><ERRORS>1</ERRORS></RESPONSE>"
    with pytest.raises(HTTPException) as e:
        svc.post_month(db, hr, c, ent, 2026, 10, again=True)
    assert "Input GST" in e.value.detail
    assert db.query(ConnectorRun).filter_by(status="error").one().error.startswith("Tally refused it")


def test_routes_full_hr_sets_up_pay_hr_posts(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import accounting_apps as routes
    ent, hr = month_with_a_bill(db)
    payroll = make_employee(db, "Pay", role="admin")
    payroll.hr_role = "payroll"
    db.commit()
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    api.include_router(routes.public, prefix="/api")
    who = {"u": payroll}
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    cl = TestClient(api)
    body = {"kind": "tally", "tally_url": "http://10.0.0.5:9000", "tally_company": "ABC"}
    assert cl.post("/api/integrations/apps", json=body).status_code == 403            # payroll can't set it up
    who["u"] = hr
    aid = cl.post("/api/integrations/apps", json=body).json()["id"]
    who["u"] = payroll
    r = cl.post(f"/api/integrations/apps/{aid}/post", json={"entity_id": ent.id, "year": 2026, "month": 10})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "posted" and cl.get(f"/api/integrations/apps/{aid}/runs").json()[0]["their_ref"]
    bad = cl.get("/api/public/apps/callback", params={"state": "x", "code": "y"}, follow_redirects=False)
    assert bad.status_code == 303 and "connected=0" in bad.headers["location"]
