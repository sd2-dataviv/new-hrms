"""
Roadmap 29 F: where candidates come from: portal accounts, posting from one screen, the kit for manual
channels, agency links, the Indeed XML feed, and the resume store shared by e-mail-in, referrals and agencies.

  account_view / save_account / test_account     a portal's account (sealed; secrets shown as ***)
  job_of(db, v)                                  the vacancy as a connector reads it (texts per language)
  post(db, v, channels, by, names)               post on each channel (live via the API, or manual + kit); §80 D1:
                                                 HR's named channels (Hiring Settings) as "other" posts with a run
  close_post / close_posts(db, v)                close one / every live post (call when a vacancy closes / pauses)
  sync_google(db, v)                             Google for Jobs: live while the vacancy is public and open
  agency_link / open_agency                      a per-vacancy, per-agency submission link
  indeed_xml(db, entity_id)                      the public XML feed (no account needed)
  store_resume(db, a, filename, data, mime)      keep a resume (encrypted) and read it (resume_parse when present)
"""
from __future__ import annotations

import hashlib
import hmac
import io
import logging
import os
import re
import secrets
import zipfile
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.recruit import CONNECTORS, Applicant, ApplicantFile, ChannelAccount, ChannelPost, Vacancy
from app.services import job_connectors as jc
from app.services import recruit_core as rc

log = logging.getLogger(__name__)

ACCOUNT_CHANNELS = CONNECTORS + ("email",)
SECRET_KEYS = ("api_key", "client_secret", "token", "password", "secret", "webhook_secret")
MASK = "***"
POST_STATUSES = ("draft", "live", "manual", "failed", "closed")
POSTABLE = CONNECTORS + ("google",) + jc.MANUAL
EMAIL_FIELDS = ("host", "port", "user", "password", "folder", "ssl", "webhook_secret", "address")
LIVE = ("live", "manual")
AGENCY_LINK_DAYS = 180


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


# ─────────────────────────────────────────────── accounts

def masked(config: dict | None) -> dict:
    return {k: (MASK if k in SECRET_KEYS and v else v) for k, v in (config or {}).items()}


def account_of(db: Session, entity_id: int, channel: str) -> ChannelAccount | None:
    return (db.query(ChannelAccount).filter(ChannelAccount.entity_id == entity_id, ChannelAccount.channel == channel)
            .first())


def account_view(acc: ChannelAccount | None, channel: str) -> dict:
    fields = EMAIL_FIELDS if channel == "email" else jc.get(channel).fields
    cfg = acc.config if acc is not None else None
    connected = (bool(acc and acc.enabled and (cfg or {}).get("host")) if channel == "email"
                 else jc.get(channel, acc).has_credentials())
    out = {"channel": channel, "enabled": bool(acc and acc.enabled), "config": masked(cfg), "fields": list(fields),
           "status": (acc.status if acc else None) or "not_tested", "last_error": acc.last_error if acc else None,
           "connected": connected, "id": acc.id if acc else None}
    if channel == "email":                     # whether a webhook secret is set; never its value
        out["webhook_set"] = bool((cfg or {}).get("webhook_secret"))
        out["webhook_path"] = "/api/public/hiring/mail/{secret}"
    return out


