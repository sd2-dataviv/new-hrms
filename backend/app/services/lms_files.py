"""
§75 (§66 phase 9): the outside LMS by file, for an LMS with no API (or alongside it). Group HR only.

  template(kind)                  completions or catalogue (.xlsx)
  check / import_file             read through bulk_import.read_rows (its limits); check is a dry run with the same
                                  rules as the API (lms.decide); import needs a note, keeps the file's SHA-256 and
                                  applies through lms.receive / lms.upsert_course (source "file")
"""
from __future__ import annotations

import hashlib
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.lms import LmsCompletion, LmsCourse, LmsSyncRun
from app.services import bulk_import, lms
from app.services.bulk_import import C

COLUMNS = {
    "completions": [C("user", "Person", True, "The person's e-mail or employee code, as the LMS has it"),
                    C("course_id", "LMS Course ID", False, "The course's id in the LMS (or fill the title)"),
                    C("course_title", "LMS Course Title", False, "Used when there is no id: the title in the catalogue"),
                    C("completed_on", "Completed On", True, "The day it was completed, like 2026-12-20"),
                    C("score", "Score %", False, "0 to 100, if the LMS gives one"),
                    C("completion_id", "Completion ID", False, "The LMS's own id of this completion, if it has one")],
    "catalogue": [C("course_id", "LMS Course ID", True, "The course's id in the LMS"),
                  C("title", "Title", True, "The course's title"),
                  C("link", "Link", False, "The course's address in the LMS (https://...)"),
                  C("minutes", "Minutes", False, "How long it takes")],
}
LABEL = {"completions": "LMS Completions", "catalogue": "LMS Catalogue"}
SHOWN = 300


def template(kind: str) -> bytes:
    from app.services import excel
    cols = COLUMNS[kind]
    book = excel.Book()
    book.sheet(LABEL[kind], [c["label"] + (" *" if c["required"] else "") for c in cols], [],
               note="One row per " + ("completion" if kind == "completions" else "course") + " from row 4. "
                    "* = required.")
    book.sheet("Help", ["Column", "Required", "What to fill"],
               [[c["label"], "yes" if c["required"] else "", c["help"]] for c in cols])
    return book.bytes()


def _rows(kind: str, name: str, data: bytes) -> list[tuple[int, dict]]:
    try:
        return bulk_import.read_rows(f"lms_{kind}", name, data, columns=COLUMNS[kind])
    except bulk_import.ImportError_ as e:
        raise AppError(422, str(e), "bad_file") from None


def _course_ext(db: Session, row: dict) -> str | None:
    ext = bulk_import._s(row.get("course_id"))[:120]
    if ext:
        return ext
    title = bulk_import._s(row.get("course_title")).lower()
    if not title:
        return None
    lc = db.query(LmsCourse).filter(func.lower(LmsCourse.title) == title).first()
    return lc.external_id if lc is not None else f"title:{title}"[:120]


def _completion(db: Session, n: int, row: dict) -> tuple[dict | None, str | None]:
    user = bulk_import._s(row.get("user"))[:254]
    if not user:
        return None, "Person: the e-mail or employee code"
    ext = _course_ext(db, row)
    if not ext:
        return None, "LMS Course ID or Title: one of them"
    try:
        day = bulk_import._date(row.get("completed_on"), "Completed On")
        score = bulk_import._num(row.get("score"), "Score %")
    except ValueError as e:
        return None, str(e)
    if day is None:
        return None, "Completed On: the day it was completed"
    if day > datetime.utcnow().date():
        return None, "Completed On: a day that has come"
    cid = bulk_import._s(row.get("completion_id"))[:120] or None
    return {"id": cid, "user": user, "course_id": ext, "completed_at": datetime.combine(day, datetime.min.time()),
            "score": score}, None


