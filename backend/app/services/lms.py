"""
§75 (§66 phase 9): the outside LMS ("SV University"). Plan: docs/plans/2026-12-25-p9-learning-nudges.md, ADR 0010.

  config / save / check       the system root's connector (AppSetting "lms.connector"; the key sealed, never returned):
                              off, file import only, or REST with paths and field names; a REST connector is saved
                              only after the LMS answered
  run_sync / tick / start_sync   the catalogue (full pull) and the completions since the cursor (the updated-since
                              filter, else the last good run's start minus 48 h plus a daily re-read of 30 days); a page
                              budget per run with saved progress; the cursor moves only when the last page was read;
                              retries after a failure (15 min, 30 min, 1 h, 2 h, then 6 h); one run at a time
  receive / decide / apply_row   a completion: matched to a person (e-mail or employee code) and a mapped course, then
                              it passes the open assignment (or a new one, source "lms"); an older completion never
                              passes a renewal; unmatched ones are kept with the reason (nothing is thrown away)
  map_course / unmap / apply_change   group HR links an LMS course to an HRMS course (or makes one); a link change on the
                              same host follows at once, other changes wait for HR
  course_link / links_for / is_lms_course / mapped_course_ids   what the learning pages need
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.learning import OPEN, Course, CourseAssignment, CourseItem
from app.models.lms import LmsCompletion, LmsCourse, LmsSyncRun
from app.services import lms_rest
from app.services.lms_rest import LmsError

log = logging.getLogger(__name__)

KEY, STATE = "lms.connector", "lms.state"
MODES, AUTHS, MATCH = ("off", "file", "rest"), ("bearer", "header", "basic"), ("email", "employee_code")
CATALOGUE_PAGES, PAGES_PER_RUN = 100, 200
BACKOFF = (timedelta(minutes=15), timedelta(minutes=30), timedelta(hours=1), timedelta(hours=2), timedelta(hours=6))
LEASE_MINUTES = 60
TELL_DAYS = 7
NAME_RE = re.compile(r"^[\w.]{0,80}$")
HEADER_RE = re.compile(r"^[A-Za-z0-9-]{1,60}$")
COURSE_FIELDS = ("id", "title", "description", "url", "category", "minutes", "active", "updated_at")
COMPLETION_FIELDS = ("id", "user", "course_id", "completed_at", "score", "status")
DEFAULTS = {
    "mode": "off", "name": "", "base_url": "", "auth": "bearer", "header_name": "X-API-Key", "username": "",
    "match_by": "email", "every_hours": 6, "first_sync_from": None,
    "courses": {"path": "/api/courses", "list_field": "data", "next_field": "next", "page_param": "",
                "fields": {"id": "id", "title": "title", "description": "description", "url": "url",
                           "category": "category", "minutes": "duration_minutes", "active": "active",
                           "updated_at": "updated_at"}},
    "completions": {"path": "/api/completions", "list_field": "data", "next_field": "next", "page_param": "",
                    "since_param": "updated_since", "since_is_updated": True,
                    "fields": {"id": "id", "user": "user_email", "course_id": "course_id",
                               "completed_at": "completed_at", "score": "score", "status": "status"},
                    "done_values": ["completed", "passed"]},
}


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) and d.tzinfo is None else "")


def _parse(v) -> datetime | None:
    return lms_rest.when(v) if v else None


def _err(field: str, msg: str) -> AppError:
    return AppError(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}], "invalid")


def _audit(db: Session, action: str, by: int | None, details: dict, request=None, rid=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, details, request=request, resource_type="lms", resource_id=rid)


# ─────────────────────────────────────────────────────────────── the connector (system root)

def _raw(db: Session, key: str) -> dict:
    row = db.get(AppSetting, key)
    try:
        got = json.loads(row.value) if row is not None and row.value else {}
    except (ValueError, TypeError):
        got = {}
    return got if isinstance(got, dict) else {}


def _store(db: Session, key: str, value: dict) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=json.dumps(value, default=str)))
    else:
        row.value = json.dumps(value, default=str)
    db.commit()


def config(db: Session) -> dict:
    got = _raw(db, KEY)
    out = {k: got.get(k, v) for k, v in DEFAULTS.items() if k not in ("courses", "completions")}
    for part in ("courses", "completions"):
        mine = got.get(part) if isinstance(got.get(part), dict) else {}
        out[part] = {**DEFAULTS[part], **{k: v for k, v in mine.items() if k != "fields"},
                     "fields": {**DEFAULTS[part]["fields"], **(mine.get("fields") or {})}}
    out["first_sync_from"] = out["first_sync_from"] or (date.today() - timedelta(days=90)).isoformat()
    return out


def secret(db: Session) -> str:
    from app.services import secretbox
    return secretbox.open_(_raw(db, KEY).get("secret_enc")) or ""


def state(db: Session) -> dict:
    return _raw(db, STATE)


def _save_state(db: Session, st: dict) -> None:
    _store(db, STATE, st)


def root_view(db: Session) -> dict:
    from app.services import central_settings
    cfg, key = config(db), secret(db)
    return {**cfg, "secret_set": bool(key), "secret_hint": central_settings.hint(key), "state": hr_state(db)}


def _clean(data: dict, cur: dict) -> dict:
    """The connector from the root's form (nothing saved here)."""
    mode = data.get("mode", cur["mode"])
    if mode not in MODES:
        raise _err("mode", "Off, file import only, or REST")
    out = {**cur, "mode": mode}
    name = str(data.get("name", cur["name"]) or "").strip()
    if mode != "off" and not 2 <= len(name) <= 60:
        raise _err("name", "The LMS's name people see, 2 to 60 characters (e.g. SV University)")
    out["name"] = name[:60]
    match = data.get("match_by", cur["match_by"])
    if match not in MATCH:
        raise _err("match_by", "E-mail or employee code")
    out["match_by"] = match
    first = str(data.get("first_sync_from", cur["first_sync_from"]) or "")[:10]
    try:
        d = date.fromisoformat(first)
    except ValueError:
        raise _err("first_sync_from", "A date like 2026-09-01") from None
    if d > date.today() or d < date.today() - timedelta(days=5 * 366):
        raise _err("first_sync_from", "A date within the last 5 years")
    out["first_sync_from"] = d.isoformat()
    if mode != "rest":
        return out
    base = str(data.get("base_url", cur["base_url"]) or "").strip().rstrip("/")
    try:
        lms_rest.check_address(base)
    except LmsError as e:
        raise _err("base_url", str(e)) from None
    out["base_url"] = base[:300]
    auth = data.get("auth", cur["auth"])
    if auth not in AUTHS:
        raise _err("auth", "Bearer token, API key header, or user name and password")
    out["auth"] = auth
    header = str(data.get("header_name", cur["header_name"]) or "").strip()
    if auth == "header" and not HEADER_RE.match(header):
        raise _err("header_name", "The header's name, like X-API-Key")
    out["header_name"] = header or "X-API-Key"
    user = str(data.get("username", cur["username"]) or "").strip()
    if auth == "basic" and not 1 <= len(user) <= 120:
        raise _err("username", "The user name the LMS gave")
    out["username"] = user[:120]
    try:
        hours = int(data.get("every_hours", cur["every_hours"]))
    except (TypeError, ValueError):
        hours = 0
    if not 1 <= hours <= 48:
        raise _err("every_hours", "Every 1 to 48 hours")
    out["every_hours"] = hours
    for part, fields in (("courses", COURSE_FIELDS), ("completions", COMPLETION_FIELDS)):
        given = data.get(part) if isinstance(data.get(part), dict) else {}
        p = {**cur[part], **{k: v for k, v in given.items() if k != "fields"},
             "fields": {**cur[part]["fields"], **(given.get("fields") or {})}}
        path = str(p.get("path") or "").strip()
        if not path.startswith("/") or len(path) > 200 or " " in path:
            raise _err(f"{part}.path", "The path on the LMS, starting with /")
        p["path"] = path
        for k in ("list_field", "next_field", "page_param", "since_param"):
            v = str(p.get(k) or "").strip()
            if not NAME_RE.match(v):
                raise _err(f"{part}.{k}", "Letters, digits, _ and . only")
            p[k] = v
        clean_fields = {}
        for f in fields:
            v = str(p["fields"].get(f) or "").strip()
            if not NAME_RE.match(v):
                raise _err(f"{part}.fields.{f}", "Letters, digits, _ and . only")
            clean_fields[f] = v
        need = ("id", "title") if part == "courses" else ("user", "course_id", "completed_at")
        for f in need:
            if not clean_fields[f]:
                raise _err(f"{part}.fields.{f}", "This field is needed")
        p["fields"] = clean_fields
        if part == "completions":
            p["since_is_updated"] = bool(p.get("since_is_updated"))
            p["done_values"] = [str(x).strip().lower()[:40] for x in (p.get("done_values") or []) if str(x).strip()][:10]
        out[part] = {k: p[k] for k in DEFAULTS[part]}
    return out