def save_account(db: Session, entity_id: int, channel: str, enabled: bool, config: dict | None, by=None) -> dict:
    """Secrets sent back as *** keep their stored value; an e-mail webhook secret "new" makes a new one."""
    if channel not in ACCOUNT_CHANNELS:
        raise HTTPException(404, "Unknown channel")
    acc = account_of(db, entity_id, channel)
    old = dict(acc.config or {}) if acc else {}
    new = {}
    for k, v in (config or {}).items():
        k = str(k)[:40]
        if k in SECRET_KEYS and v == MASK:
            if k in old:
                new[k] = old[k]
            continue
        if isinstance(v, str):
            v = v.strip()[:500]
        new[k] = v
    if new.get("base_url"):
        from app.services.webhooks import BadUrl, check_url
        try:
            new["base_url"] = check_url(new["base_url"])
        except BadUrl as e:
            raise _err("config", str(e)) from None
    fresh = None
    if channel == "email":
        if new.get("port") not in (None, ""):
            try:
                new["port"] = int(new["port"])
            except (TypeError, ValueError):
                raise _err("config", "The port is a number, e.g. 993") from None
        new["ssl"] = new.get("ssl") not in (False, "false", "0", 0)
        new["folder"] = new.get("folder") or "INBOX"
        ws = new.get("webhook_secret")
        if ws == "new" or (not ws and not old.get("webhook_secret")):
            fresh = new["webhook_secret"] = secrets.token_urlsafe(24)
        elif not ws:
            new["webhook_secret"] = old["webhook_secret"]
        elif len(str(ws)) < 16:
            raise _err("config", "The webhook secret: at least 16 characters (or \"new\" to make one)")
    if acc is None:
        acc = ChannelAccount(entity_id=entity_id, channel=channel)
        db.add(acc)
    acc.enabled, acc.config, acc.status, acc.last_error = bool(enabled), new, "not_tested", None
    db.flush()
    from app.services.audit_service import log_action
    log_action(db, "channel_account_saved", performed_by=getattr(by, "id", None), resource_type="channel_account",
               resource_id=acc.id, details={"channel": channel, "enabled": acc.enabled, "keys": sorted(new)})
    out = account_view(acc, channel)
    if fresh:
        out["webhook_url"] = rc.public_url(f"/api/public/hiring/mail/{fresh}")   # shown this once
    return out


def test_account(db: Session, entity_id: int, channel: str) -> dict:
    acc = account_of(db, entity_id, channel)
    if channel == "email":
        from app.services import email_in
        res = email_in.test(acc)
    else:
        r = jc.get(channel, acc).test()
        res = {"ok": r.status == "ok", "manual": r.status == "manual", "message": r.message or r.error}
    if acc is not None:
        acc.status = "ok" if res["ok"] else ("not_tested" if res.get("manual") else "error")
        acc.last_error = None if res["ok"] else (res.get("message") or "")[:500]
    return res


# ─────────────────────────────────────────────── the vacancy as the channels see it

def job_of(db: Session, v: Vacancy) -> dict:
    from app.models.location import Location
    from app.models.org import LegalEntity
    loc = db.get(Location, v.location_id)
    ent = db.get(LegalEntity, v.entity_id)
    texts = {"en": {"title": v.title, "description": v.description or "", "pay": rc.pay_text(v, "en")}}
    for lang, t in (v.i18n or {}).items():
        if lang in ("hi", "ar") and isinstance(t, dict) and (t.get("title") or t.get("description")):
            texts[lang] = {"title": t.get("title") or v.title, "description": t.get("description") or "",
                           "pay": rc.pay_text(v, lang)}
    return {"code": v.code, "texts": texts, "site": loc.name if loc else None, "state": getattr(loc, "state", None),
            "country": ent.country if ent else None, "company": (ent.legal_name or ent.name) if ent else None,
            "employment_type": v.employment_type, "openings": v.openings, "experience_min": v.experience_min,
            "designation": v.designation, "department": None, "currency": v.currency, "pay_basis": v.pay_basis,
            "pay_min": v.pay_min, "pay_max": v.pay_max or v.pay_target, "pay_visible": v.pay_disclosure != "none",
            "closes_on": v.closes_on.isoformat() if v.closes_on else None,
            "apply_url": careers_url(v)}


def careers_url(v: Vacancy) -> str:
    return rc.public_url(f"/careers/{v.entity_id}/jobs/{v.code}")


def is_open(v: Vacancy, today: date | None = None) -> bool:
    today = today or date.today()
    return v.status == "open" and (v.closes_on is None or v.closes_on >= today) and (
        v.opens_on is None or v.opens_on <= today)


def connected(db: Session, entity_id: int, channel: str) -> bool:
    """Posts by itself: a portal with credentials, or Google (the careers page's markup)."""
    if channel == "google":
        return True
    return channel in CONNECTORS and jc.get(channel, account_of(db, entity_id, channel)).has_credentials()


def label(p: ChannelPost) -> str:
    """§80 D1: a named channel's name, else the channel."""
    return p.channel_name or p.channel