def _course(row: dict) -> tuple[dict | None, str | None]:
    ext, title = bulk_import._s(row.get("course_id"))[:120], bulk_import._s(row.get("title"))[:300]
    if not ext or not title:
        return None, "LMS Course ID and Title are needed"
    link = bulk_import._s(row.get("link"))[:500] or None
    if link and not link.lower().startswith(("https://", "http://")):
        return None, "Link: an address starting with https://"
    try:
        mins = bulk_import._num(row.get("minutes"), "Minutes")
    except ValueError as e:
        return None, str(e)
    return {"external_id": ext, "title": title, "url": link,
            "minutes": int(mins) if mins and 0 < mins <= 100000 else None}, None


def check(db: Session, kind: str, name: str, data: bytes) -> dict:
    """What the file would do; nothing is saved."""
    cfg = lms.config(db)
    _usable(cfg)
    out, counts = [], {}
    for n, row in _rows(kind, name, data):
        if kind == "completions":
            it, err = _completion(db, n, row)
            if it is None:
                st, reason, who, course = "error", err, bulk_import._s(row.get("user")), _course_ext(db, row)
            elif db.query(LmsCompletion.id).filter(LmsCompletion.external_key == lms._key(it)).first():
                st, reason, who, course = "duplicate", "Received already", it["user"], it["course_id"]
            else:
                d = lms.decide(db, cfg, it["user"], it["course_id"], it["completed_at"])
                st, reason, who, course = d["status"], d["reason"], it["user"], it["course_id"]
            line = {"row": n, "user": who, "course": course,
                    "completed_on": it["completed_at"].date().isoformat() if it else None}
        else:
            it, err = _course(row)
            have = db.query(LmsCourse).filter(LmsCourse.external_id == it["external_id"]).first() if it else None
            st = "error" if it is None else "new" if have is None else "changed" if (
                have.title != it["title"] or (it["url"] and have.url != it["url"])) else "same"
            reason = err
            line = {"row": n, "course": it["external_id"] if it else bulk_import._s(row.get("course_id")),
                    "title": it["title"] if it else None}
        counts[st] = counts.get(st, 0) + 1
        if len(out) < SHOWN:
            out.append({**line, "status": st, "reason": reason})
    return {"kind": kind, "rows": out, "counts": counts, "total": sum(counts.values())}


def _usable(cfg: dict) -> None:
    if cfg["mode"] == "off":
        raise AppError(409, "The outside LMS is not set up: ask your system admin (System Console → Settings)",
                       "lms_not_set_up")


def import_file(db: Session, hr: Employee, kind: str, name: str, data: bytes, note: str, request=None) -> dict:
    note = (note or "").strip()
    if len(note) < 3:
        raise AppError(422, [{"loc": ["body", "note"], "msg": "Say where this file comes from (e.g. the LMS export "
                                                              "of 20 December)", "type": "value_error"}], "invalid")
    cfg = lms.config(db)
    _usable(cfg)
    rows = _rows(kind, name, data)
    digest = hashlib.sha256(data).hexdigest()
    now = datetime.utcnow()
    run = LmsSyncRun(trigger="file", started_at=now, counts={}, file_sha256=digest, note=note[:300], by_id=hr.id)
    db.add(run)
    db.commit()
    counts: dict = {}
    for i, (n, row) in enumerate(rows, 1):
        if kind == "completions":
            it, err = _completion(db, n, row)
            if it is not None:
                lms.receive(db, cfg, it, "file", run, counts)
        else:
            it, err = _course(row)
            if it is not None:
                lms.upsert_course(db, it, now, counts, by=hr.id)
        if err:
            counts["errors"] = counts.get("errors", 0) + 1
        if i % 200 == 0:
            db.commit()
    run.ok, run.finished_at, run.counts = True, datetime.utcnow(), counts
    db.commit()
    lms._audit(db, "lms_file_imported", hr.id, {"kind": kind, "rows": len(rows), "sha256": digest, "note": note,
                                                "counts": counts}, request=request, rid=run.id)
    return {"kind": kind, "rows": len(rows), "counts": counts, "sha256": digest, "run_id": run.id}
