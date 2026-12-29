"""
Phase 16 B: the company feed, announcements, celebrations and awards.

The stream      posts whose audience includes me (HR: every post in their scope, hidden ones marked), pinned first,
                then newest first, with 15 C's public praise merged in at read time (rows are not copied).
                Cursor pagination over (created_at, source, id). Praise items are READ-ONLY in the feed: no
                reactions or comments (they live on the Feedback page; the sender decides who sees them).
Audience        None = everyone, else {entity_ids, location_ids, department_ids}: a person is in it when they
                match EVERY list that is not empty. Someone with no site is at the default site (as broadcast does).
                A scoped HR Head's "everyone" means everyone in their entities.
Announcements   HR: text, an optional photo (8 MB, checked by its content), the audience, pinned or not; an in-app
                notification always, WhatsApp only when HR ticks it (messaging respects each person's opt-in).
                Read count: an announcement shown to someone in the audience (in the feed or opened) is a read
Reactions       👍 👏 ❤️ 🎉, each at most once per person. Comments: anyone in the audience; the author deletes
                their own; anyone reports one (HR's Inbox); HR hides / unhides posts and comments (audited)
Celebrations    run_daily(db, today=None): birthdays (day and month only, never the year), work anniversaries
                (whole years since joining, 1 or more) and a welcome on the first day, each posted once
                (feed_posts.dedupe_key) for the person's site and department, in the site's local date. Switched
                off in My profile = left out. Managers are reminded in the app the day before. Never for inactive people
Awards          HR sets one up (name, site, period); managers nominate their direct reports at that site with a
                reason; HR picks the winner: an "award" post for the site and a signed certificate PDF published to
                the person's documents. No points.

For 16 A        create_post(db, author, kind, text, audience=None, ref=None, pinned=False) -> FeedPost
For the Inbox   inbox_items(db, user): "feed_report" (HR: a reported comment; hide / keep) and "award_nomination"
                (managers: an award open for nominations they haven't nominated for; no actions)
"""
from __future__ import annotations

import base64
import calendar
import logging
import os
import re
import secrets
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.feed import (POST_KINDS, REACTION_EMOJI, REACTIONS, Award, AwardNomination, FeedComment, FeedPost,
                             FeedReaction, PostRead)
from app.services import profile_photo

log = logging.getLogger(__name__)

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "feed")
MAX_IMAGE = 8 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg": (b"\xff\xd8",), "image/png": (b"\x89PNG",), "image/webp": (b"RIFF",)}
PAGE = 20
KIND_LABELS = {"announcement": "Announcement", "birthday": "Birthday", "anniversary": "Work anniversary",
               "welcome": "Welcome", "award": "Award", "survey_result": "Survey result", "praise": "Praise"}
PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
AUDIENCE_KEYS = ("entity_ids", "location_ids", "department_ids")
TOP = (datetime(9999, 12, 31), 9, 0)            # a cursor before everything (the first page was all pinned posts)


def _err(field: str, msg: str) -> HTTPException:
    loc = [int(p) if p.isdigit() else p for p in field.split(".")]
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) and d.tzinfo is None else "")


def is_hr(user: Employee | None) -> bool:
    return user is not None and user.role == "admin"


def _emp(e: Employee | None) -> dict | None:
    from app.services.profile_photo import version
    return {"id": e.id, "name": e.name, "employee_code": e.employee_code, "photo": version(e)} if e else None


def _clean_text(v, field: str, lo: int, hi: int, msg: str) -> str:
    s = re.sub(r"[ \t]+", " ", str(v or "")).strip()
    if len(s) < lo:
        raise _err(field, msg)
    if len(s) > hi:
        raise _err(field, f"At most {hi} characters")
    return s


def _audit(db: Session, action: str, by: int | None, details: dict, rtype: str, rid: int | None, request=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, details, request=request, resource_type=rtype, resource_id=rid)


def _tell(db: Session, ids, title: str, message: str | None, link: str, by: int | None = None,
          category: str = "general") -> None:
    from app.services.notification_service import notify
    for pid in {i for i in ids if i}:
        notify(db, pid, title=title, message=message, category=category, link=link, created_by=by, commit=False)


def _hr_ids(db: Session) -> list[int]:
    return [i for (i,) in db.query(Employee.id).filter(Employee.role == "admin", Employee.is_active == True)]  # noqa: E712


def _scope(db: Session, user: Employee):
    from app.services import org_scope
    return org_scope.current(db) if is_hr(user) else None


# ─────────────────────────────────────────────────────────────── who is where

class People:
    """Each person's site (the default site when they have none, or theirs is closed), its entity and timezone."""

    def __init__(self, db: Session):
        from app.models.location import Location
        from app.services import org_scope
        locs = db.query(Location).execution_options(skip_scope=True).all()
        self.active = {loc.id for loc in locs if loc.is_active}
        self.loc_entity = {loc.id: loc.entity_id for loc in locs}
        self.loc_name = {loc.id: loc.name for loc in locs}
        self.loc_tz = {loc.id: loc.timezone for loc in locs}
        dflt = next((loc for loc in locs if loc.is_default and loc.is_active), None)
        self.default_loc = dflt.id if dflt else None
        ent = org_scope.default_entity(db)
        self.default_entity = ent.id if ent else None

    def site(self, e: Employee) -> int | None:
        return e.location_id if e.location_id in self.active else self.default_loc

    def entity(self, e: Employee) -> int | None:
        s = self.site(e)
        return (self.loc_entity.get(s) if s else None) or self.default_entity

    def matches(self, audience: dict | None, e: Employee) -> bool:
        a = audience or {}
        if a.get("entity_ids") and self.entity(e) not in a["entity_ids"]:
            return False
        if a.get("location_ids") and self.site(e) not in a["location_ids"]:
            return False
        if a.get("department_ids") and e.department_id not in a["department_ids"]:
            return False
        return True

    def local_today(self, e: Employee) -> date:
        from app.services import location_service
        tz = self.loc_tz.get(self.site(e)) or location_service.FALLBACK_TIMEZONE
        return location_service.now_in(tz).date()


def _norm_audience(audience: dict | None) -> dict | None:
    """{entity_ids, location_ids, department_ids} with the empty lists left out; None = everyone."""
    if not audience:
        return None
    out = {}
    for k in AUDIENCE_KEYS:
        ids = sorted({int(x) for x in (audience.get(k) or []) if str(x).strip().lstrip("-").isdigit()})
        if ids:
            out[k] = ids
    return out or None