def _key_for(data_secret: str | None, cur_key: str, cur: dict, new: dict) -> str:
    """None keeps the saved key, but only for the same server: a saved key never goes to another address."""
    if data_secret is not None:
        return data_secret
    if cur_key and urlparse(cur["base_url"]).hostname != urlparse(new["base_url"]).hostname:
        raise _err("secret", "Type the key for this server (a saved key is never sent to another address)")
    return cur_key


def _try(new: dict, key: str) -> int:
    if not key:
        raise _err("secret", "The LMS's key or password is needed")
    items, _ = lms_rest.fetch_page(new, key, "courses", None)
    return len(items)


def check(db: Session, actor, data: dict, data_secret: str | None, request=None) -> dict:
    """Try the connection without saving."""
    cur = config(db)
    new = _clean(data, cur)
    if new["mode"] != "rest":
        return {"ok": True, "courses_seen": None, "error": None}
    key = _key_for(data_secret, secret(db), cur, new)
    try:
        n, error = _try(new, key), None
    except LmsError as e:
        n, error = None, str(e)
    actor.audit(db, "lms_settings_tested", {"ok": error is None, "host": urlparse(new["base_url"]).hostname},
                request=request, resource_type="settings", resource_id="lms")
    return {"ok": error is None, "courses_seen": n, "error": error}


