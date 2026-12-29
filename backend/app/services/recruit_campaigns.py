"""
§78 K: recruitment campaigns (HR): a push for some vacancies over some dates, with a budget per channel.

  save(db, hr, data, c=None)   create / change: name, purpose, dates (once it runs, a later end date needs a reason;
                               each change kept), budget in all and per channel, vacancies, owner, close posts
  cancel(db, hr, c)            a planned or running campaign stops; its posts stay as they are
  campaign_of(db, v)           the running campaign an application for this vacancy counts for (the latest started)
  numbers(db, c)               spend (its vacancies' posts started in its dates, agency fees of its joiners) against
                               the budget per channel, applications by source, shortlisted, hired, cost per hire
  run_due(db, today)           in the 10-minute hiring job: planned ones start, running ones past their end date end;
                               at the end the live posts of its vacancies close (not when another running campaign has
                               the vacancy, or the campaign says not to) and the owner is told
  report(db, ...)              Hiring Reports: By Campaign
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.recruit import CHANNELS, Applicant, Application, ChannelPost, Vacancy
from app.models.recruit_campaign import RecruitCampaign, RecruitCampaignVacancy

SHORTLISTED = ("shortlisted", "interview", "selected")
OPEN = ("planned", "running")


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _log(db: Session, action: str, by: int | None, c: RecruitCampaign, details: dict | None = None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, by, {"campaign": c.name, **(details or {})}, resource_type="recruit_campaign",
               resource_id=c.id)


def iso(d) -> str | None:
    return d.isoformat() if d else None


def _visible(db: Session, q):
    from app.services import org_scope
    seen = org_scope.visible_entity_ids(db)
    return q if seen is None else q.filter(RecruitCampaign.entity_id.in_(list(seen) or [-1]))


def get(db: Session, cid: int) -> RecruitCampaign:
    c = _visible(db, db.query(RecruitCampaign)).filter(RecruitCampaign.id == cid).first()
    if c is None:
        raise HTTPException(404, "Campaign not found")
    return c


def vacancy_ids(db: Session, c: RecruitCampaign) -> list[int]:
    return [v for (v,) in db.query(RecruitCampaignVacancy.vacancy_id)
            .filter(RecruitCampaignVacancy.campaign_id == c.id).order_by(RecruitCampaignVacancy.id)]


def _status_by_dates(c: RecruitCampaign, today: date) -> str:
    return "planned" if c.starts_on > today else "running"


# ─────────────────────────────────────────────────────────────── create / change

def save(db: Session, hr: Employee, data: dict, c: RecruitCampaign | None = None) -> RecruitCampaign:
    from app.models.org import LegalEntity
    from app.services import org_scope
    from app.services.recruit_vacancies import keep_date_changes
    made, today = c is None, date.today()
    if not made and c.status not in OPEN:
        raise HTTPException(409, f"This campaign has {c.status}: start a new one")
    if made:
        eid = org_scope.ensure_entity(db, data.get("entity_id"))
        ent = db.get(LegalEntity, eid) if eid else org_scope.default_entity(db)
        if ent is None:
            raise _err("entity_id", "Choose the company")
        c = RecruitCampaign(entity_id=ent.id, currency=(ent.currency or "INR").upper(), created_by=hr.id,
                            owner_id=hr.id, close_posts=True, status="planned")
    elif data.get("entity_id") not in (None, c.entity_id):
        raise _err("entity_id", "A campaign stays with its company")
    old = None if made else {"starts_on": c.starts_on, "ends_on": c.ends_on}
    if made or "name" in data:
        name = " ".join(str(data.get("name") or "").split())[:120]
        if len(name) < 2:
            raise _err("name", "Name the campaign")
        c.name = name
    if "purpose" in data:
        c.purpose = (str(data["purpose"] or "").strip()[:1000]) or None
    for k in ("starts_on", "ends_on"):
        if data.get(k) is not None:
            setattr(c, k, data[k])
        elif made:
            raise _err(k, "The date it starts" if k == "starts_on" else "The date it ends")
    if c.ends_on < c.starts_on:
        raise _err("ends_on", "On or after the day it starts")
    if made and c.ends_on < today:
        raise _err("ends_on", "The end date has passed")
    if "budget" in data:
        c.budget = None if data["budget"] is None else round(float(data["budget"]), 2)
    if "channel_budget" in data:
        from app.services.recruit_core import posting_channels
        named = {c["name"].lower(): c["name"] for c in posting_channels(db)}      # §80 D1: by name too
        clean = {}
        for ch, amount in (data["channel_budget"] or {}).items():
            ch = ch if ch in CHANNELS else named.get(str(ch).strip().lower())
            if ch is None:
                raise _err("channel_budget", "Unknown channel: a built-in one or one named in Hiring Settings")
            if amount is None:
                continue
            if float(amount) < 0:
                raise _err("channel_budget", "0 or more")
            clean[ch] = round(float(amount), 2)
        c.channel_budget = clean or None
    if c.budget is not None and c.channel_budget and sum(c.channel_budget.values()) > c.budget + 0.004:
        raise _err("channel_budget", "The channels' budgets add up to more than the whole budget")
    if data.get("owner_id"):
        owner = db.query(Employee).filter(Employee.id == data["owner_id"]).first()
        if owner is None or not owner.is_active:
            raise _err("owner_id", "An active person")
        c.owner_id = owner.id
    if data.get("close_posts") is not None:
        c.close_posts = bool(data["close_posts"])
    wanted = _check_vacancies(db, c.entity_id, data["vacancy_ids"]) if data.get("vacancy_ids") is not None else None
    extended = None
    if old is not None and c.status == "running":
        changes = [(k, old[k], getattr(c, k)) for k in ("starts_on", "ends_on") if getattr(c, k) != old[k]]
        if changes:
            later, text = keep_date_changes(c, hr, changes, "ends_on", data.get("date_reason"),
                                            "Say why the end date moves")
            extended = {"changes": [[k, str(o), str(n)] for k, o, n in changes], "reason": text or None, "later": later}
    if c.status in OPEN and c.ends_on >= today:
        c.status = _status_by_dates(c, today)
        if c.status == "running" and c.started_at is None:
            c.started_at = datetime.utcnow()
    c.updated_by = hr.id
    if made:
        db.add(c)
    db.flush()
    if wanted is not None:
        _set_vacancies(db, hr, c, wanted)
    db.commit()
    _log(db, "campaign_saved", hr.id, c, {"new": made, "vacancies": len(vacancy_ids(db, c)), "status": c.status})
    if extended:
        _log(db, "campaign_extended" if extended["later"] else "campaign_dates_changed", hr.id, c, extended)
    return c


def _check_vacancies(db: Session, entity_id: int, ids: list) -> list[int]:
    wanted = list(dict.fromkeys(int(i) for i in ids))
    found = {v.id: v for v in db.query(Vacancy).filter(Vacancy.id.in_(wanted or [-1]))}
    missing = [i for i in wanted if i not in found]
    if missing:
        raise _err("vacancy_ids", f"Vacancy not found: {missing[0]}")
    other = next((v for v in found.values() if v.entity_id != entity_id), None)
    if other is not None:
        raise _err("vacancy_ids", f"{other.code} is another company's vacancy")
    return wanted


def _set_vacancies(db: Session, hr: Employee, c: RecruitCampaign, wanted: list[int]) -> None:
    have = {r.vacancy_id: r for r in db.query(RecruitCampaignVacancy).filter(RecruitCampaignVacancy.campaign_id == c.id)}
    for vid, r in have.items():
        if vid not in wanted:
            db.delete(r)
    for vid in wanted:
        if vid not in have:
            db.add(RecruitCampaignVacancy(campaign_id=c.id, vacancy_id=vid, added_by=hr.id))
    db.flush()


def cancel(db: Session, hr: Employee, c: RecruitCampaign) -> RecruitCampaign:
    if c.status not in OPEN:
        raise HTTPException(409, f"This campaign has {c.status}")
    c.status, c.ended_at, c.updated_by = "cancelled", datetime.utcnow(), hr.id
    db.commit()
    _log(db, "campaign_cancelled", hr.id, c)
    return c


# ─────────────────────────────────────────────────────────────── applications and the numbers

def campaign_of(db: Session, v: Vacancy, today: date | None = None) -> int | None:
    """The campaign an application for this vacancy counts for: one running today (the latest started wins)."""
    today = today or date.today()
    row = (db.query(RecruitCampaign.id)
           .join(RecruitCampaignVacancy, RecruitCampaignVacancy.campaign_id == RecruitCampaign.id)
           .execution_options(skip_scope=True)
           .filter(RecruitCampaignVacancy.vacancy_id == v.id, RecruitCampaign.status.in_(OPEN),
                   RecruitCampaign.starts_on <= today, RecruitCampaign.ends_on >= today)
           .order_by(RecruitCampaign.starts_on.desc(), RecruitCampaign.id.desc()).first())
    return row[0] if row else None


def _post_day(p: ChannelPost) -> date:
    return p.runs_from or (p.posted_at or p.created_at or datetime.utcnow()).date()


def numbers(db: Session, c: RecruitCampaign) -> dict:
    from app.models.workforce import ApplicationStageEvent
    from app.services import recruit_reports as rr
    from app.services.recruit_channels import agency_fee
    vids = vacancy_ids(db, c)
    spend: dict[str, float] = defaultdict(float)
    other = 0
    for p in db.query(ChannelPost).filter(ChannelPost.vacancy_id.in_(vids or [-1]), ChannelPost.cost.isnot(None)):
        if not p.cost or not c.starts_on <= _post_day(p) <= c.ends_on:
            continue
        if p.currency and p.currency.upper() != c.currency.upper():
            other += 1
            continue
        spend[p.channel_name or p.channel] += float(p.cost)
    apps = db.query(Application).filter(Application.campaign_id == c.id).all()
    cands, done = rr._candidates(db, apps), rr._interviewed(db, apps)
    names = rr.named_posts(db, apps)
    ever = {a for (a,) in db.query(ApplicationStageEvent.application_id).filter(
        ApplicationStageEvent.application_id.in_([a.id for a in apps] or [-1]),
        ApplicationStageEvent.to_stage.in_(SHORTLISTED))}
    by_source = defaultdict(lambda: {"applications": 0, "shortlisted": 0, "hired": 0})
    shortlisted = hired = 0
    for a in apps:
        level = rr._level(a, done, cands)
        sl = level >= 2 or a.stage in SHORTLISTED or a.id in ever
        hi = level >= 4
        row = by_source[rr.source_of(a, names)]
        row["applications"] += 1
        row["shortlisted"] += int(sl)
        row["hired"] += int(hi)
        shortlisted += int(sl)
        hired += int(hi)
        if hi and a.source == "agency":
            ap = db.get(Applicant, a.applicant_id)
            fee = agency_fee(db, a.vacancy_id, ap.agency_id if ap else None)
            if fee:
                spend["agency"] += float(fee)
    budget = {k: float(v) for k, v in (c.channel_budget or {}).items()}
    channels = []
    for ch in sorted(set(budget) | set(spend), key=lambda k: (k not in budget, k)):
        b, s = budget.get(ch), round(spend.get(ch, 0.0), 2)
        channels.append({"channel": ch, "budget": b, "spend": s, "left": round(b - s, 2) if b is not None else None,
                         "over": b is not None and s > b + 0.004})
    total_budget = c.budget if c.budget is not None else (round(sum(budget.values()), 2) if budget else None)
    total = round(sum(spend.values()), 2)
    return {"currency": c.currency, "budget": total_budget, "spend": total,
            "left": round(total_budget - total, 2) if total_budget is not None else None,
            "over": total_budget is not None and total > total_budget + 0.004, "channels": channels,
            "applications": len(apps), "shortlisted": shortlisted, "hired": hired,
            "cost_per_hire": round(total / hired, 2) if hired else None,
            "by_source": [{"source": k, **v} for k, v in sorted(by_source.items(), key=lambda kv: -kv[1]["applications"])],
            "other_currency_posts": other}


def campaign_view(db: Session, c: RecruitCampaign, full: bool = False) -> dict:
    names = {e.id: e.name for e in db.query(Employee).execution_options(skip_scope=True)
             .filter(Employee.id.in_([i for i in (c.owner_id, c.created_by) if i] or [-1]))}
    vids = vacancy_ids(db, c)
    out = {"id": c.id, "entity_id": c.entity_id, "name": c.name, "purpose": c.purpose, "starts_on": iso(c.starts_on),
           "ends_on": iso(c.ends_on), "budget": c.budget, "channel_budget": c.channel_budget or {},
           "currency": c.currency, "status": c.status, "owner_id": c.owner_id, "owner_name": names.get(c.owner_id),
           "close_posts": c.close_posts, "vacancy_ids": vids, "created_by": names.get(c.created_by),
           "created_at": iso(c.created_at), "started_at": iso(c.started_at), "ended_at": iso(c.ended_at),
           "updated_at": iso(c.updated_at)}
    n = numbers(db, c)
    out["summary"] = {k: n[k] for k in ("budget", "spend", "applications", "shortlisted", "hired", "cost_per_hire")}
    if full:
        vs = {v.id: v for v in db.query(Vacancy).filter(Vacancy.id.in_(vids or [-1]))}
        out.update({"numbers": n, "date_changes": c.date_changes or [],
                    "vacancies": [{"id": i, "code": vs[i].code, "title": vs[i].title, "status": vs[i].status}
                                  for i in vids if i in vs]})
    return out


def listing(db: Session, status: str | None = None, entity_id: int | None = None,
            vacancy_id: int | None = None) -> list[dict]:
    q = _visible(db, db.query(RecruitCampaign))
    if status:
        q = q.filter(RecruitCampaign.status == status)
    if entity_id:
        q = q.filter(RecruitCampaign.entity_id == entity_id)
    if vacancy_id:
        q = q.join(RecruitCampaignVacancy, RecruitCampaignVacancy.campaign_id == RecruitCampaign.id).filter(
            RecruitCampaignVacancy.vacancy_id == vacancy_id)
    rows = q.order_by(RecruitCampaign.starts_on.desc(), RecruitCampaign.id.desc()).limit(200).all()
    return [campaign_view(db, c) for c in rows]


# ─────────────────────────────────────────────────────────────── the 10-minute hiring job

def run_due(db: Session, today: date | None = None) -> dict:
    from app.services import notification_service
    from app.services.recruit_channels import LIVE, close_post
    today = today or date.today()
    now = datetime.utcnow()
    out = {"campaigns_started": 0, "campaigns_ended": 0, "campaign_posts_closed": 0}
    logs: list[tuple] = []
    for c in (db.query(RecruitCampaign).execution_options(skip_scope=True)
              .filter(RecruitCampaign.status.in_(OPEN)).order_by(RecruitCampaign.id).all()):
        if c.ends_on >= today:
            if c.status == "planned" and c.starts_on <= today:
                c.status, c.started_at = "running", now
                out["campaigns_started"] += 1
                logs.append(("campaign_started", c, {}))
            continue
        c.status, c.ended_at = "ended", now
        out["campaigns_ended"] += 1
        vids = vacancy_ids(db, c)
        closed, kept = [], set()
        if c.close_posts and vids:
            busy = {v for (v,) in db.query(RecruitCampaignVacancy.vacancy_id)
                    .join(RecruitCampaign, RecruitCampaign.id == RecruitCampaignVacancy.campaign_id)
                    .execution_options(skip_scope=True)
                    .filter(RecruitCampaignVacancy.vacancy_id.in_(vids), RecruitCampaign.id != c.id,
                            RecruitCampaign.status.in_(OPEN), RecruitCampaign.starts_on <= today,
                            RecruitCampaign.ends_on >= today)}
            for p in (db.query(ChannelPost).execution_options(skip_scope=True)
                      .filter(ChannelPost.vacancy_id.in_(vids), ChannelPost.status.in_(LIVE),
                              ChannelPost.channel != "google")):         # Google follows the careers page
                if p.vacancy_id in busy:
                    kept.add(p.vacancy_id)
                    continue
                close_post(db, p)
                closed.append(f"{p.vacancy_id}:{p.channel_name or p.channel}")
        out["campaign_posts_closed"] += len(closed)
        logs.append(("campaign_ended", c, {"posts_closed": closed, "kept_for_other_campaigns": sorted(kept)}))
        who = c.owner_id or c.created_by
        if who:
            text = (f"{len(closed)} live post{'s' if len(closed) != 1 else ''} closed" if c.close_posts
                    else "Its posts stay live (the campaign keeps them)")
            if kept:
                text += f"; {len(kept)} vacanc{'ies' if len(kept) != 1 else 'y'} kept live for another running campaign"
            notification_service.notify(db, who, f"Campaign ended: {c.name}",
                                        f"It ended on {c.ends_on:%d %b %Y}. {text}.", category="hiring",
                                        link=f"/hiring/campaigns/{c.id}", commit=False)
    db.commit()
    for action, c, details in logs:
        _log(db, action, None, c, details)
    return out


# ─────────────────────────────────────────────────────────────── Hiring Reports: By Campaign

COLUMNS = ["campaign_id", "name", "status", "starts_on", "ends_on", "currency", "budget", "spend", "applications",
           "shortlisted", "hired", "cost_per_hire"]


def report(db: Session, vacancy_id=None, entity_id=None, frm: date | None = None, to: date | None = None) -> dict:
    """Each campaign whose dates touch the period: budget, spend, applications, shortlisted, hired, cost per hire."""
    q = _visible(db, db.query(RecruitCampaign))
    if entity_id:
        q = q.filter(RecruitCampaign.entity_id == entity_id)
    if vacancy_id:
        q = q.join(RecruitCampaignVacancy, RecruitCampaignVacancy.campaign_id == RecruitCampaign.id).filter(
            RecruitCampaignVacancy.vacancy_id == vacancy_id)
    if frm:
        q = q.filter(RecruitCampaign.ends_on >= frm)
    if to:
        q = q.filter(RecruitCampaign.starts_on <= to)
    rows = []
    totals = defaultdict(lambda: {"budget": 0.0, "spend": 0.0, "applications": 0, "hired": 0})
    for c in q.order_by(RecruitCampaign.starts_on.desc(), RecruitCampaign.id.desc()).limit(500):
        n = numbers(db, c)
        rows.append({"campaign_id": c.id, "name": c.name, "status": c.status, "starts_on": iso(c.starts_on),
                     "ends_on": iso(c.ends_on), "currency": c.currency, "budget": n["budget"], "spend": n["spend"],
                     "applications": n["applications"], "shortlisted": n["shortlisted"], "hired": n["hired"],
                     "cost_per_hire": n["cost_per_hire"]})
        t = totals[c.currency]
        t["budget"] += n["budget"] or 0.0
        t["spend"] += n["spend"]
        t["applications"] += n["applications"]
        t["hired"] += n["hired"]
    summary = {cur: {"budget": round(t["budget"], 2), "spend": round(t["spend"], 2), "applications": t["applications"],
                     "hired": t["hired"], "cost_per_hire": round(t["spend"] / t["hired"], 2) if t["hired"] else None}
               for cur, t in totals.items()}
    return {"rows": rows, "summary": {"campaigns": len(rows), "by_currency": summary}}
