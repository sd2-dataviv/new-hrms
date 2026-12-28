"""
§77 (§66 phase 11): JD templates keep their versions, a JD document, and managers propose changes.

  ensure_base / record   every save that changes a template's content is kept as a version (the state before the first
                         save under §77 becomes its base version); restore saves an old version again as a new one
  save_file / file_path  the JD document (a PDF, encrypted); a new one is a new version
  propose                a manager (or HR) proposes changes to the content with a note: only the fields that differ
  decide                 HR approves (a new version, unless HR changed one of those fields since: 409) or returns it
  withdraw               the proposer, while it waits
"""
import os
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.recruit import JobTemplate, JobTemplateProposal, JobTemplateVersion
from app.services.audit_service import log_action

VERSIONED = ("name", "designation", "description", "i18n", "questions", "skills", "rounds", "experience_min",
             "education", "grade_id")
PROPOSABLE = ("description", "skills", "questions", "experience_min", "education")


def _iso(d):
    return d.isoformat(timespec="seconds") if d else None


def snapshot(t: JobTemplate) -> dict:
    return {k: getattr(t, k) for k in VERSIONED}


def _last(db: Session, t: JobTemplate) -> JobTemplateVersion | None:
    return (db.query(JobTemplateVersion).filter(JobTemplateVersion.template_id == t.id)
            .order_by(JobTemplateVersion.version.desc()).first())


def ensure_base(db: Session, t: JobTemplate) -> None:
    """A template saved before §77 has no version row: its state now is its version (t.version, 1). No commit."""
    if t.id is not None and _last(db, t) is None:
        db.add(JobTemplateVersion(template_id=t.id, version=t.version or 1, fields=snapshot(t), file=t.file,
                                  note="As it was before versions were kept"))
        db.flush()


def record(db: Session, t: JobTemplate, user_id: int | None, note: str | None = None) -> JobTemplateVersion | None:
    """After a save: a new version when the content or the document changed. No commit."""
    last = _last(db, t)
    snap = snapshot(t)
    if last is not None and last.fields == snap and (last.file or None) == (t.file or None):
        return None
    t.version = (last.version + 1) if last is not None else (t.version or 1)
    v = JobTemplateVersion(template_id=t.id, version=t.version, fields=snap, file=t.file,
                           note=(note or "").strip()[:300] or None, changed_by=user_id)
    db.add(v)
    db.flush()
    return v


def version_view(v: JobTemplateVersion, names: dict | None = None) -> dict:
    return {"version": v.version, "fields": v.fields or {}, "file": _file_view(v.file), "note": v.note,
            "changed_by": (names or {}).get(v.changed_by), "created_at": _iso(v.created_at)}


def versions(db: Session, t: JobTemplate) -> list[dict]:
    rows = (db.query(JobTemplateVersion).filter(JobTemplateVersion.template_id == t.id)
            .order_by(JobTemplateVersion.version.desc()).all())
    ids = {r.changed_by for r in rows if r.changed_by}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}
    return [version_view(r, names) for r in rows]


def restore(db: Session, t: JobTemplate, version: int, user: Employee) -> JobTemplate:
    from app.services import recruit_vacancies
    v = (db.query(JobTemplateVersion).filter(JobTemplateVersion.template_id == t.id,
                                             JobTemplateVersion.version == version).first())
    if v is None:
        raise HTTPException(404, "No such version")
    if v.version == t.version:
        raise AppError(409, "That version is the one in use", code="version_in_use")
    data = {k: v.fields.get(k) for k in VERSIONED if k in (v.fields or {})}
    t.file = v.file
    return recruit_vacancies.template_save(db, user, data, t, note=f"Restored from version {v.version}")


# ─────────────────────────────────────────────────────────────── the JD document

def _file_view(f) -> dict | None:
    return {"name": f.get("name"), "size": f.get("size")} if isinstance(f, dict) and f.get("stored") else None


def save_file(db: Session, t: JobTemplate, user: Employee, filename: str, data: bytes) -> JobTemplate:
    from app.services import vault
    ensure_base(db, t)
    saved = vault.store(f"jd{t.id}", filename, data, pdf_only=True)
    t.file = saved
    record(db, t, user.id, "JD document attached")
    log_action(db, "job_template_file_saved", user.id, {"template_id": t.id, "name": saved["name"]},
               resource_type="job_template", resource_id=t.id)
    db.commit()
    return t