def clean_audience(db: Session, hr: Employee, raw: dict | None) -> dict | None:
    """HR's choice, checked: the ids exist; a scoped HR Head stays within their entities."""
    from app.models.department import Department
    from app.models.location import Location
    from app.models.org import LegalEntity
    if raw is not None and not isinstance(raw, dict):
        raise _err("audience", "Choose who should see it")
    a = _norm_audience(raw)
    if a:
        for key, model, what in (("entity_ids", LegalEntity, "company"), ("location_ids", Location, "site"),
                                 ("department_ids", Department, "department")):
            ids = a.get(key) or []
            found = {i for (i,) in db.query(model.id).filter(model.id.in_(ids))} if ids else set()
            if set(ids) - found:
                raise _err(f"audience.{key}", f"Choose a {what} from the list")
    scope = _scope(db, hr)
    if scope is not None:
        if a is None or not (a.get("entity_ids") or a.get("location_ids")):
            a = {**(a or {}), "entity_ids": sorted(scope.entity_ids)}          # "everyone" = everyone they look after
        if set(a.get("entity_ids") or []) - set(scope.entity_ids):
            raise _err("audience.entity_ids", "Choose one of the companies you look after")
        if set(a.get("location_ids") or []) - set(scope.location_ids):
            raise _err("audience.location_ids", "Choose one of the sites you look after")
    return a


def audience_label(db: Session, audience: dict | None, names: dict | None = None) -> str:
    if not audience:
        return "Everyone"
    names = names or _names(db)
    parts = []
    for key in AUDIENCE_KEYS:
        ids = audience.get(key) or []
        if ids:
            parts.append(", ".join(names[key].get(i, f"#{i}") for i in ids))
    return " · ".join(parts) or "Everyone"


def _names(db: Session) -> dict:
    from app.models.department import Department
    from app.models.location import Location
    from app.models.org import LegalEntity
    return {"entity_ids": dict(db.query(LegalEntity.id, LegalEntity.name).execution_options(skip_scope=True).all()),
            "location_ids": dict(db.query(Location.id, Location.name).execution_options(skip_scope=True).all()),
            "department_ids": dict(db.query(Department.id, Department.name).all())}


def audience_members(db: Session, audience: dict | None, ctx: People | None = None) -> list[Employee]:
    """The active people an audience reaches (a scoped HR Head's request: only those they may see)."""
    ctx = ctx or People(db)
    return [e for e in db.query(Employee).filter(Employee.is_active == True).all()  # noqa: E712
            if ctx.matches(audience, e)]


def _hr_sees(scope, p: FeedPost) -> bool:
    if scope is None:
        return True
    a = p.audience or {}
    if not (a.get("entity_ids") or a.get("location_ids")):
        return True                                       # everyone, or departments across the company
    if set(a.get("entity_ids") or []) & set(scope.entity_ids):
        return True
    if set(a.get("location_ids") or []) & set(scope.location_ids):
        return True
    return p.author_id in scope.employee_ids


def can_see(db: Session, user: Employee, p: FeedPost, ctx: People | None = None, scope=None) -> bool:
    if is_hr(user):
        return _hr_sees(scope if scope is not None else _scope(db, user), p)
    if p.hidden:
        return False
    if p.author_id == user.id or p.subject_id == user.id:
        return True
    return (ctx or People(db)).matches(p.audience, user)


# ─────────────────────────────────────────────────────────────── posts

def create_post(db: Session, author: Employee | None, kind: str, text: str, audience: dict | None = None,
                ref: dict | None = None, pinned: bool = False, *, title: str | None = None,
                subject_id: int | None = None, image: dict | None = None, whatsapp: bool = False,
                dedupe_key: str | None = None, commit: bool = True) -> FeedPost:
    """A post in the feed (16 A shares survey results with it). `author` None = a system post; audience None =
    everyone. Nobody is notified here: announce() does that for announcements."""
    if kind not in POST_KINDS:
        raise _err("kind", "Unknown kind of post")
    body = str(text or "").strip()
    if not body:
        raise _err("text", "Write something")
    ref = dict(ref or {}) or None
    if subject_id is None and ref and isinstance(ref.get("employee_id"), int):
        subject_id = ref["employee_id"]
    p = FeedPost(kind=kind, author_id=author.id if author is not None else None, subject_id=subject_id,
                 title=(str(title).strip()[:160] or None) if title else None, text=body[:4000],
                 audience=_norm_audience(audience), ref=ref, pinned=bool(pinned), whatsapp=bool(whatsapp),
                 image_stored=(image or {}).get("stored"), image_type=(image or {}).get("type"), dedupe_key=dedupe_key)
    db.add(p)
    db.flush()
    if commit:
        db.commit()
        db.refresh(p)
    return p


def _store_image(filename: str, data: bytes) -> dict:
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "The photo is over 8 MB. Take it again, or choose a smaller one.")
    ctype = next((t for t, m in IMAGE_TYPES.items() if any(data.startswith(x) for x in m)), None)
    if ctype is None or (ctype == "image/webp" and data[8:12] != b"WEBP"):
        raise HTTPException(415, "A photo (JPG, PNG or WebP), please")
    os.makedirs(FILES_DIR, exist_ok=True)
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[ctype]
    stored = f"post-{secrets.token_hex(8)}{ext}"
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(os.path.join(FILES_DIR, stored), data)
    return {"stored": stored, "type": ctype, "name": (filename or stored)[:120]}


def image_path(p: FeedPost) -> str:
    return os.path.join(FILES_DIR, os.path.basename(p.image_stored))


def _whatsapp(db: Session, emp: Employee, text: str) -> bool:
    """WhatsApp, if the person said yes to it (messaging checks the opt-in). Never raises."""
    try:
        from app.services import messaging
        return messaging.notify_employee(db, emp, "hr_message", message=text) is not None
    except Exception:  # noqa: BLE001  (a message that can't go out never undoes the post)
        log.warning("feed: WhatsApp message failed", exc_info=True)
        return False


def announce(db: Session, hr: Employee, data: dict, image: tuple[str, bytes] | None = None, request=None,
             dedupe_key: str | None = None, subject_id: int | None = None) -> dict:
    """HR's announcement: the post, an in-app notification to everyone it reaches, WhatsApp only when ticked,
    an e-mail copy when ticked (Phase 5, sent after the answer)."""
    if not is_hr(hr):
        raise HTTPException(403, "Only HR posts announcements")
    title = (str(data.get("title") or "").strip() or None)
    if title and len(title) > 160:
        raise _err("title", "At most 160 characters")
    text = _clean_text(data.get("text"), "text", 3, 4000, "Write the announcement")
    audience = clean_audience(db, hr, data.get("audience"))
    stored = _store_image(image[0], image[1]) if image and image[1] else None
    send_whatsapp = bool(data.get("whatsapp"))
    p = create_post(db, hr, "announcement", text, audience, pinned=bool(data.get("pinned")), title=title,
                    image=stored, whatsapp=send_whatsapp, dedupe_key=dedupe_key, subject_id=subject_id, commit=False)
    ctx = People(db)
    people = [e for e in audience_members(db, audience, ctx) if e.id != hr.id]
    _tell(db, [e.id for e in people], f"Announcement: {title}" if title else "New announcement", text[:140],
          f"/feed?post={p.id}", hr.id, category="announcement")
    db.commit()
    db.refresh(p)
    sent = 0
    if send_whatsapp:
        msg = f"{title + ': ' if title else ''}{text[:500]}" + (" (more in the HR app)" if len(text) > 500 else "")
        for e in people:
            sent += 1 if _whatsapp(db, e, msg) else 0
    emailed = 0
    if data.get("email"):
        from html import escape

        from app.services import central_settings, messaging
        addresses = messaging.mail_addresses(people)
        if addresses and central_settings.email_ready(db):
            messaging.email_many_later(addresses, title or "Announcement",
                                       (f"<h3>{escape(title)}</h3>" if title else "") + f"<p>{escape(text)}</p>")
            emailed = len(addresses)
    _audit(db, "feed_announcement_posted", hr.id, {"post_id": p.id, "audience": audience, "pinned": p.pinned,
                                                   "whatsapp": send_whatsapp, "reached": len(people),
                                                   "whatsapp_sent": sent, "emailed": emailed}, "feed_post", p.id,
           request)
    return {"post": p, "reached": len(people), "whatsapp_sent": sent, "emailed": emailed}


