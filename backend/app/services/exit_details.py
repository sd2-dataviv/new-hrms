"""
§80 (phase 14): the offboarding details of the SOPs.

  pension_notice(db, case, hr, ...)     D11 the notice to the pension administrator (HR's draft); the statement is due
                                        N working days later (Exit Settings), a step with a reminder to its owner
  clean_form / clean_answers / form_for / form_totals   D12 HR's exit interview form (none: the five ratings)
  send_checklist / on_signed            D13 the separation checklist the person signs by e-sign, filed on the case and
                                        in their documents
  share_counselling / save_counselling_file   D15 HR's counselling text or file, shared with the person
  email_documents(db, case, hr, to)     D16 the final documents by e-mail as well as by post
  nominees_on_file / save_split / split_lines  D16 a death's F&F split among the nominees by their shares
  fixed_asset_notice(db, case, hr)      D17 the company assets returned, for Finance
  after_journey / view_extras           the exit's steps and view
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.exit import ExitCase
from app.services import exits, org_scope
from app.services.audit_service import log_action

log = logging.getLogger(__name__)

PENSION_STEP = "Pension and insurer exit notice"                      # §77's step
STATEMENT_STEP = "Pension administrator's statement received"
FIXED_ASSET_STEP = "Fixed-asset transfer notice to Finance"           # §77's step
COUNSELLING_STEP = "Share counselling and support information"        # §77's step
EMAILED_STEP = "Final documents e-mailed to the address on file"
NOTICE_STEP = "All-staff notice shown and e-mailed"
MEMBER_EXIT_TYPES = {"resignation": "Termination: resignation", "redundancy": "Termination: redundancy",
                     "dismissal": "Termination: dismissal", "death": "Termination: death",
                     "retirement_early": "Retirement: early", "retirement_normal": "Retirement: normal",
                     "retirement_late": "Retirement: late", "retirement_disability": "Retirement: disability",
                     "transfer": "Transfer"}
KIND_TO_MEMBER = {"resignation": "resignation", "redundancy": "redundancy", "termination": "dismissal",
                  "not_confirmed": "dismissal", "absconding": "dismissal", "death": "death",
                  "retirement": "retirement_normal", "end_of_contract": "resignation", "other": "resignation"}
HR_KEYS = ("pension", "pension_notice", "fixed_asset_notice", "emailed", "notice_emailed", "posted")
NO_COUNSELLING = ("death", "absconding")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MAX_ATTACH = 15 * 1024 * 1024


def _err(loc: list, msg: str) -> dict:
    return {"loc": ["body", *loc], "msg": msg, "type": "value_error"}


def _refuse(errors: list) -> None:
    if errors:
        raise HTTPException(422, errors)


def _ready(case: ExitCase) -> None:
    if case.status not in ("approved", "completed") or not case.last_day:
        raise HTTPException(409, "HR approves the exit (and its last day) first")


def _not_hidden(case: ExitCase, what: str) -> None:
    if case.hidden:
        raise AppError(409, f"Release the exit before {what}", code="exit_confidential")


def _audit(db: Session, action: str, by: int | None, case: ExitCase, details: dict, request=None) -> None:
    log_action(db, action, by, {"exit_id": case.id, **details}, request=request, resource_type="exit",
               resource_id=case.id)


def _task(case: ExitCase, title: str, open_only: bool = True):
    j = case.journey
    if j is None or j.status != "active":
        return None
    return next((t for t in j.tasks if t.title == title and (not open_only or t.status in ("open", "blocked"))), None)


def _tick(db: Session, case: ExitCase, title: str, by: Employee | None, evidence: dict, note: str) -> None:
    """The open step of that title is done, with what was made (a step HR had already ticked stays)."""
    from app.services import journeys
    t = _task(case, title)
    if t is None:
        return
    t.evidence = {**(t.evidence or {}), **evidence}
    try:
        journeys.complete(db, t, by, note=note)
    except HTTPException as e:                                 # someone else's step: the document is made anyway
        db.rollback()
        log.info("exit %s: step %r left open: %s", case.id, title, e.detail)


def _date(v) -> date | None:
    return v.date() if isinstance(v, datetime) else v


def _fmt(amount: float) -> str:
    return f"{amount:,.2f}"


def _plain(v) -> str:
    """A value put into an e-sign document: no {{field}} the signing could fill in."""
    return str(v or "").replace("{{", "{ {")


# ─────────────────────────────────────────────────────────────── D11 the pension administrator's notice

def member_exit_type(db: Session, case: ExitCase) -> str:
    """The member-exit type for the exit's kind; a retirement before or after the retirement age is early or late."""
    t = KIND_TO_MEMBER.get(case.kind, "resignation")
    born, last = _date(case.employee.date_of_birth), case.last_day
    limit = exits.retirement_age_for(db, case.employee) if t == "retirement_normal" else 0
    if born and last and limit:
        age = last.year - born.year - ((last.month, last.day) < (born.month, born.day))
        t = "retirement_early" if age < limit else "retirement_late" if age > limit else t
    return t


def due_after(db: Session, emp: Employee, start: date, n: int) -> date:
    """n working days after `start`: the company's weekend and the site's holidays skipped (no company: Sat, Sun)."""
    from app.services import recruit_core
    ent = org_scope.entity_of(db, emp)
    if ent is not None:
        return recruit_core.working_days_after(db, ent.id, emp.location_id, start, n)
    d, left = start, n
    while left > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            left -= 1
    return d


