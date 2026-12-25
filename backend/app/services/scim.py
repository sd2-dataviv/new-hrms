"""
Phase 17 B: SCIM 2.0 user provisioning (RFC 7643 / 7644, the subset Microsoft Entra ID and Okta use).

The identity provider creates, updates and deactivates employees at /api/scim/v2/Users with a
SCIM token: an API key with the scope "scim" (Integrations → API keys), sent as
`Authorization: Bearer <key>`.

Attribute map
  userName (an email) / emails[primary|work]       -> email
  displayName, else name.givenName + familyName    -> name
  phoneNumbers[work], else [mobile]                -> phone
  title                                            -> designation
  enterprise department                            -> department (department_service.assign_by_name)
  enterprise manager.value (our id or externalId)  -> reporting manager
  enterprise employeeNumber                        -> employee code
  externalId                                       -> scim_links.external_id
  active                                           -> sign-in (see below)

New people: role employee, a random unusable password (they sign in by SSO), joined today; HR is told.
PUT changes the attributes it sends and keeps the ones it leaves out (HR's own fields are never
wiped by a provider that does not map them).

Deactivation (active false, or DELETE) does NOT make the employee inactive and never starts an
exit case: it blocks sign-in (scim_links.blocked_at; services.sso.sign_in_blocked), signs the
person out everywhere and tells HR, who decides what happens next. active true clears the block.
SCIM never changes employees.is_active: a person HR made inactive stays so (HR is told).
Every write is audited with the API key as the actor.
"""
from __future__ import annotations

import hmac
import re
import secrets
from datetime import date, datetime, time
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.integrations import ApiKey
from app.models.sso import ScimLink
from app.services.audit_service import log_action, log_failure

USER = "urn:ietf:params:scim:schemas:core:2.0:User"
ENT = "urn:ietf:params:scim:schemas:extension:enterprise:2.0:User"
LIST = "urn:ietf:params:scim:api:messages:2.0:ListResponse"
ERROR = "urn:ietf:params:scim:api:messages:2.0:Error"
PATCH = "urn:ietf:params:scim:api:messages:2.0:PatchOp"
MEDIA = "application/scim+json"
SCOPE = "scim"
MAX_RESULTS = 200
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ScimError(Exception):
    def __init__(self, status: int, detail: str, scim_type: str | None = None, headers: dict | None = None):
        super().__init__(detail)
        self.status, self.detail, self.scim_type, self.headers = status, detail, scim_type, headers or {}

    def response(self) -> JSONResponse:
        body = {"schemas": [ERROR], "status": str(self.status), "detail": self.detail}
        if self.scim_type:
            body["scimType"] = self.scim_type
        return JSONResponse(body, status_code=self.status, media_type=MEDIA, headers=self.headers)


