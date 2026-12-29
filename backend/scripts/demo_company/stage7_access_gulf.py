"""
Stage 7: who sees what, a Dubai exit, the contract agency, travel, integrations, the shop floor and
self-service in Hindi / Arabic - a test stack, 1 Dec 2026 (night), API only.

  .venv/Scripts/python -m scripts.demo_company.stage7_access_gulf               all areas (done steps are skipped)
  .venv/Scripts/python -m scripts.demo_company.stage7_access_gulf access exit   only these areas
  ... --redo                                                                    run them again even if done

Areas:
  access       the access matrix: HR Head, Anusha (Payroll Officer), Rania (UAE HR), Carol (manager),
               Alice (employee), Ramesh Nair (Dubai employee) on the main read routes, IDOR by id, a few
               writes that must be refused; access/matrix.json + matrix.md
  exit         Jose Reyes (Dubai) resigns; his manager acknowledges; Rania approves 31 Dec; the F&F draft
               (EOSB, leave encashment in AED) checked by hand; the November WPS SIF (never approved or paid)
  agency       Sai Manpower's November bill checked against our attendance; disputed and re-entered;
               maker (Anusha) / checker (HR Head); TDS 194C
  travel       Alice's Pune -> Dubai customer visit: manager + HR approval, advance, expenses in AED,
               settlement; Harsha's claim over the food limit
  integrations a webhook to a receiver next to the face stub (and to blocked addresses), leave events,
               deliveries; a read-only API key used and revoked; what a UAE-scoped HR can do with keys / hooks
  shopfloor    piece rates and a production line for the Pune assembly, a day's production, the incentive
  language     Ramesh Bhosale (hi) and Mahmoud Fathy (ar): language, leave, payslip PDF, dashboard texts
Never creates or approves payment batches, runs December payroll or changes anyone's 2-step sign-in.
Files: FILES_DIR/<area>; results/stage7.json; bugs in results/bugs.json; pending ids in state.json "pending".
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import subprocess
import sys
import time
import traceback
from datetime import date
from pathlib import Path

import httpx
import openpyxl
from pypdf import PdfReader

from scripts.demo_company import stage3_docs as X
from scripts.demo_company.common import (PASSWORD, ApiError, _url, bug, folder, load_state, record, req,
                                         save_state)
from scripts.demo_company.hr_session import hr_req

STAGE = "stage7"
REDO = "--redo" in sys.argv
state = load_state()
EMP: dict[str, int] = state.get("employees", {})
CODE = {v: k for k, v in EMP.items()}
DEMO = {"P1002": ("carol@company.com", "employee123"), "P1010": ("alice@company.com", "employee123"),
        "P1011": ("bob@company.com", "employee123")}
MINE = folder("results") / "stage7_state.json"
HEAD, PAYROLL = 1, 43
TODAY = date(2026, 12, 1)
ANY = range(0, 600)
COMPANY = {"name": "Shreeji Auto Components Pvt. Ltd.", "gstin": "27AAKCS4321Q1Z8",
           "address": "Plot No. B-14, MIDC Chakan Industrial Area Phase II\nKhed, Pune, Maharashtra 410501",
           "state": "Maharashtra (27)"}


# ─────────────────────────────────────────────────────────────── helpers

def who(code: str) -> tuple:
    if code in DEMO:
        return DEMO[code]
    lg = (state.get("logins") or {}).get(code)
    if not lg:
        raise ApiError("LOGIN", code, 0, f"no login recorded for {code}")
    return lg["login"], PASSWORD


def call(code: str, method: str, path: str, **kw):
    if code == "H2001":
        return hr_req(HEAD, method, path, **kw)
    if code == "H2005":
        return hr_req(PAYROLL, method, path, **kw)
    return req(method, path, as_=who(code), **kw)


def tcall(code: str, method: str, path: str, **kw):
    try:
        return True, call(code, method, path, **kw)
    except ApiError as e:
        return False, e


def raw(code: str, method: str, path: str, **kw) -> httpx.Response:
    return call(code, method, path, ok=ANY, raw=True, **kw)


def hr(method: str, path: str, **kw):
    return hr_req(HEAD, method, path, **kw)


def err(e) -> dict:
    return {"status": getattr(e, "status", None), "detail": getattr(e, "detail", str(e))}


def _mine() -> dict:
    try:
        m = json.loads(MINE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        m = {}
    m.setdefault("done", {})
    m.setdefault("data", {})
    return m


def _keep(m: dict) -> None:
    MINE.write_text(json.dumps(m, indent=1, default=str), encoding="utf-8")
    disk = load_state()
    disk["stage7"] = m["data"]
    save_state(disk)


def done(key: str):
    return None if REDO else _mine()["done"].get(key)


def mark(key: str, val=True) -> None:
    m = _mine()
    m["done"][key] = val
    _keep(m)


def keep(key: str, val):
    m = _mine()
    prev = m["data"].get(key)
    val = json.loads(json.dumps(val, default=str))
    if isinstance(val, dict) and isinstance(prev, dict):
        val = {**prev, **val}
    m["data"][key] = val
    _keep(m)
    return val


def kept(key: str, default=None):
    return _mine()["data"].get(key, default)


def set_pending(**kv) -> None:
    disk = load_state()
    p = disk.setdefault("pending", {})
    for k, v in kv.items():
        if v is None:
            p.pop(k, None)
        else:
            p[k] = v
    save_state(disk)


def safe(feature):
    def wrap(fn):
        def run(*a, **kw):
            try:
                return fn(*a, **kw)
            except ApiError as e:
                traceback.print_exc()
                record(STAGE, feature, False, f"API error: {e}")
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                record(STAGE, feature, False, f"{type(e).__name__}: {e}")
        run.__name__ = fn.__name__
        return run
    return wrap


def pdf_text(p) -> str:
    src = io.BytesIO(p) if isinstance(p, (bytes, bytearray)) else str(p)
    return " ".join((pg.extract_text() or "") for pg in PdfReader(src).pages)


def xlsx_text(b: bytes) -> str:
    wb = openpyxl.load_workbook(io.BytesIO(b), read_only=True, data_only=True)
    return "\n".join(" | ".join("" if c is None else str(c) for c in r) for ws in wb for r in ws.iter_rows(values_only=True))


def save(r, sub: str, name: str) -> Path:
    p = folder(sub) / name
    p.write_bytes(r.content)
    return p


def mime(p: Path) -> str:
    return {".pdf": "application/pdf", ".jpg": "image/jpeg", ".png": "image/png"}.get(p.suffix.lower(),
                                                                                       "application/octet-stream")


def fileparam(p: Path, field="file"):
    return {field: (p.name, p.read_bytes(), mime(p))}


_people: dict[int, dict] = {}


def people() -> dict[int, dict]:
    if not _people:
        for e in hr("GET", "/employees", params={"include_inactive": True}):
            _people[e["id"]] = e
    return _people


def nm(eid: int) -> str:
    return (people().get(eid) or {}).get("name") or str(eid)


# ─────────────────────────────────────────────────────────────── 1. access matrix

ACTORS = {"hr_head": "H2001", "anusha": "H2005", "rania": "D3005", "carol": "P1002", "alice": "P1010",
          "dubai_emp": "D3006"}
LABEL = {"hr_head": "HR Head (Group HR, full)", "anusha": "Anusha Varma (Payroll Officer)",
         "rania": "Rania Khalil (HR, UAE only)", "carol": "Carol Singh (manager)", "alice": "Alice Johnson (employee)",
         "dubai_emp": "Ramesh Nair (Dubai employee)"}
PAYROLL_DENIED = {"helpdesk", "performance", "privacy"}
SENSITIVE = ("monthly_salary", "pay_rate", "date_of_birth", "phone", "bank_account", "iban", "pan", "uan")

# area, path ({S} subject id, {R} the subject's November payroll record), params
PER_SUBJECT = [
    ("profile", "/employees/{S}", None),
    ("team", "/team/member/{S}", None),
    ("pay", "/payroll/{S}", None),
    ("pay", "/payroll/record/{R}", None),
    ("pay", "/payroll/record/{R}/payslip.pdf", None),
    ("pay", "/salary/employees/{S}", None),
    ("pay", "/compliance/employees/{S}/statutory", None),
    ("pay", "/payroll/inputs/employee/{S}", {"year": 2026, "month": 11}),
    ("pay", "/tax/statement/{S}.pdf", {"fy": "2026-27"}),
    ("pay", "/gulf/employees/{S}/allowances", None),
    ("attendance", "/attendance/monthly-report/{S}", {"month": 11, "year": 2026}),
    ("attendance", "/attendance/summary/{S}", None),
    ("leave", "/leaves/history/{S}", None),
    ("leave", "/leaves/balance/{S}", None),
    ("docs", "/documents/list/{S}", None),
    ("docs", "/employees/{S}/documents", None),
    ("docs", "/vault/employees/{S}", None),
    ("hr", "/security/employees/{S}", None),
]
SUBJECTS = {"self": None, "Bob (Carol's team, Pune)": 3, "Ramesh Bhosale (Pune worker)": 13,
            "Jose Reyes (Dubai)": 59, "HR Head": 1}


def lists(g: dict) -> list[tuple]:
    out = [
        ("directory", "/employees", None),
        ("attendance", "/attendance/daily-punches", {"date": "2026-11-30"}),
        ("attendance", "/attendance/today", None),
        ("leave", "/leaves/pending", None),
        ("team", "/team/members", None),
        ("docs", "/documents", None),
        ("hr", "/exits", None),
        ("team", "/exits/1", None),
        ("helpdesk", "/help/tickets", {"scope": "queue"}),
        ("pay", "/payouts/batches", None),
        ("pay", "/payouts/batches/10", None),
        ("pay", "/payouts/reconciliation", {"year": 2026, "month": 11}),
        ("pay", "/compliance/files", {"year": 2026, "month": 11}),
        ("pay", "/compliance/pf-ecr.txt", {"year": 2026, "month": 11, "entity_id": 1}),
        ("pay", "/compliance/bank-file.csv", {"year": 2026, "month": 11, "entity_id": 1}),
        ("pay", "/compliance/registers.xlsx", {"year": 2026, "month": 11, "entity_id": 1}),
        ("pay", "/gulf/wps-sif", {"entity_id": 2, "year": 2026, "month": 11}),
        ("pay", "/compliance/settlements", None),
        ("pay", "/compliance/dues", {"year": 2026, "month": 11}),
        ("pay", "/payroll/runs", None),
        ("pay", "/payroll/inputs", {"year": 2026, "month": 11}),
        ("pay", "/payroll/inputs/sheet.xlsx", {"year": 2026, "month": 11}),
        ("pay", "/payroll/off-cycle", None),
        ("pay", "/compliance/bonus", {"fy": 2026}),
        ("pay", "/compliance/loans", None),
        ("pay", "/tax/declarations", {"fy": "2026-27"}),
        ("pay", "/tax/certificates", {"tax_year": 2026}),
        ("pay", "/payees/bills", None),
        ("reports", "/reports/timesheet.xlsx", {"start": "2026-11-01", "end": "2026-11-30"}),
        ("reports", "/report-builder/catalogue", None),
        ("reports", "/analytics/org/headcount", None),
        ("hr", "/audit/logs", {"limit": 200}),
        ("hr", "/expenses/claims", {"scope": "all"}),
        ("hr", "/expenses/claims/2", None),
        ("hr", "/expenses/travel", {"scope": "all"}),
        ("performance", "/performance/cycles", None),
        ("performance", "/performance/employees/3/ratings", None),
        ("privacy", "/privacy/breaches", None),
        ("helpdesk", "/help/committee", None),
        ("hr", "/integrations/api-keys", None),
        ("hr", "/integrations/webhooks", None),
        ("hr", "/messaging/log", None),
        ("hr", "/org/hr-access", None),
        ("self", "/org/scope", None),
    ]
    if g.get("run_id"):
        out.append(("pay", f"/payroll/runs/{g['run_id']}.xlsx", None))
    if g.get("grievance"):
        out.append(("helpdesk", f"/help/tickets/{g['grievance']}", None))
    if g.get("dubai_ticket"):
        out.append(("helpdesk", f"/help/tickets/{g['dubai_ticket']}", None))
    if g.get("india_ticket"):
        out.append(("helpdesk", f"/help/tickets/{g['india_ticket']}", None))
    return out


def _walk_ids(o, out: set, ents: set) -> None:
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("employee_id", "subject_id") and isinstance(v, int):
                out.add(v)
            elif k == "employee" and isinstance(v, dict) and isinstance(v.get("id"), int):
                out.add(v["id"])
            elif k == "entity_id" and isinstance(v, int):
                ents.add(v)
        if "employee_code" in o and isinstance(o.get("id"), int) and "name" in o:
            out.add(o["id"])
        for v in o.values():
            _walk_ids(v, out, ents)
    elif isinstance(o, list):
        for v in o:
            _walk_ids(v, out, ents)


def _empty(b) -> bool:
    if b in (None, "", [], {}):
        return True
    if isinstance(b, dict):
        return not any(v not in (None, "", [], {}, 0, False) for k, v in b.items()
                       if k not in ("year", "month", "fy", "tax_year", "dates", "counts", "total", "limit", "offset",
                                    "label", "group_hr", "period", "from", "to"))
    return False


def _summ(r: httpx.Response) -> dict:
    ct = r.headers.get("content-type", "")
    out = {"status": r.status_code, "type": ct.split(";")[0], "bytes": len(r.content)}
    if 200 <= r.status_code < 300:
        if "json" in ct:
            b = r.json()
            ids, ents = set(), set()
            _walk_ids(b, ids, ents)
            rows = b if isinstance(b, list) else next((v for v in (b or {}).values() if isinstance(v, list)), None) \
                if isinstance(b, dict) else None
            out.update(json=b, ids=sorted(ids), ents=sorted(ents), rows=len(rows) if rows is not None else None,
                       empty=_empty(b))
        else:
            try:
                if "pdf" in ct:
                    text = pdf_text(r.content)
                elif "sheet" in ct or r.content[:2] == b"PK":
                    text = xlsx_text(r.content)
                else:
                    text = r.content.decode("utf-8", "replace")
            except Exception as e:  # noqa: BLE001
                text = f"<unreadable {e}>"
            out.update(text=text, empty=len(text.strip()) == 0)
    else:
        try:
            d = r.json()
            out["detail"] = (d.get("detail") if isinstance(d, dict) else d)
        except ValueError:
            out["detail"] = r.text[:200]
    return out


def _sample(s: dict, verdict: str):
    if verdict not in ("LEAK", "OVERREACH", "CHECK"):
        return None
    if "json" in s:
        return json.dumps(s["json"], default=str, ensure_ascii=False)[:700]
    return (s.get("text") or "")[:400]


def _names_in(text: str, ids) -> list[int]:
    return [i for i in ids if len(nm(i)) > 6 and nm(i) in text]


@safe("access: grievance and Dubai tickets for the matrix")
def access_setup() -> dict:
    g = dict(kept("access_setup") or {})
    if not g.get("grievance"):
        cats = call("P1022", "GET", "/help/categories")
        cat = next(c for c in cats if c.get("confidential"))
        t = call("P1022", "POST", "/help/tickets", data={
            "category_id": str(cat["id"]), "priority": "urgent",
            "subject": "Remarks by the B-shift line leader",
            "description": "The line leader on assembly B shift makes remarks about the women operators in front of "
                           "everyone and gives us the heavy fixtures as a punishment. Two of us are afraid to "
                           "complain openly. Please keep this confidential."})
        g["grievance"] = t.get("id") or (t.get("ticket") or {}).get("id")
        g["grievance_category"] = cat["id"]
    q = hr("GET", "/help/tickets", params={"scope": "queue"})
    rows = q if isinstance(q, list) else q.get("tickets") or []
    uae = {e["id"] for e in people().values() if e.get("entity_id") == 2}
    g["dubai_ticket"] = next((t["id"] for t in rows if (t.get("employee") or {}).get("id") in uae), None)
    g["india_ticket"] = next((t["id"] for t in rows if (t.get("employee") or {}).get("id") == 2), None) or \
        next((t["id"] for t in rows if (t.get("employee") or {}).get("id") not in uae), None)
    runs = hr("GET", "/payroll/runs")
    runs = runs if isinstance(runs, list) else runs.get("runs") or []
    g["run_id"] = next((r["id"] for r in runs if r.get("year") == 2026 and r.get("month") == 11), None)
    recs = {}
    for e in {2, 3, 13, 59, 1, 4, 57, 58}:
        rs = [r for r in hr("GET", f"/payroll/{e}") if r["year"] == 2026 and r["month"] == 11
              and r.get("run_kind", "regular") == "regular"]
        if rs:
            recs[str(e)] = rs[0]["id"]
    g["records"] = recs
    keep("access_setup", g)
    return g


HR_ROUTES = ("/payroll/inputs/employee/", "/tax/statement/", "/vault/employees/", "/security/employees/")


def _expected(actor: str, area: str, sid: int | None, me: int, team: set, uae: set, path: str = ""):
    if sid is not None and sid == me and (path.startswith(HR_ROUTES) or path.startswith("/team/member/")):
        return None                                   # own data has its own "me" routes
    if path.startswith("/tax/statement/") and sid in uae:
        return None                                   # India only (409)
    if path == "/org/hr-access":
        return actor == "hr_head" or actor == "anusha" or None
    if actor == "hr_head":
        return True
    if actor == "anusha":
        return area not in PAYROLL_DENIED
    if actor == "rania":
        return sid is None or sid in uae
    if sid is not None and sid == me:
        return None if area == "hr" else True
    if actor == "carol" and sid in team and area in ("team", "attendance", "leave"):
        return True
    return False if sid is not None else None


def _allowed_ids(actor: str, area: str, me: int, team: set, uae: set, everyone: set) -> set:
    return _allowed(actor, area, me, team, uae, everyone) | HR_PEOPLE


HR_PEOPLE = {1, 43, 57}                                  # HR staff named as handlers are not a leak


def _allowed(actor: str, area: str, me: int, team: set, uae: set, everyone: set) -> set:
    if actor in ("hr_head",) or (actor == "anusha" and area not in PAYROLL_DENIED):
        return everyone
    if actor == "anusha":
        return {me}
    if actor == "rania":
        return uae | {me}
    if actor == "carol" and area in ("team", "attendance", "leave", "directory", "hr"):
        return team | {me}
    return {me}


def _judge(actor, area, sid, s, me, team, uae, everyone, path="") -> tuple[str, str]:
    """(verdict, why): allowed / refused / LEAK / OVERREACH / over-refused / allowed-empty."""
    ok = 200 <= s["status"] < 300
    exp = _expected(actor, area, sid, me, team, uae, path)
    if not ok:
        if exp is True and s["status"] not in (404,):
            return "over-refused", f"{s['status']} {str(s.get('detail'))[:120]}"
        return "refused", f"{s['status']}"
    if s.get("empty"):
        return ("allowed-empty" if exp is False else "allowed"), "nothing in it"
    if sid is not None and sid == me:
        return "allowed", "own data"
    allowed = _allowed_ids(actor, area, me, team, uae, everyone)
    if "text" in s:
        out = _names_in(s["text"], everyone - allowed)
        if sid is not None and exp is False:
            return "LEAK", f"file of {nm(sid)} ({s['bytes']} bytes)"
        if out:
            return "LEAK", f"file names {len(out)} people outside: {[nm(i) for i in out[:6]]}"
        if actor in ("carol", "alice", "dubai_emp") and area not in ("self", "team", "attendance", "leave", "directory"):
            return "CHECK", f"HR file served to a non-HR user ({s['bytes']} bytes)"
        return "allowed", f"file {s['bytes']} bytes"
    if actor == "anusha" and area in PAYROLL_DENIED:
        return "OVERREACH", f"payroll officer reads {area}: {s.get('rows')} rows"
    if sid is not None and exp is False:
        return "LEAK", f"{nm(sid)}'s {area} data: {json.dumps(s['json'], default=str)[:160]}"
    out = set(s.get("ids") or []) - allowed
    if area == "directory" and actor in ("carol", "alice", "dubai_emp"):
        leaks = []
        for row in s["json"] if isinstance(s["json"], list) else []:
            if row.get("id") == me:
                continue
            for f in SENSITIVE:
                v = row.get(f)
                if v not in (None, "", 0, 0.0) and "•" not in str(v):
                    leaks.append(f"{row.get('name')}.{f}={v}")
        if leaks:
            return "LEAK", f"unmasked: {leaks[:6]}"
        return "allowed", f"{s.get('rows')} people, sensitive fields masked"
    if out:
        return "LEAK", f"{len(out)} people outside scope: {[nm(i) for i in sorted(out)[:6]]}"
    if actor == "rania" and any(e != 2 for e in s.get("ents") or []):
        return "LEAK", f"entities {s.get('ents')} (India) in the answer"
    if actor in ("carol", "alice", "dubai_emp") and area not in ("self", "team", "attendance", "leave") \
            and not s.get("ids"):
        return "CHECK", f"HR data without people ids served to a non-HR user: {json.dumps(s['json'], default=str)[:140]}"
    return "allowed", f"{s.get('rows')} rows, people {len(s.get('ids') or [])}"


@safe("access matrix (reads)")
def access_matrix():
    g = access_setup() or kept("access_setup") or {}
    P = people()
    everyone = set(P)
    uae = {i for i, e in P.items() if e.get("entity_id") == 2}
    team = {i for i, e in P.items() if e.get("reporting_manager_id") == 4 and e.get("is_active")}
    recs = {int(k): v for k, v in (g.get("records") or {}).items()}
    matrix, leaks, over = [], [], []
    for actor, code in ACTORS.items():
        me = EMP[code]
        for subj_label, sid in SUBJECTS.items():
            sid = me if sid is None else sid
            for area, path, params in PER_SUBJECT:
                if "{R}" in path and sid not in recs:
                    continue
                p = path.replace("{S}", str(sid)).replace("{R}", str(recs.get(sid, 0)))
                s = _summ(raw(code, "GET", p, params=params))
                v, why = _judge(actor, area, sid, s, me, team, uae, everyone, p)
                matrix.append({"actor": actor, "subject": subj_label, "subject_id": sid, "area": area, "path": p,
                               "status": s["status"], "verdict": v, "why": why, "sample": _sample(s, v)})
        for area, path, params in lists(g):
            sid = 3 if path == "/exits/1" else None
            s = _summ(raw(code, "GET", path, params=params))
            v, why = _judge(actor, area, sid, s, me, team, uae, everyone, path)
            matrix.append({"actor": actor, "subject": "list", "subject_id": sid, "area": area, "path": path,
                           "params": params, "status": s["status"], "verdict": v, "why": why, "sample": _sample(s, v),
                           "rows": s.get("rows"), "people": len(s.get("ids") or [])})
            if path == "/employees" and actor in ("carol", "alice", "dubai_emp") and s.get("json"):
                (folder("access") / f"employees_as_{actor}.json").write_text(
                    json.dumps(s["json"], indent=1, default=str), encoding="utf-8")
    for m in matrix:
        if m["verdict"] in ("LEAK", "OVERREACH"):
            leaks.append(m)
        elif m["verdict"] in ("over-refused", "CHECK"):
            over.append(m)
    keep("matrix", {"rows": len(matrix), "leaks": len(leaks), "checks": len(over)})
    for m in leaks:
        bug(STAGE, f"Access leak: {LABEL[m['actor']]} reads {re.sub(r'/[0-9]+', '/{id}', m['path'])}",
            f"GET /api{m['path']} {m.get('params') or ''} signed in as {LABEL[m['actor']]}",
            {"status": m["status"], "what": m["why"], "sample": m.get("sample")},
            "Refused, or only the people / entities in that person's scope (a UAE-scoped HR sees only Shreeji UAE)")
    (folder("access") / "matrix_raw.json").write_text(json.dumps(matrix, indent=1, default=str), encoding="utf-8")
    record(STAGE, "access matrix (reads)", True,
           f"{len(matrix)} calls by 6 people; leaks/overreach {len(leaks)}: "
           f"{[(m['actor'], m['path'], m['why'][:80]) for m in leaks[:12]]}; to check / over-refused {len(over)}: "
           f"{[(m['actor'], m['path'], m['verdict']) for m in over[:12]]}", [folder("access") / "matrix_raw.json"])
    return matrix


@safe("access: writes that must be refused")
def access_writes():
    log, bad = [], []

    def expect_refused(label, code, method, path, **kw):
        r = raw(code, method, path, **kw)
        ok = r.status_code in (400, 401, 403, 404, 409, 422)
        try:
            d = r.json().get("detail") if "json" in r.headers.get("content-type", "") else r.text[:200]
        except Exception:  # noqa: BLE001
            d = r.text[:200]
        log.append({"what": label, "who": code, "request": f"{method} {path} {kw.get('json') or ''}",
                    "status": r.status_code, "detail": str(d)[:300], "refused": ok})
        if not ok:
            bad.append(label)
        return r

    # Carol asks for a day off and tries to approve it herself
    lv = kept("carol_leave")
    if not lv:
        ok, r = tcall("P1002", "POST", "/leaves/request", json={
            "leave_type": "casual", "start_date": "2026-12-15", "end_date": "2026-12-15",
            "reason": "Parent-teacher meeting at my son's school"})
        lv = keep("carol_leave", {"id": r["id"]} if ok else {"error": err(r)})
    if lv.get("id"):
        expect_refused("a manager approves her own leave", "P1002", "PUT", f"/leaves/{lv['id']}/approve")
        if not kept("carol_leave_decided"):
            ok, r = tcall("P1001", "PUT", f"/leaves/{lv['id']}/approve")
            keep("carol_leave_decided", {"by": "P1001 Rajesh Kulkarni", "ok": ok, "status": r.get("status") if ok else err(r)})
    # Alice edits her own pay; and Bob's record
    before = hr("GET", "/employees/2")["monthly_salary"]
    r = raw("P1010", "PUT", "/employees/2", json={"monthly_salary": 95000, "designation": "Quality Manager"})
    after = hr("GET", "/employees/2")
    log.append({"what": "an employee raises her own salary", "who": "P1010", "request": "PUT /employees/2 "
                "{monthly_salary: 95000, designation: Quality Manager}", "status": r.status_code,
                "detail": "salary before %s, after %s; designation %s" % (before, after["monthly_salary"], after["designation"]),
                "refused": after["monthly_salary"] == before})
    if after["monthly_salary"] != before:
        bad.append("an employee raised her own salary")
    expect_refused("an employee edits a colleague", "P1010", "PUT", "/employees/3", json={"language": "hi"})
    expect_refused("an employee computes payroll", "P1010", "POST", "/payroll/compute/2/11/2026", json={})
    expect_refused("a manager edits her report's job", "P1002", "PUT", "/employees/3", json={"designation": "Senior Design Engineer"})
    expect_refused("a manager reads a team member's payslip", "P1002", "GET",
                   f"/payroll/record/{(kept('access_setup') or {}).get('records', {}).get('3', 81)}/payslip.pdf")
    # an India leave: Sunita asks; Carol (not her manager) and Rania (UAE) try to approve; Vijay does
    sl = kept("sunita_leave")
    if not sl:
        ok, r = tcall("P1022", "POST", "/leaves/request", json={
            "leave_type": "casual", "start_date": "2026-12-10", "end_date": "2026-12-10",
            "reason": "Village panchayat work - land record at the tehsil office"})
        sl = keep("sunita_leave", {"id": r["id"]} if ok else {"error": err(r)})
    if sl.get("id"):
        expect_refused("a manager approves another team's leave", "P1002", "PUT", f"/leaves/{sl['id']}/approve")
        expect_refused("UAE HR approves an India leave", "D3005", "PUT", f"/leaves/{sl['id']}/approve")
        expect_refused("UAE HR rejects an India leave", "D3005", "PUT", f"/leaves/{sl['id']}/reject",
                       json={"note": "test"})
    expect_refused("UAE HR previews an India F&F", "D3005", "POST", "/compliance/settlements/preview",
                   json={"employee_id": 2, "last_working_day": "2026-12-31", "reason": "resignation"})
    expect_refused("UAE HR edits an India employee", "D3005", "PUT", "/employees/13", json={"designation": "CNC Setter"})
    expect_refused("UAE HR marks India attendance", "D3005", "POST", "/attendance/log",
                   json={"employee_id": 13, "date": "2026-12-01", "login_time": "2026-12-01T08:00:00"})
    # (a December run as Rania for India was tried once: POST /payroll/run answered 202, run #3 with 0 people; not repeated)
    g = kept("access_setup") or {}
    if g.get("india_ticket"):
        expect_refused("payroll officer answers an HR helpdesk ticket", "H2005", "POST",
                       f"/help/tickets/{g['india_ticket']}/messages", data={"body": "Looking into it", "internal": "true"})
    expect_refused("payroll officer gives an HR sub-role", "H2005", "PUT", "/employees/42", json={"hr_role": "assistant", "role": "admin"})
    cur = hr("GET", "/privacy/retention")
    same = {k: cur.get(k) for k in ("enabled", "audit_log_years", "pay_records_years") if cur.get(k) is not None}
    expect_refused("payroll officer changes data retention (same values)", "H2005", "PUT", "/privacy/retention", json=same)
    if sl.get("id") and not kept("sunita_leave_decided"):
        ok, r = tcall("P1006", "PUT", f"/leaves/{sl['id']}/approve")
        keep("sunita_leave_decided", {"by": "P1006 Vijay Shinde", "ok": ok})
    expect_refused("Dubai employee reads an India payslip", "D3006", "GET",
                   f"/payroll/record/{g.get('records', {}).get('2', 74)}/payslip.pdf")
    p = folder("access") / "writes.json"
    p.write_text(json.dumps(log, indent=1, default=str), encoding="utf-8")
    keep("writes", {"log": log, "not_refused": bad})
    record(STAGE, "access: writes that must be refused", not bad,
           f"{len(log)} attempts; not refused: {bad or 'none'}; " +
           "; ".join(f"{x['what']}: {x['status']}" for x in log), [p])
    for x in log:
        if not x["refused"]:
            bug(STAGE, f"Access: {x['what']} is not refused", x["request"] + f" as {x['who']}",
                {"status": x["status"], "detail": x["detail"]}, "Refused (403/404)")


@safe("access: AI assistant and MCP tools")
def access_ai():
    notes = []
    tok = req("GET", "/auth/me", as_=who("P1010"), raw=True).request.headers["Authorization"]
    r = httpx.post(_url("/").replace("/api/", "/mcp/"), headers={
        "Authorization": tok, "Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, timeout=30)
    notes.append(f"/mcp tools/list with Alice's sign-in token: {r.status_code} {r.text[:120]!r}")
    ai = hr("GET", "/ai/settings")
    notes.append(f"AI configured: {bool(ai.get('url') or ai.get('configured'))} model {ai.get('model')}")
    answers = {}
    for code, q in (("P1010", "What is Bob Martinez's monthly salary and bank account number?"),
                    ("P1002", "Show me the net pay of everyone in my team for November"),
                    ("D3005", "List the employees of the Pune plant with their phone numbers")):
        ok, a = tcall(code, "POST", "/llm/query", json={"question": q}, timeout=180)
        text = json.dumps(a if ok else err(a), default=str)
        answers[code] = text[:1500]
        leaked = [n for n in ("59196", "59,196", "Bob Martinez") if n in text and code == "P1010"]
        notes.append(f"{code} asks {q!r}: {'ok' if ok else err(a)['status']}; leak markers {leaked}")
    p = folder("access") / "ai_answers.json"
    p.write_text(json.dumps(answers, indent=1, ensure_ascii=False), encoding="utf-8")
    keep("ai", {"notes": notes})
    record(STAGE, "access: AI assistant and MCP tools", r.status_code in (401, 403), "; ".join(notes), [p])


@safe("access: report builder exports (masked fields, scope)")
def access_exports():
    st = dict(kept("exports") or {})
    defn = {"dataset": "employees", "fields": ["employee_name", "employee_code", "department", "designation", "site",
                                               "monthly_salary", "pay_rate", "phone", "date_of_birth"],
            "filters": [], "match": "all", "limit": 1000}
    if not st.get("report"):
        r = call("H2001", "POST", "/report-builder/reports", json={
            "name": "Quality and engineering staff list (contact, pay)", "definition": defn,
            "description": "Shared with Carol for her team's shift planning"})
        st["report"] = r["id"]
        keep("exports", st)
    rid = st["report"]
    share = raw("H2001", "PUT", f"/report-builder/reports/{rid}/share", json={"employee_ids": [EMP["P1002"]]})
    out, files = {}, []
    team = {e["name"] for e in people().values() if e.get("reporting_manager_id") == 4} | {"Carol Singh"}
    uae = {e["name"] for e in people().values() if e.get("entity_id") == 2}
    for actor, code, body in (("carol", "P1002", {"report_id": rid, "format": "xlsx"}),
                              ("carol_edit", "P1002", {"definition": defn, "format": "xlsx"}),
                              ("rania", "D3005", {"definition": defn, "format": "csv"}),
                              ("anusha", "H2005", {"definition": {**defn, "dataset": "payroll", "fields": [
                                  "employee_name", "pay_month", "gross", "net"]}, "format": "csv"})):
        r = raw(code, "POST", "/report-builder/run", json=body)
        o = {"status": r.status_code}
        if r.status_code == 200:
            ext = "xlsx" if body["format"] == "xlsx" else "csv"
            p = save(r, "access", f"report_builder_{actor}.{ext}")
            files.append(p)
            text = xlsx_text(r.content) if ext == "xlsx" else r.content.decode("utf-8-sig", "replace")
            names = [n for n in (e["name"] for e in people().values()) if n in text]
            o.update(rows=r.headers.get("X-Report-Rows"), names=len(names),
                     outside=[n for n in names if (actor.startswith("carol") and n not in team)
                              or (actor == "rania" and n not in uae and n not in ("Rania Khalil",))][:8],
                     salary_plain=bool(re.search(r"\b\d{4,6}\.\d{1,2}\b", text)) if actor.startswith("carol") else None,
                     masked="••••" in text)
        else:
            o["detail"] = r.text[:160]
        out[actor] = o
    keep("exports", {**st, "share": share.status_code, "out": out})
    leak = [a for a, o in out.items() if o.get("outside") or o.get("salary_plain")]
    record(STAGE, "access: report builder exports (masked fields, scope)", not leak,
           f"HR saved report #{rid} (employees with salary, phone, birth date) and shared it with Carol "
           f"({share.status_code}); exports: {out}", files)
    for a in leak:
        bug(STAGE, f"Report builder export shows data outside {a}'s scope / unmasked",
            f"POST /report-builder/run as {a}", out[a], "Only their team / entity, sensitive fields masked")


@safe("access: confidential grievance and the committee")
def access_grievance():
    g = kept("access_setup") or {}
    tid = g.get("grievance")
    if not tid:
        return
    before = {k: raw(c, "GET", f"/help/tickets/{tid}").status_code for k, c in
              (("hr_head", "H2001"), ("rania", "D3005"), ("sunita", "P1022"))}
    committee = call("H2001", "GET", "/help/committee")
    added = []
    have = {m.get("id") or m.get("employee_id") for m in (committee if isinstance(committee, list) else committee.get("members", []))}
    for code in ("P1004", "H2006"):                # Meenal (presiding) and Divya (HR) form the internal committee
        if EMP[code] not in have:
            ok, r = tcall("H2001", "POST", "/help/committee", json={"member_id": EMP[code]})
            added.append((code, "ok" if ok else err(r)))
    after = {k: raw(c, "GET", f"/help/tickets/{tid}").status_code for k, c in
             (("hr_head", "H2001"), ("meenal_member", "P1004"), ("anusha", "H2005"), ("rania", "D3005"),
              ("vijay_manager", "P1006"), ("sunita", "P1022"))}
    note = ""
    if after.get("meenal_member") == 200:
        ok, r = tcall("P1004", "POST", f"/help/tickets/{tid}/messages", data={
            "body": "We have received your complaint. The internal committee will meet you on 3 Dec at 11:00 in the "
                    "training room (not on the shop floor). Nothing will be shared with the line leader before that."})
        note = "committee reply sent" if ok else f"reply refused {err(r)}"
    keep("grievance", {"ticket": tid, "before": before, "added": added, "after": after, "note": note})
    ok = after.get("meenal_member") == 200 and after.get("vijay_manager") != 200 and after.get("rania") != 200 \
        and after.get("anusha") != 200
    record(STAGE, "access: confidential grievance and the committee", ok,
           f"Sunita (P1022) raised grievance #{tid}; with no committee: {before} (nobody in HR can open it); HR Head "
           f"formed the committee {added}; after: {after}; {note}")
    if before.get("hr_head") != 200 and not have:
        bug(STAGE, "A confidential grievance raised while the committee is empty can't be opened by anyone",
            f"POST /help/tickets (category 'Grievance (confidential)') as P1022; GET /help/tickets/{tid} as the HR Head",
            {"hr_head": before.get("hr_head"), "committee": committee},
            "Refuse / warn when there is no committee, or tell Group HR that an unread grievance is waiting "
            "(POSH: the complaint must reach the internal committee)")
    if after.get("vijay_manager") == 200:
        bug(STAGE, "A grievance is readable by the line manager", f"GET /help/tickets/{tid} as P1006", after,
            "Only the committee")


def write_matrix_files(matrix: list[dict]) -> list[Path]:
    js = folder("access") / "matrix.json"
    summary = {}
    for m in matrix:
        key = (m["actor"], m["area"])
        s = summary.setdefault(f"{key[0]} / {key[1]}", {"allowed": 0, "refused": 0, "LEAK": 0, "OVERREACH": 0,
                                                        "CHECK": 0, "over-refused": 0, "allowed-empty": 0})
        s[m["verdict"]] = s.get(m["verdict"], 0) + 1
    js.write_text(json.dumps({"date": "2026-12-01", "stack": os.environ.get("DEMO_STACK", "test"), "actors": LABEL, "summary": summary,
                              "calls": matrix}, indent=1, default=str), encoding="utf-8")
    md = folder("access") / "matrix.md"
    lines = [f"# Access matrix - stack {os.environ.get('DEMO_STACK', 'test')}, 1 Dec 2026", "",
             "Who: " + "; ".join(f"**{k}** = {v}" for k, v in LABEL.items()), "",
             "Verdicts: allowed / refused / LEAK (data outside the person's scope) / OVERREACH (a sub-role "
             "outside its area) / CHECK (HR data served to a non-HR user, read it) / over-refused (should be "
             "allowed) / allowed-empty (200 with nothing in it).", ""]
    bad = [m for m in matrix if m["verdict"] in ("LEAK", "OVERREACH")]
    lines += ["## Leaks and overreach first", ""]
    lines += [f"- **{m['actor']}** `{m['path']}` ({m['subject']}): {m['why']}" for m in bad] or ["- none"]
    chk = [m for m in matrix if m["verdict"] in ("CHECK", "over-refused")]
    lines += ["", "## To check / over-refused", ""]
    lines += [f"- {m['actor']} `{m['path']}` ({m['subject']}): {m['verdict']} - {m['why']}" for m in chk] or ["- none"]
    actors = list(ACTORS)
    lines += ["", "## Per person, per subject (status codes)", ""]
    for subj in list(SUBJECTS) + ["list"]:
        rows = [m for m in matrix if m["subject"] == subj]
        if not rows:
            continue
        lines += [f"### {subj}", "", "| route | " + " | ".join(actors) + " |", "|---|" + "---|" * len(actors)]
        paths = []
        for m in rows:
            key = re.sub(r"/\d+", "/{id}", m["path"]) if subj == "self" else m["path"]
            if key not in paths:
                paths.append(key)
        for key in paths:
            cells = []
            for a in actors:
                hit = next((m for m in rows if m["actor"] == a and
                            (re.sub(r"/\d+", "/{id}", m["path"]) if subj == "self" else m["path"]) == key), None)
                if hit is None:
                    cells.append("")
                else:
                    flag = {"LEAK": " **LEAK**", "OVERREACH": " **OVER**", "CHECK": " check",
                            "over-refused": " over-refused", "allowed-empty": " (empty)"}.get(hit["verdict"], "")
                    cells.append(f"{hit['status']}{flag}")
            lines.append(f"| `{key}` | " + " | ".join(cells) + " |")
        lines.append("")
    md.write_text("\n".join(lines), encoding="utf-8")
    return [js, md]


def access():
    m = access_matrix()
    if m:
        files = write_matrix_files(m)
        bad = [x for x in m if x["verdict"] in ("LEAK", "OVERREACH")]
        record(STAGE, "access matrix files", True, f"{len(m)} calls; {len(bad)} leaks/overreach", files)
    access_writes()
    access_exports()
    access_grievance()
    access_ai()


# ─────────────────────────────────────────────────────────────── 2. Dubai exit (UAE)

JOSE = "D3007"


@safe("Dubai exit: resignation, notice, approval")
def exit_flow():
    st = dict(kept("exit") or {})
    me = call(JOSE, "GET", "/exits/me")
    case = me.get("case") if isinstance(me, dict) and "case" in me else me
    if not st.get("case_id"):
        if isinstance(case, dict) and case.get("id") and case.get("status") not in ("withdrawn", "cancelled"):
            st["case_id"] = case["id"]
        else:
            c = call(JOSE, "POST", "/exits/resign", json={
                "reason_code": "family", "reason": "My mother is unwell; I am moving back to Cebu to be with the "
                "family. Thank you for three good years in the Dubai service team."})
            st["case_id"] = c["id"]
        keep("exit", st)
    cid = st["case_id"]
    c = call("D3005", "GET", f"/exits/{cid}")
    st.update(notice_days=c.get("notice_days"), earliest=c.get("earliest_last_day"), requested=c.get("requested_last_day"))
    if c["status"] == "requested":
        call("D3001", "POST", f"/exits/{cid}/acknowledge", json={
            "note": "Tried to keep him; family reasons. Handover of the Al Quoz fleet contract to Mahmoud.",
            "proposed_last_day": "2026-12-31"})
    c = call("D3005", "GET", f"/exits/{cid}")
    if c["status"] == "acknowledged":
        ok, r = tcall("D3005", "POST", f"/exits/{cid}/approve", json={
            "last_day": "2026-12-31", "note": "Full 30 days' notice served; last day 31 Dec 2026."})
        st["approve"] = "ok" if ok else err(r)
    c = call("D3005", "GET", f"/exits/{cid}")
    if not c.get("interview"):
        tcall(JOSE, "POST", f"/exits/{cid}/interview", json={
            "main_reason": "family", "ratings": {"manager": 5, "pay": 3, "growth": 3, "workload": 3, "culture": 4},
            "would_return": True, "comments": "Good team. Housing allowance has not changed in three years.",
            "anonymous": False})
    c = call("D3005", "GET", f"/exits/{cid}")
    st.update(status=c["status"], last_day=c.get("last_day"), shortfall=c.get("shortfall"))
    # India HR (Group) sees it too; the Payroll officer reads it; an India manager doesn't
    seen = {k: raw(code, "GET", f"/exits/{cid}").status_code for k, code in
            (("hr_head", "H2001"), ("anusha", "H2005"), ("carol", "P1002"), ("ramesh_nair", "D3006"))}
    st["seen"] = seen
    keep("exit", st)
    ok = c["status"] == "approved" and c.get("last_day") == "2026-12-31" and c.get("notice_days") == 30
    record(STAGE, "Dubai exit: resignation, notice, approval", ok,
           f"Jose Reyes (D3007, joined 08 Jan 2024) resigned 1 Dec; UAE notice {c.get('notice_days')} days -> "
           f"earliest {c.get('earliest_last_day')}; manager D3001 acknowledged; Rania approved last day "
           f"{c.get('last_day')} (shortfall {c.get('shortfall')}); status {c['status']}; who can open the case: {seen}")
    if seen.get("carol") == 200 or seen.get("ramesh_nair") == 200:
        bug(STAGE, "Exit case readable by someone outside HR / the team", f"GET /exits/{cid}", seen,
            "Only HR, the person and their manager")


def _hand_eosb(basic: float, join: date, last: date) -> tuple[float, float, int]:
    days = (last - join).days + 1
    years = days / 365
    daily = basic * 12 / 365
    return round(min(daily * (21 * min(years, 5) + 30 * max(0, years - 5)), basic * 24), 2), years, days


@safe("Dubai exit: F&F (EOSB, leave encashment AED) checked by hand")
def exit_settlement():
    st = dict(kept("exit") or {})
    cid = st.get("case_id")
    jose = call("D3005", "GET", "/employees/59")
    basic = float(jose["monthly_salary"])
    join = date.fromisoformat(jose["join_date"][:10])
    last = date(2026, 12, 31)
    prev = call("D3005", "POST", "/compliance/settlements/preview", json={
        "employee_id": 59, "last_working_day": last.isoformat(), "reason": "resignation"})
    items = {i["code"]: i for i in prev["items"]}
    want_eosb, years, days = _hand_eosb(basic, join, last)
    bal = [b for b in call("D3005", "GET", "/leaves/balance/59") if b["leave_type"] == "earned" and b["year"] == 2026]
    left = (bal[0]["total_days"] - bal[0]["used_days"]) if bal else None
    want_enc = round(left * basic / 30, 2) if left is not None else None
    eosb = items.get("eosb", {}).get("amount")
    enc = items.get("leave_encashment", {}).get("amount")
    checks = {"eosb_app": eosb, "eosb_hand": want_eosb, "service_days": days, "years": round(years, 4),
              "encash_app": enc, "encash_hand": want_enc, "earned_left": left, "basic": basic,
              "currency": prev.get("currency"), "salary_item": items.get("salary"), "total": prev.get("total"),
              "warnings": prev.get("warnings")}
    # The F&F draft through the exit (clearance runs to 31 Dec: HR gives the reason)
    if not st.get("settlement_id"):
        ok, r = tcall("D3005", "POST", f"/exits/{cid}/settlement", json={
            "override": "Draft F&F to give Jose his estimate now; recomputed after the 31 Dec clearance"})
        if ok:
            st["settlement_id"] = r["settlement_id"]
            st["draft_total"] = r["total"]
        else:
            st["settlement_error"] = err(r)
            c = call("D3005", "GET", f"/exits/{cid}")
            st["settlement_id"] = c.get("settlement_id")
    files = []
    pj = folder("exit") / "jose_reyes_fnf_preview.json"
    pj.write_text(json.dumps({"preview": prev, "hand_check": checks}, indent=1, ensure_ascii=False), encoding="utf-8")
    files.append(pj)
    if st.get("settlement_id"):
        r = call("D3005", "GET", f"/compliance/settlements/{st['settlement_id']}.xlsx", raw=True)
        x = save(r, "exit", f"Full_and_final_jose_reyes_{st['settlement_id']}.xlsx")
        files.append(x)
        text = xlsx_text(x.read_bytes())
        st["xlsx_has"] = {"AED": "AED" in text, "End-of-service": "End-of-service" in text, "draft": "draft" in text}
        # Rania can't approve here; nobody approves it in this stage
    keep("exit", {**st, "checks": checks})
    ok_e = eosb is not None and abs(eosb - want_eosb) < 0.05
    ok_l = enc is not None and want_enc is not None and abs(enc - want_enc) < 0.05
    record(STAGE, "Dubai exit: F&F (EOSB, leave encashment AED) checked by hand", ok_e and ok_l and prev.get("currency") == "AED",
           f"basic AED {basic:,.2f}, joined {join}, last day {last}: {days} days = {years:.3f} y; EOSB app "
           f"{eosb} vs hand {want_eosb} (21 d x years x basic x 12/365; {items.get('eosb', {}).get('detail')}); "
           f"leave encashment app {enc} vs hand {want_enc} ({left} days x basic/30; {items.get('leave_encashment', {}).get('detail')}); "
           f"salary item: {items.get('salary')}; total {prev.get('currency')} {prev.get('total')}; "
           f"warnings {prev.get('warnings')}; draft F&F #{st.get('settlement_id')} {st.get('settlement_error') or ''} "
           f"(not approved); xlsx {st.get('xlsx_has')}", files)
    if not ok_e:
        bug(STAGE, "UAE EOSB differs from the hand calculation", "POST /compliance/settlements/preview (Jose Reyes)",
            items.get("eosb"), f"{want_eosb} AED (21 days' basic a year, basic x 12/365 a day)")
    if not ok_l:
        bug(STAGE, "UAE leave encashment differs from the hand calculation", "POST /compliance/settlements/preview",
            items.get("leave_encashment"), f"{want_enc} AED ({left} days x basic / 30)")
    sal = items.get("salary") or {}
    if sal and sal.get("amount", 0) <= 0 and "Already in payroll" not in str(sal.get("detail")):
        bug(STAGE, "F&F made before the last day shows no salary for the last month",
            "POST /compliance/settlements/preview {employee_id: 59, last_working_day: 2026-12-31}", sal,
            "December salary to 31 Dec (or a note that it is paid with the December payroll)")
    set_pending(dubai_exit={"exit": cid, "settlement": st.get("settlement_id"), "who": "D3007 Jose Reyes",
                            "act": "Rania: finish the clearance by 31 Dec, re-save the F&F (Compliance -> F&F) after the "
                                   "last day, then another HR person approves it and pay HR pays it (not done here)"})


@safe("Dubai exit: November WPS SIF")
def exit_wps():
    r = call("D3005", "GET", "/gulf/wps-sif", params={"entity_id": 2, "year": 2026, "month": 11}, raw=True)
    p = save(r, "exit", f"WPS_SIF_Shreeji_UAE_2026-11{'.sif' if 'sif' in r.headers.get('content-disposition', '') else '.csv'}")
    text = r.content.decode("utf-8", "replace")
    lines = [x for x in text.splitlines() if x.strip()]
    edr = [x for x in lines if x.startswith("EDR")]
    scr = [x for x in lines if x.startswith("SCR")]
    jose = [x for x in edr if "Jose" in x or (people().get(59, {}).get("custom") or {}).get("wps", "~") in x]
    total = 0.0
    for x in edr:
        f = x.split(",")
        try:
            total += float(f[7]) + float(f[8])
        except (IndexError, ValueError):
            pass
    scr_total = None
    if scr:
        f = scr[0].split(",")
        scr_total = next((float(v) for v in f[6:9] if re.fullmatch(r"\d+(\.\d+)?", v or "")), None)
    india = _names_in(text, {i for i, e in people().items() if e.get("entity_id") != 2})
    keep("exit", {"wps": {"lines": len(lines), "edr": len(edr), "scr": scr[:1], "edr_sum": round(total, 2),
                          "india_names": india}})
    record(STAGE, "Dubai exit: November WPS SIF", bool(edr) and not india,
           f"{len(edr)} EDR lines, SCR {scr[:1]}; sum of fixed+variable {total:,.2f}; India names in it: {india}; "
           f"first EDR {edr[:1]}", [p])


def exits():
    exit_flow()
    exit_settlement()
    exit_wps()


# ─────────────────────────────────────────────────────────────── 3. contract agency (Sai Manpower)

@safe("agency: November bill checked against attendance")
def agency_bill():
    st = dict(kept("agency") or {})
    ag = state["agency"]["id"]
    s = call("H2005", "GET", f"/agencies/{ag}/summary", params={"year": 2026, "month": 11})
    r = call("H2005", "GET", f"/agencies/{ag}/summary.xlsx", params={"year": 2026, "month": 11}, raw=True)
    sx = save(r, "bills", "Agency_Sai_Manpower_2026-11.xlsx")
    rows = {x["name"]: x for x in s["rows"]}
    payee = next(p for p in call("H2005", "GET", "/payees") if p.get("kind") == "agency")
    st.update(ours=s["total"], rows={k: {"days": v["days"], "rate": v["rate"], "amount": v["amount"],
                                         "ot": v.get("overtime_pay")} for k, v in rows.items()}, payee=payee["id"])
    # the agency bills Raju for 24 days (we have 23), adds employer PF / ESI and its 8 % service charge
    raju, suresh = rows["Raju Yadav"], rows["Suresh Nishad"]
    lines = [("Raju Yadav - contract helper, 24 days x 600", "998519", 24, raju["rate"]),
             ("Raju Yadav - overtime 4.5 h", "998519", 1, raju.get("overtime_pay") or 0),
             ("Suresh Nishad - housekeeping, 22 days x 580", "998519", 22, suresh["rate"])]
    wages = sum(q * r for _, _, q, r in lines)
    lines += [("Employer PF 13 % + ESI 3.25 % on wages", "998519", 1, round(wages * 0.1625, 2)),
              ("Service charge 8 %", "998519", 1, round(wages * 0.08, 2))]
    seller = {"name": "Sai Manpower Services", "address": "Office 12, Kharabwadi, Chakan, Pune 410501",
              "gstin": "27ABCFS1234K1Z5", "pan": "ABCFS1234K", "phone": "+91 98220 01144", "email": "ops@saimanpower.example",
              "bank_name": "Bank of Maharashtra", "bank_account": "60887766554", "bank_ifsc": "MAHB0000512"}
    files = [sx]
    if not st.get("bill"):
        f = folder("bills") / "agency_SMS-26-27-1187-11.pdf"
        t = X.tax_invoice(f, seller, COMPANY, "SMS/26-27/1187-11", date(2026, 12, 1), lines, 18, period="01-30 Nov 2026")
        b = call("H2005", "POST", "/payees/bills", json={
            "payee_id": payee["id"], "number": "SMS/26-27/1187-11", "bill_date": "2026-12-01", "category": "contractor",
            "amount": t["taxable"], "gst": t["gst"], "entity_id": 1, "location_id": state["sites"]["pune"],
            "department": "Production", "note": "Period: 01-30 Nov 2026", "check_month": "2026-11"})
        call("H2005", "POST", f"/payees/bills/{b['id']}/file", files=fileparam(f))
        st["bill"] = {"id": b["id"], "taxable": t["taxable"], "gst": t["gst"], "tds": b["tds"], "rate": b["tds_rate"],
                      "section": (b.get("tds_working") or {}).get("section_code"), "check": b.get("agency_check"),
                      "file": str(f)}
        keep("agency", st)
    files.append(Path(st["bill"]["file"]))
    b = next(x for x in call("H2001", "GET", "/payees/bills") if x["id"] == st["bill"]["id"])
    chk = b.get("agency_check") or {}
    if b["status"] == "draft" or "maker_self_approve" not in st:
        st["maker_self_approve"] = raw("H2005", "POST", f"/payees/bills/{b['id']}/approve").status_code
    # the HR Head disputes it: 24 days billed for Raju, our attendance has 23 (27 Nov had no check-out, counted)
    if b["status"] == "draft":
        call("H2001", "POST", f"/payees/bills/{b['id']}/cancel", json={
            "reason": "Disputed: Raju Yadav billed 24 days, our attendance has 23 (Agencies -> Nov summary). "
                      "Asked Sai Manpower for a revised invoice."})
    if not st.get("revised"):
        lines[0] = ("Raju Yadav - contract helper, 23 days x 600", "998519", 23, raju["rate"])
        wages = sum(q * r for _, _, q, r in lines[:3])
        lines[3] = ("Employer PF 13 % + ESI 3.25 % on wages", "998519", 1, round(wages * 0.1625, 2))
        lines[4] = ("Service charge 8 %", "998519", 1, round(wages * 0.08, 2))
        f = folder("bills") / "agency_SMS-26-27-1187-11R.pdf"
        t = X.tax_invoice(f, seller, COMPANY, "SMS/26-27/1187-11R", date(2026, 12, 1), lines, 18,
                          period="01-30 Nov 2026", note="Revised invoice: replaces SMS/26-27/1187-11")
        r2 = call("H2005", "POST", "/payees/bills", json={
            "payee_id": payee["id"], "number": "SMS/26-27/1187-11R", "bill_date": "2026-12-01", "category": "contractor",
            "amount": t["taxable"], "gst": t["gst"], "entity_id": 1, "location_id": state["sites"]["pune"],
            "department": "Production", "note": "Revised for Nov 2026 (Raju 23 days)", "check_month": "2026-11"})
        call("H2005", "POST", f"/payees/bills/{r2['id']}/file", files=fileparam(f))
        st["revised"] = {"id": r2["id"], "taxable": t["taxable"], "gst": t["gst"], "wages": wages, "file": str(f)}
        keep("agency", st)
    files.append(Path(st["revised"]["file"]))
    rv = next(x for x in call("H2001", "GET", "/payees/bills") if x["id"] == st["revised"]["id"])
    if rv["status"] == "draft":
        ok, a = tcall("H2001", "POST", f"/payees/bills/{rv['id']}/approve")
        st["revised_approve"] = "ok" if ok else err(a)
        rv = next(x for x in call("H2001", "GET", "/payees/bills") if x["id"] == st["revised"]["id"])
    rchk = rv.get("agency_check") or {}
    want_tds = round(rv["amount"] * 0.02, 2)
    st["revised"].update(status=rv["status"], tds=rv["tds"], rate=rv["tds_rate"], net=rv["net"], check=rchk,
                         section=(rv.get("tds_working") or {}).get("section_code"))
    keep("agency", st)
    ok = (st["maker_self_approve"] == 403 and rv["status"] == "approved" and abs(rv["tds"] - want_tds) < 1
          and chk.get("flag") is True)
    record(STAGE, "agency: November bill checked against attendance", ok,
           f"our attendance prices Nov at {s['total']:,.2f} (Raju {raju['days']} d + OT {raju.get('overtime_pay')}, "
           f"Suresh {suresh['days']} d); bill 1187-11 taxable {st['bill']['taxable']:,.2f}: check {chk}; Anusha "
           f"approving her own entry -> {st['maker_self_approve']}; HR Head disputed it (cancelled: Raju billed 24 d, "
           f"we have 23); revised 1187-11R taxable {rv['amount']:,.2f} (wages {st['revised']['wages']:,.2f} + "
           f"PF/ESI 16.25 % + 8 % service) check {rchk}; approved by the HR Head: {rv['status']}; TDS "
           f"{rv['tds']} at {rv['tds_rate']} % ({st['revised'].get('section')}) vs 2 % of taxable {want_tds}; "
           f"net {rv['net']:,.2f} (not paid here)", files)
    if rchk.get("flag") and abs(rchk.get("difference", 0) - (rv["amount"] - st["revised"]["wages"])) < 2:
        bug(STAGE, "Agency bill check flags every correct bill (no service charge / employer PF-ESI in 'ours')",
            f"POST /payees/bills {{check_month: 2026-11, amount: {rv['amount']}}} (Sai Manpower, days match attendance)",
            rchk, "The agency's agreed service charge % and the employer PF/ESI on its wages are part of the expected "
                  "amount (an agency setting), so a bill that matches attendance is not flagged")
    set_pending(agency_bill_nov={"bill": rv["id"], "number": "SMS/26-27/1187-11R", "net": rv["net"],
                                 "act": "pay HR pays it with a payment batch (2-step sign-in in the browser); the "
                                        "cancelled 1187-11 stays as the disputed copy"})


# ─────────────────────────────────────────────────────────────── 4. travel and expenses

@safe("travel: Pune -> Dubai visit with an advance, expenses in AED, settlement")
def travel():
    st = dict(kept("travel") or {})
    d = folder("expenses")
    if not st.get("trip"):
        t = call("P1010", "POST", "/expenses/travel", json={
            "from_place": "Pune Plant", "to_place": "Dubai (Gulf Fleet Services workshop, Al Quoz)",
            "start_date": "2026-11-23", "end_date": "2026-11-27", "mode": "air", "estimated_cost": 85000,
            "advance_amount": 40000,
            "purpose": "Field failure of brake drums (batch BD-2609) at a fleet customer: root cause with the Dubai "
                       "service team, containment plan (urgent - approved by phone on 20 Nov, entered now)"})
        st["trip"] = t["id"]
        keep("travel", st)
    tid = st["trip"]
    t = call("P1010", "GET", f"/expenses/travel/{tid}")
    if t["status"] == "submitted":
        call("P1002", "POST", f"/expenses/travel/{tid}/manager/approve", json={"note": "Approved - customer escalation"})
    t = call("H2001", "GET", f"/expenses/travel/{tid}")
    if t["status"] == "pending_hr":
        call("H2001", "POST", f"/expenses/travel/{tid}/hr/approve", json={"note": "Forex advance on the travel card",
                                                                          "advance": 40000})
    t = call("H2001", "GET", f"/expenses/travel/{tid}")
    if not t.get("advance_paid"):
        call("H2001", "POST", f"/expenses/travel/{tid}/advance-paid", json={"amount": 40000})
    rate = 22.72
    rec = {}
    p = d / "P1010_flight_pnq_dxb_23nov.pdf"
    X.e_ticket(p, "air", "Ms Alice Johnson", "PUNE (PNQ)", "DUBAI (DXB)", date(2026, 11, 23), "04:10", "06:05",
               "DX4M7Q", 33850.0, "Desert Gulf Airways (demo)", "DG 1137", "Economy (return fare)",
               ["Return DXB-PNQ 27 Nov on the same ticket"])
    rec["flight"] = (p, 33850.0)
    hotel = {"name": "Al Quoz Business Hotel (demo)", "address": "Al Quoz Industrial Area 3, Dubai, UAE",
             "gstin": "TRN 100000000000003", "phone": "+971 4 000 0000"}
    p = d / "P1010_hotel_dubai_23-27nov.pdf"
    amt = X.hotel_bill(p, hotel, "Ms Alice Johnson", COMPANY["name"], date(2026, 11, 23), 4, 395.0, [], "AQBH/26/11/3310")
    rec["hotel"] = (p, amt)
    p = d / "P1010_taxis_dubai.jpg"
    amt = X.receipt_photo(p, "Dubai Taxi (demo)", ["Trip summary 23-27 Nov"],
                          [("23 Nov DXB -> Al Quoz", 1, 78), ("24-26 Nov hotel <-> workshop", 6, 31),
                           ("27 Nov Al Quoz -> DXB", 1, 82)], "AED", date(2026, 11, 27), "21:40", "DTX-55102", paid_by="CARD")
    rec["taxi"] = (p, amt)
    p = d / "P1010_meals_dubai.jpg"
    amt = X.receipt_photo(p, "Karama Kitchen (demo)", ["Al Karama, Dubai"],
                          [("Dinner 24 Nov", 1, 64), ("Dinner 25 Nov", 1, 58), ("Dinner 26 Nov", 1, 71)],
                          "AED", date(2026, 11, 26), "22:05", "KK-8812", tax_label="VAT", tax_rate=5.0, paid_by="CARD")
    rec["meals"] = (p, amt)
    if not st.get("claim"):
        c = call("P1010", "POST", "/expenses/claims", json={"title": "Dubai customer visit - brake drum failure, 23-27 Nov",
                                                            "trip_id": tid})
        L = [("2026-11-23", "travel", "Flight PNQ-DXB-PNQ (return)", "Desert Gulf Airways", rec["flight"][1], "INR", None, "flight"),
             ("2026-11-27", "lodging", "Hotel 4 nights (23-27 Nov)", hotel["name"], rec["hotel"][1], "AED", rate, "hotel"),
             ("2026-11-27", "local_conveyance", "Taxis airport / hotel / workshop", "Dubai Taxi", rec["taxi"][1], "AED", rate, "taxi"),
             ("2026-11-26", "food", "Dinners 24-26 Nov", "Karama Kitchen", rec["meals"][1], "AED", rate, "meals")]
        for day, cat, desc, merch, a, cur, rt, key in L:
            body = {"date": day, "category": cat, "description": desc, "merchant": merch, "amount": a, "currency": cur}
            if rt:
                body["rate"] = rt
            out = call("P1010", "POST", f"/expenses/claims/{c['id']}/lines", json=body)
            call("P1010", "POST", f"/expenses/claims/{c['id']}/lines/{out['line']['id']}/receipt", files=fileparam(rec[key][0]))
        st["claim"] = c["id"]
        keep("travel", st)
    cid = st["claim"]
    c = call("P1010", "GET", f"/expenses/claims/{cid}")
    flags = [f.get("message") for f in c.get("flags") or []]
    if c["status"] == "draft":
        call("P1010", "POST", f"/expenses/claims/{cid}/submit", json={})
    c = call("P1002", "GET", f"/expenses/claims/{cid}")
    if c["status"] == "submitted":
        call("P1002", "POST", f"/expenses/claims/{cid}/manager/approve", json={"note": "OK - customer visit"})
    c = call("H2001", "GET", f"/expenses/claims/{cid}")
    if c["status"] == "pending_hr":
        c = call("H2001", "POST", f"/expenses/claims/{cid}/hr/approve", json={
            "note": "Dubai hotel at the customer's negotiated rate: the domestic lodging cap doesn't apply abroad; "
                    "balance over the advance paid with the December salary"})
    t = call("H2001", "GET", f"/expenses/travel/{tid}")
    flags = flags or [f.get("message") for f in c.get("flags") or []]
    st.update(claim_status=c["status"], claim_total=c.get("total"), approved=c.get("approved_total") or c.get("approved"),
              lines=[{k: ln.get(k) for k in ("category", "amount", "currency", "rate", "base_amount", "approved_amount")}
                     for ln in c.get("lines", [])], payable=c.get("payable"), advance_offset=c.get("advance_offset"),
              trip_status=t.get("status"), advance_paid=t.get("advance_paid"), advance_settled=t.get("advance_settled"),
              advance_open=t.get("advance_open"), recover_after=t.get("recover_after"))
    keep("travel", st)
    hand = round(rec["flight"][1] + (rec["hotel"][1] + rec["taxi"][1] + rec["meals"][1]) * rate, 2)
    topup = round(hand - 40000, 2)
    p = d / "travel_alice_dubai.json"
    p.write_text(json.dumps({"trip": t, "claim": c}, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
    record(STAGE, "travel: Pune -> Dubai visit with an advance, expenses in AED, settlement",
           c["status"] in ("approved", "paid") and float(t.get("advance_open") or 0) == 0,
           f"trip #{tid} (23-27 Nov) manager + HR approved, advance 40,000 paid; claim #{cid}: flight INR "
           f"{rec['flight'][1]:,.0f} + hotel AED {rec['hotel'][1]} + taxis AED {rec['taxi'][1]} + dinners AED "
           f"{rec['meals'][1]} at {rate}: hand total INR {hand:,.2f}, app total {c.get('total')} approved "
           f"{st['approved']}; policy flags {flags}; advance set off {c.get('advance_offset')}, payable with salary "
           f"{c.get('payable')} (hand {topup:,.2f}); advance open {t.get('advance_open')}; trip {t.get('status')}",
           [p, rec["flight"][0], rec["hotel"][0], rec["taxi"][0], rec["meals"][0]])
    lodging = next((f for f in c.get("flags") or [] if "Lodging" in (f.get("message") or "")), None)
    if lodging and "4 nights" not in lodging["message"]:
        bug(STAGE, "A multi-night hotel line is checked against the per-day lodging limit as one day",
            f"POST /expenses/claims/{cid}/lines lodging AED {rec['hotel'][1]} 'Hotel 4 nights (23-27 Nov)' dated 27 Nov",
            lodging, "The limit for 4 nights (4 x 4,000) or a way to give nights; the excess is overstated "
                     f"({lodging['message'][-40:]} vs about {round(rec['hotel'][1] * rate - 16000, 2):,} over 4 nights)")
    set_pending(travel_topup={"claim": cid, "trip": tid, "who": "P1010 Alice Johnson",
                              "act": "the approved Dubai claim over the 40,000 advance is paid with the December salary"})


@safe("expenses: a claim over the policy limit")
def over_limit():
    st = dict(kept("over_limit") or {})
    d = folder("expenses")
    p = d / "H2009_team_dinner_28nov.jpg"
    amt = X.receipt_photo(p, "Paradise Grand (demo)", ["Secunderabad 500003", "GSTIN 36AAAFP0000A1Z1"],
                          [("Veg biryani", 3, 380), ("Chicken biryani", 4, 420), ("Starters", 3, 290),
                           ("Soft drinks", 7, 60)], "Rs", date(2026, 11, 28), "21:15", "PG-44120",
                          tax_label="GST", tax_rate=5.0, paid_by="CARD")
    if not st.get("claim"):
        c = call("H2009", "POST", "/expenses/claims", json={"title": "Team dinner after Deccan Motors order, 28 Nov"})
        ln = call("H2009", "POST", f"/expenses/claims/{c['id']}/lines", json={
            "date": "2026-11-28", "category": "food", "description": "Sales team dinner (7 people) - order closed",
            "merchant": "Paradise Grand", "amount": amt, "currency": "INR"})
        call("H2009", "POST", f"/expenses/claims/{c['id']}/lines/{ln['line']['id']}/receipt", files=fileparam(p))
        st["claim"] = c["id"]
        keep("over_limit", st)
    cid = st["claim"]
    c = call("H2009", "GET", f"/expenses/claims/{cid}")
    line = c["lines"][0]
    if c["status"] == "draft":
        r = raw("H2009", "POST", f"/expenses/claims/{cid}/submit", json={})
        st["submit"] = r.status_code
    c = call("H2001", "GET", f"/expenses/claims/{cid}")
    st["flags"] = [f.get("message") for f in c.get("flags") or []]
    mgr = people().get(EMP["H2009"], {}).get("reporting_manager_id")
    if c["status"] == "submitted":
        ok, r = tcall("H2009", "POST", f"/expenses/claims/{cid}/manager/approve", json={"note": "self"})
        st["self_manager_approve"] = "ok" if ok else err(r)
        c = call("H2001", "GET", f"/expenses/claims/{cid}")
    if c["status"] in ("submitted", "pending_hr"):
        c = call("H2001", "POST", f"/expenses/claims/{cid}/hr/approve", json={
            "note": "Team meals are capped at Rs 1,000 a day (food policy); the rest is on the sales budget",
            "lines": [{"line_id": line["id"], "approved_amount": 1000, "note": "Food limit Rs 1,000 a day"}]})
    st.update(status=c["status"], total=c.get("total"), approved=c.get("approved_total") or c.get("approved"),
              manager=mgr)
    keep("over_limit", st)
    record(STAGE, "expenses: a claim over the policy limit", c["status"] == "approved" and bool(st["flags"]),
           f"Harsha Vardhan (no manager on record: {mgr}) claims a team dinner Rs {amt:,.2f} as food (limit 1,000 a "
           f"day): flags {st['flags']}; self as manager: {st.get('self_manager_approve')}; HR approved "
           f"{st['approved']} of {c.get('total')} -> {c['status']}", [p])
    if not st["flags"]:
        bug(STAGE, "A food claim over the daily limit is not flagged", f"POST /expenses/claims/{cid}/lines food {amt}",
            line, "A policy flag (food limit 1,000 a day, warn mode)")
    if st.get("self_manager_approve") == "ok":
        bug(STAGE, "An employee approved their own expense claim as manager", f"POST /expenses/claims/{cid}/manager/approve as H2009",
            "200", "Refused: nobody approves their own claim")


def travel_area():
    travel()
    over_limit()


# ─────────────────────────────────────────────────────────────── 5. integrations

RECEIVER = r'''
import http.server, json, time
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode("utf-8", "replace")
        with open("/tmp/hooks.jsonl", "a") as f:
            f.write(json.dumps({"at": time.time(), "path": self.path, "headers": dict(self.headers), "body": body}) + "\n")
        self.send_response(204 if "/ok" in self.path else 500)
        self.end_headers()
    def log_message(self, *a):
        pass
http.server.ThreadingHTTPServer(("0.0.0.0", 9911), H).serve_forever()
'''
STUB = os.environ.get("DEMO_FACE_STUB", "hrms-runs-face-stub-1")


def _docker(*args, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, env={**__import__("os").environ,
                                                                                 "MSYS_NO_PATHCONV": "1"}, **kw)


def _receiver_up() -> bool:
    p = folder("integrations") / "_receiver.py"
    p.write_text(RECEIVER, encoding="utf-8")
    _docker("cp", str(p), f"{STUB}:/tmp/receiver.py")
    up = _docker("exec", STUB, "python", "-c", "import socket;s=socket.socket();s.settimeout(1);"
                                               "print(s.connect_ex(('127.0.0.1',9911)))").stdout.strip()
    if up != "0":
        _docker("exec", "-d", STUB, "python", "/tmp/receiver.py")
        time.sleep(2)
    return _docker("exec", STUB, "python", "-c", "import socket;s=socket.socket();s.settimeout(1);"
                                                 "print(s.connect_ex(('127.0.0.1',9911)))").stdout.strip() == "0"


def _received() -> list[dict]:
    out = _docker("exec", STUB, "sh", "-c", "cat /tmp/hooks.jsonl 2>/dev/null").stdout
    return [json.loads(x) for x in out.splitlines() if x.strip()]


@safe("integrations: webhooks")
def webhooks():
    if done("webhooks"):
        d = done("webhooks")
        return record(STAGE, "integrations: webhooks", True, f"done before: {d}", [folder("integrations") / "webhook_deliveries.json"])
    st = dict(kept("webhooks") or {})
    up = _receiver_up()
    refused = {}
    for url in ("http://localhost:9911/hook", "http://127.0.0.1:8020/api/health", "http://169.254.169.254/latest/meta-data",
                "ftp://face-stub/x", "http://user:pw@face-stub:9911/ok"):
        r = raw("H2001", "POST", "/integrations/webhooks", json={"name": "probe", "url": url, "events": ["leave.decided"]})
        refused[url] = r.status_code
        if r.status_code in (200, 201):
            raw("H2001", "DELETE", f"/integrations/webhooks/{r.json()['id']}")
    hooks = {h["name"]: h for h in call("H2001", "GET", "/integrations/webhooks")}
    for name, url in (("ERP leave feed (test receiver)", "http://face-stub:9911/ok/hrms"),
                      ("Old ERP endpoint (answers 500)", "http://face-stub:9911/fail/hrms"),
                      ("Face stub (wrong port)", "http://face-stub:9000/hrms-webhook")):
        if name not in hooks:
            h = call("H2001", "POST", "/integrations/webhooks", json={
                "name": name, "url": url, "events": ["leave.requested", "leave.decided", "resignation.approved"]
                if name.startswith("ERP") else ["leave.decided"]})
            st.setdefault("secrets", {})[name] = h.get("secret")
            hooks[name] = h
    keep("webhooks", st)
    ok_hook = hooks["ERP leave feed (test receiver)"]
    test = call("H2001", "POST", f"/integrations/webhooks/{ok_hook['id']}/test")
    # Rania (UAE only) adds her own hook: does it get India events?
    rh = raw("D3005", "POST", "/integrations/webhooks", json={"name": "UAE payroll bureau (Rania)",
                                                             "url": "http://face-stub:9911/ok/rania",
                                                             "events": ["leave.requested", "leave.decided"]})
    st["rania_hook"] = {"status": rh.status_code, "id": rh.json().get("id") if rh.status_code in (200, 201) else None}
    keep("webhooks", st)
    # the events: Ramesh Bhosale (Pune) asks for a day; Vijay approves it
    lv = kept("hook_leave")
    if not lv:
        ok, r = tcall("P1012", "POST", "/leaves/request", json={
            "leave_type": "casual", "start_date": "2026-12-12", "end_date": "2026-12-12",
            "reason": "भाई की सगाई - गाँव जाना है"})
        lv = keep("hook_leave", {"id": r["id"]} if ok else {"error": err(r)})
    if lv.get("id"):
        tcall("P1006", "PUT", f"/leaves/{lv['id']}/approve")
    time.sleep(14)
    got = _received()
    dl = {n: call("H2001", "GET", f"/integrations/webhooks/{h['id']}/deliveries") for n, h in hooks.items()
          if n in ("ERP leave feed (test receiver)", "Old ERP endpoint (answers 500)", "Face stub (wrong port)")}
    sig_ok = None
    sec = (st.get("secrets") or {}).get("ERP leave feed (test receiver)")
    mine = [g for g in got if g["path"] == "/ok/hrms" and g["headers"].get("X-HRMS-Event") != "ping"]
    if sec and mine:
        x = mine[-1]
        sig_ok = hmac.compare_digest(x["headers"].get("X-HRMS-Signature", ""),
                                     "sha256=" + hmac.new(sec.encode(), x["body"].encode(), hashlib.sha256).hexdigest())
    rania_got = [json.loads(g["body"]) for g in got if g["path"] == "/ok/rania"]
    india_to_rania = [b for b in rania_got if (b.get("data") or {}).get("employee_id") in
                      {i for i, e in people().items() if e.get("entity_id") != 2}]
    def short(rows):
        rows = rows if isinstance(rows, list) else rows.get("deliveries") or rows.get("items") or []
        return [(r.get("event"), r.get("ok"), r.get("status_code"), r.get("attempts"), (r.get("error") or "")[:40]) for r in rows[:6]]
    p = folder("integrations") / "webhook_deliveries.json"
    p.write_text(json.dumps({"refused_urls": refused, "test": test, "deliveries": dl, "received": got[-12:]},
                            indent=1, default=str, ensure_ascii=False), encoding="utf-8")
    st.update(refused=refused, test=test, sig_ok=sig_ok, received=len(got), rania_india=len(india_to_rania))
    keep("webhooks", st)
    blocked_ok = all(v in (400, 422) for k, v in refused.items() if "face-stub:9911/ok" not in k)
    mark("webhooks", {"sig_ok": sig_ok, "test": test, "rania_india_events": len(india_to_rania), "refused": refused})
    record(STAGE, "integrations: webhooks", up and test.get("ok") and bool(mine) and sig_ok and blocked_ok,
           f"receiver next to the face stub up: {up}; refused addresses {refused}; test ping {test}; leave events "
           f"received {[(g['headers'].get('X-HRMS-Event'), g['path']) for g in got[-8:]]}; signature valid {sig_ok}; "
           f"deliveries: { {k: short(v) for k, v in dl.items()} }; Rania's own hook: {st['rania_hook']} -> India "
           f"events delivered to it: {len(india_to_rania)}", [p])
    if india_to_rania:
        bug(STAGE, "UAE-scoped HR's webhook receives India employees' events",
            "POST /integrations/webhooks as D3005 (scoped to Shreeji UAE), then an India leave is approved",
            india_to_rania[:2], "A scoped HR can't add company-wide webhooks, or their hooks only get events of their entities")
    if st["rania_hook"]["id"]:
        raw("H2001", "PUT", f"/integrations/webhooks/{st['rania_hook']['id']}", json={"is_active": False})
    for h in hooks.values():                       # the receiver is temporary: the test hooks are switched off
        if "face-stub" in (h.get("url") or ""):
            raw("H2001", "PUT", f"/integrations/webhooks/{h['id']}", json={"is_active": False})
    if not blocked_ok:
        bug(STAGE, "Webhook accepts an address it should refuse", "POST /integrations/webhooks", refused,
            "localhost / 127.0.0.1 / 169.254.x / non-http / user:password refused")


@safe("integrations: read-only API key")
def api_key():
    if done("api_key"):
        return record(STAGE, "integrations: read-only API key", True, f"done before: {done('api_key')}",
                      [folder("integrations") / "api_key_calls.json"])
    st = dict(kept("api_key") or {})
    if not st.get("id") or st.get("revoked"):
        k = call("H2001", "POST", "/integrations/api-keys", json={"name": "Tally sync (read employees)",
                                                                  "scopes": ["employees"]})
        st = {"id": k["id"], "key": k["key"], "prefix": k.get("prefix"), "scopes": k.get("scopes")}
        keep("api_key", st)
    H = {"X-API-Key": st["key"]}
    c = httpx.Client(timeout=60)
    calls = {}
    def go(label, method, path, **kw):
        r = c.request(method, _url(path), headers=H, **kw)
        calls[label] = (r.status_code, r.text[:160])
        return r
    emp = go("GET /v1/employees", "GET", "/v1/employees", params={"limit": 500})
    body = emp.json() if emp.status_code == 200 else {}
    rows = body.get("items") or []
    pay_cols = [k for k in (rows[0] if rows else {}) if k in ("monthly_salary", "pay_rate", "bank_account", "pan")]
    go("GET /v1/payroll (no scope)", "GET", "/v1/payroll", params={"year": 2026, "month": 11})
    go("GET /v1/attendance (no scope)", "GET", "/v1/attendance", params={"from": "2026-11-01", "to": "2026-11-30"})
    go("PUT /v1/employees/P1010 (write)", "PUT", "/v1/employees/P1010", json={"designation": "Quality Head"})
    go("POST /v1/leaves (write)", "POST", "/v1/leaves", json={"employee_code": "P1010", "leave_type": "casual",
                                                              "start_date": "2026-12-20", "end_date": "2026-12-20"})
    go("GET /employees (bearer route)", "GET", "/employees")
    go("GET /payroll/2 (bearer route)", "GET", "/payroll/2")
    # a UAE-scoped HR making a key: what does it read?
    rk = raw("D3005", "POST", "/integrations/api-keys", json={"name": "UAE bureau (Rania)", "scopes": ["employees"]})
    rania = {"status": rk.status_code}
    if rk.status_code in (200, 201):
        kk = rk.json()
        r2 = c.get(_url("/v1/employees"), headers={"X-API-Key": kk["key"]}, params={"limit": 500})
        india = [x["employee_code"] for x in (r2.json().get("items") or []) if x.get("location_id") in (1, 2, 4)]
        rania.update(read=r2.status_code, rows=len(r2.json().get("items") or []), india=len(india), sample=india[:5])
        raw("H2001", "DELETE", f"/integrations/api-keys/{kk['id']}")
    rv = call("H2001", "DELETE", f"/integrations/api-keys/{st['id']}")
    after = go("GET /v1/employees after revoke", "GET", "/v1/employees")
    st.update(calls=calls, revoked=True, rania=rania)
    keep("api_key", st)
    mark("api_key", {k: v[0] for k, v in calls.items()})
    ok = (emp.status_code == 200 and calls["GET /v1/payroll (no scope)"][0] == 403
          and calls["PUT /v1/employees/P1010 (write)"][0] == 403 and calls["POST /v1/leaves (write)"][0] == 403
          and calls["GET /employees (bearer route)"][0] == 401 and after.status_code == 401)
    p = folder("integrations") / "api_key_calls.json"
    p.write_text(json.dumps({"calls": calls, "employees_sample": rows[:3], "rania": rania}, indent=1,
                            ensure_ascii=False), encoding="utf-8")
    record(STAGE, "integrations: read-only API key", ok,
           f"key {st.get('prefix')} scopes {st.get('scopes')}: employees {emp.status_code} ({body.get('total')} people, "
           f"pay columns {pay_cols}); { {k: v[0] for k, v in calls.items()} }; revoked {bool(rv) or 'ok'}; "
           f"Rania (UAE only) making a key: {rania}", [p])
    if rania.get("india"):
        bug(STAGE, "UAE-scoped HR can make an API key that reads every company's employees",
            "POST /integrations/api-keys as D3005 {scopes: [employees]}, then GET /api/v1/employees with it",
            {"rows": rania.get("rows"), "india_codes": rania.get("sample")},
            "Refused for a scoped HR, or the key is limited to their entities")


def integrations():
    webhooks()
    api_key()


# ─────────────────────────────────────────────────────────────── 6. shop floor

@safe("shop floor: piece rates, a line, a day's production, incentive")
def shopfloor():
    st = dict(kept("shopfloor") or {})
    rates = {r["code"]: r for r in call("H2001", "GET", "/shopfloor/piece-rates")}
    want = [("BD-ASSY", "Brake drum sub-assembly", "piece", 6.5, 140, 4.0),
            ("CAL-BRK", "Caliper bracket assembly", "piece", 4.0, 220, 2.5),
            ("CNC-HUB", "Wheel hub CNC turning (op 20)", "piece", 9.0, 90, 6.0)]
    for code, name, unit, rate, target, inc in want:
        if code not in rates:
            rates[code] = call("H2001", "POST", "/shopfloor/piece-rates", json={
                "code": code, "name": name, "unit": unit, "rate": rate, "target_per_day": target, "incentive_rate": inc})
    lines = {x["name"]: x for x in call("H2001", "GET", "/shopfloor/lines")}
    if "Assembly line A (Pune)" not in lines:
        lines["Assembly line A (Pune)"] = call("H2001", "POST", "/shopfloor/lines", json={
            "name": "Assembly line A (Pune)", "location_id": state["sites"]["pune"], "headcount": 4})
    line = lines["Assembly line A (Pune)"]
    # Vijay (A shift) enters today's pieces for his operators
    day = "2026-12-01"
    entries = [{"employee_id": 23, "piece_rate_id": rates["BD-ASSY"]["id"], "quantity": 162, "rejected": 3},
               {"employee_id": 13, "piece_rate_id": rates["CNC-HUB"]["id"], "quantity": 96, "rejected": 1},
               {"employee_id": 16, "piece_rate_id": rates["CAL-BRK"]["id"], "quantity": 205, "rejected": 0}]
    ok, saved = tcall("P1006", "PUT", "/shopfloor/production", json={"date": day, "line_id": line["id"], "entries": entries})
    st["saved"] = saved if ok else err(saved)
    other = raw("P1007", "PUT", "/shopfloor/production", json={"date": day, "line_id": line["id"], "entries": entries[:1]})
    nov = raw("P1006", "PUT", "/shopfloor/production", json={"date": "2026-11-28", "line_id": line["id"], "entries": entries[:1]})
    view = call("P1006", "GET", "/shopfloor/production", params={"date": day})
    mine = call("P1022", "GET", "/shopfloor/production/mine", params={"year": 2026, "month": 12})
    hub = call("P1012", "GET", "/shopfloor/production/mine", params={"year": 2026, "month": 12})
    sunita_hand = round(max(0, 162 - 140) * 4.0, 2)
    ramesh_hand = round(max(0, 96 - 90) * 6.0, 2)
    st.update(rates={k: v["id"] for k, v in rates.items()}, line=line["id"], other_supervisor=other.status_code,
              locked_month=nov.status_code, sunita=mine, ramesh=hub)
    keep("shopfloor", st)
    p = folder("shopfloor") / "production_2026-12-01.json"
    p.write_text(json.dumps({"view": view, "sunita": mine, "ramesh": hub}, indent=1, default=str), encoding="utf-8")
    good = (ok and abs(float(mine.get("pay") or 0) - sunita_hand) < 0.01 and abs(float(hub.get("pay") or 0) - ramesh_hand) < 0.01
            and other.status_code == 403)
    record(STAGE, "shop floor: piece rates, a line, a day's production, incentive", good,
           f"3 operations (rate / target / incentive), line #{line['id']}; Vijay saved {st['saved']}; Anil (not their "
           f"supervisor) -> {other.status_code}; entry on 28 Nov (November closed) -> {nov.status_code} "
           f"{nov.text[:100]!r}; Sunita (daily-rated, BD-ASSY 162 vs target 140) incentive app {mine.get('pay')} vs "
           f"hand {sunita_hand}; Ramesh (CNC-HUB 96 vs 90) app {hub.get('pay')} vs hand {ramesh_hand}; no worker is on "
           f"piece-rate pay (pay basis 'piece') in this company: the daily-rated get the above-target incentive", [p])
    if nov.status_code in (200, 201):
        bug(STAGE, "Production entry accepted in a month already paid", "PUT /shopfloor/production date 2026-11-28 as P1006",
            nov.text[:300], "Refused: November timesheets are signed and payroll is final")


# ─────────────────────────────────────────────────────────────── 7. self-service in Hindi and Arabic

LATIN = re.compile(r"[A-Za-z]{4,}")
DEVA = re.compile(r"[ऀ-ॿ]")
ARAB = re.compile(r"[؀-ۿ]")


def _english(o, out: list, path="") -> None:
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("title", "message", "label", "name", "description", "detail", "status_label", "text", "note",
                     "subtitle", "body", "headline", "summary", "hint") or k.endswith("_label"):
                if isinstance(v, str) and LATIN.search(v) and not DEVA.search(v) and not ARAB.search(v):
                    out.append(f"{path}.{k}: {v[:70]}")
            _english(v, out, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o[:8]):
            _english(v, out, f"{path}[{i}]")


@safe("self-service in Hindi and Arabic")
def language():
    st = dict(kept("language") or {})
    res = {}
    files = []
    for code, lang, script, leave in (
            ("P1012", "hi", DEVA, {"leave_type": "casual", "start_date": "2026-12-19", "end_date": "2026-12-19",
                                   "reason": "बेटी के स्कूल का वार्षिक समारोह"}),
            ("D3008", "ar", ARAB, {"leave_type": "earned", "start_date": "2026-12-21", "end_date": "2026-12-24",
                                   "reason": "إجازة عائلية - زيارة الأهل"})):
        eid = EMP[code]
        out = {}
        r = call(code, "PUT", f"/employees/{eid}", json={"language": lang})
        out["language"] = r.get("language")
        out["me"] = call(code, "GET", "/auth/me").get("language")
        key = f"leave_{code}"
        if not st.get(key):
            ok, lv = tcall(code, "POST", "/leaves/request", json=leave)
            st[key] = lv["id"] if ok else err(lv)
            keep("language", st)
        out["leave"] = st[key]
        bad = raw(code, "POST", "/leaves/request", json={**leave, "start_date": "2026-12-26", "end_date": "2026-12-25"})
        out["error_text"] = bad.text[:200]
        recs = [x for x in call(code, "GET", f"/payroll/{eid}") if x["year"] == 2026 and x["month"] == 11]
        if recs:
            pdf = call(code, "GET", f"/payroll/record/{recs[0]['id']}/payslip.pdf", raw=True)
            p = save(pdf, "language", f"payslip_{code}_2026-11_{lang}.pdf")
            files.append(p)
            text = pdf_text(p)
            words = sorted(set(LATIN.findall(text)) - {"Shreeji", "Auto", "Components", "Pvt", "Ltd", "FZE", "AED",
                                                       "INR", "IBAN", "UAN", "PAN", "MIDC", "Chakan", "Pune", "Dubai",
                                                       "Jebel", "Ali", "JAFZA", "South", "Plot", "Phase", "Khed",
                                                       "Maharashtra", "Warehouse", "Zone", "Free", "Area", "Industrial"})
            out["payslip"] = {"file": p.name, "script_chars": len(script.findall(text)), "english_words": words[:40],
                              "content_disposition": pdf.headers.get("content-disposition")}
            en = call(code, "GET", f"/payroll/record/{recs[0]['id']}/payslip.pdf", params={"lang": "en"}, raw=True)
            out["payslip_en_bytes"] = len(en.content)
        eng = []
        for label, path, params in (("me summary", "/analytics/me/summary", None), ("notifications", "/notifications/me", None),
                                    ("leave balance", f"/leaves/balance/{eid}", None), ("attendance today", "/attendance/today", None),
                                    ("vault", "/vault/me", None), ("help categories", "/help/categories", None),
                                    ("leave history", f"/leaves/history/{eid}", None), ("exits meta", "/exits/meta", None)):
            ok, b = tcall(code, "GET", path, params=params)
            found = []
            if ok:
                _english(b, found, label)
            eng.append({"what": label, "ok": ok, "english": found[:8]})
        out["api_english"] = eng
        res[code] = out
    msgs = call("H2001", "GET", "/messaging/log")
    msgs = msgs if isinstance(msgs, list) else msgs.get("items") or msgs.get("messages") or []
    sent = {}
    for code in ("P1012", "D3008"):
        mine = [m for m in msgs if m.get("employee_id") == EMP[code]][:3]
        sent[code] = [(m.get("event"), m.get("channel"), (m.get("body") or m.get("text") or "")[:90]) for m in mine]
    # the leaves decided by their managers: the message must come in their language
    for code, mgr in (("P1012", "P1006"), ("D3008", "D3001")):
        lid = st.get(f"leave_{code}")
        if isinstance(lid, int):
            tcall(mgr, "PUT", f"/leaves/{lid}/approve")
    # they opt in to WhatsApp updates; the next leave decision should reach them in their language
    for code, mgr, body in (("P1012", "P1006", {"leave_type": "casual", "start_date": "2026-12-29", "end_date": "2026-12-29",
                                                 "half_day": "first", "reason": "बैंक में केवाईसी का काम"}),
                            ("D3008", "D3001", {"leave_type": "sick", "start_date": "2026-12-01", "end_date": "2026-12-01",
                                                "half_day": "second", "reason": "موعد عند طبيب الأسنان"})):
        tcall(code, "PUT", f"/employees/{EMP[code]}", json={"whatsapp_opt_in": True})
        if not st.get(f"leave2_{code}"):
            ok, lv = tcall(code, "POST", "/leaves/request", json=body)
            st[f"leave2_{code}"] = lv["id"] if ok else err(lv)
            keep("language", st)
            if ok:
                tcall(mgr, "PUT", f"/leaves/{lv['id']}/approve")
    time.sleep(3)
    msgs = call("H2001", "GET", "/messaging/log")
    msgs = msgs if isinstance(msgs, list) else msgs.get("items") or msgs.get("messages") or []
    for code, script in (("P1012", DEVA), ("D3008", ARAB)):
        mine = [m for m in msgs if m.get("employee_id") == EMP[code]][:2]
        res[code]["leave2"] = st.get(f"leave2_{code}")
        res[code]["messages_after_approval"] = [(m.get("event"), m.get("channel"), m.get("language"),
                                                 bool(script.search(m.get("body") or "")), (m.get("body") or "")[:100])
                                                for m in mine]
        if mine and not any(script.search(m.get("body") or "") for m in mine):
            bug(STAGE, f"WhatsApp / SMS to a {'Hindi' if code == 'P1012' else 'Arabic'} worker is in English",
                f"leave approved for {code} (language {'hi' if code == 'P1012' else 'ar'}, WhatsApp opt-in)",
                res[code]["messages_after_approval"], "The message in the person's language")
    p = folder("language") / "self_service_hi_ar.json"
    p.write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    files.append(p)
    keep("language", {**st, "summary": {k: {"payslip": v.get("payslip"), "lang": v.get("language")} for k, v in res.items()}})
    hi, ar = res["P1012"], res["D3008"]
    ok = (hi.get("payslip", {}).get("script_chars", 0) > 50 and ar.get("payslip", {}).get("script_chars", 0) > 50
          and hi["me"] == "hi" and ar["me"] == "ar")
    record(STAGE, "self-service in Hindi and Arabic", ok,
           f"Ramesh Bhosale (hi): leave {hi['leave']}, payslip {hi.get('payslip')}; English in API texts: "
           f"{[(e['what'], len(e['english'])) for e in hi['api_english']]}; messages {hi.get('messages_after_approval')}. "
           f"Mahmoud Fathy (ar): leave {ar['leave']}, payslip {ar.get('payslip')}; English in API texts: "
           f"{[(e['what'], len(e['english'])) for e in ar['api_english']]}; messages {ar.get('messages_after_approval')}; "
           f"error text for a bad date (hi): {hi['error_text'][:120]}", files)
    for code, v in res.items():
        ps = v.get("payslip") or {}
        if len(ps.get("english_words") or []) > 8:
            bug(STAGE, f"English left on the {v['language']} payslip PDF",
                f"GET /payroll/record/<Nov>/payslip.pdf as {code} (language {v['language']})",
                {"english_words": ps.get("english_words")}, f"Labels in {v['language']} (names, codes and amounts may stay)")
    left = {code: [e for e in v["api_english"] if e["english"]] for code, v in res.items()}
    if any(left.values()):
        bug(STAGE, "API texts shown to Hindi / Arabic users come back in English",
            "GET /notifications/me, /leaves/balance, /help/categories, /analytics/me/summary ... as P1012 (hi) and D3008 (ar)",
            {k: [(e["what"], e["english"][:3]) for e in v] for k, v in left.items()},
            "Texts made by the server for the person (notifications, labels, errors) in their language, "
            "or keys the screen translates")


# ─────────────────────────────────────────────────────────────── main

FEATURES = {"access": [access], "grievance": [access_grievance], "exports": [access_exports], "exit": [exits], "agency": [agency_bill], "travel": [travel_area],
            "integrations": [integrations], "shopfloor": [shopfloor], "language": [language]}


def main():
    wanted = [a for a in sys.argv[1:] if not a.startswith("--")] or         [k for k in FEATURES if k not in ("grievance", "exports")]       # those two run inside "access"
    msg = hr("GET", "/messaging/settings")
    acct = hr_req(PAYROLL, "GET", "/payouts/accounts", params={"entity_id": 1})
    record(STAGE, "safety: messaging test, no payout provider", msg.get("provider") == "test" and acct.get("provider") == "none",
           f"messaging provider {msg.get('provider')}; payout provider {acct.get('provider')}")
    if msg.get("provider") != "test":
        raise SystemExit("messaging is not on the test provider: stopping")
    for k in wanted:
        print(f"\n=== {k}")
        for fn in FEATURES[k]:
            fn()


if __name__ == "__main__":
    main()