def _plans(db: Session, emp: Employee, last: date) -> list[dict]:
    from app.models.benefits import PLAN_KINDS, BenefitEnrolment
    rows = (db.query(BenefitEnrolment).filter(BenefitEnrolment.employee_id == emp.id, BenefitEnrolment.from_date <= last)
            .order_by(BenefitEnrolment.from_date).all())
    return [{"name": e.plan.name, "kind": PLAN_KINDS.get(e.plan.kind, e.plan.kind), "insurer": e.plan.insurer or "",
             "policy_no": e.plan.policy_no or "", "member_id": e.member_id or ""}
            for e in rows if e.plan is not None and (e.to_date is None or e.to_date >= last)]


def _contributions(db: Session, case: ExitCase, ent) -> dict | None:
    """Jamaica: the pension plan's contributions this year to the exit, both shares from the final payslips."""
    from app.services import exit_extras, india_compliance, jamaica_payroll
    if not jamaica_payroll.is_jamaica(ent):
        return None
    emp, last = case.employee, case.last_day
    a = dict.fromkeys(("employee", "employer"), 0.0)
    for rec in exit_extras._jm_payslips(db, emp, ent, last, year=last.year):
        line = jamaica_payroll.item(rec, "pension")
        for side in a:
            a[side] += float(line.get(side) or 0)
    a = {k: round(v, 2) for k, v in a.items()}
    if not (a["employee"] or a["employer"]):
        return None
    join = india_compliance.to_date(emp.join_date)
    start = max(date(last.year, 1, 1), join) if join else date(last.year, 1, 1)
    return {"plan": str(india_compliance.rules_of(ent).get("pension_name") or "").strip(),
            "period": f"{start:%d %B %Y} to {last:%d %B %Y}", "employee": _fmt(a["employee"]),
            "voluntary": _fmt(0), "employer": _fmt(a["employer"])}


def pension_notice(db: Session, case: ExitCase, hr: Employee, member_type: str | None = None,
                   plan_number: str | None = None, request=None) -> dict:
    from app.models.compliance import EmployeeStatutory
    from app.services import exit_extras, jamaica_payroll
    _ready(case)
    t = member_type or member_exit_type(db, case)
    if t not in MEMBER_EXIT_TYPES:
        raise HTTPException(422, [_err(["member_type"], "Choose the type of exit")])
    plan_no = " ".join(str(plan_number or "").split())
    if len(plan_no) > 60:
        raise HTTPException(422, [_err(["plan_number"], "At most 60 characters")])
    emp = case.employee
    ent = org_scope.entity_of(db, emp)
    days = exits.settings_of(db)["pension_statement_days"]
    made_on = exits.today_for(db, emp)
    due = due_after(db, emp, made_on, days)
    ctx = exits.letter_context(db, case)
    groups = {"resignation": "Termination", "redundancy": "Termination", "dismissal": "Termination",
              "death": "Termination", "transfer": "Transfer"}
    ctx.update(member_type_label=MEMBER_EXIT_TYPES[t], plan_number=plan_no, plans=_plans(db, emp, case.last_day),
               member_types=[{"group": groups.get(k, "Retirement"), "label": v.split(": ")[-1].capitalize(),
                              "marked": k == t} for k, v in MEMBER_EXIT_TYPES.items()],
               statement_due=due.strftime("%d %B %Y"), statement_days=days,
               contributions=_contributions(db, case, ent),
               date_of_birth=_date(emp.date_of_birth).strftime("%d %B %Y") if emp.date_of_birth else "")
    if jamaica_payroll.is_jamaica(ent):
        ids = exit_extras._jm_ids(db, ent, emp)
        ctx.update(trn=ids["trn"], nis_number=ids["nis_number"])
    else:
        st = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first()
        ctx.update(uan=getattr(st, "uan", None) or "", pf_number=getattr(st, "pf_number", None) or "")
    doc = exits.publish_letter(db, emp, "pension_exit_notice", ctx, hr.id, status="draft")
    case.letters = {**(case.letters or {}), "pension_notice": doc.id,
                    "pension": {"type": t, "plan_number": plan_no or None, "made_on": made_on.isoformat(),
                                "statement_due": due.isoformat(), "days": days, "by": hr.id}}
    _statement_task(db, case, due, days)
    db.commit()
    _audit(db, "exit_pension_notice_made", hr.id, case, {"document_id": doc.id, "type": t,
                                                         "statement_due": due.isoformat()}, request)
    return {"document_id": doc.id, "statement_due": due.isoformat(), "type": t}


def _statement_task(db: Session, case: ExitCase, due: date, days: int):
    """The step for the administrator's statement: due on its own day, owned like the notice step (reminded on the
    day, escalated when late by the journeys' daily job)."""
    from app.models.journey import JourneyTask
    j = case.journey
    if j is None or j.status != "active":
        return None
    t = _task(case, STATEMENT_STEP)
    if t is None:
        notice = _task(case, PENSION_STEP, open_only=False)
        t = JourneyTask(step_id=None, sort=(notice.sort + 1) if notice is not None else 995, title=STATEMENT_STEP,
                        owner=notice.owner if notice is not None else "hr", type="checklist", required=False,
                        help=f"The administrator's statement of the member's benefits (the pension booklet), due "
                             f"{days} working days after the notice.", config={},
                        offset_days=(due - j.anchor_date).days, due_date=due,
                        assignee_id=notice.assignee_id if notice is not None else None)
        j.tasks.append(t)
    else:
        t.due_date, t.offset_days, t.reminded = due, (due - j.anchor_date).days, 0
    return t