def respond(data: Any, status: int = 200, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(data, status_code=status, media_type=MEDIA, headers=headers or {})


# ─────────────────────────────────────────────────────────────── auth: an API key with the scim scope

def authenticate(db: Session, request: Request) -> ApiKey:
    """Same keys and checks as the ERP API (routers.public_api.api_key), read from the Bearer header."""
    from app.routers.integrations import hash_key
    from app.routers.public_api import _rate
    auth = request.headers.get("authorization") or ""
    raw = auth[7:].strip() if auth[:7].lower() == "bearer " else (request.headers.get("x-api-key") or "").strip()
    bad = ScimError(401, "A SCIM token is required: Authorization: Bearer <API key with the scim scope>",
                    headers={"WWW-Authenticate": 'Bearer realm="scim"'})
    if not raw or raw.count("_") < 2:
        raise bad
    prefix = "_".join(raw.split("_")[:2])
    k = db.query(ApiKey).filter(ApiKey.prefix == prefix).first()
    if k is None or not hmac.compare_digest(k.key_hash, hash_key(raw)):
        raise bad
    if k.revoked_at is not None:
        raise ScimError(401, "This SCIM token was revoked", headers={"WWW-Authenticate": 'Bearer realm="scim"'})
    if SCOPE not in (k.scopes or []):
        raise ScimError(403, "This API key has no 'scim' scope")
    try:
        _rate(k.id)
    except HTTPException as e:
        raise ScimError(429, str(e.detail), headers=e.headers or {})
    now = datetime.utcnow()
    if k.last_used_at is None or (now - k.last_used_at).total_seconds() > 60:
        k.last_used_at = now
        db.commit()
    return k


def actor(key: ApiKey) -> str:
    return f"{key.name} ({key.prefix})"


def audit(db: Session, action: str, key: ApiKey, emp: Employee | None, details: dict, request: Request | None,
          failure: bool = False) -> None:
    fn = log_failure if failure else log_action
    fn(db, action, None, details={**details, "api_key": actor(key), "api_key_id": key.id, "via": "scim"},
       request=request, resource_type="employee", resource_id=emp.id if emp else None)


# ─────────────────────────────────────────────────────────────── the resource

def _iso(d) -> str | None:
    if d is None:
        return None
    if isinstance(d, date) and not isinstance(d, datetime):
        d = datetime.combine(d, time())
    return d.replace(microsecond=0).isoformat() + "Z"


def _split(name: str | None) -> tuple[str, str]:
    parts = (name or "").strip().rsplit(" ", 1)
    return (parts[0], parts[1]) if len(parts) == 2 else (parts[0] if parts else "", "")


def link_of(db: Session, emp: Employee) -> ScimLink | None:
    return db.query(ScimLink).filter(ScimLink.employee_id == emp.id).first()


_UNSET = object()


def to_resource(db: Session, emp: Employee, base: str, link=_UNSET) -> dict:
    link = link_of(db, emp) if link is _UNSET else link
    given, family = (link.given_name, link.family_name) if link and (link.given_name or link.family_name) \
        else _split(emp.name)
    blocked = bool(link and link.blocked_at)
    r: dict[str, Any] = {
        "schemas": [USER, ENT], "id": str(emp.id), "userName": emp.email,
        "name": {"givenName": given or None, "familyName": family or None, "formatted": emp.name},
        "displayName": emp.name, "active": bool(emp.is_active) and not blocked,
        "emails": [{"value": emp.email, "type": "work", "primary": True}] if emp.has_email else [],
    }
    if link and link.external_id:
        r["externalId"] = link.external_id
    if emp.phone:
        r["phoneNumbers"] = [{"value": emp.phone, "type": "work", "primary": True}]
    if emp.designation:
        r["title"] = emp.designation
    ent: dict[str, Any] = {}
    if emp.employee_code:
        ent["employeeNumber"] = emp.employee_code
    if emp.department:
        ent["department"] = emp.department
    if emp.reporting_manager_id:
        mgr = db.get(Employee, emp.reporting_manager_id)
        if mgr is not None:
            ent["manager"] = {"value": str(mgr.id), "$ref": f"{base}/Users/{mgr.id}", "displayName": mgr.name}
    r[ENT] = ent
    created = (link.created_at if link else None) or emp.join_date
    r["meta"] = {"resourceType": "User", "created": _iso(created),
                 "lastModified": _iso((link.updated_at if link else None) or created),
                 "location": f"{base}/Users/{emp.id}"}
    return r


# ─────────────────────────────────────────────────────────────── reading what the provider sent

def _bool(v) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"          # Entra: {"op":"Replace","path":"active","value":"False"}
    raise ScimError(400, f"active must be true or false, not {v!r}", "invalidValue")


def _pick(items, prefer=("work", "mobile")) -> str | None:
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        return None
    items = [i for i in items if isinstance(i, dict) and i.get("value")]
    for i in items:
        if i.get("primary") in (True, "true", "True"):
            return str(i["value"])
    for t in prefer:
        for i in items:
            if str(i.get("type") or "").lower() == t:
                return str(i["value"])
    return str(items[0]["value"]) if items else None


FILTERED = re.compile(r'^(emails|phonenumbers)\[type eq "([a-z]+)"\]\.value$')


def _set(ch: dict, path: str, value, op: str = "replace") -> None:
    """One attribute of a PATCH (or of a full resource) into the change set."""
    p = path.strip()
    low = p.lower()
    if low.startswith(USER.lower() + ":"):
        p = p[len(USER) + 1:]
        low = p.lower()
    remove = op == "remove"
    if low.startswith(ENT.lower()):
        rest = p[len(ENT):].lstrip(":.")
        if not rest:
            if isinstance(value, dict):
                for k, v in value.items():
                    _set(ch, f"{ENT}:{k}", v, op)
            return
        sub = rest.lower()
        if sub == "department":
            ch["department"] = None if remove else (str(value).strip() if value is not None else None)
        elif sub == "employeenumber":
            ch["employee_number"] = None if remove else (str(value).strip() if value is not None else None)
        elif sub in ("manager", "manager.value"):
            if remove:
                ch["manager"] = None
            else:
                v = value.get("value") if isinstance(value, dict) else value
                ch["manager"] = str(v).strip() if v not in (None, "") else None
        return                                     # other enterprise attributes: not kept here
    if low == "active":
        ch["active"] = True if remove else _bool(value)
    elif low == "username":
        ch["user_name"] = None if remove else value
    elif low == "displayname":
        ch["display_name"] = None if remove else value
    elif low == "name":
        if remove:
            ch["given"] = ch["family"] = None
        elif isinstance(value, dict):
            for k, v in value.items():
                _set(ch, f"name.{k}", v, op)
    elif low == "name.givenname":
        ch["given"] = None if remove else value
    elif low == "name.familyname":
        ch["family"] = None if remove else value
    elif low == "name.formatted":
        ch["formatted"] = None if remove else value
    elif low == "title":
        ch["title"] = None if remove else value
    elif low == "externalid":
        ch["external_id"] = None if remove else value
    elif low in ("emails", "emails.value"):
        ch["email"] = None if remove else (_pick(value, ("work",)) if not isinstance(value, str) else value)
    elif low in ("phonenumbers", "phonenumbers.value"):
        ch["phone"] = None if remove else (_pick(value) if not isinstance(value, str) else value)
    elif FILTERED.match(low):
        attr, typ = FILTERED.match(low).groups()
        if attr == "emails":
            if typ == "work" or "email" not in ch:
                ch["email"] = None if remove else value
        elif typ in ("work", "mobile"):
            ch.setdefault("_phones", {})[typ] = None if remove else value
    elif low.startswith('emails[primary eq true]'):
        ch["email"] = None if remove else value
    # anything else (addresses, locale, preferredLanguage, roles, fax, ...): not kept here


def from_resource(body: dict) -> dict:
    """A whole User (POST / PUT) as a change set of the attributes it carries."""
    if not isinstance(body, dict):
        raise ScimError(400, "The body must be a SCIM User (a JSON object)", "invalidSyntax")
    ch: dict[str, Any] = {}
    for k, v in body.items():
        if k in ("schemas", "id", "meta", "groups", "password"):
            continue
        _set(ch, k, v, "replace")
    return ch


def from_patch(body: dict) -> dict:
    if not isinstance(body, dict) or not isinstance(body.get("Operations"), list):
        raise ScimError(400, "A PATCH needs schemas [PatchOp] and a list of Operations", "invalidSyntax")
    ch: dict[str, Any] = {}
    for o in body["Operations"]:
        if not isinstance(o, dict):
            raise ScimError(400, "Each operation is an object", "invalidSyntax")
        op = str(o.get("op") or "").strip().lower()
        if op not in ("add", "replace", "remove"):
            raise ScimError(400, f"Unknown op {o.get('op')!r}: add, replace or remove", "invalidSyntax")
        path, value = o.get("path"), o.get("value")
        if path:
            _set(ch, str(path), value, op)
        elif op == "remove":
            raise ScimError(400, "A remove needs a path", "noTarget")
        elif isinstance(value, dict):                  # Okta / Entra: {"op":"replace","value":{"active":false}}
            for k, v in value.items():
                _set(ch, k, v, op)
        else:
            raise ScimError(400, "An operation without a path needs an object value", "invalidValue")
    return ch


# ─────────────────────────────────────────────────────────────── applying it

def _email_of(ch: dict) -> str | None:
    un = ch.get("user_name")
    if isinstance(un, str) and "@" in un:
        return un.strip().lower()
    em = ch.get("email")
    return em.strip().lower() if isinstance(em, str) and em.strip() else None


def _text(v, field: str, n: int) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    if len(s) > n:
        raise ScimError(400, f"{field} is longer than {n} characters", "invalidValue")
    return s or None


def _manager(db: Session, value: str, emp: Employee) -> Employee | None:
    m = None
    if value.isdigit():
        m = db.get(Employee, int(value))
    if m is None:
        link = db.query(ScimLink).filter(ScimLink.external_id == value).first()
        m = db.get(Employee, link.employee_id) if link else None
    return m if (m is not None and m.id != emp.id) else None


def apply(db: Session, emp: Employee, link: ScimLink, ch: dict) -> dict:
    """Write the change set to the employee; returns {field: new value} of what changed (active aside)."""
    changed: dict[str, Any] = {}

    def put(field, value):
        if getattr(emp, field) != value:
            setattr(emp, field, value)
            changed[field] = value

    if "user_name" in ch or "email" in ch:
        email = _email_of(ch)                          # none usable (a removed one, a userName that is not
        if email:                                      # an email): the one we have is kept
            if len(email) > 100 or not EMAIL.match(email):
                raise ScimError(400, f"'{email}' is not a valid email address", "invalidValue")
            other = (db.query(Employee).filter(func.lower(Employee.email) == email, Employee.id != (emp.id or -1))
                     .first())
            if other is not None:
                raise ScimError(409, f"Another employee already has the email {email}", "uniqueness")
            put("email", email)

    if "given" in ch:
        link.given_name = _text(ch["given"], "name.givenName", 100)
    if "family" in ch:
        link.family_name = _text(ch["family"], "name.familyName", 100)
    display = _text(ch.get("display_name") or ch.get("formatted"), "displayName", 100)
    if display:
        put("name", display)
    elif any(k in ch for k in ("given", "family", "display_name", "formatted")):
        composed = " ".join(x for x in (link.given_name, link.family_name) if x).strip()
        if composed:
            put("name", composed[:100])

    if "_phones" in ch or "phone" in ch:
        phones = ch.get("_phones") or {}
        raw = phones.get("work") or phones.get("mobile") or ch.get("phone")   # all removed: cleared
        phone = re.sub(r"[\s\-().]", "", str(raw)) if raw else None
        if phone and len(phone) > 20:
            raise ScimError(400, "The phone number is longer than 20 characters", "invalidValue")
        put("phone", phone or None)

    if "title" in ch:
        put("designation", _text(ch["title"], "title", 100))

    if "employee_number" in ch:
        code = _text(ch["employee_number"], "employeeNumber", 30)
        if code:
            taken = db.query(Employee).filter(func.lower(Employee.employee_code) == code.lower(),
                                              Employee.id != (emp.id or -1)).first()
            if taken is not None:
                raise ScimError(409, f"Another employee already has the employee number {code}", "uniqueness")
        put("employee_code", code)

    if "department" in ch:
        from app.services import department_service
        name = _text(ch["department"], "department", 100)
        if (emp.department or None) != name:
            department_service.assign_by_name(db, emp, name, commit=False)
            changed["department"] = name

    if "manager" in ch:
        if ch["manager"] is None:
            put("reporting_manager_id", None)
        else:
            m = _manager(db, ch["manager"], emp)
            if m is None:
                changed["manager_not_found"] = ch["manager"]          # kept as it was; in the audit
            else:
                put("reporting_manager_id", m.id)

    if "external_id" in ch:
        ext = _text(ch["external_id"], "externalId", 255)
        if ext != link.external_id:
            link.external_id = ext
            changed["external_id"] = ext
    return changed


def _hr_ids(db: Session) -> list[int]:
    return [h.id for h in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)]  # noqa: E712