# ─────────────────────────────────────────────────────────────── Phase 5: a joiner's welcome notice

def _notice_key(candidate_id: int) -> str:
    return f"welcome_notice:{candidate_id}"


def welcome_draft(db: Session, c) -> dict:
    """The notice HR edits before sending: who joins, as what, where and when, to the joiner's company."""
    from app.services import candidates
    ent = candidates.entity_of(db, c)
    bits = [f"as {c.designation}" if c.designation else "", f"in {c.department}" if c.department else "",
            f"at {c.location.name}" if c.location is not None else ""]
    job = " ".join(b for b in bits if b)
    when = f"on {c.joining_date:%d %b %Y}" if c.joining_date else ""
    return {"title": f"Welcome {c.name}", "text": f"Please welcome {c.name}, who joins us {job} {when}.".replace("  ", " ")
            .replace(" .", "."), "audience": {"entity_ids": [ent.id]} if ent is not None else None,
            "sent": db.query(FeedPost.id).filter(FeedPost.dedupe_key == _notice_key(c.id)).first() is not None}


def welcome_notice(db: Session, hr: Employee, c, data: dict, request=None) -> dict:
    """Once per joiner, from Ready to Join on: the feed (with an in-app notice), e-mail and WhatsApp when ticked."""
    if c.status not in ("ready", "hired"):
        raise HTTPException(409, f"{c.name} is {c.status}: the welcome notice goes once they are ready to join")
    draft = welcome_draft(db, c)
    if draft.pop("sent"):
        raise HTTPException(409, "The welcome notice was sent already")
    d = {**draft, **{k: v for k, v in (data or {}).items() if k in ("title", "text", "audience", "email", "whatsapp")
                     and v not in (None, "")}}
    out = announce(db, hr, d, request=request, dedupe_key=_notice_key(c.id), subject_id=c.employee_id)
    _audit(db, "welcome_notice_sent", hr.id, {"candidate_id": c.id, "post_id": out["post"].id,
                                              "reached": out["reached"], "emailed": out["emailed"]},
           "candidate", c.id, request)
    return out


def get_post(db: Session, user: Employee, pid: int, ctx: People | None = None) -> FeedPost:
    p = db.get(FeedPost, pid)
    if p is None or not can_see(db, user, p, ctx):
        raise HTTPException(404, "Post not found")
    return p


def _record_reads(db: Session, user: Employee, posts: list[FeedPost], ctx: People) -> None:
    """An announcement shown to someone it was meant for counts as read (once)."""
    ids = [p.id for p in posts if p.kind == "announcement" and not p.hidden and ctx.matches(p.audience, user)]
    if not ids:
        return
    have = {i for (i,) in db.query(PostRead.post_id).filter(PostRead.employee_id == user.id, PostRead.post_id.in_(ids))}
    new = [i for i in ids if i not in have]
    if not new:
        return
    try:
        for i in new:
            db.add(PostRead(post_id=i, employee_id=user.id))
        db.commit()
    except IntegrityError:                     # the same person on two screens at once
        db.rollback()


def read_counts(db: Session, posts: list[FeedPost], ctx: People | None = None) -> dict[int, dict]:
    ann = [p for p in posts if p.kind == "announcement"]
    if not ann:
        return {}
    from sqlalchemy import func
    ctx = ctx or People(db)
    reads = dict(db.query(PostRead.post_id, func.count(PostRead.id)).filter(PostRead.post_id.in_([p.id for p in ann]))
                 .group_by(PostRead.post_id).all())
    people = db.query(Employee).filter(Employee.is_active == True).all()  # noqa: E712
    return {p.id: {"read": int(reads.get(p.id, 0)), "total": sum(1 for e in people if ctx.matches(p.audience, e))}
            for p in ann}


def comment_view(c: FeedComment, user: Employee) -> dict:
    hr = is_hr(user)
    mine = c.employee_id == user.id
    out = {"id": c.id, "post_id": c.post_id, "text": c.text, "author": _emp(c.author), "created_at": _iso(c.created_at),
           "mine": mine, "can_delete": mine, "can_report": not mine and not c.hidden}
    if hr:
        out.update(reported=bool(c.reported), report_reason=c.report_reason, hidden=bool(c.hidden))
    return out


def _subject(p: FeedPost, ctx: People) -> dict | None:
    e = p.subject
    if e is None:
        return None
    site = ctx.site(e)
    return {"id": e.id, "name": e.name, "employee_code": e.employee_code, "designation": e.designation,
            "department": e.department, "site": ctx.loc_name.get(site) if site else None,
            "photo": profile_photo.version(e)}


def post_views(db: Session, user: Employee, posts: list[FeedPost], ctx: People | None = None,
               all_comments: bool = False) -> list[dict]:
    if not posts:
        return []
    ctx = ctx or People(db)
    hr = is_hr(user)
    ids = [p.id for p in posts]
    counts: dict[int, dict] = {i: {k: 0 for k in REACTIONS} for i in ids}
    mine: dict[int, list] = {i: [] for i in ids}
    for r in db.query(FeedReaction).filter(FeedReaction.post_id.in_(ids)):
        if r.kind in counts[r.post_id]:
            counts[r.post_id][r.kind] += 1
        if r.employee_id == user.id:
            mine[r.post_id].append(r.kind)
    comments: dict[int, list] = {i: [] for i in ids}
    q = db.query(FeedComment).filter(FeedComment.post_id.in_(ids))
    if not hr:
        q = q.filter(FeedComment.hidden == False)  # noqa: E712
    for c in q.order_by(FeedComment.created_at, FeedComment.id):
        comments[c.post_id].append(c)
    reads = read_counts(db, posts, ctx) if hr else {}
    names = _names(db)
    out = []
    for p in posts:
        cs = comments[p.id]
        shown = cs if all_comments else cs[-3:]
        out.append({
            "id": p.id, "key": f"post-{p.id}", "source": "post", "kind": p.kind, "kind_label": KIND_LABELS.get(p.kind, p.kind),
            "title": p.title, "text": p.text, "author": _emp(p.author), "subject": _subject(p, ctx),
            "audience": p.audience, "audience_label": audience_label(db, p.audience, names),
            "image": {"url": f"/api/feed/posts/{p.id}/image", "type": p.image_type} if p.image_stored and os.path.exists(image_path(p)) else None,   # 40 D: no 404 for a lost file
            "pinned": bool(p.pinned), "created_at": _iso(p.created_at),
            "ref": {k: v for k, v in (p.ref or {}).items() if k in ("employee_id", "years", "award_id", "period",
                                                                    "period_label", "survey_id")},
            "reactions": counts[p.id], "my_reactions": sorted(mine[p.id]),
            "comment_count": len(cs), "comments": [comment_view(c, user) for c in shown],
            "can_react": not p.hidden, "can_comment": not p.hidden, "can_moderate": hr, "read_only": False,
            "hidden": bool(p.hidden) if hr else False,
            "reads": reads.get(p.id) if hr else None,
            "whatsapp": bool(p.whatsapp) if hr else None,
        })
    return out