# ─────────────────────────────────────────────────────────────── D12 the exit interview form

AGREE = ["Strongly Disagree", "Disagree", "Agree", "Strongly Agree"]
SOP_INTERVIEW_FORM = {"name": "Exit Interview Form", "sections": [
    {"key": "reasons", "title": "Reasons for Leaving", "kind": "choices", "other": True, "comments": True,
     "comment_label": "Comments", "options": [
         "Higher salary", "Better benefits", "Better career opportunity", "Improved work/life balance",
         "Career change", "Closer to home", "Conflict with other employees", "Conflict with managers",
         "Family and/or personal reasons", "Company instability", "Other"]},
    {"key": "job", "title": "The Job", "kind": "scale", "scale": AGREE, "comments": True,
     "comment_label": "What do you think can be improved about the job?", "statements": [
         "Job was challenging", "There were sufficient opportunities for advancement", "Workload was manageable",
         "Sufficient resources and staff were available", "Your colleagues listened and appreciated your suggestions",
         "Your skills were effectively used", "You had access to adequate training and development programs"]},
    {"key": "pay", "title": "Remuneration and Benefits", "kind": "scale", "scale": AGREE, "comments": True,
     "comment_label": "What improvements could be made and what other benefits could the company offer?",
     "statements": [
         "The salary was adequate in relation to responsibilities", "Salaries were paid on time",
         "Other benefits were good", "Work-life balance was promoted and practised",
         "The company's pension fund returned good results"]},
    {"key": "company", "title": "The Company", "kind": "scale", "scale": AGREE, "comments": True,
     "comment_label": "What do you think can be improved about the department and the company?", "statements": [
         "When you started, the induction helped and was accurate", "It was a good and positive environment to work in",
         "Had adequate equipment and supplies to work with", "Got on well with other staff within the company",
         "There were sufficient staff to cover the duties", "The company was efficient in its dealings",
         "Internal communication worked well", "There was no bullying or harassment",
         "There are adequate parking facilities", "The company did not discriminate against any employee"]},
    {"key": "manager", "title": "Supervisor / Manager", "kind": "scale", "scale": AGREE, "comments": True,
     "comment_label": "What are your suggestions for improvements to your supervisor?", "statements": [
         "Had sufficient knowledge of the job", "Is experienced in supervision", "Was open to suggestions",
         "Recognized and acknowledged achievements", "Acknowledged employees' contributions",
         "Offered and promoted ways to develop", "Provided constructive feedback",
         "Clearly communicated management decisions and how they would affect your work",
         "Maintained a professional relationship with you"]},
    {"key": "senior", "title": "Senior Management", "kind": "scale", "scale": AGREE, "comments": True,
     "comment_label": "What are your suggestions or improvements to management?", "statements": [
         "Gave fair and equal treatment", "Was available to discuss job related issues",
         "Encouraged feedback and suggestions", "Maintained consistent policies and practices",
         "Provided recognition for achievements", "Gave opportunities to develop", "Provided constructive feedback",
         "Clearly communicated decisions and how they would affect your work"]},
]}
FORM_LIMITS = {"sections": 12, "scale": (2, 7), "statements": 25, "options": (2, 20)}


def _words(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n + 1]


def _list(raw, loc: list, lo: int, hi: int, size: int, errors: list, what: str) -> list[str]:
    items = [_words(x, size) for x in (raw if isinstance(raw, list) else [])]
    items = [x for x in items if x]
    if any(len(x) > size for x in items):
        errors.append(_err(loc, f"Each {what}: at most {size} characters"))
    if not lo <= len(items) <= hi:
        errors.append(_err(loc, f"{lo} to {hi} {what}s"))
    if len({x.lower() for x in items}) != len(items):
        errors.append(_err(loc, f"A {what} is there twice"))
    return items[:hi]


def clean_form(raw) -> dict | None:
    """HR's form, checked: sections with a title, a kind (a scale with statements, or tick options) and a comment box;
    empty: None (the five ratings)."""
    if not isinstance(raw, dict) or not raw.get("sections"):
        return None
    errors: list = []
    base = ["interview_form"]
    name = _words(raw.get("name"), 80) or "Exit Interview"
    if len(name) > 80:
        errors.append(_err([*base, "name"], "At most 80 characters"))
    sections, keys = [], set()
    rows = raw["sections"] if isinstance(raw["sections"], list) else []
    if not 1 <= len(rows) <= FORM_LIMITS["sections"]:
        errors.append(_err([*base, "sections"], f"1 to {FORM_LIMITS['sections']} sections"))
    for i, s in enumerate(rows[:FORM_LIMITS["sections"]]):
        s = s if isinstance(s, dict) else {}
        loc = [*base, "sections", i]
        title = _words(s.get("title"), 120)
        if not 2 <= len(title) <= 120:
            errors.append(_err([*loc, "title"], "A title, 2 to 120 characters"))
        kind = s.get("kind")
        if kind not in ("scale", "choices"):
            errors.append(_err([*loc, "kind"], "A scale with statements, or options to tick"))
        key = re.sub(r"[^a-z0-9_]", "", str(s.get("key") or "").lower())[:30]
        if not key or key in keys:
            key = f"s{i + 1}"
            while key in keys:
                key += "x"
        keys.add(key)
        label = _words(s.get("comment_label"), 200)
        if len(label) > 200:
            errors.append(_err([*loc, "comment_label"], "At most 200 characters"))
        out = {"key": key, "title": title, "kind": kind, "comments": bool(s.get("comments")),
               "comment_label": label or None}
        if kind == "scale":
            lo, hi = FORM_LIMITS["scale"]
            out["scale"] = _list(s.get("scale"), [*loc, "scale"], lo, hi, 40, errors, "scale point")
            out["statements"] = _list(s.get("statements"), [*loc, "statements"], 1, FORM_LIMITS["statements"], 200,
                                      errors, "statement")
        elif kind == "choices":
            lo, hi = FORM_LIMITS["options"]
            out["options"] = _list(s.get("options"), [*loc, "options"], lo, hi, 80, errors, "option")
            out["other"] = bool(s.get("other"))
        sections.append(out)
    _refuse(errors)
    return {"name": name, "sections": sections}