def tell_hr(db: Session, title: str, message: str, link: str) -> None:
    from app.services.notification_service import notify
    for hid in _hr_ids(db):
        notify(db, hid, title=title, message=message, category="general", link=link, commit=False)


def set_active(db: Session, key: ApiKey, emp: Employee, link: ScimLink, active: bool, request: Request | None) -> str | None:
    """Block or unblock sign-in; returns 'deactivated' / 'reactivated' / None (no change). Caller commits."""
    if not active and link.blocked_at is None:
        from app.routers.auth import revoke_all_sessions
        link.blocked_at = datetime.utcnow()
        revoked = revoke_all_sessions(db, emp.id)
        tell_hr(db, f"Sign-in blocked: {emp.name}",
                f"{key.name} (your identity provider) deactivated {emp.name}. They can no longer sign in and were "
                "signed out everywhere. Their HR record is unchanged and no exit was started: if they left, "
                "start the exit on their page.", f"/employees/{emp.id}")
        link._revoked = revoked
        return "deactivated"
    if active and link.blocked_at is not None:
        link.blocked_at = None
        extra = "" if emp.is_active else " Their HR record is inactive: reactivate it on their page if they rejoined."
        tell_hr(db, f"Sign-in allowed again: {emp.name}",
                f"{key.name} (your identity provider) reactivated {emp.name}.{extra}", f"/employees/{emp.id}")
        return "reactivated"
    return None