def post_view(p: ChannelPost, db: Session | None = None) -> dict:
    meta = dict(p.meta or {})
    if p.channel == "agency":
        meta["links"] = [{k: x.get(k) for k in ("agency_id", "agency", "fee", "created_at", "revoked")}
                         for x in meta.get("links", [])]
    return {"id": p.id, "vacancy_id": p.vacancy_id, "channel": p.channel, "channel_name": p.channel_name or None,
            "status": p.status,
            "external_id": p.external_id, "url": p.url, "cost": p.cost, "currency": p.currency, "error": p.error,
            "posted_at": p.posted_at.isoformat() if p.posted_at else None,
            "closed_at": p.closed_at.isoformat() if p.closed_at else None, "meta": meta,
            "runs_from": p.runs_from.isoformat() if p.runs_from else None,
            "runs_to": p.runs_to.isoformat() if p.runs_to else None,
            "connected": connected(db, p.entity_id, p.channel) if db is not None else p.channel == "google"}


def _post_row(db: Session, v: Vacancy, channel: str, name: str = "") -> ChannelPost:
    p = db.query(ChannelPost).filter(ChannelPost.vacancy_id == v.id, ChannelPost.channel == channel,
                                     ChannelPost.channel_name == name).first()
    if p is None:
        p = ChannelPost(vacancy_id=v.id, entity_id=v.entity_id, channel=channel, channel_name=name,
                        currency=v.currency)
        db.add(p)
        db.flush()
    return p


def _named(db: Session, names: list[str]) -> list[dict]:
    have = {c["name"].lower(): c for c in rc.posting_channels(db)}
    bad = [n for n in names if str(n).strip().lower() not in have]
    if bad:
        raise _err("names", f"Not a channel in Hiring Settings: {', '.join(str(b)[:80] for b in bad)}")
    return list({have[str(n).strip().lower()]["name"]: have[str(n).strip().lower()] for n in names}.values())


def _post_named(db: Session, v: Vacancy, c: dict, job: dict, by=None) -> dict:
    """§80 D1: a named channel is posted by hand with its kit; its run starts today for the channel's days."""
    p = _post_row(db, v, "other", c["name"])
    if p.status not in LIVE:
        today = date.today()
        p.status, p.error, p.posted_at, p.closed_at = "manual", None, datetime.utcnow(), None
        p.posted_by = getattr(by, "id", None)
        p.runs_from, p.runs_to = today, today + timedelta(days=int(c["run_days"]) - 1)
        p.meta = {**(p.meta or {}), "kind": c["kind"]}
    db.flush()
    return {**post_view(p, db), "kit": named_kit(job, p)}


def named_kit(job: dict, p: ChannelPost) -> dict:
    """The kit with a link that counts applicants for this one post."""
    return {**jc.kit(job, p.channel, src=f"post-{p.id}"), "channel_name": p.channel_name}


def tracked_post(db: Session, v: Vacancy, src: str | None) -> ChannelPost | None:
    """§80 D1: "post-<id>" in a tracked link: that post of this vacancy."""
    m = re.fullmatch(r"post-(\d{1,9})", (src or "").strip())
    if not m:
        return None
    return (db.query(ChannelPost).execution_options(skip_scope=True)
            .filter(ChannelPost.id == int(m.group(1)), ChannelPost.vacancy_id == v.id).first())


def post(db: Session, v: Vacancy, channels: list[str], by=None, names: list[str] | None = None) -> list[dict]:
    """Post on each channel; returns each post with its kit when it is manual."""
    bad = [c for c in channels if c not in POSTABLE]
    if bad:
        raise _err("channels", f"Unknown channel: {', '.join(bad)}")
    named = _named(db, names or [])
    if not channels and not named:
        raise _err("channels", "Tick at least one channel")
    if not is_open(v):
        raise HTTPException(409, f"{v.code} is not open: open the vacancy before posting it")
    job = job_of(db, v)
    out = [_post_named(db, v, c, job, by) for c in named]
    for ch in dict.fromkeys(channels):
        p = _post_row(db, v, ch)
        if ch == "google":
            sync_google(db, v)
            out.append(post_view(p, db))
            continue
        res = jc.get(ch, account_of(db, v.entity_id, ch)).post(job)
        p.status, p.error = res.status, res.error
        p.external_id = res.external_id or p.external_id
        p.url = res.url or p.url
        if res.status in LIVE:
            p.posted_at, p.closed_at = datetime.utcnow(), None
            p.posted_by = getattr(by, "id", None)
        view = post_view(p, db)
        if res.kit:
            view["kit"] = res.kit
        if res.message:
            view["message"] = res.message
        out.append(view)
    from app.services.audit_service import log_action
    log_action(db, "vacancy_posted", performed_by=getattr(by, "id", None), resource_type="vacancy", resource_id=v.id,
               details={"channels": [(o["channel_name"] or o["channel"]) + ":" + o["status"] for o in out]})
    db.flush()
    return out