def clean_answers(form: dict, raw) -> dict:
    """The person's answers to the form: a point of each section's scale per statement, the ticked options (and the
    other reason), a comment; anything left out stays unanswered."""
    raw = raw if isinstance(raw, dict) else {}
    errors, out = [], {}
    for s in form.get("sections") or []:
        a = raw.get(s["key"]) if isinstance(raw.get(s["key"]), dict) else {}
        loc = ["answers", s["key"]]
        got: dict = {}
        if s["kind"] == "scale":
            ratings = {}
            for k, v in (a.get("ratings") or {}).items() if isinstance(a.get("ratings"), dict) else []:
                try:
                    i, n = int(k), int(v)
                except (TypeError, ValueError):
                    errors.append(_err([*loc, "ratings", str(k)], "Pick a point of the scale"))
                    continue
                if not 0 <= i < len(s["statements"]):
                    continue
                if not 1 <= n <= len(s["scale"]):
                    errors.append(_err([*loc, "ratings", str(k)], f"1 to {len(s['scale'])}"))
                    continue
                ratings[str(i)] = n
            if ratings:
                got["ratings"] = ratings
        else:
            ticked = a.get("choices") if isinstance(a.get("choices"), list) else []
            picked = [o for o in s["options"] if o in {str(x) for x in ticked}]
            if picked:
                got["choices"] = picked
            other = _words(a.get("other"), 300)
            if other and s.get("other"):
                if len(other) > 300:
                    errors.append(_err([*loc, "other"], "At most 300 characters"))
                got["other"] = other[:300]
        comment = str(a.get("comments") or "").strip()
        if comment and s.get("comments"):
            if len(comment) > 2000:
                errors.append(_err([*loc, "comments"], "At most 2000 characters"))
            got["comments"] = comment[:2000]
        if got:
            out[s["key"]] = got
    _refuse(errors)
    return out


def form_for(db: Session, case: ExitCase) -> dict | None:
    """The form this exit's interview uses: a saved one keeps the form it was given (none: the five ratings);
    otherwise the form in Exit Settings."""
    if case.interview:
        return case.interview.get("form") or None
    return exits.settings_of(db)["interview_form"]


def form_totals(interviews: list) -> list[dict]:
    """Form answers in totals, by section and statement (anonymous ones included): a scale's average point and the
    ticks of each option."""
    out: dict = {}
    for iv in interviews:
        form = (iv or {}).get("form")
        if not form:
            continue
        answers = iv.get("answers") or {}
        for s in form.get("sections") or []:
            row = out.setdefault((s["title"], s["kind"]), {"title": s["title"], "kind": s["kind"],
                                                         "scale": s.get("scale"), "items": {}, "comments": 0})
            a = answers.get(s["key"]) or {}
            if s["kind"] == "scale":
                for i, text in enumerate(s.get("statements") or []):
                    n = (a.get("ratings") or {}).get(str(i))
                    item = row["items"].setdefault(text, [0, 0])
                    if n:
                        item[0], item[1] = item[0] + n, item[1] + 1
            else:
                for o in s.get("options") or []:
                    row["items"].setdefault(o, [0, 0])
                for o in a.get("choices") or []:
                    row["items"].setdefault(o, [0, 0])[1] += 1
            row["comments"] += 1 if a.get("comments") else 0
    return [{"title": r["title"], "kind": r["kind"], "scale": r["scale"], "comments": r["comments"],
             "items": [{"text": k, "count": c, "average": round(t / c, 2) if r["kind"] == "scale" and c else None}
                       for k, (t, c) in r["items"].items()]} for r in out.values()]


# ─────────────────────────────────────────────────────────────── D13 the separation checklist

def _returned(db: Session, case: ExitCase) -> tuple[list[dict], list[dict]]:
    """Company assets they returned during this exit (from the day it started), and what they still hold."""
    from app.models.asset import Asset, AssetMovement
    from app.services import assets
    emp = case.employee
    since = datetime.combine(_date(case.created_at) or date.today(), datetime.min.time())
    moves = (db.query(AssetMovement).filter(AssetMovement.person_id == emp.id, AssetMovement.kind == "returned",
                                            AssetMovement.created_at >= since)
             .order_by(AssetMovement.created_at, AssetMovement.id).all())
    returned = []
    for m in moves:
        a = db.get(Asset, m.asset_id)
        if a is None:
            continue
        returned.append({"tag": a.tag, "item": f"{a.category.name}: {a.name}", "serial": a.serial or "",
                         "condition": (m.condition or "").capitalize(), "returned_on": m.created_at.strftime("%d %B %Y"),
                         "now": assets.LABELS.get(a.status, a.status)})
    held = [{"tag": a.tag, "item": f"{a.category.name}: {a.name}", "serial": a.serial or "",
             "status": assets.LABELS.get(a.status, a.status)} for a in assets.held_by(db, emp.id)]
    return returned, held