def _emit(db: Session, event: str, emp: Employee, fields=None) -> None:
    try:
        from app.services import webhooks
        data = webhooks.employee_data(emp)
        if fields is not None:
            data["fields"] = sorted(fields)
        webhooks.emit(db, event, data)
    except Exception:                    # a webhook / automation problem never fails the provisioning
        db.rollback()


def _ensure_link(db: Session, key: ApiKey, emp: Employee) -> ScimLink:
    link = link_of(db, emp)
    if link is None:
        link = ScimLink(employee_id=emp.id, api_key_id=key.id, created_at=datetime.utcnow())
        db.add(link)
        db.flush()
    else:
        link.api_key_id = key.id
    return link


# ─────────────────────────────────────────────────────────────── the operations

def get_employee(db: Session, user_id: str) -> Employee:
    emp = db.get(Employee, int(user_id)) if str(user_id).isdigit() else None
    if emp is None:
        raise ScimError(404, f"User {user_id} not found")
    return emp


FILTER = re.compile(r'^\s*([A-Za-z0-9_.:\[\]" ]+?)\s+eq\s+"((?:[^"\\]|\\.)*)"\s*$', re.IGNORECASE)


def list_users(db: Session, base: str, filter_: str | None, start_index: int | None, count: int | None) -> dict:
    q = db.query(Employee)
    if filter_:
        m = FILTER.match(filter_)
        if not m:
            raise ScimError(400, 'Only filters like userName eq "a@b.com" are supported', "invalidFilter")
        attr, value = m.group(1).strip(), m.group(2).replace('\\"', '"').replace("\\\\", "\\")
        a = attr.lower()
        if a.startswith(USER.lower() + ":"):
            a = a[len(USER) + 1:]
        if a in ("username", "emails.value", 'emails[type eq "work"].value'):
            q = q.filter(func.lower(Employee.email) == value.lower())
        elif a == "externalid":
            q = q.join(ScimLink, ScimLink.employee_id == Employee.id).filter(ScimLink.external_id == value)
        elif a == "id":
            q = q.filter(Employee.id == (int(value) if value.isdigit() else -1))
        elif a == f"{ENT.lower()}:employeenumber":
            q = q.filter(func.lower(Employee.employee_code) == value.lower())
        elif a == "displayname":
            q = q.filter(Employee.name == value)
        else:
            raise ScimError(400, f"Filtering on {attr} is not supported", "invalidFilter")
    total = q.count()
    start = max(1, int(start_index or 1))
    n = MAX_RESULTS if count is None else max(0, min(int(count), MAX_RESULTS))
    rows = q.order_by(Employee.id).offset(start - 1).limit(n).all() if n else []
    links = {lk.employee_id: lk for lk in db.query(ScimLink).filter(ScimLink.employee_id.in_([e.id for e in rows] or [-1]))}
    return {"schemas": [LIST], "totalResults": total, "startIndex": start, "itemsPerPage": len(rows),
            "Resources": [to_resource(db, e, base, links.get(e.id)) for e in rows]}


