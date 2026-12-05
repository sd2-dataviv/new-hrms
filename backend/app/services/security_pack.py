"""Roadmap 35 B3/B4: the security starter pack. Adds once (skips what is already there):
the 12 security policies as drafts (HR access only, signed again every 12 months), the yearly awareness course
for people with HR access, and the starter risk register."""
import json
import os
from datetime import date

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.hr_policy import HRPolicy
from app.models.learning import Course, CourseItem, CourseRule
from app.models.security_controls import SecRisk
from app.services import controls

DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "security_pack")
COURSE_TITLE = "Information security awareness"


def _policies() -> list[tuple[str, str]]:
    out = []
    for name in sorted(os.listdir(DIR)):
        if name.endswith(".md") and name[:2].isdigit():
            with open(os.path.join(DIR, name), encoding="utf-8") as fh:
                text = fh.read()
            title = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("# ")), name[3:-3])
            out.append((title[:200], text))
    return out


def status(db: Session) -> dict:
    names = {t for t, _ in _policies()}
    have = {p.policy_name for p in db.query(HRPolicy).filter(HRPolicy.category == "security")}
    return {"policies": len(names & have), "policies_total": len(names),
            "course": db.query(Course.id).filter(Course.category == "security").first() is not None,
            "risks": db.query(SecRisk.id).count()}


def install(db: Session, user: Employee) -> dict:
    controls.ensure_edit(db, user)
    added = {"policies": 0, "course": False, "rule": False, "risks": 0}
    have = {p.policy_name for p in db.query(HRPolicy).filter(HRPolicy.category == "security")}
    for title, text in _policies():
        if title in have:
            continue
        db.add(HRPolicy(policy_name=title, category="security", description=text, is_active=True, version=0,
                        require_ack=True, audience={"access_only": True}, resign_months=12))
        added["policies"] += 1
    db.commit()

    c = db.query(Course).filter(Course.category == "security").first()
    if c is None:
        from app.services.learning import _clean_item, _clean_tr
        with open(os.path.join(DIR, "course.json"), encoding="utf-8") as fh:
            spec = json.load(fh)
        c = Course(title=spec["title"], description=spec["description"], category="security", est_minutes=10,
                   pass_mark=80, max_attempts=3, validity_months=12, tr=_clean_tr(spec.get("tr"), ("title", "description")),
                   created_by=user.id)
        db.add(c)
        db.flush()
        for i, raw in enumerate(spec["items"]):
            c.items.append(CourseItem(course_id=c.id, sort=i, **_clean_item(raw, i)))
        added["course"] = True
    if not db.query(CourseRule.id).filter(CourseRule.course_id == c.id).first():
        db.add(CourseRule(course_id=c.id, who="hr_access", due_days=14, starts_on=date.today(), repeat=True,
                          created_by=user.id))
        added["rule"] = True
    db.commit()

    if not db.query(SecRisk.id).first():
        from app.services import sec_registers
        with open(os.path.join(DIR, "RISK_REGISTER.csv"), "rb") as fh:
            added["risks"] = sec_registers.import_risks(db, user, fh.read())["added"]
    if added["rule"]:
        try:
            from app.services import learning
            learning.apply_rules(db)
        except Exception:  # noqa: BLE001
            pass
    return added