def health_card(db: Session, case: ExitCase) -> str:
    """Kept while health cover runs on after the last day (Exit Settings), else destroyed."""
    from app.services import exit_playbooks
    months = int(exits.settings_of(db)["cover_months"].get(case.kind, 0) or 0)
    if not case.last_day:
        return ""
    if months > 0:
        end = exit_playbooks._add_months(case.last_day, months)
        return f"Kept: health cover runs to {end:%d %B %Y}."
    return "Destroyed: health cover ends on the last day."


def _owner_label(owner: str) -> str:
    return {"hr": "HR", "it": "IT"}.get(owner, owner.replace("_", " ").capitalize())


def checklist_html(db: Session, case: ExitCase, hr: Employee) -> str:
    from app.routers.exits import LABELS
    from app.services import document_service
    emp = case.employee
    returned, held = _returned(db, case)
    steps = []
    for t in sorted(case.journey.tasks if case.journey is not None else [], key=lambda x: (x.sort, x.id or 0)):
        if t.title == exits.CHECKLIST_STEP:
            continue
        state = {"done": "Done", "skipped": "Skipped"}.get(t.status, "Open")
        when = t.done_at.strftime("%d %b %Y") if t.done_at and t.status in ("done", "skipped") else \
            f"due {t.due_date:%d %b %Y}" if t.due_date else ""
        steps.append({"title": _plain(t.title), "owner": _owner_label(t.owner), "state": state, "date": when})
    clean = lambda rows: [{k: _plain(v) for k, v in r.items()} for r in rows]  # noqa: E731
    tpl = document_service._jinja_env.get_template("separation_checklist_sign.html")
    return tpl.render(name=_plain(emp.name), code=_plain(emp.employee_code), designation=_plain(emp.designation),
                      department=_plain(emp.department), kind=LABELS["kinds"].get(case.kind, case.kind),
                      last_day=case.last_day.strftime("%d %B %Y"), hr_name=_plain(hr.name),
                      today=datetime.utcnow().strftime("%d %B %Y"), returned=clean(returned), held=clean(held),
                      steps=steps, health_card=health_card(db, case))


def send_checklist(db: Session, case: ExitCase, hr: Employee, request=None) -> ExitCase:
    """The checklist goes to the person to sign (My Documents → To Sign); a new one cancels one still open."""
    from app.models.esign import OPEN, SignRequest
    from app.services import candidates, esign
    if case.kind in ("death", "absconding"):
        raise AppError(409, "The person signs this checklist: not for this kind of exit", code="checklist_not_for_kind")
    if case.status != "approved" or not case.last_day:
        raise HTTPException(409, "While the exit is approved, before their access ends")
    _not_hidden(case, "sending the checklist")
    if case.employee_id == hr.id:
        raise HTTPException(403, "Another HR person sends your own checklist")
    emp = case.employee
    info = (case.letters or {}).get("checklist") or {}
    old = db.get(SignRequest, info["request_id"]) if info.get("request_id") else None
    if old is not None and old.status in (*OPEN, "draft"):
        esign.cancel(db, hr, old, "A new separation checklist was sent")
    ent = org_scope.entity_of(db, emp)
    days = max(3, min(90, (case.last_day - exits.today_for(db, emp)).days + 2))
    body = {"html": checklist_html(db, case, hr), "title": f"Separation checklist: {emp.name}"[:200], "kind": "other",
            "expires_in_days": days, "signer_download": False,
            "signers": [{"party": "employee", "employee_id": emp.id, "role": "signer"}]}
    if ent is not None:
        body["entity_id"] = ent.id
    r = esign.create(db, hr, body)
    case.letters = {**(case.letters or {}), "checklist": {"request_id": r.id, "sent_at": datetime.utcnow().isoformat(
        timespec="seconds"), "by": hr.id}}
    db.commit()
    esign.send(db, hr, r, candidates.public_base(None))
    _audit(db, "exit_checklist_sent", hr.id, case, {"request_id": r.id}, request)
    return case


def on_signed(db: Session, r) -> None:
    """Signed: the copy goes to the case and to the person's documents; the step is done."""
    from app.services import esign
    people = {s.employee_id for s in r.signers if s.employee_id and s.role == "signer"}
    if not people:
        return
    for case in (db.query(ExitCase).execution_options(skip_scope=True).filter(ExitCase.employee_id.in_(people))
                 .order_by(ExitCase.id.desc())):
        info = (case.letters or {}).get("checklist") or {}
        if info.get("request_id") != r.id:
            continue
        doc = exits.publish_letter(db, case.employee, "separation_checklist", {}, r.created_by, pdf=esign.final_pdf(r))
        case.letters = {**(case.letters or {}), "separation_checklist": doc.id,
                        "checklist": {**info, "signed_at": datetime.utcnow().isoformat(timespec="seconds")}}
        db.commit()
        _tick(db, case, exits.CHECKLIST_STEP, None, {"document_id": doc.id}, "Signed by e-sign")
        exits._tell(db, [h.id for h in exits._hr_of(db, case)], "Separation checklist signed",
                    f"{case.employee.name} signed the separation checklist.", f"/exits/{case.id}")
        _audit(db, "exit_checklist_signed", None, case, {"request_id": r.id, "document_id": doc.id})
        return


