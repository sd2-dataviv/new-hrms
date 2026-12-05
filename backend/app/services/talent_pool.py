"""
Roadmap 29 C: the talent pool: find past applicants like a vacancy (bge-m3 embeddings, else keywords) and
invite those who agreed to be contacted.

  profile_text(a)              what is embedded (no protected traits; resume lines about them are cut)
  embed(db, texts)             vectors, or None when the model is off / slow
  refresh_embeddings(db)       new / changed applicants (scheduler)
  search(db, ...)              ranked, each with `why`
  invite(db, user, v, ids)     an apply link with tell(), only to pool_consent
Applicant.embedding is stored as {"h": <hash of the text>, "v": [floats]}.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.recruit import Applicant, Application, Vacancy
from app.services import recruit_applicants  # noqa: F401  (its candidate texts)
from app.services import recruit_core as rc
from app.services import recruit_texts
from app.services.audit_service import log_action

log = logging.getLogger(__name__)
BATCH = 16
PER_RUN = 300


def profile_text(a: Applicant) -> str:
    from app.services.resume_parse import redact
    parts = [f"Skills: {', '.join(map(str, a.skills or []))}",
             f"Experience: {a.experience_years or 0:g} years" if a.experience_years is not None else "",
             f"Employers: {'; '.join((e.get('title') or '') + ' at ' + (e.get('name') or '') for e in (a.employers or []) if isinstance(e, dict))}",
             f"Education: {', '.join(map(str, a.education or []))}",
             f"Certifications: {', '.join(map(str, a.certifications or []))}",
             f"City: {a.city or ''}", redact(a.resume_text or "")[:2000]]
    return "\n".join(p for p in parts if p and not p.endswith(": "))[:4000]


def vacancy_text(v: Vacancy, q: str | None = None) -> str:
    skills = ", ".join(s.get("name", "") + (" (" + ", ".join(s.get("keywords") or []) + ")" if s.get("keywords") else "")
                       for s in (v.skills or [])) if v else ""
    parts = [f"Job: {v.title} ({v.designation})" if v else "", f"Skills: {skills}" if skills else "",
             f"Experience: {v.experience_min:g}+ years" if v and v.experience_min else "",
             f"Education: {v.education}" if v and v.education else "", (v.description or "")[:1500] if v else "",
             q or ""]
    return "\n".join(p for p in parts if p)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def embed(db: Session, texts: list[str], timeout: float | None = None) -> list[list[float]] | None:
    from app.ai import routing
    from app.core.config import settings
    if not texts or not settings.AI_EMBED_MODEL:
        return None
    try:
        client = routing._client(db)
        if client is None:
            return None
        return routing._embed(client, texts, timeout=timeout or 30)
    except Exception:  # noqa: BLE001  (off / slow: keywords instead)
        log.info("talent pool: embeddings unavailable", exc_info=True)
        return None


def vector_of(a: Applicant) -> list[float] | None:
    e = a.embedding
    if isinstance(e, dict):
        return e.get("v")
    return e if isinstance(e, list) else None


def refresh_embeddings(db: Session, limit: int = PER_RUN) -> int:
    """Embed applicants whose profile is new or changed; stops quietly when the model doesn't answer."""
    todo = []
    for a in (db.query(Applicant).execution_options(skip_scope=True).filter(Applicant.erased_at.is_(None))
              .order_by(Applicant.updated_at.desc()).limit(5000)):
        text = profile_text(a)
        if len(text) < 10:
            continue
        h = _hash(text)
        if not (isinstance(a.embedding, dict) and a.embedding.get("h") == h):
            todo.append((a, text, h))
        if len(todo) >= limit:
            break
    done = 0
    for i in range(0, len(todo), BATCH):
        chunk = todo[i:i + BATCH]
        vecs = embed(db, [t for _, t, _ in chunk], timeout=60)
        if not vecs:
            break
        for (a, _, h), v in zip(chunk, vecs):
            a.embedding = {"h": h, "v": [round(float(x), 6) for x in v]}
            done += 1
        db.commit()
    return done


def _cos(a: list[float], b: list[float]) -> float:
    from app.ai.routing import _cos
    return _cos(a, b)


WORD_RE = re.compile(r"[\w+#.]{2,}", re.U)
STOP = {"the", "and", "for", "with", "job", "years", "year", "work", "from", "our", "are", "you", "who", "will"}


def _hay(a: Applicant) -> str:
    return " ".join([" ".join(map(str, a.skills or [])), " ".join(map(str, a.certifications or [])),
                     " ".join(map(str, a.education or [])),
                     " ".join(str(e.get("title") or "") + " " + str(e.get("name") or "") for e in (a.employers or [])
                              if isinstance(e, dict)),
                     a.current_employer or "", a.resume_text or ""]).lower()


def _terms(v: Vacancy | None, q: str | None, skills: list[str] | None) -> list[tuple[str, float]]:
    """(term, weight): the vacancy's skills (their weight) and keywords, the designation, the words asked."""
    out: dict[str, float] = {}
    if v is not None:
        for s in v.skills or []:
            w = float(s.get("weight") or 1)
            for t in [s.get("name")] + list(s.get("keywords") or []):
                if t and t.strip():
                    out[t.strip().lower()] = max(out.get(t.strip().lower(), 0), w)
        if v.designation:
            out.setdefault(v.designation.lower(), 2.0)
    for s in skills or []:
        if s and s.strip():
            out[s.strip().lower()] = max(out.get(s.strip().lower(), 0), 3.0)
    for w in WORD_RE.findall((q or "").lower()):
        if w not in STOP:
            out.setdefault(w, 1.0)
    return list(out.items())