def _praise_view(f) -> dict:
    return {"id": f.id, "key": f"praise-{f.id}", "source": "praise", "kind": "praise", "kind_label": "Praise",
            "title": None, "text": f.text, "value_tag": f.value_tag, "author": _emp(f.sender), "subject": _emp(f.receiver),
            "audience": None, "audience_label": "Everyone", "image": None, "pinned": False, "created_at": _iso(f.created_at),
            "ref": {}, "reactions": None, "my_reactions": [], "comment_count": 0, "comments": [],
            "can_react": False, "can_comment": False, "can_moderate": False, "read_only": True, "hidden": False,
            "reads": None, "whatsapp": None, "link": "/feedback"}


def _cursor(key: tuple) -> str:
    dt, rank, i = key
    return base64.urlsafe_b64encode(f"{dt.isoformat()}|{rank}|{i}".encode()).decode().rstrip("=")


def _parse_cursor(cursor: str | None):
    if not cursor:
        return None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        dt, rank, i = raw.split("|")
        return datetime.fromisoformat(dt), int(rank), int(i)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(422, "The page link is not valid: reload the feed") from None


def stream(db: Session, user: Employee, limit: int = PAGE, cursor: str | None = None, kind: str | None = None) -> dict:
    """My feed: pinned posts first (on the first page), then posts and public praise, newest first."""
    from app.models.okr import Feedback
    limit = min(max(int(limit or PAGE), 1), 50)
    if kind and kind not in POST_KINDS and kind != "praise":
        kind = None
    c = _parse_cursor(cursor)
    ctx = People(db)
    scope = _scope(db, user)

    def visible(p: FeedPost) -> bool:
        return can_see(db, user, p, ctx, scope)

    pinned: list[FeedPost] = []
    if c is None and kind != "praise":
        q = db.query(FeedPost).filter(FeedPost.pinned == True)  # noqa: E712
        if kind:
            q = q.filter(FeedPost.kind == kind)
        pinned = [p for p in q.order_by(FeedPost.created_at.desc(), FeedPost.id.desc()).limit(100) if visible(p)][:limit]
    posts: list[FeedPost] = []
    if kind != "praise":
        q = db.query(FeedPost).filter(FeedPost.pinned == False)  # noqa: E712
        if kind:
            q = q.filter(FeedPost.kind == kind)
        if c:
            q = q.filter(FeedPost.created_at <= c[0])
        q = q.order_by(FeedPost.created_at.desc(), FeedPost.id.desc())
        offset = 0
        while len(posts) <= limit and offset < 5000:
            batch = q.offset(offset).limit(200).all()
            if not batch:
                break
            offset += len(batch)
            posts.extend(p for p in batch if (c is None or (p.created_at, 1, p.id) < c) and visible(p))
    praise = []
    if kind in (None, "praise"):
        # 15 C's rule: praise the sender left public is seen by everyone (okr.can_see_feedback)
        q = db.query(Feedback).filter(Feedback.kind == "praise", Feedback.is_public == True)  # noqa: E712
        if c:
            q = q.filter(Feedback.created_at <= c[0])
        praise = [f for f in q.order_by(Feedback.created_at.desc(), Feedback.id.desc()).limit(limit + 10)
                  if c is None or (f.created_at, 0, f.id) < c]
    merged = sorted([((p.created_at, 1, p.id), p) for p in posts] + [((f.created_at, 0, f.id), f) for f in praise],
                    key=lambda x: x[0], reverse=True)
    room = limit - len(pinned)                   # the first page holds `limit` items, pinned ones included
    page = merged[:room]
    shown_posts = [x for _, x in page if isinstance(x, FeedPost)]
    views = {p.id: v for p, v in zip(pinned + shown_posts, post_views(db, user, pinned + shown_posts, ctx))}
    items = [views[p.id] for p in pinned]
    items += [views[x.id] if isinstance(x, FeedPost) else _praise_view(x) for _, x in page]
    _record_reads(db, user, pinned + shown_posts, ctx)
    more = len(merged) > room
    return {"items": items, "next": (_cursor(page[-1][0]) if page else _cursor(TOP)) if more else None}


def open_post(db: Session, user: Employee, pid: int) -> dict:
    ctx = People(db)
    p = get_post(db, user, pid, ctx)
    view = post_views(db, user, [p], ctx, all_comments=True)[0]
    _record_reads(db, user, [p], ctx)
    return view


def readers(db: Session, hr: Employee, pid: int) -> dict:
    """HR: who has read an announcement and who hasn't (names), with the count."""
    if not is_hr(hr):
        raise HTTPException(403, "HR sees who has read it")
    ctx = People(db)
    p = get_post(db, hr, pid, ctx)
    if p.kind != "announcement":
        raise HTTPException(409, "Read counts are kept for announcements")
    read_ids = {i for (i,) in db.query(PostRead.employee_id).filter(PostRead.post_id == p.id)}
    people = audience_members(db, p.audience, ctx)
    return {"read": sum(1 for e in people if e.id in read_ids), "total": len(people),
            "not_read": [_emp(e) for e in sorted(people, key=lambda e: e.name or "") if e.id not in read_ids][:500]}


def set_pinned(db: Session, hr: Employee, pid: int, pinned: bool, request=None) -> FeedPost:
    if not is_hr(hr):
        raise HTTPException(403, "Only HR pins posts")
    p = get_post(db, hr, pid)
    p.pinned = bool(pinned)
    db.commit()
    _audit(db, "feed_post_pinned" if pinned else "feed_post_unpinned", hr.id, {"post_id": p.id}, "feed_post", p.id, request)
    return p