def create_user(db: Session, key: ApiKey, body: dict, base: str, request: Request | None) -> dict:
    from app.core.security import hash_password
    ch = from_resource(body)
    email = _email_of(ch)
    if not email:
        raise ScimError(400, "userName (or a work email) must be the person's work email", "invalidValue")
    existing = db.query(Employee).filter(func.lower(Employee.email) == email).first()
    if existing is not None:
        raise ScimError(409, f"An employee with the email {email} already exists (id {existing.id}): "
                             f'match it with filter userName eq "{email}"', "uniqueness")
    name = _text(ch.get("display_name") or ch.get("formatted"), "displayName", 100) \
        or " ".join(str(x).strip() for x in (ch.get("given"), ch.get("family")) if x).strip()[:100] \
        or email.split("@")[0]
    emp = Employee(name=name, email=email, hashed_password=hash_password(secrets.token_urlsafe(32)),
                   role="employee", is_active=True, profile_complete=False,
                   join_date=datetime.combine(date.today(), time()))
    db.add(emp)
    db.flush()
    link = _ensure_link(db, key, emp)
    try:
        changed = apply(db, emp, link, ch)
    except ScimError:
        db.rollback()
        raise
    state = None
    if "active" in ch and ch["active"] is False:
        state = set_active(db, key, emp, link, False, request)
    tell_hr(db, f"New employee from {key.name}: {emp.name}",
            f"Your identity provider added {emp.name} ({email}) as an employee. They sign in with single sign-on. "
            "Check their site, shift, pay and documents.", f"/employees/{emp.id}")
    db.commit()
    db.refresh(emp)
    audit(db, "scim_user_created", key, emp, {"email": email, "name": emp.name, "changed": dict(changed),
                                              "blocked": state == "deactivated"}, request)
    _emit(db, "employee.created", emp)
    return to_resource(db, emp, base, link_of(db, emp))