def _checklist_view(db: Session, info: dict, letters: dict) -> dict:
    from app.models.esign import SignRequest
    r = db.get(SignRequest, info.get("request_id")) if info.get("request_id") else None
    return {"request_id": info.get("request_id"), "status": r.status if r is not None else None,
            "sent_at": info.get("sent_at"), "signed_at": info.get("signed_at"),
            "expires_at": r.expires_at.isoformat() if r is not None and r.expires_at else None,
            "document_id": letters.get("separation_checklist")}


# ─────────────────────────────────────────────────────────────── D17 the fixed asset transfer notice

def fixed_asset_notice(db: Session, case: ExitCase, hr: Employee, request=None) -> dict:
    """The assets returned, for Finance: HR's draft (never published); the step is done and Finance is told (the
    notice by e-mail when the person has an address)."""
    from app.services import journeys, messaging
    from app.services.notification_service import notify
    _ready(case)
    _not_hidden(case, "telling Finance")
    emp = case.employee
    ctx = exits.letter_context(db, case)
    ctx["returned"], ctx["held"] = _returned(db, case)
    doc = exits.publish_letter(db, emp, "fixed_asset_notice", ctx, hr.id, status="draft")
    case.letters = {**(case.letters or {}), "fixed_asset_notice": doc.id}
    db.commit()
    step = _task(case, FIXED_ASSET_STEP)
    finance = step.assignee_id if step is not None and step.assignee_id else (
        journeys.resolve(db, "finance", emp, case.journey) if case.journey is not None else None)
    _tick(db, case, FIXED_ASSET_STEP, hr, {"document_id": doc.id}, "Fixed asset notice made")
    emailed = False
    person = db.get(Employee, finance) if finance else None
    if person is not None and person.id != emp.id:
        notify(db, person.id, title="Fixed asset transfer notice",
               message=f"{emp.name}: {len(ctx['returned'])} asset(s) returned, {len(ctx['held'])} still held.",
               category="task", link="/journeys?tab=tasks", created_by=hr.id)
        to = messaging.mail_addresses([person])
        if to:
            from app.routers.documents import DOCS_DIR  # noqa: F401  (the files' folder is set up)
            from app.services import filestore
            messaging.notify_email(db, to[0], "exit_fixed_assets", f"Fixed asset transfer notice: {emp.name}",
                                   f"The company assets {emp.name} returned are listed in the attached notice.",
                                   employee_id=person.id,
                                   attachments=[(doc.filename, filestore.read(doc.file_path), "application/pdf")])
            emailed = True
    _audit(db, "exit_fixed_asset_notice_made", hr.id, case, {"document_id": doc.id, "finance_id": finance,
                                                             "emailed": emailed}, request)
    return {"document_id": doc.id, "finance_id": finance, "emailed": emailed}


# ─────────────────────────────────────────────────────────────── D15 counselling and support

def save_counselling_file(db: Session, hr: Employee, filename: str | None, data: bytes | None, request=None) -> dict:
    """The PDF in Exit Settings shared with the counselling text (None: removed)."""
    import os

    from app.services import vault
    old = (exits.settings_of(db)["counselling"].get("file") or {}).get("stored")
    saved = None
    if data is not None:
        f = vault.store("exit-counselling", filename or "counselling.pdf", data, pdf_only=True)
        saved = {**f, "by": hr.id, "at": datetime.utcnow().isoformat(timespec="seconds")}
    out = exits.save_settings(db, {"counselling_file": saved})
    if old and (saved is None or old != saved["stored"]):
        try:
            os.remove(vault.path(old))
        except OSError:
            pass
    log_action(db, "exit_counselling_file_saved" if saved else "exit_counselling_file_removed", hr.id,
               {"name": saved["name"] if saved else None}, request=request, resource_type="settings")
    return out


def counselling_ready(db: Session) -> bool:
    c = exits.settings_of(db)["counselling"]
    return bool((c.get("text") or "").strip() or c.get("file"))


def share_counselling(db: Session, case: ExitCase, by: Employee | None, quiet: bool = False, request=None):
    """HR's counselling and financial advice information to the person's documents, and the step done. quiet: at the
    redundancy's announcement, nothing when HR set none (never stops the exit)."""
    if quiet and (not counselling_ready(db) or case.hidden or case.kind in NO_COUNSELLING):
        return None
    try:
        return _share(db, case, by, request)
    except Exception:  # noqa: BLE001
        if not quiet:
            raise
        db.rollback()
        log.warning("exit %s: counselling not shared", case.id, exc_info=True)
        return None