def save(db: Session, actor, data: dict, data_secret: str | None, request=None) -> dict:
    """Saved only after a REST connector's LMS answered ("Nothing was saved." otherwise). Audited without the key."""
    from app.services import secretbox
    cur, cur_key = config(db), secret(db)
    new = _clean(data, cur)
    key = cur_key
    if new["mode"] == "rest":
        key = _key_for(data_secret, cur_key, cur, new)
        try:
            _try(new, key)
        except LmsError as e:
            raise AppError(400, f"{e}. Nothing was saved.", "lms_check_failed") from None
    elif data_secret is not None:
        key = data_secret
    _store(db, KEY, {**new, "secret_enc": secretbox.seal(key) if key else None})
    changed = sorted(k for k in new if new[k] != cur.get(k))
    actor.audit(db, "lms_settings_changed", {"mode": new["mode"], "changed": changed,
                                             "key_changed": key != cur_key}, request=request,
                resource_type="settings", resource_id="lms")
    return root_view(db)


# ─────────────────────────────────────────────────────────────── what HR sees

def hr_state(db: Session) -> dict:
    from app.services import central_settings, learning_nudges
    cfg, st = config(db), state(db)
    last = db.query(LmsSyncRun).order_by(LmsSyncRun.id.desc()).first()
    every = timedelta(hours=int(cfg["every_hours"] or 6))
    nxt = st.get("next_try_at") if st.get("fails") else (
        _iso(_parse(st["last_ok_at"]) + every) if st.get("last_ok_at") else None)
    return {"mode": cfg["mode"], "name": cfg["name"], "configured": cfg["mode"] != "off",
            "every_hours": cfg["every_hours"], "match_by": cfg["match_by"],
            "last_ok_at": st.get("last_ok_at"), "last_try_at": st.get("last_try_at"),
            "last_error": central_settings.scrub(st.get("last_error"), cfg.get("base_url") or None),
            "fails": st.get("fails") or 0, "next_try_at": nxt if cfg["mode"] == "rest" else None,
            "partial": bool(st.get("resume")), "running": learning_nudges.lease_state(db, "lms_sync")["running"],
            "last_run": {"trigger": last.trigger, "started_at": _iso(last.started_at), "ok": last.ok,
                         "counts": last.counts or {}} if last else None}


def hr_view(db: Session, user: Employee) -> dict:
    from app.services import org_scope
    counts = {"courses": db.query(LmsCourse.id).count(),
              "mapped": db.query(LmsCourse.id).filter(LmsCourse.course_id.isnot(None)).count(),
              "changed": sum(1 for (c,) in db.query(LmsCourse.changed).filter(LmsCourse.course_id.isnot(None))
                             if c),
              "unmatched": db.query(LmsCompletion.id).filter(LmsCompletion.status.in_(("no_person", "not_mapped")))
              .count()}
    return {**hr_state(db), "counts": counts, "group_hr": org_scope.is_group_hr(db, user)}