HR_MANAGED = "HR accounts are managed in the HRMS, not by the identity provider"


def update_user(db: Session, key: ApiKey, emp: Employee, ch: dict, base: str, request: Request | None,
                how: str) -> dict:
    # Go-live Stage 3 (the user's decision): SCIM never changes or blocks an HR account, so a mistake or an
    # attack in the identity system can't lock HR out; HR accounts are managed in the HRMS. §66 phase 6: an HR role
    # a SCIM group gave (role_source "scim") is the identity provider's to manage, so that person is not refused.
    if emp.role == "admin" and (getattr(emp, "role_source", None) or "manual") != "scim":
        audit(db, "scim_hr_change_refused", key, emp, {"how": how, "fields": sorted(ch)}, request)
        raise ScimError(403, HR_MANAGED)
    link = _ensure_link(db, key, emp)
    try:
        changed = apply(db, emp, link, ch)
    except ScimError:
        db.rollback()
        raise
    state = set_active(db, key, emp, link, ch["active"], request) if "active" in ch else None
    if changed or state:
        link.updated_at = datetime.utcnow()
    revoked = getattr(link, "_revoked", None)
    db.commit()
    db.refresh(emp)
    if changed:
        audit(db, "scim_user_updated", key, emp, {"how": how, "changed": dict(changed)}, request)
        _emit(db, "employee.updated", emp, [k for k in changed if k != "manager_not_found"])
    if state == "deactivated":
        audit(db, "scim_user_deactivated", key, emp, {"how": how, "sign_in": "blocked", "sessions_revoked": revoked},
              request)
    elif state == "reactivated":
        audit(db, "scim_user_reactivated", key, emp, {"how": how, "sign_in": "allowed"}, request)
    return to_resource(db, emp, base, link_of(db, emp))