def remove_file(db: Session, t: JobTemplate, user: Employee) -> JobTemplate:
    if not t.file:
        raise HTTPException(404, "No JD document")
    ensure_base(db, t)
    t.file = None                                      # the file stays for the versions that name it
    record(db, t, user.id, "JD document removed")
    log_action(db, "job_template_file_removed", user.id, {"template_id": t.id}, resource_type="job_template",
               resource_id=t.id)
    db.commit()
    return t


def file_path(t: JobTemplate, version: int | None = None, db: Session | None = None) -> tuple[str, dict]:
    from app.services import vault
    f = t.file
    if version is not None and db is not None:
        v = (db.query(JobTemplateVersion).filter(JobTemplateVersion.template_id == t.id,
                                                 JobTemplateVersion.version == version).first())
        f = v.file if v is not None else None
    if not isinstance(f, dict) or not f.get("stored"):
        raise HTTPException(404, "No JD document")
    p = vault.path(f["stored"])
    if not os.path.isfile(p):
        raise HTTPException(404, "No JD document")
    return p, f


# ─────────────────────────────────────────────────────────────── proposals

def proposal_view(p: JobTemplateProposal, names: dict | None = None, t: JobTemplate | None = None) -> dict:
    return {"id": p.id, "template_id": p.template_id, "template": t.name if t is not None else None,
            "base_version": p.base_version, "changes": p.changes or {}, "note": p.note, "status": p.status,
            "proposed_by": (names or {}).get(p.proposed_by), "proposed_by_id": p.proposed_by,
            "decided_by": (names or {}).get(p.decided_by), "decided_at": _iso(p.decided_at),
            "decision_note": p.decision_note, "version_made": p.version_made, "created_at": _iso(p.created_at)}


def proposals(db: Session, user: Employee, template_id: int | None = None, status: str | None = None) -> list[dict]:
    q = db.query(JobTemplateProposal)
    if template_id is not None:
        q = q.filter(JobTemplateProposal.template_id == template_id)
    if status:
        q = q.filter(JobTemplateProposal.status == status)
    if user.role != "admin":
        q = q.filter(JobTemplateProposal.proposed_by == user.id)
    rows = q.order_by(JobTemplateProposal.id.desc()).limit(200).all()
    ids = {r.proposed_by for r in rows} | {r.decided_by for r in rows}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_([i for i in ids if i] or [-1]))}
    temps = {t.id: t for t in db.query(JobTemplate).filter(JobTemplate.id.in_({r.template_id for r in rows} or {-1}))}
    return [proposal_view(r, names, temps.get(r.template_id)) for r in rows]


def _clean(t: JobTemplate, changes: dict) -> dict:
    from app.services import recruit_vacancies as rv
    out = {}
    for k, v in (changes or {}).items():
        if k not in PROPOSABLE:
            raise rv.err(k, "This part of the template is changed by HR")
        if k == "questions":
            v = rv.validate_questions(v)
        elif k == "skills":
            v = rv.validate_skills(v)
        elif k == "experience_min" and v is not None and not (0 <= float(v) <= 50):
            raise rv.err(k, "0 to 50 years")
        elif k in ("description", "education") and v is not None:
            v = str(v).strip()[:10_000 if k == "description" else 200]
        if v != getattr(t, k):
            out[k] = v
    if not out:
        raise AppError(422, "Nothing differs from the template", code="no_change")
    return out


def propose(db: Session, t: JobTemplate, user: Employee, changes: dict, note: str | None) -> dict:
    from app.services import notification_service, org_scope
    if not t.is_active:
        raise AppError(409, "This template is archived", code="template_archived")
    clean = _clean(t, changes)
    ensure_base(db, t)
    p = JobTemplateProposal(template_id=t.id, base_version=t.version or 1, changes=clean,
                            note=(note or "").strip()[:500] or None, proposed_by=user.id)
    db.add(p)
    db.flush()
    log_action(db, "job_template_change_proposed", user.id, {"template_id": t.id, "proposal_id": p.id,
                                                             "fields": sorted(clean)},
               resource_type="job_template", resource_id=t.id)
    db.commit()
    for pid in set(org_scope.hr_covering(db, user)) - {user.id}:
        notification_service.notify(db, pid, f"JD template change proposed: {t.name}",
                                    f"{user.name} proposes changes to {', '.join(sorted(clean))}.",
                                    category="hiring", link=f"/hiring/templates?proposal={p.id}", created_by=user.id)
    return proposal_view(p, {user.id: user.name}, t)