def courses_view(db: Session, which: str | None = None) -> list[dict]:
    q = db.query(LmsCourse)
    if which == "unmapped":
        q = q.filter(LmsCourse.course_id.is_(None), LmsCourse.active == True)  # noqa: E712
    elif which == "mapped":
        q = q.filter(LmsCourse.course_id.isnot(None))
    elif which == "gone":
        q = q.filter(LmsCourse.active == False)  # noqa: E712
    rows = q.order_by(LmsCourse.title).limit(2000).all()
    titles = {c.id: c.title for c in db.query(Course).filter(Course.id.in_({r.course_id for r in rows} - {None} or {-1}))}
    waiting = dict(db.query(LmsCompletion.external_course_id, func.count(LmsCompletion.id))
                   .filter(LmsCompletion.status == "not_mapped").group_by(LmsCompletion.external_course_id).all())
    out = [{"id": r.id, "external_id": r.external_id, "title": r.title, "url": r.url, "category": r.category,
            "minutes": r.minutes, "active": r.active, "course_id": r.course_id,
            "course": titles.get(r.course_id), "changed": r.changed or {}, "waiting": waiting.get(r.external_id, 0),
            "first_seen_at": _iso(r.first_seen_at), "last_seen_at": _iso(r.last_seen_at)} for r in rows]
    return [x for x in out if x["changed"]] if which == "changed" else out


def completions_view(db: Session, status: str | None = None, limit: int = 500) -> list[dict]:
    q = db.query(LmsCompletion)
    if status == "unmatched":
        q = q.filter(LmsCompletion.status.in_(("no_person", "not_mapped")))
    elif status:
        q = q.filter(LmsCompletion.status == status)
    return _completion_rows(db, q.order_by(LmsCompletion.id.desc()).limit(limit).all())


def _completion_rows(db: Session, rows: list[LmsCompletion]) -> list[dict]:
    people = {e.id: e for e in db.query(Employee).filter(Employee.id.in_({r.employee_id for r in rows} - {None} or {-1}))}
    lcs = {c.id: c for c in db.query(LmsCourse).filter(LmsCourse.id.in_({r.lms_course_id for r in rows} - {None} or {-1}))}
    return [{"id": r.id, "user": r.external_user, "external_course_id": r.external_course_id,
             "course": lcs[r.lms_course_id].title if r.lms_course_id in lcs else None,
             "employee_id": r.employee_id, "name": people[r.employee_id].name if r.employee_id in people else None,
             "employee_code": people[r.employee_id].employee_code if r.employee_id in people else None,
             "completed_at": _iso(r.completed_at), "score": r.score, "status": r.status, "reason": r.reason,
             "source": r.source, "received_at": _iso(r.received_at), "assignment_id": r.assignment_id} for r in rows]


# ─────────────────────────────────────────────────────────────── links for the learning pages

def mapped_course_ids(db: Session) -> set[int]:
    return {cid for (cid,) in db.query(LmsCourse.course_id).filter(LmsCourse.course_id.isnot(None))}


def is_lms_course(db: Session, course_id: int | None) -> bool:
    return bool(course_id) and db.query(LmsCourse.id).filter(LmsCourse.course_id == course_id).first() is not None


def links_for(db: Session, course_ids) -> dict[int, dict]:
    """{course id: {name, external_id, url}}: the URL is the HRMS course's own link item (what HR approved)."""
    ids = set(course_ids or [])
    if not ids:
        return {}
    rows = db.query(LmsCourse).filter(LmsCourse.course_id.in_(ids)).all()
    if not rows:
        return {}
    name = config(db)["name"] or "the LMS"
    links = {}
    for it in (db.query(CourseItem).filter(CourseItem.course_id.in_({r.course_id for r in rows}),
                                           CourseItem.kind == "link").order_by(CourseItem.sort)):
        links.setdefault(it.course_id, it.url)
    return {r.course_id: {"name": name, "external_id": r.external_id, "url": links.get(r.course_id)} for r in rows}


def course_link(db: Session, course_id: int) -> dict | None:
    return links_for(db, {course_id}).get(course_id)


# ─────────────────────────────────────────────────────────────── the catalogue

def _same_host(a: str | None, b: str | None) -> bool:
    ua, ub = urlparse(a or ""), urlparse(b or "")
    return bool(ua.hostname) and (ua.scheme, ua.hostname, ua.port) == (ub.scheme, ub.hostname, ub.port)