def set_post_hidden(db: Session, hr: Employee, pid: int, hidden: bool, reason: str | None = None, request=None) -> FeedPost:
    if not is_hr(hr):
        raise HTTPException(403, "Only HR hides posts")
    p = get_post(db, hr, pid)
    if bool(p.hidden) == bool(hidden):                  # hidden (or shown) already: nothing to do
        return p
    p.hidden = bool(hidden)
    p.hidden_by, p.hidden_at = (hr.id, datetime.utcnow()) if hidden else (None, None)
    if hidden:                                       # 42: staff can't open it any more, so its notifications go
        from app.models.notification import Notification
        staff = db.query(Employee.id).filter(Employee.role != "admin")
        (db.query(Notification).filter(Notification.link == f"/feed?post={p.id}", Notification.employee_id.in_(staff))
         .delete(synchronize_session=False))
    why = (reason or "").strip()[:200]
    if p.author_id and p.author_id != hr.id:            # 42: the author is told, not left guessing
        _tell(db, [p.author_id], "HR hid your post" if hidden else "Your post is back in the feed",
              (why or (p.text or "")[:140]) if hidden else (p.text or "")[:140],
              "/feed" if hidden else f"/feed?post={p.id}", hr.id)
    db.commit()
    _audit(db, "feed_post_hidden" if hidden else "feed_post_unhidden", hr.id,
           {"post_id": p.id, "kind": p.kind, "author_id": p.author_id, "text": (p.text or "")[:200],
            "reason": (reason or "").strip()[:300] or None}, "feed_post", p.id, request)
    if not hidden and p.subject_id:                     # §80: a death's notice shown goes to all staff by e-mail
        from app.services import exit_playbooks
        try:
            exit_playbooks.notice_shown(db, p, hr, request)
        except Exception:  # noqa: BLE001  (the post is shown; HR can send it again from the exit)
            db.rollback()
            log.exception("feed post %s: death notice e-mail", p.id)
    return p


# ─────────────────────────────────────────────────────────────── reactions and comments

def _live_post(db: Session, user: Employee, pid: int) -> FeedPost:
    p = get_post(db, user, pid)
    if p.hidden:
        raise HTTPException(409, "HR has hidden this post")
    return p


def _reaction_summary(db: Session, user: Employee, p: FeedPost) -> dict:
    v = post_views(db, user, [p])[0]
    return {"post_id": p.id, "reactions": v["reactions"], "my_reactions": v["my_reactions"]}


def react(db: Session, user: Employee, pid: int, kind: str) -> dict:
    if kind not in REACTIONS:
        raise _err("kind", "Choose " + " ".join(REACTION_EMOJI.values()))
    p = _live_post(db, user, pid)
    if not db.query(FeedReaction.id).filter(FeedReaction.post_id == p.id, FeedReaction.employee_id == user.id,
                                            FeedReaction.kind == kind).first():
        try:
            db.add(FeedReaction(post_id=p.id, employee_id=user.id, kind=kind))
            db.commit()
        except IntegrityError:                 # tapped twice: still one
            db.rollback()
    return _reaction_summary(db, user, p)


def unreact(db: Session, user: Employee, pid: int, kind: str) -> dict:
    p = get_post(db, user, pid)
    db.query(FeedReaction).filter(FeedReaction.post_id == p.id, FeedReaction.employee_id == user.id,
                                  FeedReaction.kind == kind).delete(synchronize_session=False)
    db.commit()
    return _reaction_summary(db, user, p)


def add_comment(db: Session, user: Employee, pid: int, text: str) -> FeedComment:
    p = _live_post(db, user, pid)
    body = _clean_text(text, "text", 1, 1000, "Write a comment")
    c = FeedComment(post_id=p.id, employee_id=user.id, text=body)
    db.add(c)
    db.flush()
    who = (user.name or "").split(" ")[0] or "Someone"
    _tell(db, [i for i in (p.author_id, p.subject_id) if i and i != user.id], f"{who} commented",
          body[:140], f"/feed?post={p.id}", user.id)
    db.commit()
    db.refresh(c)
    return c


def _comment(db: Session, user: Employee, cid: int) -> FeedComment:
    c = db.get(FeedComment, cid)
    if c is None or c.post is None or not can_see(db, user, c.post) or (c.hidden and not is_hr(user)):
        raise HTTPException(404, "Comment not found")
    return c


def delete_comment(db: Session, user: Employee, cid: int) -> None:
    c = _comment(db, user, cid)
    if c.employee_id != user.id:
        raise HTTPException(403, "Only who wrote it deletes a comment (HR can hide it)")
    db.delete(c)
    db.commit()


def report_comment(db: Session, user: Employee, cid: int, reason: str | None, request=None) -> FeedComment:
    c = _comment(db, user, cid)
    if c.employee_id == user.id:
        raise HTTPException(409, "You can delete your own comment instead")
    if c.hidden:
        raise HTTPException(409, "HR has already hidden it")
    why = (str(reason or "").strip() or None)
    if why and len(why) > 300:
        raise _err("reason", "At most 300 characters")
    if not c.reported:
        c.reported, c.reported_by, c.reported_at, c.report_reason = True, user.id, datetime.utcnow(), why
        _tell(db, [i for i in _hr_ids(db) if i != user.id], "A comment was reported",
              f"“{c.text[:100]}”" + (f" · {why}" if why else ""), f"/feed?post={c.post_id}", user.id, category="approval")
        db.commit()
        _audit(db, "feed_comment_reported", user.id, {"comment_id": c.id, "post_id": c.post_id, "reason": why},
               "feed_comment", c.id, request)
    return c


def set_comment_hidden(db: Session, hr: Employee, cid: int, hidden: bool, request=None) -> FeedComment:
    if not is_hr(hr):
        raise HTTPException(403, "Only HR hides comments")
    c = _comment(db, hr, cid)
    c.hidden = bool(hidden)
    c.hidden_by, c.hidden_at = (hr.id, datetime.utcnow()) if hidden else (None, None)
    if hidden:
        c.reported = False                      # dealt with: off HR's Inbox
        _tell(db, [c.employee_id] if c.employee_id != hr.id else [], "HR hid your comment",
              f"“{c.text[:100]}”", f"/feed?post={c.post_id}", hr.id)
    db.commit()
    _audit(db, "feed_comment_hidden" if hidden else "feed_comment_unhidden", hr.id,
           {"comment_id": c.id, "post_id": c.post_id, "author_id": c.employee_id, "text": c.text[:200],
            "report_reason": c.report_reason}, "feed_comment", c.id, request)
    return c


def keep_comment(db: Session, hr: Employee, cid: int, request=None) -> FeedComment:
    """HR looked at a reported comment and keeps it: the report is closed."""
    if not is_hr(hr):
        raise HTTPException(403, "Only HR decides on reports")
    c = _comment(db, hr, cid)
    if not c.reported:
        raise HTTPException(409, "This comment is not reported")
    c.reported = False
    db.commit()
    _audit(db, "feed_comment_report_dismissed", hr.id, {"comment_id": c.id, "post_id": c.post_id,
                                                        "report_reason": c.report_reason}, "feed_comment", c.id, request)
    return c


def comments_of(db: Session, user: Employee, pid: int) -> list[dict]:
    p = get_post(db, user, pid)
    q = db.query(FeedComment).filter(FeedComment.post_id == p.id)
    if not is_hr(user):
        q = q.filter(FeedComment.hidden == False)  # noqa: E712
    return [comment_view(c, user) for c in q.order_by(FeedComment.created_at, FeedComment.id).limit(500)]


