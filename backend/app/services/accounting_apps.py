"""
Roadmap 28 P, part 1: the monthly journal pushed to the accounting app (not downloaded).

  Zoho Books   OAuth 2 (the client's own app: client id / secret), the data centre's accounts server; a manual
               journal (POST /journals, JSON; Authorization "Zoho-oauthtoken"); DELETE to replace it
  QuickBooks   OAuth 2 (Basic client id / secret at the token URL; realmId from the redirect); a JournalEntry
               (minorversion 75); delete with Id + SyncToken; the latest refresh token is always kept
  Xero         34 H: OAuth 2 (Basic client id / secret at identity.xero.com; granular scopes); the organisation
               (tenant) from /connections; a ManualJournal (POSTED; VOIDED to replace it); approved claims paid at
               once as bills (ACCPAY invoices), then left out of the month's journal so they count once
  Tally Prime  the Tally XML (as downloaded today) POSTed to Tally's own port (default 9000) when the server can
               reach it; LINEERROR in the answer = refused

  authorize_url / finish (the redirect) / accounts (their chart) / save_map / post_month / runs
Every token and secret is sealed (secretbox). A month posted again (after a reopen) replaces the old journal at the
other side: never twice.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.integrations import Connector, ConnectorRun, LedgerMap
from app.services import secretbox

KINDS = {"zoho_books": "Zoho Books", "quickbooks": "QuickBooks Online", "xero": "Xero", "tally": "Tally Prime"}
ZOHO_ACCOUNTS = {"in": "https://accounts.zoho.in", "com": "https://accounts.zoho.com", "eu": "https://accounts.zoho.eu",
                 "com.au": "https://accounts.zoho.com.au", "ae": "https://accounts.zoho.ae", "sa": "https://accounts.zoho.sa",
                 "jp": "https://accounts.zoho.jp", "uk": "https://accounts.zoho.uk", "ca": "https://accounts.zohocloud.ca"}
ZOHO_API = {"in": "https://www.zohoapis.in", "com": "https://www.zohoapis.com", "eu": "https://www.zohoapis.eu",
            "com.au": "https://www.zohoapis.com.au", "ae": "https://www.zohoapis.ae", "sa": "https://www.zohoapis.sa",
            "jp": "https://www.zohoapis.jp", "uk": "https://www.zohoapis.uk", "ca": "https://www.zohoapis.ca"}
ZOHO_SCOPES = "ZohoBooks.accountants.CREATE,ZohoBooks.accountants.READ,ZohoBooks.accountants.DELETE,ZohoBooks.settings.READ"
QBO_AUTH = "https://appcenter.intuit.com/connect/oauth2"
QBO_TOKEN = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
QBO_API = {False: "https://quickbooks.api.intuit.com", True: "https://sandbox-quickbooks.api.intuit.com"}
QBO_MINOR = 75
XERO_AUTH = "https://login.xero.com/identity/connect/authorize"
XERO_TOKEN = "https://identity.xero.com/connect/token"
XERO_REVOKE = "https://identity.xero.com/connect/revocation"
XERO_CONNECTIONS = "https://api.xero.com/connections"
XERO_API = "https://api.xero.com/api.xro/2.0"
# granular scopes (apps made from 2 March 2026 get no accounting.transactions)
XERO_SCOPES = "offline_access accounting.settings.read accounting.contacts accounting.invoices accounting.manualjournals"
XERO_REFRESH_DAYS = 60
TIMEOUT = 20.0
client_factory = lambda: httpx.Client(timeout=TIMEOUT, follow_redirects=False)  # noqa: E731  (tests replace it)


class AppError(HTTPException):
    def __init__(self, msg: str, status: int = 502):
        super().__init__(status, msg)


def _err(loc: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", loc], "msg": msg, "type": "value_error"}])


# ─────────────────────────────────────────────────────────────── set-up

def save(db: Session, hr, data: dict, c: Connector | None = None) -> Connector:
    new = c is None
    c = c or Connector(created_by=hr.id, status="draft", settings={})
    kind = data.get("kind", c.kind)
    if kind not in KINDS:
        raise _err("kind", "Zoho Books, QuickBooks Online, Xero or Tally Prime")
    if not new and kind != c.kind:
        raise _err("kind", "Make a new connection for another app")
    c.kind = kind
    if "entity_id" in data or new:
        c.entity_id = data.get("entity_id") or None
    s = dict(c.settings or {})
    if kind == "zoho_books":
        dc = data.get("data_centre", s.get("data_centre") or "in")
        if dc not in ZOHO_ACCOUNTS:
            raise _err("data_centre", "The data centre of your Zoho account (India: in, US: com, UAE: ae, ...)")
        s["data_centre"] = dc
        if data.get("organization_id") is not None:
            s["organization_id"] = re.sub(r"\D", "", str(data["organization_id"]))[:20] or None
    elif kind == "quickbooks":
        if "sandbox" in data:
            s["sandbox"] = bool(data["sandbox"])
    elif kind == "xero":
        if data.get("tenant_id"):
            pick = next((t for t in s.get("tenants") or [] if t["id"] == data["tenant_id"]), None)
            if pick is None:
                raise _err("tenant_id", "One of the Xero organisations you connected")
            s["tenant_id"], s["tenant_name"] = pick["id"], pick["name"]
    else:
        if "tally_url" in data or new:
            url = str(data.get("tally_url") or s.get("tally_url") or "").strip().rstrip("/")
            if not re.match(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$", url):
                raise _err("tally_url", "Tally's address and port, e.g. http://192.168.1.20:9000")
            s["tally_url"] = url
        if "tally_company" in data or new:
            name = str(data.get("tally_company") or s.get("tally_company") or "").strip()
            if len(name) < 2:
                raise _err("tally_company", "The company's name exactly as in Tally")
            s["tally_company"] = name[:120]
    if kind != "tally":
        if data.get("client_id") is not None:
            c.client_id = str(data["client_id"]).strip()[:200] or None
        if data.get("client_secret"):
            c.client_secret_sealed = secretbox.seal(str(data["client_secret"]).strip())
        if new and not (c.client_id and c.client_secret_sealed):
            where = {"zoho_books": "Zoho (api-console.zoho.com)", "quickbooks": "Intuit (developer.intuit.com)",
                     "xero": "Xero (developer.xero.com, a Web app)"}[kind]
            raise _err("client_id", f"The client id and secret of the app you registered with {where}")
    if data.get("name"):
        c.name = str(data["name"]).strip()[:100]
    c.name = c.name or KINDS[kind]
    c.settings = s
    if kind == "tally":
        c.status = "connected"
    if new:
        db.add(c)
    db.commit()
    return c


def view(c: Connector) -> dict:
    s = c.settings or {}
    return {"id": c.id, "kind": c.kind, "kind_label": KINDS.get(c.kind, c.kind), "name": c.name,
            "entity_id": c.entity_id, "status": c.status, "settings": {k: v for k, v in s.items()},
            "client_id": c.client_id, "has_secret": bool(c.client_secret_sealed),
            "connected": bool(c.refresh_token_sealed) or c.kind == "tally",
            "last_sync_at": c.last_sync_at.isoformat() if c.last_sync_at else None, "last_error": c.last_error,
            "refresh_expires_at": c.refresh_expires_at.isoformat() if c.refresh_expires_at else None}


def redirect_uri() -> str:
    base = (settings.PUBLIC_APP_URL or "").strip().rstrip("/")
    if not base:
        raise HTTPException(409, "Set PUBLIC_APP_URL (the app's public address): the app's sign-in comes back to it")
    return f"{base}/api/public/apps/callback"


def _state(c: Connector) -> str:
    import jwt
    return jwt.encode({"p": "app-connect", "c": c.id, "exp": datetime.now(timezone.utc) + timedelta(minutes=15)},
                      settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def authorize_url(c: Connector) -> str:
    if c.kind == "tally":
        raise HTTPException(409, "Tally needs no sign-in")
    if not c.client_id:
        raise HTTPException(409, "Enter the client id and secret first")
    if c.kind == "zoho_books":
        dc = (c.settings or {}).get("data_centre") or "in"
        q = {"scope": ZOHO_SCOPES, "client_id": c.client_id, "response_type": "code", "redirect_uri": redirect_uri(),
             "access_type": "offline", "prompt": "consent", "state": _state(c)}
        return f"{ZOHO_ACCOUNTS[dc]}/oauth/v2/auth?{urlencode(q)}"
    if c.kind == "xero":
        q = {"response_type": "code", "client_id": c.client_id, "redirect_uri": redirect_uri(), "scope": XERO_SCOPES,
             "state": _state(c)}
        return f"{XERO_AUTH}?{urlencode(q)}"
    q = {"client_id": c.client_id, "scope": "com.intuit.quickbooks.accounting", "redirect_uri": redirect_uri(),
         "response_type": "code", "state": _state(c)}
    return f"{QBO_AUTH}?{urlencode(q)}"


def _tokens(c: Connector, got: dict) -> None:
    if got.get("refresh_token"):
        c.refresh_token_sealed = secretbox.seal(got["refresh_token"])         # always the latest
    c.access_token_sealed = secretbox.seal(got["access_token"])
    c.access_expires_at = datetime.utcnow() + timedelta(seconds=int(got.get("expires_in") or 3600) - 60)
    if got.get("x_refresh_token_expires_in"):
        c.refresh_expires_at = datetime.utcnow() + timedelta(seconds=int(got["x_refresh_token_expires_in"]))
    elif c.kind == "xero" and got.get("refresh_token"):            # 60 days, renewed with each refresh
        c.refresh_expires_at = datetime.utcnow() + timedelta(days=XERO_REFRESH_DAYS)
    if got.get("api_domain"):
        c.settings = {**(c.settings or {}), "api_domain": got["api_domain"]}


def _basic(c: Connector) -> str:
    return "Basic " + base64.b64encode(f"{c.client_id}:{secretbox.open_(c.client_secret_sealed)}".encode()).decode()


def _token_call(c: Connector, form: dict, accounts: str | None = None) -> dict:
    with client_factory() as h:
        if c.kind == "zoho_books":
            url = (accounts or ZOHO_ACCOUNTS[(c.settings or {}).get("data_centre") or "in"]) + "/oauth/v2/token"
            r = h.post(url, params={**form, "client_id": c.client_id,
                                    "client_secret": secretbox.open_(c.client_secret_sealed)})
        elif c.kind == "xero":
            r = h.post(XERO_TOKEN, data=form, headers={"Authorization": _basic(c), "Accept": "application/json"})
        else:
            r = h.post(QBO_TOKEN, data=form, headers={"Authorization": _basic(c), "Accept": "application/json",
                                                      "x-include-refresh-token-hard-expires-in": "true"})
    try:
        got = r.json()
    except ValueError:
        got = {}
    if r.status_code >= 400 or "access_token" not in got:
        raise AppError(f"{KINDS[c.kind]} refused the sign-in: {got.get('error') or r.status_code}")
    return got


def finish(db: Session, state: str, code: str, realm_id: str | None = None, accounts_server: str | None = None) -> Connector:
    import jwt
    from jwt import PyJWTError as JWTError
    try:
        data = jwt.decode(state, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise HTTPException(400, "This sign-in link is old: start the connection again") from None
    c = db.get(Connector, int(data.get("c") or 0)) if data.get("p") == "app-connect" else None
    if c is None:
        raise HTTPException(404, "Connection not found")
    acc = None
    if c.kind == "zoho_books" and accounts_server:
        if accounts_server.rstrip("/") not in ZOHO_ACCOUNTS.values():
            raise HTTPException(400, "Not a Zoho accounts server")
        acc = accounts_server.rstrip("/")
    got = _token_call(c, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri()}, acc)
    _tokens(c, got)
    if c.kind == "quickbooks":
        if not realm_id or not re.fullmatch(r"\d{1,30}", realm_id):
            raise HTTPException(400, "QuickBooks did not say which company (realmId)")
        c.settings = {**(c.settings or {}), "realm_id": realm_id}
    if acc:
        c.settings = {**(c.settings or {}), "accounts_server": acc}
    if c.kind == "xero":
        _xero_tenants(c)
    c.status, c.last_error = "connected", None
    db.commit()
    return c


def _access(db: Session, c: Connector) -> str:
    if not c.refresh_token_sealed:
        raise HTTPException(409, f"Connect {KINDS[c.kind]} first (Sign in)")
    if c.access_token_sealed and c.access_expires_at and c.access_expires_at > datetime.utcnow():
        return secretbox.open_(c.access_token_sealed)
    got = _token_call(c, {"grant_type": "refresh_token", "refresh_token": secretbox.open_(c.refresh_token_sealed)},
                      (c.settings or {}).get("accounts_server"))
    _tokens(c, got)
    db.commit()
    return secretbox.open_(c.access_token_sealed)


def disconnect(db: Session, c: Connector) -> None:
    if c.kind == "xero" and c.refresh_token_sealed:                 # revoke at Xero too; best effort
        try:
            with client_factory() as h:
                h.post(XERO_REVOKE, data={"token": secretbox.open_(c.refresh_token_sealed)},
                       headers={"Authorization": _basic(c)})
        except Exception:                                           # noqa: BLE001
            pass
    c.refresh_token_sealed = c.access_token_sealed = None
    c.access_expires_at = None
    c.status = "draft" if c.kind != "tally" else "connected"
    db.commit()


# ─────────────────────────────────────────────────────────────── their side

def _zoho(db: Session, c: Connector, method: str, path: str, body: dict | None = None) -> dict:
    s = c.settings or {}
    if not s.get("organization_id"):
        raise HTTPException(409, "Enter the Zoho Books organization id (Settings → Organization profile)")
    base = (s.get("api_domain") or ZOHO_API[s.get("data_centre") or "in"]).rstrip("/")
    with client_factory() as h:
        r = h.request(method, f"{base}/books/v3{path}", params={"organization_id": s["organization_id"]},
                      json=body, headers={"Authorization": f"Zoho-oauthtoken {_access(db, c)}"})
    try:
        got = r.json()
    except ValueError:
        got = {}
    if r.status_code == 429:
        raise AppError("Zoho Books is busy (too many requests): try again in a minute", 429)
    if r.status_code >= 400 or got.get("code", 0) != 0:
        raise AppError(f"Zoho Books: {got.get('message') or ('HTTP ' + str(r.status_code))}")
    return got


def _qbo(db: Session, c: Connector, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
    s = c.settings or {}
    if not s.get("realm_id"):
        raise HTTPException(409, "Connect QuickBooks first (Sign in)")
    url = f"{QBO_API[bool(s.get('sandbox'))]}/v3/company/{s['realm_id']}{path}"
    with client_factory() as h:
        r = h.request(method, url, params={"minorversion": QBO_MINOR, **(params or {})}, json=body,
                      headers={"Authorization": f"Bearer {_access(db, c)}", "Accept": "application/json"})
    try:
        got = r.json()
    except ValueError:
        got = {}
    fault = got.get("Fault")
    if r.status_code >= 400 or fault:
        errs = (fault or {}).get("Error") or [{}]
        msg = errs[0].get("Detail") or errs[0].get("Message") or f"HTTP {r.status_code}"
        raise AppError(f"QuickBooks: {msg}")
    return got


def _xero_tenants(c: Connector) -> None:
    """The organisations this sign-in allowed (GET /connections); one is used, HR picks if there are several."""
    with client_factory() as h:
        r = h.request("GET", XERO_CONNECTIONS, headers={"Authorization": f"Bearer {secretbox.open_(c.access_token_sealed)}",
                                                         "Accept": "application/json"})
    try:
        got = r.json()
    except ValueError:
        got = None
    if r.status_code >= 400 or not isinstance(got, list):
        raise AppError(f"Xero did not list the organisations (HTTP {r.status_code})")
    orgs = sorted((t for t in got if (t.get("tenantType") or "ORGANISATION") == "ORGANISATION"),
                  key=lambda t: t.get("updatedDateUtc") or t.get("createdDateUtc") or "", reverse=True)
    if not orgs:
        raise AppError("No Xero organisation was allowed: sign in again and pick the organisation")
    tenants = [{"id": t["tenantId"], "name": t.get("tenantName") or t["tenantId"], "connection_id": t.get("id")}
               for t in orgs]
    s = dict(c.settings or {})
    keep = next((t for t in tenants if t["id"] == s.get("tenant_id")), tenants[0])
    s.update({"tenants": tenants, "tenant_id": keep["id"], "tenant_name": keep["name"]})
    c.settings = s


def _xero_message(got) -> str:
    if not isinstance(got, dict):
        return ""
    for el in got.get("Elements") or []:
        for v in el.get("ValidationErrors") or []:
            if v.get("Message"):
                return v["Message"]
    return got.get("Detail") or got.get("Message") or got.get("title") or ""


def _xero(db: Session, c: Connector, method: str, path: str, body: dict | None = None,
          params: dict | None = None) -> dict:
    s = c.settings or {}
    if not s.get("tenant_id"):
        raise HTTPException(409, "Connect Xero first (Sign in)")
    with client_factory() as h:
        r = h.request(method, f"{XERO_API}{path}", params=params or None, json=body,
                      headers={"Authorization": f"Bearer {_access(db, c)}", "xero-tenant-id": s["tenant_id"],
                               "Accept": "application/json"})
    try:
        got = r.json()
    except ValueError:
        got = {}
    if r.status_code == 429:
        raise AppError("Xero is busy (too many requests): try again in a minute", 429)
    if r.status_code in (401, 403):
        raise AppError(f"Xero refused it ({r.status_code}): sign in again, allowing the organisation")
    if r.status_code >= 400:
        raise AppError(f"Xero: {_xero_message(got) or 'HTTP ' + str(r.status_code)}")
    return got


def accounts(db: Session, c: Connector) -> list[dict]:
    """Their chart of accounts, to map our ledgers to."""
    if c.kind == "zoho_books":
        got = _zoho(db, c, "GET", "/chartofaccounts")
        return [{"id": str(a["account_id"]), "name": a.get("account_name"), "type": a.get("account_type"),
                 "code": a.get("account_code")} for a in got.get("chartofaccounts", []) if a.get("is_active", True)]
    if c.kind == "quickbooks":
        got = _qbo(db, c, "GET", "/query", params={"query": "select * from Account maxresults 1000"})
        return [{"id": str(a["Id"]), "name": a.get("Name"), "type": a.get("AccountType"), "code": a.get("AcctNum")}
                for a in (got.get("QueryResponse") or {}).get("Account", []) if a.get("Active", True)]
    if c.kind == "xero":
        got = _xero(db, c, "GET", "/Accounts")
        return [{"id": str(a["AccountID"]), "name": a.get("Name"), "type": a.get("Type"), "code": a.get("Code")}
                for a in got.get("Accounts", []) if a.get("Status", "ACTIVE") == "ACTIVE"]
    raise HTTPException(409, "Tally uses the ledger names set on Integrations → Accounting")


def save_map(db: Session, c: Connector, items: dict) -> dict:
    from app.services import accounting
    for key, acct in (items or {}).items():
        if key not in accounting.DEFAULT_LEDGERS:
            raise _err("map", f"Not one of our ledgers: {key}")
        row = db.query(LedgerMap).filter(LedgerMap.connector_id == c.id, LedgerMap.ledger_key == key).first()
        if not acct:
            if row:
                db.delete(row)
            continue
        row = row or LedgerMap(connector_id=c.id, ledger_key=key)
        row.account_id, row.account_name = str(acct.get("id")), str(acct.get("name") or "")[:150]
        db.add(row)
    db.commit()
    return get_map(db, c)


def get_map(db: Session, c: Connector) -> dict:
    return {m.ledger_key: {"id": m.account_id, "name": m.account_name}
            for m in db.query(LedgerMap).filter(LedgerMap.connector_id == c.id)}


# ─────────────────────────────────────────────────────────────── posting a month

def _by_ledger(j: dict) -> list[tuple[str, str, float, float]]:
    """(ledger key, ledger name, debit, credit), the cost-centre lines of a ledger added together."""
    out: dict[str, list] = {}
    for l in j["lines"]:
        x = out.setdefault(l["ledger_key"], [l["ledger"], 0.0, 0.0])
        x[1] += l["debit"]
        x[2] += l["credit"]
    dp = j["dp"]
    return [(k, v[0], round(v[1], dp), round(v[2], dp)) for k, v in out.items() if round(v[1], dp) or round(v[2], dp)]


def _reference(j: dict) -> str:
    return f"PAY-{j['year']}-{j['month']:02d}-{j['entity_id']}"[:21]


def _digest(j: dict, lines: list | None = None) -> str:
    return hashlib.sha256(json.dumps(sorted(lines if lines is not None else _by_ledger(j)), default=str).encode()).hexdigest()


def _without_billed(db: Session, c: Connector, entity, year: int, month: int, lines: list, dp: int) -> list:
    """Xero: claims already sent as bills are left out of the journal (the bill holds the expense)."""
    from app.services import accounting
    billed = billed_claims(db, c)
    cut = round(sum(float(x.payable or 0) for x, kind in accounting._claims_now(db, entity, year, month)
                    if kind == "claim" and x.id in billed), dp)
    if not cut:
        return lines
    out = []
    for key, name, dr, cr in lines:
        if key == "reimbursements":
            dr = round(dr - cut, dp)
        elif key == "claims_bank":
            cr = round(cr - cut, dp)
        if dr or cr:
            out.append((key, name, dr, cr))
    return out


def post_month(db: Session, hr, c: Connector, entity, year: int, month: int, again: bool = False) -> ConnectorRun:
    from app.services import accounting
    j = accounting.journal(db, entity, year, month)
    if not (j["records"] or j.get("bills") or j.get("advances") or j.get("claims_now")):
        raise HTTPException(409, f"Nothing to post for {month:02d}/{year}: no final payroll, bills, advances or claims")
    if not j["balanced"]:
        raise HTTPException(409, "The journal doesn't balance: check the payroll before posting")
    lines = _by_ledger(j)
    if c.kind == "xero":
        lines = _without_billed(db, c, entity, year, month, lines, j["dp"])
        if not lines:
            raise HTTPException(409, f"Nothing to post for {month:02d}/{year}: the claims went as bills")
    digest = _digest(j, lines)
    last = next((r for r in db.query(ConnectorRun).filter(
        ConnectorRun.connector_id == c.id, ConnectorRun.entity_id == entity.id, ConnectorRun.year == year,
        ConnectorRun.month == month, ConnectorRun.status == "posted").order_by(ConnectorRun.id.desc())
        if (r.totals or {}).get("kind") != "claim_bills"), None)
    if last is not None and last.digest == digest and not again:
        raise HTTPException(409, f"{month:02d}/{year} is posted already (the same figures): {last.their_ref}")
    if c.kind == "tally" and last is not None and not again:            # Tally's voucher can't be deleted from here
        raise HTTPException(409, f"{month:02d}/{year} was posted to Tally already ({last.their_ref}): delete that "
                                 "voucher in Tally, then post again")
    dp = j["dp"]
    run = ConnectorRun(connector_id=c.id, entity_id=entity.id, year=year, month=month, digest=digest,
                       totals={"debit": round(sum(x[2] for x in lines), dp), "credit": round(sum(x[3] for x in lines), dp),
                               "lines": len(lines)},
                       created_by=getattr(hr, "id", None), status="error")
    db.add(run)
    try:
        if c.kind == "tally":
            run.their_ref = _post_tally(c, j)
            if last is not None:
                last.status = "replaced"
        else:
            m = get_map(db, c)
            missing = sorted({name for key, name, *_ in lines if key not in m})
            if missing:
                raise HTTPException(409, "Map these ledgers to your accounts first: " + ", ".join(missing))
            if last is not None and last.their_ref:                     # replaced, never twice
                _delete(db, c, last)
                last.status = "replaced"
            post = {"zoho_books": _post_zoho, "quickbooks": _post_qbo, "xero": _post_xero}[c.kind]
            run.their_ref, run.their_token = post(db, c, j, lines, m)
        run.status, run.error = "posted", None
        c.last_sync_at, c.last_error = datetime.utcnow(), None
    except HTTPException as e:
        run.error = str(e.detail)[:500]
        c.last_error = run.error
        db.commit()
        raise
    db.commit()
    return run


def _post_zoho(db, c, j, lines, m) -> tuple[str, str | None]:
    body = {"journal_date": j["date"], "reference_number": _reference(j), "journal_type": "Both",
            "notes": f"Payroll {j['month']:02d}/{j['year']}, {j['entity']} (from the HRMS)",
            "line_items": [x for key, name, dr, cr in lines for x in (
                ([{"account_id": m[key]["id"], "debit_or_credit": "debit", "amount": dr, "description": name}] if dr else [])
                + ([{"account_id": m[key]["id"], "debit_or_credit": "credit", "amount": cr, "description": name}] if cr else []))]}
    got = _zoho(db, c, "POST", "/journals", body)
    return str((got.get("journal") or {}).get("journal_id")), None


def _post_qbo(db, c, j, lines, m) -> tuple[str, str | None]:
    line = []
    for key, name, dr, cr in lines:
        for amt, side in ((dr, "Debit"), (cr, "Credit")):
            if amt:
                line.append({"Amount": amt, "Description": name, "DetailType": "JournalEntryLineDetail",
                             "JournalEntryLineDetail": {"PostingType": side, "AccountRef": {"value": m[key]["id"]}}})
    body = {"TxnDate": j["date"], "DocNumber": _reference(j),
            "PrivateNote": f"Payroll {j['month']:02d}/{j['year']}, {j['entity']} (from the HRMS)", "Line": line}
    if (j.get("currency") or "INR") != "USD":
        body["GlobalTaxCalculation"] = "NotApplicable"
    got = _qbo(db, c, "POST", "/journalentry", body)
    je = got.get("JournalEntry") or {}
    return str(je.get("Id")), str(je.get("SyncToken", "0"))


def _post_xero(db, c, j, lines, m) -> tuple[str, str | None]:
    jl = []
    for key, name, dr, cr in lines:
        for amt in (dr, -cr):                                       # Xero: debit positive, credit negative
            if amt:
                jl.append({"LineAmount": amt, "AccountID": m[key]["id"], "Description": name})
    body = {"ManualJournals": [{"Narration": f"Payroll {j['month']:02d}/{j['year']}, {j['entity']} (from the HRMS) "
                                             f"{_reference(j)}", "Date": j["date"], "Status": "POSTED",
                                "LineAmountTypes": "NoTax", "ShowOnCashBasisReports": True, "JournalLines": jl}]}
    got = _xero(db, c, "POST", "/ManualJournals", body)
    mj = (got.get("ManualJournals") or [{}])[0]
    return str(mj.get("ManualJournalID")), None


def _delete(db, c, run: ConnectorRun) -> None:
    if c.kind == "zoho_books":
        _zoho(db, c, "DELETE", f"/journals/{run.their_ref}")
    elif c.kind == "quickbooks":
        _qbo(db, c, "POST", "/journalentry", {"Id": run.their_ref, "SyncToken": run.their_token or "0"},
             params={"operation": "delete"})
    elif c.kind == "xero":                                          # a posted manual journal is voided
        _xero(db, c, "POST", f"/ManualJournals/{run.their_ref}",
              {"ManualJournals": [{"ManualJournalID": run.their_ref, "Status": "VOIDED"}]})


def _post_tally(c: Connector, j: dict) -> str:
    from xml.sax.saxutils import escape

    from app.services import accounting
    o = {"tally_cost_centres": False}
    xml = accounting.tally_xml(j, o["tally_cost_centres"])
    company = (c.settings or {}).get("tally_company") or ""
    xml = xml.replace("<REPORTNAME>Vouchers</REPORTNAME>",
                      "<REPORTNAME>Vouchers</REPORTNAME>\n    <STATICVARIABLES>\n"
                      f"     <SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>\n    </STATICVARIABLES>", 1)
    try:
        with client_factory() as h:
            r = h.post((c.settings or {}).get("tally_url"), content=xml.encode("utf-8"),
                       headers={"Content-Type": "text/xml; charset=utf-8"})
    except httpx.HTTPError as e:
        raise AppError(f"Tally can't be reached at {(c.settings or {}).get('tally_url')}: is Tally open with the "
                       f"port on (F1 Help → Settings → Connectivity)? ({type(e).__name__})") from None
    text = r.text or ""
    err = re.search(r"<LINEERROR>(.*?)</LINEERROR>", text, re.S)
    if err:
        raise AppError(f"Tally refused it: {err.group(1).strip()[:300]}")
    created = re.search(r"<CREATED>(\d+)</CREATED>", text)
    if r.status_code >= 400 or not created or created.group(1) == "0":
        raise AppError(f"Tally didn't create the voucher (HTTP {r.status_code})")
    vid = re.search(r"<LASTVCHID>(\d+)</LASTVCHID>", text)
    return f"Tally voucher {vid.group(1)}" if vid else "Tally voucher"


# ─────────────────────────────────────────────────────────────── 34 H: claims as Xero bills

def billed_claims(db: Session, c: Connector) -> set[int]:
    out = set()
    for r in db.query(ConnectorRun).filter(ConnectorRun.connector_id == c.id, ConnectorRun.status == "posted"):
        if (r.totals or {}).get("kind") == "claim_bills":
            out |= {int(b["claim_id"]) for b in r.totals.get("bills") or []}
    return out


def claims_to_bill(db: Session, c: Connector, entity, year: int, month: int) -> list:
    """Approved claims paid at once (not with the salary), approved in the month, not sent yet."""
    from app.models.expense import ExpenseClaim
    from app.services import org_scope
    first = datetime(year, month, 1)
    last = datetime(year + (month == 12), month % 12 + 1, 1)
    done = billed_claims(db, c)
    out = []
    for x in db.query(ExpenseClaim).filter(ExpenseClaim.status.in_(("approved", "paid")), ExpenseClaim.hr_at >= first,
                                           ExpenseClaim.hr_at < last).order_by(ExpenseClaim.id):
        if x.id in done or x.paid_via in ("payroll", "settlement") or not (x.pay_now or x.paid_via in ("now", "outside")):
            continue
        if float(x.payable or 0) <= 0 or x.employee is None:
            continue
        ent = org_scope.entity_of(db, x.employee)
        if ent is not None and ent.id == entity.id:
            out.append(x)
    return out


def _bill(x, m: dict, dp: int) -> dict:
    e = x.employee
    items = []
    for ln in x.lines or []:
        amt = round(float(ln.approved_amount if ln.approved_amount is not None else ln.base_amount or 0), dp)
        if amt:
            items.append({"Description": f"{ln.date:%d %b %Y} {ln.category}: {ln.description}"[:4000]
                          + (f" ({ln.merchant})" if ln.merchant else ""),
                          "Quantity": 1, "UnitAmount": amt, "AccountID": m["reimbursements"]["id"]})
    total = round(float(x.approved_total if x.approved_total is not None else x.total or 0), dp)
    have = round(sum(i["UnitAmount"] for i in items), dp)
    if not items:
        items.append({"Description": x.title, "Quantity": 1, "UnitAmount": total, "AccountID": m["reimbursements"]["id"]})
    elif have != total:                                             # HR's total wins
        items[-1]["UnitAmount"] = round(items[-1]["UnitAmount"] + total - have, dp)
    if float(x.advance_offset or 0) > 0:
        items.append({"Description": "Taken from the travel advance", "Quantity": 1,
                      "UnitAmount": -round(float(x.advance_offset), dp), "AccountID": m["loans"]["id"]})
    day = (x.hr_at or datetime.utcnow()).date().isoformat()
    return {"Type": "ACCPAY", "Contact": {"Name": f"{e.name} ({e.employee_code or e.id})"[:255]}, "Date": day,
            "DueDate": day, "InvoiceNumber": f"CLAIM-{x.id}", "Reference": (x.title or "")[:255],
            "LineAmountTypes": "NoTax", "Status": "AUTHORISED", "CurrencyCode": x.currency, "LineItems": items}


def post_claims(db: Session, hr, c: Connector, entity, year: int, month: int) -> ConnectorRun:
    """Each approved claim paid at once becomes a bill (ACCPAY) in Xero; the month's journal then leaves it out."""
    from app.services.gulf_payroll import money_dp
    if c.kind != "xero":
        raise HTTPException(409, "Claims go as bills to Xero only")
    todo = claims_to_bill(db, c, entity, year, month)
    if not todo:
        raise HTTPException(409, f"No approved claims to send for {month:02d}/{year} (paid at once, not sent yet)")
    m = get_map(db, c)
    need = {"reimbursements"} | ({"loans"} if any(float(x.advance_offset or 0) > 0 for x in todo) else set())
    from app.services import accounting
    missing = sorted(accounting.DEFAULT_LEDGERS[k] for k in need if k not in m)
    if missing:
        raise HTTPException(409, "Map these ledgers to your accounts first: " + ", ".join(missing))
    dp = money_dp(entity.currency)
    done, error = [], None
    for x in todo:
        try:
            got = _xero(db, c, "POST", "/Invoices", {"Invoices": [_bill(x, m, dp)]})
        except HTTPException as e:
            error = f"CLAIM-{x.id}: {e.detail}"[:500]
            break
        inv = (got.get("Invoices") or [{}])[0]
        done.append({"claim_id": x.id, "invoice_id": str(inv.get("InvoiceID")), "amount": round(float(x.payable), dp)})
    total = round(sum(b["amount"] for b in done), dp)
    run = ConnectorRun(connector_id=c.id, entity_id=entity.id, year=year, month=month,
                       digest=hashlib.sha256(json.dumps([b["claim_id"] for b in done]).encode()).hexdigest(),
                       their_ref=f"{len(done)} bill{'s' if len(done) != 1 else ''}", status="posted" if done else "error",
                       totals={"kind": "claim_bills", "bills": done, "debit": total, "credit": total, "lines": len(done)},
                       error=error, created_by=getattr(hr, "id", None))
    db.add(run)
    c.last_error = error
    if done:
        c.last_sync_at = datetime.utcnow()
    db.commit()
    if error:
        raise AppError(f"{len(done)} sent, then Xero refused {error}")
    return run


def run_view(r: ConnectorRun) -> dict:
    return {"id": r.id, "entity_id": r.entity_id, "year": r.year, "month": r.month, "status": r.status,
            "their_ref": r.their_ref, "totals": r.totals, "error": r.error, "created_at": r.created_at.isoformat()}