def _move_link(db: Session, course_id: int, old: str | None, new: str) -> int:
    n = 0
    for it in db.query(CourseItem).filter(CourseItem.course_id == course_id, CourseItem.kind == "link"):
        if it.url == old or (old is None and n == 0):
            it.url = new[:500]
            n += 1
    return n


def upsert_course(db: Session, it: dict, now: datetime, counts: dict, by: int | None = None) -> LmsCourse:
    lc = db.query(LmsCourse).filter(LmsCourse.external_id == it["external_id"]).first()
    if lc is None:
        lc = LmsCourse(external_id=it["external_id"], title=it["title"], description=it.get("description"),
                       url=it.get("url"), category=it.get("category"), minutes=it.get("minutes"),
                       active=it.get("active", True), remote_updated_at=it.get("remote_updated_at"),
                       first_seen_at=now, last_seen_at=now, changed={})
        db.add(lc)
        counts["courses_new"] = counts.get("courses_new", 0) + 1
        return lc
    diff = {f: (getattr(lc, f), it.get(f)) for f in ("title", "url", "minutes", "description", "category", "active")
            if f in it and it.get(f) != getattr(lc, f)}
    if diff:
        counts["courses_changed"] = counts.get("courses_changed", 0) + 1
        if lc.course_id:
            ch = dict(lc.changed or {})
            if "url" in diff and diff["url"][1]:
                old, new = diff["url"]
                if old and _same_host(old, new):
                    _move_link(db, lc.course_id, old, new)
                    _audit(db, "lms_link_followed", by, {"lms_course": lc.external_id, "course_id": lc.course_id,
                                                          "url": new}, rid=lc.id)
                else:
                    ch["url"] = {"from": old, "to": new}
            if "title" in diff:
                c = db.get(Course, lc.course_id)
                if c is not None and c.title != it["title"][:160]:
                    ch["title"] = {"from": c.title, "to": it["title"][:160]}
            if "active" in diff and it.get("active"):
                ch.pop("gone", None)
            elif "active" in diff:
                ch["gone"] = True
            lc.changed = ch
        for f, (_, v) in diff.items():
            setattr(lc, f, v)
    lc.remote_updated_at = it.get("remote_updated_at") or lc.remote_updated_at
    lc.last_seen_at = now
    return lc


def _mark_gone(db: Session, started: datetime, counts: dict) -> None:
    for lc in db.query(LmsCourse).filter(LmsCourse.active == True, LmsCourse.last_seen_at < started):  # noqa: E712
        lc.active = False
        if lc.course_id:
            lc.changed = {**(lc.changed or {}), "gone": True}
        counts["courses_gone"] = counts.get("courses_gone", 0) + 1


# ─────────────────────────────────────────────────────────────── completions

def _key(it: dict) -> str:
    if it.get("id"):
        return str(it["id"])[:120]
    raw = f"{it['user'].strip().lower()}|{it['course_id']}|{it['completed_at'].date().isoformat()}"
    return "h:" + hashlib.sha256(raw.encode()).hexdigest()[:40]


def _person(db: Session, cfg: dict, value: str | None) -> Employee | None:
    v = (value or "").strip()
    if not v:
        return None
    q = db.query(Employee).execution_options(skip_scope=True)
    q = q.filter(Employee.employee_code == v) if cfg["match_by"] == "employee_code" else \
        q.filter(func.lower(Employee.email) == v.lower())
    return q.order_by(Employee.is_active.desc(), Employee.id.desc()).first()


def decide(db: Session, cfg: dict, user: str | None, course_ext: str | None, completed_at: datetime,
           employee: Employee | None = None) -> dict:
    """What a completion would do (nothing is written): status, reason and what it found."""
    lc = db.query(LmsCourse).filter(LmsCourse.external_id == course_ext).first() if course_ext else None
    emp = employee or _person(db, cfg, user)
    out = {"lc": lc, "employee": emp, "course": None, "open": None, "last": None}
    if emp is None:
        what = "employee code" if cfg["match_by"] == "employee_code" else "e-mail"
        return {**out, "status": "no_person", "reason": f"No employee with this {what}"}
    course = db.get(Course, lc.course_id) if lc is not None and lc.course_id else None
    if course is None:
        return {**out, "status": "not_mapped", "reason": "The LMS course is not linked to an HRMS course"}
    out["course"] = course
    last = (db.query(CourseAssignment).execution_options(skip_scope=True)
            .filter(CourseAssignment.employee_id == emp.id, CourseAssignment.course_id == course.id,
                    CourseAssignment.status.in_(("passed", "expired")), CourseAssignment.completed_at.isnot(None))
            .order_by(CourseAssignment.completed_at.desc()).first())
    if last is not None and last.completed_at >= completed_at:
        return {**out, "last": last, "status": "already_passed", "reason": "Passed in the HRMS on or after this date"}
    out["open"] = (db.query(CourseAssignment).execution_options(skip_scope=True)
                   .filter(CourseAssignment.employee_id == emp.id, CourseAssignment.course_id == course.id,
                           CourseAssignment.status.in_(OPEN)).order_by(CourseAssignment.id.desc()).first())
    return {**out, "status": "applied", "reason": None}