def kit_of(db: Session, p: ChannelPost) -> dict:
    v = db.get(Vacancy, p.vacancy_id)
    return named_kit(job_of(db, v), p) if p.channel_name else jc.kit(job_of(db, v), p.channel)


def update_post(p: ChannelPost, data: dict) -> ChannelPost:
    if "status" in data and data["status"] is not None:
        if data["status"] not in POST_STATUSES:
            raise _err("status", f"One of {', '.join(POST_STATUSES)}")
        if data["status"] in LIVE and p.status not in LIVE:
            p.posted_at, p.closed_at = datetime.utcnow(), None
        if data["status"] == "closed" and p.status != "closed":
            p.closed_at = datetime.utcnow()
        p.status = data["status"]
    if data.get("url") is not None:
        url = str(data["url"]).strip()[:500]
        if url and not re.match(r"^https?://", url):
            raise _err("url", "The post's full address, starting with https://")
        p.url = url or None
    if "cost" in data and data["cost"] is not None:
        if float(data["cost"]) < 0:
            raise _err("cost", "0 or more")
        p.cost = float(data["cost"])
    if data.get("currency"):
        p.currency = str(data["currency"])[:3].upper()
    if data.get("external_id") is not None:
        p.external_id = str(data["external_id"]).strip()[:120] or None
    for k in ("runs_from", "runs_to"):                     # §70: the planned run on this channel
        if k in data:
            setattr(p, k, data[k])
    if p.runs_from and p.runs_to and p.runs_to < p.runs_from:
        raise _err("runs_to", "The run ends on or after the day it starts")
    return p


def close_post(db: Session, p: ChannelPost) -> ChannelPost:
    if p.status == "closed":
        return p
    if p.channel in CONNECTORS and p.status == "live":
        res = jc.get(p.channel, account_of(db, p.entity_id, p.channel)).close(p.external_id)
        if res.status == "failed":
            p.error = res.error                          # closed here anyway; HR sees why the portal refused
    p.status, p.closed_at = "closed", datetime.utcnow()
    return p


def close_posts(db: Session, v: Vacancy) -> int:
    """Close every live / manual post of a vacancy (call when it is closed, paused or filled)."""
    n = 0
    for p in db.query(ChannelPost).filter(ChannelPost.vacancy_id == v.id, ChannelPost.status.in_(LIVE)):
        close_post(db, p)
        n += 1
    db.flush()
    return n


def close_due_posts(db: Session, today: date | None = None) -> dict:
    """§70: live posts whose run ended, or whose vacancy's closing date passed, close; the recruiter is told once."""
    from app.services import notification_service
    from app.services.audit_service import log_action
    today = today or date.today()
    rows = (db.query(ChannelPost, Vacancy).join(Vacancy, Vacancy.id == ChannelPost.vacancy_id)
            .execution_options(skip_scope=True)
            .filter(ChannelPost.status.in_(LIVE),
                    ((ChannelPost.runs_to.isnot(None)) & (ChannelPost.runs_to < today))
                    | ((Vacancy.closes_on.isnot(None)) & (Vacancy.closes_on < today))).all())
    by_vacancy: dict[int, tuple[Vacancy, list[str]]] = {}
    for p, v in rows:
        close_post(db, p)
        by_vacancy.setdefault(v.id, (v, []))[1].append(label(p))
    for v, channels in by_vacancy.values():
        log_action(db, "post_closed_auto", resource_type="vacancy", resource_id=v.id,
                   details={"code": v.code, "channels": channels})
        who = v.recruiter_id or v.created_by
        if who:
            passed = v.closes_on is not None and v.closes_on < today
            notification_service.notify(
                db, who, f"{v.code}: {len(channels)} post{'s' if len(channels) != 1 else ''} closed",
                (f"The closing date ({v.closes_on:%d %b}) has passed" if passed else "Their run has ended")
                + f": {', '.join(channels)}. Extend the date or close the job.", category="hiring",
                link=f"/hiring/vacancies/{v.id}", commit=False)
    db.commit()
    return {"posts_closed": len(rows), "vacancies": len(by_vacancy)}