def _share(db: Session, case: ExitCase, by: Employee | None, request=None) -> dict:
    from app.services import document_service, esign, filestore, vault
    c = exits.settings_of(db)["counselling"]
    text, f = (c.get("text") or "").strip(), c.get("file")
    if not text and not f:
        raise AppError(409, "Write the counselling text or add its file in Exit Settings first",
                       code="counselling_not_set")
    if case.kind in NO_COUNSELLING:
        raise AppError(409, "Not for this kind of exit", code="counselling_not_for_kind")
    _ready(case)
    _not_hidden(case, "sharing it")
    emp = case.employee
    ctx = exits.letter_context(db, case)
    ctx.update(paragraphs=[" ".join(p.split()) for p in re.split(r"\n\s*\n", text) if p.strip()], attached=bool(f))
    html = document_service.render_html("counselling_information", ctx)
    pdf = document_service.html_to_pdf(html)
    if f:
        pdf = esign._merge([pdf, filestore.read(vault.path(f["stored"]))])
    by_id = by.id if by else None
    doc = exits.publish_letter(db, emp, "counselling_information", ctx, by_id, pdf=pdf, html=html)
    case.letters = {**(case.letters or {}), "counselling": doc.id,
                    "counselling_info": {"at": datetime.utcnow().isoformat(timespec="seconds"), "text": text,
                                         "file": f.get("name") if f else None, "by": by_id}}
    db.commit()
    _tick(db, case, COUNSELLING_STEP, by, {"document_id": doc.id}, "Shared with the person")
    exits._tell(db, [emp.id], "Counselling and support", "HR shared counselling and support information with you: "
                "it is in your documents.", "/my-exit", by_id)
    _audit(db, "exit_counselling_shared", by_id, case, {"document_id": doc.id}, request)
    return {"document_id": doc.id}


# ─────────────────────────────────────────────────────────────── D16 final documents by e-mail; a death's nominees

def default_address(case: ExitCase) -> str:
    from app.services import messaging
    if case.kind == "death":
        return ((case.next_of_kin or {}).get("email") or "").strip()
    found = messaging.mail_addresses([case.employee])
    return found[0] if found else ""


def final_documents(db: Session, case: ExitCase) -> list:
    """The exit's documents the person (or the family) receives: published, never HR's drafts."""
    from app.models.document import Document
    from app.services import exit_extras
    letters = case.letters or {}
    ids = [letters[k] for k in exit_extras.EXIT_LETTERS if isinstance(letters.get(k), int)]
    return (db.query(Document).filter(Document.id.in_(ids or [-1]), Document.status == "published")
            .order_by(Document.id).all())


def email_documents(db: Session, case: ExitCase, hr: Employee, to: str | None, request=None) -> dict:
    from app.services import filestore, messaging
    _ready(case)
    _not_hidden(case, "sending its documents")
    addr = (to or default_address(case)).strip().lower()
    if not EMAIL.fullmatch(addr) or len(addr) > 120:
        raise HTTPException(422, [_err(["to"], "An e-mail address, like name@example.com")])
    docs = final_documents(db, case)
    if not docs:
        raise AppError(409, "No final documents yet: make the letters, the F&F or the P45 first", code="no_documents")
    files, size = [], 0
    for d in docs:
        data = filestore.read(d.file_path)
        size += len(data)
        files.append((d.filename, data, "application/pdf"))
    if size > MAX_ATTACH:
        raise AppError(409, "The documents are over 15 MB together: send them in parts from Documents",
                       code="documents_too_big")
    emp = case.employee
    company = (exits.letter_context(db, case)["company"] or {}).get("name") or "the company"
    names = [d.document_type.replace("_", " ").capitalize() for d in docs]
    who = (case.next_of_kin or {}).get("name") if case.kind == "death" else emp.name
    text = (f"Dear {who or 'Sir or Madam'},\n\nThe final documents from {company} for {emp.name} are attached: "
            f"{', '.join(names)}.\n\nPlease keep them safe.")
    sent = messaging.notify_email(db, addr, "exit_documents", f"{company}: final documents", text,
                                  employee_id=emp.id, attachments=files)
    if sent is not None and getattr(sent, "status", "sent") not in ("test", "sent"):
        raise AppError(502, "The e-mail could not be sent: check the e-mail settings", code="email_failed")
    case.letters = {**(case.letters or {}), "emailed": {"at": datetime.utcnow().isoformat(timespec="seconds"),
                                                       "to": addr, "names": names, "by": hr.id}}
    db.commit()
    _tick(db, case, EMAILED_STEP, hr, {"emailed_to": addr}, "E-mailed")
    _audit(db, "exit_documents_emailed", hr.id, case, {"documents": [d.id for d in docs]}, request)
    return case.letters["emailed"]


def nominees_on_file(db: Session, emp: Employee) -> list[dict]:
    """The nominees and their shares from the person's pre-boarding (the latest joining)."""
    from app.models.candidate import Candidate
    from app.services import preboarding
    for c in (db.query(Candidate).execution_options(skip_scope=True).filter(Candidate.employee_id == emp.id)
              .order_by(Candidate.id.desc())):
        pb = preboarding.get(db, c, create=False)
        data = (pb.data or {}).get("nominees") if pb is not None else None
        rows = data.get("nominees") if isinstance(data, dict) else data
        if isinstance(rows, list) and rows:
            return [{"name": str(r.get("name") or "")[:120], "relation": str(r.get("relation") or "")[:60],
                     "share": float(r.get("share") or 0)} for r in rows if isinstance(r, dict)]
    return []


def split_lines(total: float, nominees: list[dict]) -> list[dict]:
    """Each nominee's amount by their share; the last takes what rounding leaves."""
    out, paid = [], 0.0
    for i, n in enumerate(nominees):
        amount = round(float(total) - paid, 2) if i == len(nominees) - 1 else round(float(total) * n["share"] / 100, 2)
        paid += amount
        out.append({"name": n["name"], "relation": n.get("relation") or "", "share": n["share"], "amount": amount})
    return out