def apply_row(db: Session, cfg: dict, row: LmsCompletion, employee: Employee | None = None,
              by: Employee | None = None) -> LmsCompletion:
    from app.services import learning
    d = decide(db, cfg, row.external_user, row.external_course_id, row.completed_at, employee)
    row.lms_course_id = d["lc"].id if d["lc"] is not None else row.lms_course_id
    row.employee_id = d["employee"].id if d["employee"] is not None else None
    row.status, row.reason = d["status"], d["reason"]
    if d["status"] == "already_passed":
        row.assignment_id = d["last"].id
    if d["status"] != "applied":
        return row
    a = d["open"] or learning._new_assignment(db, d["course"], d["employee"], None, "lms")
    score = int(round(row.score)) if row.score is not None and 0 <= row.score <= 100 else None
    learning._start(a)
    learning.pass_assignment(db, a, score, by=by, when=row.completed_at, via="lms",
                             tell=row.completed_at >= datetime.utcnow() - timedelta(days=TELL_DAYS))
    row.assignment_id, row.applied_at, row.applied_by = a.id, datetime.utcnow(), by.id if by else None
    return row


def receive(db: Session, cfg: dict, it: dict, source: str, run: LmsSyncRun | None, counts: dict) -> LmsCompletion | None:
    """A completion from the LMS: dropped when already received (its key), else kept and applied."""
    key = _key(it)
    if db.query(LmsCompletion.id).execution_options(skip_scope=True).filter(LmsCompletion.external_key == key).first():
        counts["duplicates"] = counts.get("duplicates", 0) + 1
        return None
    row = LmsCompletion(external_key=key, external_user=it["user"][:254], external_course_id=it["course_id"][:120],
                        completed_at=it["completed_at"], score=it.get("score"), source=source,
                        sync_run_id=run.id if run is not None else None, status="no_person")
    db.add(row)
    db.flush()                                       # a second copy in the same page finds it
    apply_row(db, cfg, row)
    counts["completions"] = counts.get("completions", 0) + 1
    group = "applied" if row.status == "applied" else "already_passed" if row.status == "already_passed" else "unmatched"
    counts[group] = counts.get(group, 0) + 1
    return row


def apply_waiting(db: Session, cfg: dict, lc: LmsCourse) -> int:
    n = 0
    for row in (db.query(LmsCompletion).execution_options(skip_scope=True)
                .filter(LmsCompletion.status == "not_mapped", LmsCompletion.external_course_id == lc.external_id)
                .order_by(LmsCompletion.completed_at)):
        apply_row(db, cfg, row)
        n += int(row.status == "applied")
    db.commit()
    return n


def apply_one(db: Session, hr: Employee, row: LmsCompletion, employee_id: int | None, note: str | None,
              request=None) -> dict:
    """Group HR: try a kept completion again, or give it to a person they pick (a note is required)."""
    cfg = config(db)
    if row.status not in ("no_person", "not_mapped"):
        raise AppError(409, "This completion was applied already", "already_applied")
    emp = None
    if employee_id:
        note = (note or "").strip()
        if len(note) < 3:
            raise _err("note", "Say why this completion belongs to this person")
        emp = db.get(Employee, int(employee_id))
        if emp is None:
            raise _err("employee_id", "Pick an employee")
    apply_row(db, cfg, row, employee=emp, by=hr if emp is not None else None)
    db.commit()
    _audit(db, "lms_completion_applied", hr.id, {"completion": row.id, "employee_id": row.employee_id,
                                                 "status": row.status, "note": note if emp else None},
           request=request, rid=row.id)
    return _completion_rows(db, [row])[0]


# ─────────────────────────────────────────────────────────────── mapping