def close_vacancy_posts(db: Session, v: Vacancy) -> int:
    """The hook 29 B's vacancy_status calls on paused / closed / filled."""
    return close_posts(db, v)


def sync_google(db: Session, v: Vacancy) -> ChannelPost | None:
    """Google reads the JobPosting markup on the careers page: nothing to post; live while public and open."""
    p = db.query(ChannelPost).filter(ChannelPost.vacancy_id == v.id, ChannelPost.channel == "google").first()
    if p is None:
        return None
    if v.is_public and is_open(v):
        if p.status != "live":
            p.status, p.posted_at, p.closed_at = "live", datetime.utcnow(), None
        p.url = careers_url(v)
    elif p.status != "closed":
        p.status, p.closed_at = "closed", datetime.utcnow()
    return p


def fetch_post(db: Session, p: ChannelPost, by=None) -> dict:
    """Applicants the portal holds for a live post (API accounts only) → applicants + applications."""
    v = db.get(Vacancy, p.vacancy_id)
    res = jc.get(p.channel, account_of(db, p.entity_id, p.channel)).fetch_applicants(p.external_id)
    if res.status != "ok":
        return {"status": res.status, "message": res.message or res.error, "made": 0}
    made = 0
    for r in res.applicants:
        if not (r.get("phone") or r.get("email")):
            continue
        a, _ = rc.upsert_applicant(db, v.entity_id, name=r.get("name") or "Unknown", phone=r.get("phone"),
                                   email=r.get("email"), source=p.channel, source_detail=r.get("external_id"),
                                   by=getattr(by, "id", None))
        _, new = rc.apply(db, a, v, source=p.channel, channel_post_id=p.id, by=getattr(by, "id", None))
        made += int(new)
    return {"status": "ok", "made": made, "seen": len(res.applicants)}


# ─────────────────────────────────────────────── agency links (one "agency" post per vacancy; a link per agency)

def agency_link(db: Session, v: Vacancy, agency, fee: float | None = None, by=None) -> dict:
    """A new link for this agency (an older one for the same agency stops working)."""
    raw = secrets.token_urlsafe(24)
    p = _post_row(db, v, "agency")
    meta = dict(p.meta or {})
    links = [dict(x) for x in meta.get("links", [])]
    for x in links:
        if x.get("agency_id") == agency.id and not x.get("revoked"):
            x["revoked"] = datetime.utcnow().isoformat()
            fee = fee if fee is not None else x.get("fee")
    expires = datetime.utcnow() + timedelta(days=AGENCY_LINK_DAYS)
    links.append({"agency_id": agency.id, "agency": agency.name, "token_sha256": rc.sha(raw), "fee": fee,
                  "created_at": datetime.utcnow().isoformat(), "expires_at": expires.isoformat(),
                  "by": getattr(by, "id", None)})
    meta["links"] = links
    p.meta = meta
    if p.status not in LIVE:
        p.status, p.posted_at, p.closed_at = "live", datetime.utcnow(), None
    db.flush()
    from app.services.audit_service import log_action
    log_action(db, "agency_link_made", performed_by=getattr(by, "id", None), resource_type="vacancy",
               resource_id=v.id, details={"agency_id": agency.id, "fee": fee})
    return {"url": rc.public_url(f"/hiring/agency/{raw}"), "token": raw, "agency_id": agency.id, "fee": fee,
            "post_id": p.id, "expires_at": expires.isoformat()}