def _settlement(db: Session, case: ExitCase):
    from app.models.compliance import FinalSettlement
    return db.get(FinalSettlement, case.settlement_id) if case.settlement_id else None


def save_split(db: Session, case: ExitCase, hr: Employee, nominees: list | None, request=None) -> dict:
    """A death's F&F paid to the nominees by their shares (empty: to the next of kin, as before)."""
    if case.kind != "death":
        raise AppError(409, "Only a death's F&F is split among the nominees", code="split_not_for_kind")
    s = _settlement(db, case)
    if s is None:
        raise AppError(409, "Make the F&F first", code="settlement_needed")
    if s.status != "draft":
        raise HTTPException(409, f"This F&F is already {s.status}")
    errors, clean, total = [], [], 0.0
    rows = nominees if isinstance(nominees, list) else []
    if len(rows) > 5:
        errors.append(_err(["nominees"], "At most 5 nominees"))
    for i, r in enumerate(rows[:5]):
        r = r if isinstance(r, dict) else {}
        name, rel = _words(r.get("name"), 120), _words(r.get("relation"), 60)
        try:
            share = round(float(r.get("share")), 2)
        except (TypeError, ValueError):
            share = -1
        if not 2 <= len(name) <= 120:
            errors.append(_err(["nominees", i, "name"], "The nominee's name"))
        if len(rel) > 60:
            errors.append(_err(["nominees", i, "relation"], "At most 60 characters"))
        if not 0 < share <= 100:
            errors.append(_err(["nominees", i, "share"], "Share: more than 0, up to 100 %"))
        total += max(share, 0)
        clean.append({"name": name, "relation": rel, "share": share})
    if clean and abs(total - 100) > 0.01:
        errors.append(_err(["nominees"], f"The shares add up to {total:g} %; they must add up to 100 %"))
    _refuse(errors)
    payee = {k: v for k, v in (s.payee or case.next_of_kin or {}).items() if k != "nominees"}
    s.payee = {**payee, "nominees": clean} if clean else (payee or None)
    db.commit()
    _audit(db, "exit_fnf_split_saved", hr.id, case, {"settlement_id": s.id, "nominees": len(clean)}, request)
    return {"nominees": clean}


def freeze_split(settlement) -> list[dict] | None:
    """At approval: the nominees' amounts by their shares of the approved total."""
    nominees = (settlement.payee or {}).get("nominees")
    if not nominees:
        return None
    lines = split_lines(float(settlement.total or 0), nominees)
    settlement.payee = {**settlement.payee, "nominees": lines}
    return lines


# ─────────────────────────────────────────────────────────────── the journey, the view

def after_journey(db: Session, case: ExitCase) -> None:
    """The health card step says kept or destroyed; the pension statement keeps the day it was given."""
    j = case.journey
    if j is None or j.status != "active":
        return
    note = health_card(db, case)
    for t in j.tasks:
        if t.title == exits.HEALTH_CARD_STEP and t.status in ("open", "blocked") and note:
            t.help = note
    p = (case.letters or {}).get("pension") or {}
    t = _task(case, STATEMENT_STEP)
    if t is not None and p.get("statement_due"):
        due = date.fromisoformat(p["statement_due"])
        t.due_date, t.offset_days = due, (due - j.anchor_date).days


def _alert_of(db: Session, case: ExitCase) -> dict | None:
    from app.models.exit import ExitAlert
    a = db.query(ExitAlert).filter(ExitAlert.exit_id == case.id).first()
    return {"id": a.id, "kind": a.kind, "confirmations": a.confirmations or {}} if a is not None else None


def view_extras(db: Session, case: ExitCase, viewer: Employee) -> dict:
    """What §80 adds to an exit's view: the person sees their form, meetings, counselling and checklist; HR the rest."""
    hr = viewer.role == "admin"
    letters = case.letters or {}
    out: dict = {}
    if hr or viewer.id in (case.employee_id, case.manager_id):
        out["meetings"] = case.meetings or {}
    if hr or viewer.id == case.employee_id:
        out["interview_form"] = form_for(db, case)
        ci = letters.get("counselling_info")
        out["counselling"] = ({"at": ci.get("at"), "text": ci.get("text"), "file": ci.get("file"),
                               "document_id": letters.get("counselling")} if ci else None)
        out["checklist"] = _checklist_view(db, letters["checklist"], letters) if letters.get("checklist") else None
    if not hr:
        out["letters"] = {k: v for k, v in letters.items() if k not in HR_KEYS}
        return out
    from app.core.dependencies import hr_may
    p = letters.get("pension")
    out.update(pension={**p, "document_id": letters.get("pension_notice")} if p else None,
               member_exit_type=member_exit_type(db, case), counselling_ready=counselling_ready(db),
               emailed=letters.get("emailed"), notice_emailed=letters.get("notice_emailed"),
               default_email=default_address(case), alert=_alert_of(db, case) if case.kind == "absconding" else None)
    if case.kind == "death":
        s = _settlement(db, case)
        pay = hr_may(viewer, "pay")
        split = (s.payee or {}).get("nominees") if s is not None else None
        lines = (split_lines(float(s.total or 0), split) if split and s.status == "draft" else split) if split else None
        out["nominees"] = {"on_file": nominees_on_file(db, case.employee),
                           "split": [{**n, "amount": n.get("amount") if pay else None} for n in lines or []],
                           "settlement_status": s.status if s is not None else None}
    return out