def _ensure_link(db: Session, c: Course, lc: LmsCourse) -> None:
    if any(it.kind == "link" for it in c.items):
        return
    if not lc.url:
        raise AppError(409, "The LMS gave no link for this course: pick a course that has one", "no_link")
    c.items.append(CourseItem(course_id=c.id, kind="link", title=None, url=lc.url, tr={}, sort=len(c.items)))


def map_course(db: Session, hr: Employee, lc: LmsCourse, course_id: int | None = None, create: dict | None = None,
               request=None) -> dict:
    from app.services import learning
    cfg = config(db)
    if lc.course_id:
        raise AppError(409, "This LMS course is linked already: unlink it first", "already_mapped")
    if course_id:
        c = db.get(Course, int(course_id))
        if c is None:
            raise _err("course_id", "Pick a course")
        if db.query(LmsCourse.id).filter(LmsCourse.course_id == c.id).first():
            raise AppError(409, "That course is linked to another LMS course", "course_mapped")
        _ensure_link(db, c, lc)
    else:
        if not lc.url:
            raise AppError(409, "The LMS gave no link for this course: link it to a course that has one", "no_link")
        create = create or {}
        mins = lc.minutes if lc.minutes and 1 <= lc.minutes <= 1440 else None
        c = learning.save_course(db, hr, None, {
            "title": lc.title[:160], "description": (lc.description or "")[:5000] or None,
            "category": create.get("category") or "other", "est_minutes": mins, "mandatory": create.get("mandatory"),
            "items": [{"kind": "link", "url": lc.url}]}, request=request)   # untitled: the player's own words
    lc.course_id, lc.changed = c.id, {}
    db.commit()
    n = apply_waiting(db, cfg, lc)
    _audit(db, "lms_course_mapped", hr.id, {"lms_course": lc.external_id, "course_id": c.id, "made": not course_id,
                                            "applied": n}, request=request, rid=lc.id)
    return {"course_id": c.id, "applied": n}


def unmap(db: Session, hr: Employee, lc: LmsCourse, request=None) -> None:
    cid = lc.course_id
    lc.course_id, lc.changed = None, {}
    db.commit()
    _audit(db, "lms_course_unmapped", hr.id, {"lms_course": lc.external_id, "course_id": cid}, request=request,
           rid=lc.id)


def apply_change(db: Session, hr: Employee, lc: LmsCourse, field: str, request=None) -> dict:
    ch = dict(lc.changed or {})
    if field not in ("title", "url") or field not in ch or not lc.course_id:
        raise AppError(409, "Nothing to apply", "no_change")
    c = db.get(Course, lc.course_id)
    if field == "title":
        c.title = str(ch["title"]["to"])[:160]
    else:
        _move_link(db, c.id, ch["url"].get("from"), str(ch["url"]["to"]))
    ch.pop(field)
    lc.changed = ch
    db.commit()
    _audit(db, "lms_course_change_applied", hr.id, {"lms_course": lc.external_id, "field": field}, request=request,
           rid=lc.id)
    return {"changed": ch}


# ─────────────────────────────────────────────────────────────── the sync

def _since(cfg: dict, st: dict, now: datetime) -> tuple[datetime, bool]:
    """(since, a daily re-read): the cursor minus an overlap (1 h with an updated-since filter, else 48 h)."""
    comp = cfg["completions"]
    cursor = _parse(st.get("cursor"))
    if cursor is None:
        return datetime.combine(date.fromisoformat(cfg["first_sync_from"]), datetime.min.time()), False
    since = cursor - (timedelta(hours=1) if comp["since_is_updated"] else timedelta(hours=48))
    if not comp["since_is_updated"] and st.get("last_reread_on") != now.date().isoformat():
        return min(since, now - timedelta(days=30)), True
    return since, False