def open_agency(db: Session, raw: str) -> tuple[ChannelPost, Vacancy, dict]:
    if not raw or len(raw) > 100:
        raise HTTPException(404, "This link is not valid")
    want = rc.sha(raw)
    for p in (db.query(ChannelPost).execution_options(skip_scope=True).filter(ChannelPost.channel == "agency")):
        for x in (p.meta or {}).get("links", []):
            if hmac.compare_digest(x.get("token_sha256") or "", want):
                if x.get("revoked"):
                    raise HTTPException(410, "This link was replaced: ask the company for the new one")
                # links made before expiry existed have none and keep working
                if x.get("expires_at") and datetime.fromisoformat(x["expires_at"]) < datetime.utcnow():
                    raise HTTPException(410, "This link has expired: ask the company for a new one")
                from app.models.agency import Agency
                ag = db.query(Agency).execution_options(skip_scope=True).filter(Agency.id == x.get("agency_id")).first()
                if ag is None or not ag.is_active:
                    raise HTTPException(410, "This agency link is no longer active: ask the company")
                v = db.query(Vacancy).execution_options(skip_scope=True).filter(Vacancy.id == p.vacancy_id).first()
                return p, v, x
    raise HTTPException(404, "This link is not valid")


HELD_MAX = 500


def hold_agency_submission(db: Session, p: ChannelPost, v: Vacancy, link: dict, name: str, phone: str,
                           found: Applicant | None, employee: bool) -> None:
    """A person the company already knows: the agency sees "Received" as for anyone (nothing says who is known)."""
    meta = dict(p.meta or {})
    held = [dict(x) for x in meta.get("held", [])]
    key = rc.sha(f"{v.id}:{phone}")
    if any(x.get("agency_id") == link["agency_id"] and x.get("key") == key for x in held):
        raise HTTPException(409, "You have already submitted this person for this job")
    held.append({"agency_id": link["agency_id"], "key": key, "name": name.strip()[:120],
                 "at": datetime.utcnow().isoformat(), "applicant_id": found.id if found else None})
    meta["held"] = held[-HELD_MAX:]
    p.meta = meta
    if found is not None:
        rc.add_message(db, found, f"Agency {link.get('agency')} also submitted this person for {v.code}. They were "
                                  "already known, so it does not count as the agency's.", "system")
    from app.services.audit_service import log_action
    log_action(db, "agency_submission_held", resource_type="vacancy", resource_id=v.id,
               details={"agency_id": link["agency_id"], "applicant_id": found.id if found else None,
                        "employee": employee})


def held_submissions(p: ChannelPost, agency_id: int) -> list[dict]:
    return [{"id": f"h{i}", "name": x.get("name"), "where": "Received", "submitted_on": (x.get("at") or "")[:10]}
            for i, x in enumerate((p.meta or {}).get("held", [])) if x.get("agency_id") == agency_id]


def agency_fee(db: Session, vacancy_id: int, agency_id: int | None) -> float | None:
    p = db.query(ChannelPost).filter(ChannelPost.vacancy_id == vacancy_id, ChannelPost.channel == "agency").first()
    if p is None or agency_id is None:
        return None
    fees = [x.get("fee") for x in (p.meta or {}).get("links", []) if x.get("agency_id") == agency_id]
    return next((f for f in reversed(fees) if f is not None), None)


# ─────────────────────────────────────────────── the Indeed XML feed (public open jobs, no account)

def indeed_xml(db: Session, entity_id: int) -> bytes:
    from app.models.location import Location
    from app.models.org import LegalEntity
    ent = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.id == entity_id).first()
    if ent is None:
        raise HTTPException(404, "No such company")
    root = ET.Element("source")
    ET.SubElement(root, "publisher").text = ent.legal_name or ent.name
    ET.SubElement(root, "publisherurl").text = rc.public_url(f"/careers/{entity_id}")
    ET.SubElement(root, "lastBuildDate").text = datetime.utcnow().strftime("%a, %d %b %Y %H:%M:%S GMT")
    rows = (db.query(Vacancy).execution_options(skip_scope=True)
            .filter(Vacancy.entity_id == entity_id, Vacancy.status == "open", Vacancy.is_public == True)  # noqa: E712
            .order_by(Vacancy.id))
    for v in rows:
        if not is_open(v):
            continue
        loc = db.query(Location).execution_options(skip_scope=True).filter(Location.id == v.location_id).first()
        j = ET.SubElement(root, "job")
        for tag, val in (("title", v.title),
                         ("date", (v.opens_on or v.created_at.date()).strftime("%a, %d %b %Y 00:00:00 GMT")),
                         ("referencenumber", v.code),
                         ("url", careers_url(v) + "?src=indeed"),
                         ("company", ent.legal_name or ent.name),
                         ("city", loc.name if loc else ""), ("state", (loc.state if loc else "") or ""),
                         ("country", ent.country), ("description", v.description or v.title),
                         ("salary", rc.pay_text(v, "en") or ""),
                         ("jobtype", {"full_time": "fulltime", "part_time": "parttime", "contract": "contract",
                                      "intern": "internship"}.get(v.employment_type, "fulltime")),
                         ("experience", f"{v.experience_min:g}+ years" if v.experience_min else ""),
                         ("expirationdate", v.closes_on.isoformat() if v.closes_on else "")):
            ET.SubElement(j, tag).text = _xml_safe(str(val or ""))
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="utf-8")