# ─────────────────────────────────────────────────────────────── my switches

def my_settings(emp: Employee) -> dict:
    return {"show_birthday": emp.show_birthday is not False, "show_work_anniversary": emp.show_work_anniversary is not False,
            "has_date_of_birth": emp.date_of_birth is not None, "has_join_date": emp.join_date is not None}


def save_settings(db: Session, emp: Employee, data: dict, request=None) -> dict:
    changed = {}
    for k in ("show_birthday", "show_work_anniversary"):
        if data.get(k) is not None and bool(data[k]) != (getattr(emp, k) is not False):
            setattr(emp, k, bool(data[k]))
            changed[k] = bool(data[k])
    db.commit()
    if changed:
        _audit(db, "feed_celebrations_changed", emp.id, changed, "employee", emp.id, request)
    return my_settings(emp)


# ─────────────────────────────────────────────────────────────── celebrations (the daily job)

def same_day(d: date, day: date) -> bool:
    """`d`'s day and month is `day` (29 Feb is marked on 28 Feb in a year without one)."""
    if (d.month, d.day) == (day.month, day.day):
        return True
    return d.month == 2 and d.day == 29 and (day.month, day.day) == (2, 28) and not calendar.isleap(day.year)


def years_on(join: date, day: date) -> int:
    """Whole years at the company on `day` when it is the joining day's anniversary, else 0."""
    if day <= join or not same_day(join, day):
        return 0
    return day.year - join.year


def _celebration_audience(ctx: People, e: Employee) -> dict | None:
    site = ctx.site(e)
    return _norm_audience({"location_ids": [site] if site else [], "department_ids": [e.department_id] if e.department_id else []})


def _noticed(db: Session, e: Employee) -> bool:
    from app.models.candidate import Candidate
    ids = [c for (c,) in db.query(Candidate.id).execution_options(skip_scope=True).filter(Candidate.employee_id == e.id)]
    return bool(ids) and db.query(FeedPost.id).filter(FeedPost.dedupe_key.in_([_notice_key(i) for i in ids])).first() is not None


def _post_once(db: Session, kind: str, e: Employee, day: date, text: str, ctx: People, ref: dict | None = None) -> FeedPost | None:
    key = f"{kind}:{e.id}:{day.isoformat()}"
    if db.query(FeedPost.id).filter(FeedPost.dedupe_key == key).first():
        return None
    return create_post(db, None, kind, text, _celebration_audience(ctx, e), {"employee_id": e.id, **(ref or {})},
                       subject_id=e.id, dedupe_key=key, commit=False)


def _remind_once(db: Session, kind: str, emp_id: int, day: date) -> bool:
    from app.models.workflow import ApprovalReminder
    level = int(day.strftime("%Y%m%d"))
    if db.query(ApprovalReminder.id).filter(ApprovalReminder.kind == kind, ApprovalReminder.item_id == emp_id,
                                            ApprovalReminder.level == level).first():
        return False
    db.add(ApprovalReminder(kind=kind, item_id=emp_id, level=level))
    db.flush()
    return True


def _year_word(n: int) -> str:
    return f"{n} year" + ("" if n == 1 else "s")


def run_daily(db: Session, today: date | None = None) -> dict:
    """Birthdays, work anniversaries and welcomes for today (each person's site's date), each posted once;
    managers reminded the day before. `today` (tests): the same date everywhere."""
    out = {"birthdays": 0, "anniversaries": 0, "welcomes": 0, "reminders": 0}
    ctx = People(db)
    people = db.query(Employee).filter(Employee.is_active == True).all()  # noqa: E712
    by_id = {e.id: e for e in people}
    for e in people:
        if (e.employment_status or "") == "exited":
            continue
        day = today or ctx.local_today(e)
        first = (e.name or "").split(" ")[0] or e.name
        dob = e.date_of_birth
        jd = e.join_date.date() if isinstance(e.join_date, datetime) else e.join_date
        if dob and e.show_birthday is not False and same_day(dob, day):
            p = _post_once(db, "birthday", e, day, f"Happy birthday, {e.name}! 🎂 Wishing you a wonderful year ahead.", ctx)
            if p is not None:
                out["birthdays"] += 1
                _tell(db, [e.id], f"Happy birthday, {first}! 🎂", "Everyone at work wishes you a great day.",
                      f"/feed?post={p.id}")
        years = years_on(jd, day) if jd else 0
        if years >= 1 and e.show_work_anniversary is not False:
            p = _post_once(db, "anniversary", e, day,
                           f"{e.name} completes {_year_word(years)} at the company today. Congratulations! 🎉", ctx,
                           {"years": years})
            if p is not None:
                out["anniversaries"] += 1
                _tell(db, [e.id], f"Happy work anniversary, {first}!", f"{_year_word(years)} with us today. Thank you!",
                      f"/feed?post={p.id}")
        if jd and jd == day and not _noticed(db, e):           # Phase 5: HR's welcome notice went already
            site = ctx.site(e)
            bits = [f"as {e.designation}" if e.designation else "", f"in {e.department}" if e.department else "",
                    f"at {ctx.loc_name.get(site)}" if site and ctx.loc_name.get(site) else ""]
            job = " ".join(b for b in bits if b)
            if _post_once(db, "welcome", e, day, f"Please welcome {e.name}, who joins us today{' ' + job if job else ''}. 👋",
                          ctx) is not None:
                out["welcomes"] += 1
        mgr = by_id.get(e.reporting_manager_id) if e.reporting_manager_id else None
        if mgr is not None and mgr.id != e.id:
            tomorrow = day + timedelta(days=1)
            if dob and e.show_birthday is not False and same_day(dob, tomorrow) and _remind_once(db, "feed_birthday", e.id, tomorrow):
                _tell(db, [mgr.id], f"Tomorrow: {e.name}'s birthday", "Wish them in the feed tomorrow.", "/feed")
                out["reminders"] += 1
            yrs = years_on(jd, tomorrow) if jd else 0
            if yrs >= 1 and e.show_work_anniversary is not False and _remind_once(db, "feed_anniversary", e.id, tomorrow):
                _tell(db, [mgr.id], f"Tomorrow: {e.name}'s work anniversary", f"{_year_word(yrs)} at the company.", "/feed")
                out["reminders"] += 1
    db.commit()
    return out


# ─────────────────────────────────────────────────────────────── awards

def period_label(period: str | None) -> str:
    try:
        y, m = (int(x) for x in str(period).split("-"))
        return f"{calendar.month_name[m]} {y}"
    except (ValueError, IndexError, TypeError):
        return str(period or "")


def _award(db: Session, aid: int) -> Award:
    a = db.get(Award, aid)
    if a is None:
        raise HTTPException(404, "Award not found")
    return a