def search(db: Session, user: Employee, vacancy_id: int | None = None, q: str | None = None,
           location: str | None = None, min_experience: float | None = None, skills: list[str] | None = None,
           consent_only: bool = False, limit: int = 50) -> dict:
    v = None
    if vacancy_id:
        v = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
        if v is None:
            raise HTTPException(404, "Vacancy not found")
    if v is None and not (q or "").strip() and not skills:
        raise HTTPException(422, [{"loc": ["body", "q"], "msg": "Pick a vacancy, or type what you look for",
                                   "type": "value_error"}])
    query = db.query(Applicant).filter(Applicant.erased_at.is_(None))
    if v is not None:
        query = query.filter(Applicant.entity_id == v.entity_id)
    if consent_only:
        query = query.filter(Applicant.pool_consent == True)  # noqa: E712
    if min_experience:
        query = query.filter(Applicant.experience_years >= float(min_experience))
    if location and location.strip():
        query = query.filter(Applicant.city.ilike(f"%{location.strip()}%"))
    people = query.order_by(Applicant.last_activity_at.desc()).limit(3000).all()
    applied = set()
    if v is not None:
        applied = {i for (i,) in db.query(Application.applicant_id).filter(Application.vacancy_id == v.id)}
    terms = _terms(v, q, skills)
    total_w = sum(w for _, w in terms) or 1.0
    qvec = None
    if any(vector_of(a) for a in people):
        got = embed(db, [vacancy_text(v, q)])
        qvec = got[0] if got else None
    method = "embeddings" if qvec else "keywords"
    results = []
    for a in people:
        hay = _hay(a)
        hits = [t for t, _ in terms if t in hay]
        kw = sum(w for t, w in terms if t in hay) / total_w
        if skills and not all(s.strip().lower() in hay for s in skills if s.strip()):
            continue
        why = []
        if qvec and vector_of(a):
            sim = _cos(qvec, vector_of(a))
            score = round(100 * (0.8 * max(0.0, sim) + 0.2 * kw))
            why.append(f"similar profile ({sim:.2f})")
        else:
            if not hits:
                continue
            score = round(100 * kw)
        if hits:
            why.append("matches: " + ", ".join(hits[:6]))
        if v is not None and v.experience_min and a.experience_years is not None:
            why.append(f"{a.experience_years:g} years" + (" (enough)" if a.experience_years >= v.experience_min
                                                         else f" (asks {v.experience_min:g})"))
        if a.former_employee_id:
            why.append("worked here before")
        results.append({"id": a.id, "name": a.name, "city": a.city, "experience_years": a.experience_years,
                        "skills": (a.skills or [])[:10], "pool_consent": a.pool_consent, "source": a.source,
                        "last_activity_at": rc_iso(a.last_activity_at), "already_applied": a.id in applied,
                        "former_employee": bool(a.former_employee_id), "score": score, "why": why})
    results.sort(key=lambda r: (-r["score"], r["already_applied"], r["id"]))
    return {"method": method, "vacancy_id": v.id if v else None, "total": len(results),
            "items": results[:max(1, min(200, limit))]}


def rc_iso(d) -> str | None:
    return d.isoformat() + "Z" if d else None


def invite(db: Session, user: Employee, vacancy_id: int, applicant_ids: list[int]) -> dict:
    v = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if v is None:
        raise HTTPException(404, "Vacancy not found")
    if v.status != "open":
        raise HTTPException(409, "Open the job before inviting people to it")
    sent, skipped = [], []
    for aid in dict.fromkeys(applicant_ids or []):
        a = db.query(Applicant).filter(Applicant.id == aid).first()
        if a is None or a.erased_at or a.entity_id != v.entity_id:
            skipped.append({"id": aid, "reason": "not found"})
            continue
        if not a.pool_consent:
            skipped.append({"id": aid, "reason": "did not agree to be contacted about other jobs"})
            continue
        if db.query(Application.id).filter(Application.applicant_id == a.id, Application.vacancy_id == v.id).first():
            skipped.append({"id": aid, "reason": "already applied"})
            continue
        if not a.phone and not a.email:
            skipped.append({"id": aid, "reason": "no phone or e-mail"})
            continue
        lang = a.language or "en"
        tr = (v.i18n or {}).get(lang)
        job = (tr.get("title") if isinstance(tr, dict) else None) or v.title
        link = rc.public_url(f"/careers/{v.entity_id}/jobs/{v.code}?src=talent_pool")
        rc.tell(db, a, recruit_texts.t(lang, "pool_invite", name=(a.name or "").split(" ")[0], job=job, link=link),
                hr_id=user.id, author="hr")
        a.last_activity_at = datetime.utcnow()
        rc.set_retention(db, a)
        sent.append(a.id)
    log_action(db, "talent_pool_invite", user.id, {"vacancy": v.code, "sent": len(sent), "skipped": len(skipped)},
               resource_type="vacancy", resource_id=v.id)
    db.commit()
    return {"sent": sent, "skipped": skipped}
