"""Roadmap 35 A: the reports library (ready-made definitions, links to report pages, built-in pay checks) with
each person's favourites, and saved reports pinned to the dashboard."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.report_builder import ReportFavourite, ReportPin, SavedReport
from app.services import report_builder as rb
from app.services import report_reconcile as rr

MAX_FAVOURITES = 200
MAX_PINS = 8
PIN_ROWS = 12
TEMPLATE_CATEGORY = {"headcount": "People", "joiners_leavers": "People", "late_by_department": "Attendance",
                     "overtime_by_site": "Attendance", "leave_by_type": "Leave", "payroll_cost": "Payroll",
                     "open_tickets": "Helpdesk"}


def _library() -> list[dict]:
    try:
        from app.services import report_library
        return list(getattr(report_library, "LIBRARY", []))
    except ImportError:
        return []


def _definition_entry(key: str, e: dict, viewer, team: bool) -> dict | None:
    d = e.get("definition") or {}
    ds = rb.CATALOGUE.get(d.get("dataset"))
    if ds is None:
        return None
    why = rb.dataset_allowed(viewer, ds, team)
    return {"key": key, "kind": "template", "name": e["name"], "description": e.get("description"),
            "category": _cat(e.get("category") or TEMPLATE_CATEGORY.get(e.get("key"))),
            "definition": d, "dataset": ds.key, "dataset_label": ds.label, "allowed": why is None, "why": why,
            "sensitive": any(ds.by_key[a["field"]].sensitive for a in d.get("aggregates", [])
                             if a.get("field") in ds.by_key)}


def _cat(c: str | None) -> str:
    c = (c or "Other").strip()
    return c[:1].upper() + c[1:]


def entries(viewer) -> list[dict]:
    team = not rb.can_run_any(viewer)
    out = []
    for t in rb.TEMPLATES:
        e = _definition_entry(f"template:{t['key']}", t, viewer, team)
        if e:
            out.append(e)
    for item in _library():
        key = f"lib:{item['key']}"
        if item.get("kind") == "link":
            out.append({"key": key, "kind": "link", "name": item["name"], "description": item.get("description"),
                        "category": _cat(item.get("category")), "link": item.get("link"),
                        "allowed": not team or bool(item.get("everyone")), "why": None, "sensitive": False})
        else:
            e = _definition_entry(key, item, viewer, team)
            if e:
                out.append(e)
    out += rr.library_entries(viewer)
    return out


def library_view(db: Session, viewer: Employee) -> dict:
    if not rb.can_run_any(viewer):
        raise HTTPException(403, "Only HR opens the reports library. A manager runs reports shared with them.")
    favs = favourites_of(db, viewer)
    items = [{**e, "favourite": e["key"] in favs} for e in entries(viewer)]
    cats: list = []
    for e in items:
        if e["category"] not in cats:
            cats.append(e["category"])
    return {"entries": items, "categories": cats, "favourites": sorted(favs),
            "can_build": rb.can_build(viewer)}


def favourites_of(db: Session, viewer: Employee) -> set[str]:
    return {k for (k,) in db.query(ReportFavourite.key).filter(ReportFavourite.user_id == viewer.id)}


def _check_key(db: Session, viewer: Employee, key: str) -> None:
    if key.startswith("report:"):
        try:
            rb.get_report(db, viewer, int(key.split(":", 1)[1]))
        except ValueError:
            raise HTTPException(404, "No such report.")
        return
    if key not in {e["key"] for e in entries(viewer)}:
        raise HTTPException(404, "No such report.")


def add_favourite(db: Session, viewer: Employee, key: str) -> set[str]:
    key = (key or "").strip()[:60]
    _check_key(db, viewer, key)
    favs = favourites_of(db, viewer)
    if key not in favs:
        if len(favs) >= MAX_FAVOURITES:
            raise HTTPException(422, f"At most {MAX_FAVOURITES} favourites.")
        db.add(ReportFavourite(user_id=viewer.id, key=key))
        db.commit()
        favs.add(key)
    return favs


def remove_favourite(db: Session, viewer: Employee, key: str) -> set[str]:
    db.query(ReportFavourite).filter(ReportFavourite.user_id == viewer.id, ReportFavourite.key == key).delete()
    db.commit()
    return favourites_of(db, viewer)


# ─────────────────────────────────────────────────────────────── dashboard pins

def pin(db: Session, viewer: Employee, report: SavedReport) -> None:
    mine = db.query(ReportPin).filter(ReportPin.user_id == viewer.id).all()
    if any(p.report_id == report.id for p in mine):
        return
    if len(mine) >= MAX_PINS:
        raise HTTPException(422, f"At most {MAX_PINS} reports on the dashboard: unpin one first.")
    db.add(ReportPin(user_id=viewer.id, report_id=report.id, position=max([p.position for p in mine], default=-1) + 1))
    db.commit()


def unpin(db: Session, viewer: Employee, report_id: int) -> None:
    db.query(ReportPin).filter(ReportPin.user_id == viewer.id, ReportPin.report_id == report_id).delete()
    db.commit()


def pins_view(db: Session, viewer: Employee, today=None) -> list[dict]:
    """Each pinned report the viewer can still open, run as them: its chart settings and the first rows."""
    out = []
    pins = db.query(ReportPin).filter(ReportPin.user_id == viewer.id).order_by(ReportPin.position, ReportPin.id).all()
    for p in pins:
        r = db.get(SavedReport, p.report_id)
        if r is None or not rb.can_open(viewer, r):
            continue
        item = {"report_id": r.id, "name": r.name, "chart": (r.definition or {}).get("chart")}
        try:
            res = rb.execute(db, viewer, r.definition, report=r, preview=True, today=today)
            view = rb.result_view(res, preview=True)
            view["rows"] = view["rows"][:PIN_ROWS] if not item["chart"] else view["rows"]
            item["result"] = view
        except HTTPException as err:
            item["error"] = err.detail if isinstance(err.detail, str) else "This report can't run any more."
        out.append(item)
    return out


def pinned_ids(db: Session, viewer: Employee) -> list[int]:
    return [i for (i,) in db.query(ReportPin.report_id).filter(ReportPin.user_id == viewer.id)]