def eligible(db: Session, user: Employee, a: Award, ctx: People | None = None) -> list[Employee]:
    """The manager's own direct reports who work at the award's site (a stand-in only approves)."""
    if user.role not in ("manager", "admin"):
        return []
    from app.core.dependencies import team_member_ids
    ctx = ctx or People(db)
    ids = [i for i in team_member_ids(user, db, stand_in=False) if i != user.id]
    if not ids:
        return []
    return [e for e in db.query(Employee).filter(Employee.id.in_(ids), Employee.is_active == True)  # noqa: E712
            .order_by(Employee.name) if ctx.site(e) == a.location_id]


def create_award(db: Session, hr: Employee, data: dict, request=None) -> Award:
    from app.models.location import Location
    if not is_hr(hr):
        raise HTTPException(403, "Only HR sets up awards")
    name = _clean_text(data.get("name") or "Employee of the month", "name", 3, 100, "Name the award")
    loc_id = data.get("location_id")
    loc = db.get(Location, int(loc_id)) if str(loc_id or "").isdigit() else None
    if loc is None or not loc.is_active:
        raise _err("location_id", "Choose the site")
    period = str(data.get("period") or "").strip()
    if not PERIOD.match(period):
        raise _err("period", "The month, e.g. 2026-11")
    t = date.today()
    n = int(period[:4]) * 12 + int(period[5:7]) - (t.year * 12 + t.month)
    if not -1 <= n <= 1:
        raise _err("period", "Last month, this month or next month")
    if db.query(Award.id).filter(Award.location_id == loc.id, Award.period == period, Award.status != "cancelled",
                                 func.lower(Award.name) == name.lower()).first():
        raise HTTPException(409, f"{name} for {period_label(period)} at {loc.name} is already set up")
    a = Award(name=name, location_id=loc.id, period=period, status="open", created_by=hr.id)
    db.add(a)
    db.flush()
    # managers with someone at the site to nominate are told (and it waits in their Inbox)
    ctx = People(db)
    managers = db.query(Employee).filter(Employee.role.in_(("manager", "admin")), Employee.is_active == True).all()  # noqa: E712
    told = [m.id for m in managers if m.id != hr.id and eligible(db, m, a, ctx)]
    _tell(db, told, f"Nominate for {name}", f"{loc.name} · {period_label(period)}: nominate one of your team, with a reason.",
          "/awards", hr.id, category="task")
    db.commit()
    db.refresh(a)
    _audit(db, "award_created", hr.id, {"award_id": a.id, "name": name, "location_id": loc.id, "period": period},
           "award", a.id, request)
    return a


def nominate(db: Session, user: Employee, aid: int, nominee_id, reason, request=None) -> AwardNomination:
    from app.core.dependencies import is_manager_of
    a = _award(db, aid)
    if a.status != "open":
        raise HTTPException(409, "Nominations are closed for this award")
    if not str(nominee_id or "").isdigit():
        raise _err("nominee_id", "Choose who you nominate")
    nominee = db.get(Employee, int(nominee_id))
    if nominee is None or not nominee.is_active:
        raise _err("nominee_id", "Choose someone who works here")
    if nominee.id == user.id or not is_manager_of(user, nominee.id, db, stand_in=False):
        raise HTTPException(403, "Only their manager nominates them")
    ctx = People(db)
    if ctx.site(nominee) != a.location_id:
        raise _err("nominee_id", f"{nominee.name} doesn't work at {ctx.loc_name.get(a.location_id, 'this site')}")
    why = _clean_text(reason, "reason", 10, 1000, "Say what they did, in a sentence or two")
    if db.query(AwardNomination.id).filter(AwardNomination.award_id == a.id, AwardNomination.nominee_id == nominee.id,
                                           AwardNomination.nominated_by == user.id).first():
        raise HTTPException(409, f"You have already nominated {nominee.name}")
    n = AwardNomination(award_id=a.id, nominee_id=nominee.id, nominated_by=user.id, reason=why)
    db.add(n)
    db.commit()
    db.refresh(n)
    _audit(db, "award_nominated", user.id, {"award_id": a.id, "nominee_id": nominee.id}, "award", a.id, request)
    return n


def withdraw(db: Session, user: Employee, nid: int) -> None:
    n = db.get(AwardNomination, nid)
    if n is None or (n.nominated_by != user.id and not is_hr(user)):
        raise HTTPException(404, "Nomination not found")
    a = _award(db, n.award_id)
    if a.status != "open":
        raise HTTPException(409, "The award is decided")
    nominee = n.nominee_id
    db.delete(n)
    db.commit()
    _audit(db, "award_nomination_withdrawn", user.id, {"award_id": a.id, "nominee_id": nominee}, "award", a.id)


def _certificate(db: Session, hr: Employee, a: Award, winner: Employee, site: str | None, request) -> int | None:
    """The certificate, made like any other document (routers/documents), signed by HR and published to them.
    Each award is its own certificate: earlier ones stay published (generating archives same-type siblings)."""
    from app.models.document import Document
    from app.routers import documents
    try:
        earlier = [d.id for d in db.query(Document).filter(Document.employee_id == winner.id,
                                                           Document.document_type == "award_certificate",
                                                           Document.status == "published")]
        req = documents.DocumentRequest(employee_id=winner.id, document_type="award_certificate", subject=a.name,
                                        message=a.citation, effective_date=period_label(a.period), position=site)
        documents.generate_document(req, request, db, hr)
        doc = (db.query(Document).filter(Document.employee_id == winner.id, Document.document_type == "award_certificate")
               .order_by(Document.id.desc()).first())
        if doc is None:
            return None
        documents.sign_document(doc.id, request, db, hr)
        documents.publish_document(doc.id, request, db, hr)
        for old in db.query(Document).filter(Document.id.in_(earlier or [-1])):
            if old.status == "archived":
                old.status = "published"
        db.commit()
        return doc.id
    except Exception:  # noqa: BLE001  (the award stands; HR can make the certificate on Documents)
        db.rollback()
        log.exception("award certificate %s", a.id)
        return None