def delete_user(db: Session, key: ApiKey, emp: Employee, request: Request | None) -> None:
    """DELETE /Users/{id} = deactivate (block sign-in, tell HR); the employee record stays."""
    update_user(db, key, emp, {"active": False}, "", request, "delete")


# ─────────────────────────────────────────────────────────────── discovery endpoints

def service_provider_config(base: str) -> dict:
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"],
        "documentationUri": None,
        "patch": {"supported": True},
        "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
        "filter": {"supported": True, "maxResults": MAX_RESULTS},           # Users and (§66 phase 6) Groups
        "changePassword": {"supported": False},
        "sort": {"supported": False},
        "etag": {"supported": False},
        "authenticationSchemes": [{"type": "oauthbearertoken", "name": "SCIM token",
                                   "description": "An API key with the scim scope, as a Bearer token",
                                   "primary": True}],
        "meta": {"resourceType": "ServiceProviderConfig", "location": f"{base}/ServiceProviderConfig"},
    }


GROUP = "urn:ietf:params:scim:schemas:core:2.0:Group"


def resource_types(base: str) -> list[dict]:
    return [{"schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"], "id": "User", "name": "User",
             "endpoint": "/Users", "description": "Employees", "schema": USER,
             "schemaExtensions": [{"schema": ENT, "required": False}],
             "meta": {"resourceType": "ResourceType", "location": f"{base}/ResourceTypes/User"}},
            {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:ResourceType"], "id": "Group", "name": "Group",
             "endpoint": "/Groups", "description": "Groups (HR maps one to an HR role in the HRMS)", "schema": GROUP,
             "meta": {"resourceType": "ResourceType", "location": f"{base}/ResourceTypes/Group"}}]


def _attr(name, type_="string", multi=False, required=False, sub=None, mutability="readWrite", uniqueness="none"):
    a = {"name": name, "type": type_, "multiValued": multi, "required": required, "caseExact": False,
         "mutability": mutability, "returned": "default", "uniqueness": uniqueness}
    if sub:
        a["subAttributes"] = sub
    return a


def schemas(base: str) -> list[dict]:
    multi = [_attr("value"), _attr("type"), _attr("primary", "boolean")]
    return [
        {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:Schema"], "id": USER, "name": "User",
         "description": "An employee",
         "attributes": [_attr("userName", required=True, uniqueness="server"),
                        _attr("name", "complex", sub=[_attr("givenName"), _attr("familyName"), _attr("formatted")]),
                        _attr("displayName"), _attr("title"), _attr("active", "boolean"), _attr("externalId"),
                        _attr("emails", "complex", True, sub=multi), _attr("phoneNumbers", "complex", True, sub=multi)],
         "meta": {"resourceType": "Schema", "location": f"{base}/Schemas/{USER}"}},
        {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:Schema"], "id": ENT, "name": "EnterpriseUser",
         "description": "Enterprise user",
         "attributes": [_attr("employeeNumber"), _attr("department"),
                        _attr("manager", "complex", sub=[_attr("value"), _attr("$ref", "reference"),
                                                         _attr("displayName", mutability="readOnly")])],
         "meta": {"resourceType": "Schema", "location": f"{base}/Schemas/{ENT}"}},
        {"schemas": ["urn:ietf:params:scim:schemas:core:2.0:Schema"], "id": GROUP, "name": "Group",
         "description": "A group",
         "attributes": [_attr("displayName", required=True, uniqueness="server"), _attr("externalId"),
                        _attr("members", "complex", True, sub=[_attr("value"), _attr("$ref", "reference"),
                                                               _attr("display", mutability="readOnly")])],
         "meta": {"resourceType": "Schema", "location": f"{base}/Schemas/{GROUP}"}},
    ]