def run_sync(db: Session, trigger: str = "schedule", by: int | None = None) -> LmsSyncRun:
    cfg, key, st = config(db), secret(db), state(db)
    now = datetime.utcnow()
    run = LmsSyncRun(trigger=trigger, started_at=now, cursor_before=st.get("cursor"), counts={}, by_id=by)
    db.add(run)
    db.commit()
    counts: dict = {}
    pages = 0
    st["last_try_at"] = _iso(now)
    try:
        if cfg["mode"] != "rest":
            raise LmsError("The LMS has no API connection here (file import only)")
        pos, complete = None, False
        for _ in range(CATALOGUE_PAGES):
            items, nxt = lms_rest.fetch_page(cfg, key, "courses", pos)
            pages += 1
            for raw in items:
                it = lms_rest.course_item(cfg, raw)
                if it:
                    upsert_course(db, it, now, counts)
            db.commit()
            if nxt is None:
                complete = True
                break
            pos = nxt
        if complete:
            _mark_gone(db, now, counts)
            db.commit()
        resume = st.get("resume")
        if resume:
            since, pos = _parse(resume["since"]), resume.get("pos")
            started, reread = _parse(resume["started"]) or now, bool(resume.get("reread"))
        else:
            (since, reread), pos, started = _since(cfg, st, now), None, now
        finished = False
        for _ in range(PAGES_PER_RUN):
            items, nxt = lms_rest.fetch_page(cfg, key, "completions", pos, since)
            pages += 1
            for raw in items:
                it = lms_rest.completion_item(cfg, raw)
                if it:
                    receive(db, cfg, it, "api", run, counts)
            db.commit()
            if nxt is None:
                finished = True
                break
            pos = nxt
            st["resume"] = {"since": _iso(since), "pos": pos, "started": _iso(started), "reread": reread}
            _save_state(db, st)
        if finished:
            st["cursor"] = _iso(started)
            st.pop("resume", None)
            if reread:
                st["last_reread_on"] = now.date().isoformat()
        run.ok, run.cursor_after = True, st.get("cursor")
        st.update(last_ok_at=_iso(now), last_error=None, fails=0, next_try_at=None)
    except Exception as err:  # noqa: BLE001  (the LMS or its answer: retried later, nothing lost)
        db.rollback()
        text = str(err) if isinstance(err, LmsError) else f"The sync stopped ({type(err).__name__})"
        if not isinstance(err, LmsError):
            log.exception("lms: sync stopped")
        fails = int(st.get("fails") or 0) + 1
        run.ok, run.error = False, text[:300]
        st.update(fails=fails, last_error=text[:300], next_try_at=_iso(now + BACKOFF[min(fails, len(BACKOFF)) - 1]))
    run.finished_at, run.pages, run.counts = datetime.utcnow(), pages, counts
    db.commit()
    _save_state(db, st)
    _audit(db, "lms_synced" if run.ok else "lms_sync_failed", by, {"trigger": trigger, "pages": pages,
                                                                   "counts": counts, "error": run.error}, rid=run.id)
    return run


def due(db: Session, now: datetime | None = None) -> bool:
    cfg = config(db)
    if cfg["mode"] != "rest":
        return False
    st, now = state(db), now or datetime.utcnow()
    if st.get("fails"):
        return now >= (_parse(st.get("next_try_at")) or now)
    if st.get("resume"):
        return True
    last = _parse(st.get("last_ok_at"))
    return last is None or now >= last + timedelta(hours=int(cfg["every_hours"] or 6))


def tick(db: Session) -> LmsSyncRun | None:
    """The scheduler's 15-minute job: a sync when one is due, one at a time."""
    from app.services import learning_nudges
    if not due(db):
        return None
    if not learning_nudges.take_lease(db, "lms_sync", LEASE_MINUTES, "scheduler", {"started_at": _iso(datetime.utcnow())}):
        return None
    run = None
    try:
        run = run_sync(db, "schedule")
    finally:
        learning_nudges.end_lease(db, "lms_sync", {"finished_at": _iso(datetime.utcnow()),
                                                   "ok": run.ok if run else False})
    return run


def start_sync(db: Session, hr: Employee, request=None) -> dict:
    from app.services import learning_nudges
    if config(db)["mode"] != "rest":
        raise AppError(409, "The LMS has no API connection here: import a file, or ask your system admin to set it up",
                       "lms_not_set_up")
    if not learning_nudges.take_lease(db, "lms_sync", LEASE_MINUTES, f"hr:{hr.id}",
                                      {"started_at": _iso(datetime.utcnow()), "by": hr.name}):
        raise AppError(409, "A sync is running now: wait for it to end", "sync_running")
    _audit(db, "lms_sync_started", hr.id, {}, request=request)
    learning_nudges.spawn(_sync_now, hr.id)
    return hr_state(db)


def _sync_now(by: int) -> None:
    from app.services import learning_nudges
    db = learning_nudges._session()
    run = None
    try:
        run = run_sync(db, "manual", by)
    except Exception:  # noqa: BLE001
        log.exception("lms: Sync Now stopped")
        db.rollback()
    finally:
        learning_nudges.end_lease(db, "lms_sync", {"finished_at": _iso(datetime.utcnow()),
                                                   "ok": run.ok if run else False})
        db.close()