def decide(db: Session, p: JobTemplateProposal, hr: Employee, approve: bool, note: str | None) -> dict:
    from app.services import notification_service, recruit_vacancies
    if p.status != "pending":
        raise AppError(409, f"This proposal is {p.status}", code="proposal_closed")
    if p.proposed_by == hr.id:
        raise AppError(409, "Another HR person decides your own proposal", code="own_proposal")
    t = db.get(JobTemplate, p.template_id)
    note = (note or "").strip()[:500] or None
    if not approve and not note:
        raise recruit_vacancies.err("note", "Say what to change")
    if approve:
        base = (db.query(JobTemplateVersion).filter(JobTemplateVersion.template_id == t.id,
                                                    JobTemplateVersion.version == p.base_version).first())
        if base is not None:
            now = snapshot(t)
            clash = [k for k in (p.changes or {}) if (base.fields or {}).get(k) != now.get(k)]
            if clash:
                raise AppError(409, f"HR changed {', '.join(clash)} since this was proposed; return it for a fresh "
                                    "proposal", code="template_changed")
        who = db.get(Employee, p.proposed_by) if p.proposed_by else None
        recruit_vacancies.template_save(db, hr, dict(p.changes or {}), t,
                                        note=f"Proposal #{p.id}" + (f" by {who.name}" if who else ""))
        p.version_made = t.version
    p.status, p.decided_by, p.decided_at, p.decision_note = ("approved" if approve else "returned"), hr.id, \
        datetime.utcnow(), note
    log_action(db, "job_template_proposal_" + p.status, hr.id, {"template_id": t.id, "proposal_id": p.id,
                                                                "note": note}, resource_type="job_template",
               resource_id=t.id)
    db.commit()
    if p.proposed_by:
        notification_service.notify(db, p.proposed_by, f"JD template {t.name}: your change was " + p.status,
                                    note or ("It is in version %s." % p.version_made if approve else ""),
                                    category="hiring", link=f"/hiring/templates?proposal={p.id}", created_by=hr.id)
    return proposal_view(p, {hr.id: hr.name}, t)


def withdraw(db: Session, p: JobTemplateProposal, user: Employee) -> dict:
    if p.proposed_by != user.id:
        raise HTTPException(404, "Proposal not found")
    if p.status != "pending":
        raise AppError(409, f"This proposal is {p.status}", code="proposal_closed")
    p.status = "withdrawn"
    db.commit()
    return proposal_view(p, {user.id: user.name}, db.get(JobTemplate, p.template_id))


def pending_count(db: Session) -> int:
    return db.query(JobTemplateProposal.id).filter(JobTemplateProposal.status == "pending").count()


def inbox_items(db: Session, user: Employee) -> list[dict]:
    """HR: managers' proposed JD template changes waiting for a decision."""
    if user.role != "admin":
        return []
    from app.services.inbox import _iso, _overdue
    rows = (db.query(JobTemplateProposal).filter(JobTemplateProposal.status == "pending",
                                                 JobTemplateProposal.proposed_by != user.id)
            .order_by(JobTemplateProposal.created_at).limit(100).all())
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_({r.proposed_by for r in rows} or {-1}))}
    temps = {t.id: t.name for t in db.query(JobTemplate).filter(JobTemplate.id.in_({r.template_id for r in rows} or {-1}))}
    return [{"kind": "jd_proposal", "id": r.id, "title": f"JD template change: {temps.get(r.template_id, '')}",
             "subtitle": f"{', '.join(sorted(r.changes or {}))}" + (f" · by {names.get(r.proposed_by)}"
                                                                   if r.proposed_by else ""),
             "employee": None, "created_at": _iso(r.created_at), "overdue": _overdue(r.created_at),
             "link": f"/hiring/templates?proposal={r.id}", "actions": []} for r in rows]