def pick_winner(db: Session, hr: Employee, aid: int, nominee_id, citation: str | None = None, request=None) -> Award:
    if not is_hr(hr):
        raise HTTPException(403, "HR picks the winner")
    a = _award(db, aid)
    if a.status != "open":
        raise HTTPException(409, f"This award is {a.status}")
    noms = [n for n in db.query(AwardNomination).filter(AwardNomination.award_id == a.id).order_by(AwardNomination.id)
            if str(n.nominee_id) == str(nominee_id)]
    if not noms:
        raise _err("nominee_id", "Choose one of the nominees")
    winner = db.get(Employee, noms[0].nominee_id)
    if winner is None or not winner.is_active:
        raise _err("nominee_id", "They no longer work here")
    if winner.id == hr.id:
        raise HTTPException(403, "You are nominated: another HR person picks the winner")
    why = (str(citation or "").strip() or None)
    if why and len(why) > 1000:
        raise _err("citation", "At most 1000 characters")
    ctx = People(db)
    site = ctx.loc_name.get(a.location_id)
    a.citation = why or noms[0].reason
    a.winner_id, a.status, a.decided_by, a.decided_at = winner.id, "decided", hr.id, datetime.utcnow()
    label = period_label(a.period)
    p = create_post(db, hr, "award", f"{winner.name} is {a.name} for {label}{' at ' + site if site else ''}! 🏆 {a.citation}",
                    {"location_ids": [a.location_id]} if a.location_id else None,
                    {"employee_id": winner.id, "award_id": a.id, "period": a.period, "period_label": label},
                    subject_id=winner.id, commit=False)
    a.post_id = p.id
    _tell(db, [winner.id], f"You are {a.name}! 🏆", f"{label}{' · ' + site if site else ''}. Your certificate is in My documents.",
          f"/feed?post={p.id}", hr.id)
    _tell(db, {n.nominated_by for n in noms} - {hr.id}, f"{winner.name} is {a.name}", f"{label}: your nomination won.",
          f"/feed?post={p.id}", hr.id)
    db.commit()
    a.document_id = _certificate(db, hr, a, winner, site, request)
    db.commit()
    _audit(db, "award_winner_picked", hr.id, {"award_id": a.id, "winner_id": winner.id, "post_id": p.id,
                                              "document_id": a.document_id}, "award", a.id, request)
    db.refresh(a)
    return a


def cancel_award(db: Session, hr: Employee, aid: int, request=None) -> Award:
    if not is_hr(hr):
        raise HTTPException(403, "Only HR cancels an award")
    a = _award(db, aid)
    if a.status != "open":
        raise HTTPException(409, f"This award is {a.status}")
    a.status = "cancelled"
    db.commit()
    _audit(db, "award_cancelled", hr.id, {"award_id": a.id}, "award", a.id, request)
    return a


def _nom_view(n: AwardNomination) -> dict:
    return {"id": n.id, "nominee": _emp(n.nominee), "nominee_designation": n.nominee.designation if n.nominee else None,
            "nominee_department": n.nominee.department if n.nominee else None,
            "nominated_by": _emp(n.nominator), "reason": n.reason, "created_at": _iso(n.created_at)}


def award_view(db: Session, a: Award, user: Employee, ctx: People | None = None) -> dict:
    ctx = ctx or People(db)
    hr = is_hr(user)
    noms = db.query(AwardNomination).filter(AwardNomination.award_id == a.id).order_by(AwardNomination.created_at).all()
    mine = [n for n in noms if n.nominated_by == user.id]
    can = a.status == "open" and bool(eligible(db, user, a, ctx))
    return {"id": a.id, "name": a.name, "period": a.period, "period_label": period_label(a.period), "status": a.status,
            "location": {"id": a.location_id, "name": ctx.loc_name.get(a.location_id)} if a.location_id else None,
            "winner": _emp(a.winner), "citation": a.citation if a.status == "decided" else None, "post_id": a.post_id,
            "document_id": a.document_id if (hr or a.winner_id == user.id) else None,
            "nomination_count": len(noms) if hr else None,
            "nominations": [_nom_view(n) for n in (noms if hr else mine)],
            "can_nominate": can, "can_decide": hr and a.status == "open",
            "created_at": _iso(a.created_at), "decided_at": _iso(a.decided_at)}


def list_awards(db: Session, user: Employee) -> list[dict]:
    ctx = People(db)
    hr = is_hr(user)
    scope = _scope(db, user)
    rows = db.query(Award).order_by(Award.period.desc(), Award.id.desc()).limit(300).all()
    out = []
    for a in rows:
        if hr:
            if scope is not None and a.location_id not in scope.location_ids:
                continue
        elif a.status == "open":
            if not eligible(db, user, a, ctx):
                continue
        elif a.status != "decided" or (a.location_id != ctx.site(user) and a.winner_id != user.id
                                       and not db.query(AwardNomination.id).filter(AwardNomination.award_id == a.id,
                                                                                   AwardNomination.nominated_by == user.id).first()):
            continue
        out.append(award_view(db, a, user, ctx))
    return out


def meta(db: Session, user: Employee) -> dict:
    """The composer's lists (a scoped HR Head sees only theirs), the reactions and the kinds."""
    from app.models.department import Department
    from app.models.location import Location
    from app.models.org import LegalEntity
    out = {"reactions": [{"kind": k, "emoji": REACTION_EMOJI[k]} for k in REACTIONS], "kinds": KIND_LABELS,
           "is_hr": is_hr(user), "max_image_mb": MAX_IMAGE // (1024 * 1024)}
    if is_hr(user):
        out["entities"] = [{"id": e.id, "name": e.name} for e in db.query(LegalEntity).order_by(LegalEntity.name)]
        out["locations"] = [{"id": loc.id, "name": loc.name, "entity_id": loc.entity_id}
                            for loc in db.query(Location).filter(Location.is_active == True).order_by(Location.name)]  # noqa: E712
        out["departments"] = [{"id": d.id, "name": d.name}
                              for d in db.query(Department).filter(Department.is_active == True).order_by(Department.name)]  # noqa: E712
    return out


# ─────────────────────────────────────────────────────────────── the Inbox

def inbox_items(db: Session, user: Employee) -> list[dict]:
    out: list[dict] = []
    if is_hr(user):
        scope = _scope(db, user)
        rows = (db.query(FeedComment).filter(FeedComment.reported == True, FeedComment.hidden == False)  # noqa: E712
                .order_by(FeedComment.reported_at).limit(200).all())
        for c in rows:
            if c.post is None or not _hr_sees(scope, c.post):
                continue
            base = f"/api/feed/comments/{c.id}"
            out.append({"kind": "feed_report", "id": c.id, "title": f"Reported comment: {c.author.name if c.author else ''}",
                        "subtitle": f"“{c.text[:80]}”" + (f" · {c.report_reason}" if c.report_reason else ""),
                        "employee": _emp(c.author), "created_at": _iso(c.reported_at), "overdue": False,
                        "link": f"/feed?post={c.post_id}",
                        "actions": [{"action": "hide", "method": "POST", "path": f"{base}/hide", "needs_note": False,
                                     "label": "Hide"},
                                    {"action": "keep", "method": "POST", "path": f"{base}/keep", "needs_note": False,
                                     "label": "Keep"}]})
    if user.role in ("manager", "admin"):
        open_awards = db.query(Award).filter(Award.status == "open").order_by(Award.created_at).all()
        if open_awards:
            ctx = People(db)
            done = {i for (i,) in db.query(AwardNomination.award_id).filter(AwardNomination.nominated_by == user.id,
                                                                             AwardNomination.award_id.in_([a.id for a in open_awards]))}
            for a in open_awards:
                if a.id in done or not eligible(db, user, a, ctx):
                    continue
                out.append({"kind": "award_nomination", "id": a.id, "title": f"Nominate for {a.name}",
                            "subtitle": f"{ctx.loc_name.get(a.location_id) or 'Site'} · {period_label(a.period)}",
                            "employee": None, "created_at": _iso(a.created_at), "overdue": False, "link": "/awards",
                            "actions": []})
    return out