def _xml_safe(s: str) -> str:
    """Control characters XML 1.0 can't carry are dropped (ElementTree escapes <, >, &)."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)


# ─────────────────────────────────────────────── resumes (e-mail-in, referrals, agencies)

RESUME_TYPES = {".pdf": "application/pdf",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
IMAGE_MAGIC = {".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".png": b"\x89PNG", ".webp": b"RIFF"}
MAX_RESUME = 10 * 1024 * 1024


def resume_kind(filename: str) -> str | None:
    ext = os.path.splitext(filename or "")[1].lower()
    return ext if ext in RESUME_TYPES else None


def text_of(filename: str, data: bytes) -> str:
    """Plain text of a PDF / .docx (a fallback for when resume_parse is not there)."""
    ext = resume_kind(filename)
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            return "\n".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(data)).pages[:10])[:50000]
        if ext == ".docx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
            xml = re.sub(r"</w:p>", "\n", xml)
            return re.sub(r"<[^>]+>", "", xml)[:50000]
    except Exception:  # noqa: BLE001
        log.info("recruit: resume text not read", exc_info=True)
    return ""


def validate_resume(filename: str, data: bytes) -> None:
    if not resume_kind(filename):
        raise _err("resume", "A PDF, Word (.docx) or a photo (JPG, PNG, WebP), please")
    if len(data) > MAX_RESUME:
        raise _err("resume", "The resume is over 10 MB")
    if resume_kind(filename) == ".pdf" and not data.startswith(b"%PDF"):
        raise _err("resume", "This file is not a PDF")
    if resume_kind(filename) == ".docx" and not data.startswith(b"PK"):
        raise _err("resume", "This file is not a Word (.docx) file")
    magic = IMAGE_MAGIC.get(resume_kind(filename) or "")
    if magic and not data.startswith(magic):
        raise _err("resume", "This file is not a photo of that kind")


def store_resume(db: Session, a: Applicant, filename: str, data: bytes, mime: str | None = None) -> ApplicantFile:
    """Encrypted on disk; parsed by 29 C's resume_parse when it is there, else its text is kept."""
    from app.services import filestore
    digest = hashlib.sha256(data).hexdigest()
    same = next((f for f in a.files if f.sha256 == digest), None) if a.id else None
    if same is not None:
        return same
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(filename or "resume"))[-80:] or "resume"
    path = os.path.join(rc.FILES_DIR, str(a.id), f"{secrets.token_hex(8)}_{safe}")
    filestore.write(path, data)
    f = ApplicantFile(applicant=a, kind="resume", filename=safe, path=path,
                      mime=mime or RESUME_TYPES.get(resume_kind(safe) or "", None), size=len(data), sha256=digest)
    db.add(f)
    db.flush()
    from app.services import careers
    if careers.PARSE_IN_BACKGROUND:              # the AI may take a minute: an agency or a mail does not wait for it
        if not a.resume_text:
            a.resume_text = text_of(f.filename, data) or None
        careers._parse_after_commit(db, a.id, f.id)
    else:
        parse_resume(db, a, f, data)
    return f


def parse_resume(db: Session, a: Applicant, f: ApplicantFile, data: bytes | None = None) -> None:
    """29 C's resume_parse.parse when it is there (fields, confidence); else only the text is kept."""
    try:
        from app.services import resume_parse
    except ImportError:
        resume_parse = None
    fn = getattr(resume_parse, "parse", None) if resume_parse else None
    if callable(fn):
        try:
            fn(db, a, f)
        except Exception:  # noqa: BLE001  (the applicant is kept; HR can parse again)
            log.warning("recruit: resume_parse failed", exc_info=True)
    if data is not None and not a.resume_text:
        a.resume_text = text_of(f.filename, data) or None
