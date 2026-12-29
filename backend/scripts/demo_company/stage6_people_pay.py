"""
Stage 6: people and pay on 1 Dec 2026 (evening) - a test stack, API only.

  .venv/Scripts/python -m scripts.demo_company.stage6_people_pay              all areas (done steps are skipped)
  .venv/Scripts/python -m scripts.demo_company.stage6_people_pay review jobs  only these areas
  ... --redo                                                                  run them again even if done

Areas, in the order a real HR desk would do them:
  market     a salary survey uploaded, mapped to our jobs; the market guideline turned on for pay revisions
  review     a performance cycle for Quality (Pune): self, manager reviews, calibration, release, close
  jobs       a promotion with a grade and pay change (from 1 Nov: arrears), a Pune -> Hyderabad transfer,
             probation confirmations, an intern converted to a job offer
  revision   the annual increment from 1 Dec 2026 (Pune Plant + Hyderabad Office): managers propose, HR sends
             two back, approves; letters, the new pay, arrears
  bonus      the statutory bonus (Payment of Bonus Act) as an off-cycle run: computed, 3 checked by hand, finalised
  hold       a December salary hold (absconding check), then released
  timeguard  the open November exceptions decided
  privacy    a copy-of-my-data request, the audit log of today's changes, sign-in sessions
HR sign-in uses the 2-step code (scripts/demo_company/hr_session.py). Never creates payment batches, runs
December payroll, changes sign-in security or touches exits. Messaging stays on the test provider.
Files: FILES_DIR/<area>; results/stage6.json; bugs in results/bugs.json; pending ids in state.json "pending".
"""
from __future__ import annotations

import json
import sys
import traceback
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import openpyxl
from pypdf import PdfReader

from scripts.demo_company.common import PASSWORD, ApiError, bug, folder, load_state, record, req, save_state
from scripts.demo_company.hr_session import hr_req, hr_try

STAGE = "stage6"
REDO = "--redo" in sys.argv
state = load_state()
EMP: dict[str, int] = state.get("employees", {})
CODE = {v: k for k, v in EMP.items()}
DEMO = {"P1002": ("carol@company.com", "employee123"), "P1010": ("alice@company.com", "employee123"),
        "P1011": ("bob@company.com", "employee123")}
MINE = folder("results") / "stage6_state.json"
HEAD, PAYROLL = 1, 43                    # the HR Head (H2001) and Anusha (H2005), both with the sign-in code
TODAY = date(2026, 12, 1)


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


def hr(method: str, path: str, **kw):
    return hr_req(HEAD, method, path, **kw)


def htry(method: str, path: str, **kw):
    return hr_try(HEAD, method, path, **kw)


def pay(method: str, path: str, **kw):
    return hr_req(PAYROLL, method, path, **kw)


def ptry(method: str, path: str, **kw):
    return hr_try(PAYROLL, method, path, **kw)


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
    disk["stage6"] = m["data"]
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
    """Merge into state.json "pending" (None removes a key)."""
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


def pdf_text(p: Path) -> str:
    return " ".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)


def xlsx_rows(p: Path) -> list[list]:
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    return [list(r) for ws in wb for r in ws.iter_rows(values_only=True)]


def save(r, sub: str, name: str) -> Path:
    p = folder(sub) / name
    p.write_bytes(r.content)
    return p


_people: dict[int, dict] = {}


def people(fresh: bool = False) -> dict[int, dict]:
    if fresh or not _people:
        _people.clear()
        for e in hr("GET", "/employees"):
            _people[e["id"]] = e
    return _people


def eid(code: str) -> int:
    return EMP[code]


def name(code: str) -> str:
    return (people().get(EMP.get(code)) or {}).get("name") or code


def manager_code(code: str) -> str | None:
    m = (people().get(EMP[code]) or {}).get("reporting_manager_id")         # (people who left are not listed)
    return CODE.get(m) if m else None


def fcode(f: dict) -> str | None:
    e = f.get("employee")
    return CODE.get(e.get("id") if isinstance(e, dict) else f.get("employee_id"))


# ─────────────────────────────────────────────────────────────── 1a. the market: a salary survey

SURVEY = "Deccan Auto-Components Pay Survey 2026 (fictional)"
# code, survey title, region, p10, p25, p50, p75, p90 (monthly fixed pay, INR); our designation
MARKET = [
    ("MF-CNC-OP", "CNC Operator", "West India", 17500, 19000, 21500, 24000, 26500, "CNC Operator"),
    ("MF-VMC-OP", "VMC Operator", "West India", 18000, 19500, 22000, 24500, 27000, "VMC Operator"),
    ("MF-CNC-ST", "CNC Setter", "West India", 20500, 22500, 25000, 28000, 31000, "CNC Setter"),
    ("MF-WLD-MIG", "Welder - MIG", "West India", 18500, 20000, 22500, 25000, 28000, "Welder (MIG)"),
    ("MF-WLD-TIG", "Welder - TIG", "West India", 20000, 22000, 24500, 27500, 30000, "Welder (TIG)"),
    ("MF-FIT", "Fitter", "West India", 16500, 18000, 20000, 22500, 25000, "Fitter"),
    ("MF-PRS", "Press Operator", "West India", 15000, 16500, 18000, 20000, 22000, "Press Operator"),
    ("MF-LTH", "Lathe Operator", "West India", 16000, 17500, 19500, 21500, 24000, "Lathe Operator"),
    ("MF-GRN", "Grinding Operator", "West India", 16000, 17500, 19500, 21500, 24000, "Grinding Operator"),
    ("MF-ASM", "Assembly Operator", "West India", 14000, 15000, 16500, 18000, 19500, "Assembly Operator"),
    ("QA-INSP", "Quality Inspector", "West India", 16000, 17500, 19500, 22000, 24500, "Quality Inspector"),
    ("QA-CMM", "CMM Operator", "West India", 19000, 21000, 23500, 26000, 29000, "CMM Operator"),
    ("QA-ENG", "Quality Engineer", "West India", 38000, 45000, 55000, 65000, 75000, "Quality Engineer"),
    ("QA-MGR", "Quality Manager", "West India", 85000, 95000, 110000, 125000, 140000, "Quality Manager"),
    ("MT-ELEC", "Maintenance Technician - Electrical", "West India", 19000, 21000, 23500, 26000, 29000,
     "Maintenance Technician (Electrical)"),
    ("MT-MECH", "Maintenance Technician - Mechanical", "West India", 18500, 20500, 23000, 25500, 28500,
     "Maintenance Technician (Mechanical)"),
    ("SC-STK", "Store Keeper", "West India", 15000, 16500, 18500, 20500, 23000, "Store Keeper"),
    ("SC-FLT", "Forklift Operator", "West India", 16000, 17500, 19000, 21000, 23000, "Forklift Operator"),
    ("PR-PPC", "Production Planning Engineer", "West India", 38000, 44000, 50000, 58000, 66000,
     "Production Planning Engineer"),
    ("PR-SUP", "Production Supervisor", "West India", 32000, 36000, 41000, 46000, 52000,
     "Production Supervisor (A shift)"),
    ("FN-AE", "Accounts Executive", "South India", 25000, 29000, 34000, 40000, 46000, "Accounts Executive"),
    ("FN-SA", "Senior Accountant", "South India", 42000, 48000, 56000, 65000, 74000, "Senior Accountant"),
    ("FN-PAY", "Payroll Officer", "South India", 38000, 44000, 50000, 58000, 66000, "Payroll Officer"),
    ("IT-SUP", "IT Support Engineer", "South India", 25000, 29000, 34000, 40000, 47000, "IT Support Engineer"),
    ("SL-EXE", "Sales Executive", "South India", 30000, 35000, 42000, 50000, 60000, "Sales Executive"),
    ("SL-KAM", "Key Account Executive", "South India", 36000, 42000, 48000, 56000, 64000, "Key Account Executive"),
    ("HR-EXE", "HR Executive", "South India", 27000, 31000, 36000, 42000, 48000, "HR Executive"),
]


@safe("salary survey uploaded and mapped (market position)")
def market():
    src = next((s for s in pay("GET", "/benchmarks/sources") if s["name"] == SURVEY), None)
    p = folder("benchmarks") / "deccan_auto_components_pay_survey_2026.xlsx"
    if src is None:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Survey"
        ws.append(["Deccan Auto-Components Pay Survey 2026 - fixed pay a month (INR), as of 1 Jul 2026 (fictional)"])
        ws.append(["Job code", "Job title", "Region", "P10", "P25", "Median", "P75", "P90"])
        for row in MARKET:
            ws.append(list(row[:8]))
        wb.save(p)
        out = upload_as(PAYROLL, "/benchmarks/sources", p, {"name": SURVEY, "as_of": "2026-07-01", "currency": "INR",
                                                            "basis": "monthly"})
        keep("market", {"source": out["source_id"], "rows": out["rows"], "skipped": out["skipped_rows"],
                        "suggested": [(s["job_title"], s["designation"]) for s in out["suggested"]]})
        src = {"id": out["source_id"]}
    pay("PUT", "/benchmarks/regions", json=[{"region": "West India", "location_ids": [state["sites"]["pune"]]},
                                            {"region": "South India", "location_ids": [state["sites"]["hyd"]]}])
    maps = [{"job_key": None, "designation": m[8]} for m in MARKET]
    jobs = {j["job_title"]: j["job_key"] for j in pay("GET", "/benchmarks/maps")["jobs"]}
    for m, row in zip(maps, MARKET):
        m["job_key"] = jobs.get(row[1])
    pay("PUT", "/benchmarks/maps", json=[m for m in maps if m["job_key"]])
    # one survey job, three of our designations (the supervisor of each shift)
    sup = jobs.get("Production Supervisor")
    multi = [{"job_key": sup, "designation": d} for d in ("Production Supervisor (A shift)",
                                                          "Production Supervisor (B shift)",
                                                          "Production Supervisor (C shift)")]
    pay("PUT", "/benchmarks/maps", json=multi)
    mapped = [j for j in pay("GET", "/benchmarks/maps")["jobs"] if j["job_key"] == sup]
    covered = [d for d in ("Production Supervisor (A shift)", "Production Supervisor (B shift)",
                           "Production Supervisor (C shift)") if any(j["designation"] == d for j in mapped)]
    if len(covered) < 3:
        bug(STAGE, "Salary survey: one survey job can be mapped to only one of our designations",
            {"PUT": "/benchmarks/maps", "json": [{"job_key": "pr-sup", "designation": d["designation"]} for d in multi]},
            {"mapped_now": [j["designation"] for j in mapped]},
            "a survey job (Production Supervisor) maps to every designation that is that job (A / B / C shift "
            "supervisors); each map row replaces the last, so two of the three have no market rate")
        pay("PUT", "/benchmarks/maps", json=[multi[0]])
    s = pay("PUT", "/benchmarks/settings", json={"revision_market_guideline": True})
    roles = pay("GET", "/benchmarks/roles", params={"by": "site", "entity_id": 1})
    r = pay("GET", "/benchmarks/export", params={"by": "site", "entity_id": 1}, raw=True)
    px = save(r, "benchmarks", "market_position_by_site.xlsx")
    with_market = [x for x in roles if x.get("market") or x.get("p50")] if isinstance(roles, list) else []
    keep("market", {"settings": s, "roles": len(roles) if isinstance(roles, list) else roles, "with_market": len(with_market),
                    "supervisor_designations_mapped": covered})
    mark("market")
    record(STAGE, "salary survey uploaded and mapped (market position)", s.get("revision_market_guideline") is True,
           f"source {src['id']} ({len(MARKET)} jobs, regions West India -> Pune, South India -> Hyderabad); "
           f"{len(with_market)} of {len(roles) if isinstance(roles, list) else '?'} role rows show a market rate; "
           f"market guideline for pay revisions on; supervisors mapped: {covered}", [p, px])


def upload_as(emp_id: int, path: str, file_path: Path, fields: dict):
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return hr_req(emp_id, "POST", path, files={"file": (file_path.name, file_path.read_bytes(), mime)}, data=fields)


# ─────────────────────────────────────────────────────────────── 5 (first). performance review: Quality, Pune

CYCLE_NAME = "Annual review 2026 - Quality (Pune Plant)"
SELF = {   # code: (ratings by competency key, answers)
    "P1010": ({"job_knowledge": 4, "quality": 4, "ownership": 3, "communication": 4, "teamwork": 4},
              {"achievements": "Cut the PPAP backlog for the Tata Motors bracket from 9 parts to 2; ran the 8D on the "
                               "weld porosity complaint.",
               "improve": "I took too long on the gauge R&R study for the new CMM fixture.",
               "support": "Training on the new Zeiss CMM software and the IATF 16949 internal auditor course."}),
    "P1004": ({"job_knowledge": 5, "quality": 4, "ownership": 5, "communication": 4, "teamwork": 4},
              {"achievements": "Customer PPM down from 410 to 160; passed the IATF surveillance audit with 2 minor NCs.",
               "improve": "Supplier quality visits slipped in Q3.",
               "support": "One more inspector on the B shift."}),
    "P1024": ({"attendance": 5, "skill": 4, "safety": 5, "quality": 4, "teamwork": 4},
              {"support": "Please train me on the CMM so I can cover when Akash is on leave."}),
    "P1025": ({"attendance": 4, "skill": 4, "safety": 4, "quality": 5, "teamwork": 4}, {}),
    "P1026": ({"attendance": 4, "skill": 5, "safety": 4, "quality": 5, "teamwork": 3},
              {"support": "A second probe set for the CMM; the old one needs calibration often."}),
}
MANAGER = {  # code: (ratings, comment, proposed rating, potential)
    "P1010": ({"job_knowledge": 4, "quality": 3, "ownership": 3, "communication": 4, "teamwork": 4},
              "Alice handles customer complaints well and her 8D reports are clear. The gauge study and two PPAP "
              "files ran late, which held up the Tata bracket approval. Next year: own the PPAP calendar end to end.",
              3, "medium"),
    "P1004": ({"job_knowledge": 5, "quality": 4, "ownership": 5, "communication": 4, "teamwork": 4},
              "Meenal brought customer PPM down by more than half and led a clean IATF audit. She should delegate "
              "more of the daily inspection planning and build a successor on the B shift.", 4, "high"),
    "P1024": ({"attendance": 5, "skill": 4, "safety": 5, "quality": 4, "teamwork": 4},
              "Swati never missed a shift, caught the bore-size drift on line 2 before it reached the customer, and "
              "keeps the inspection area safe. Ready to learn the CMM.", 4, "high"),
    "P1025": ({"attendance": 3, "skill": 3, "safety": 4, "quality": 4, "teamwork": 3},
              "Vaishali's checks are accurate, but she was late eleven times and two first-off reports on the B shift "
              "were missed in October. Needs to be on time for the shift handover.", 3, "medium"),
    "P1026": ({"attendance": 4, "skill": 5, "safety": 4, "quality": 5, "teamwork": 3},
              "Akash runs the CMM single-handed and turns layout reports round in a day. He should share the "
              "programs with the team instead of keeping them on his desktop.", 4, "medium"),
}
CALIBRATE = [("P1026", {"rating": 3, "reason": "Calibrated with the plant head: strong CMM work, but the team depends "
                                              "on him alone; 4 is kept for those who also grow others."}),
             ("P1024", {"rating": 5, "potential": "high",
                        "reason": "Zero escapes all year on line 2, and the bore-size catch saved a customer recall."})]
ACK = {"P1010": ("Thanks, agreed on the PPAP calendar.", False), "P1024": ("Thank you sir.", False),
       "P1026": ("OK. I will put the CMM programs on the shared drive.", False),
       "P1025": ("The late marks in October were the bus strike days (13-17 Oct), and the B-shift reports were "
                 "missed because the CMM was down. Please look at it again.", True),
       "P1004": ("Agreed.", False)}


def _cycle() -> dict | None:
    return next((c for c in hr("GET", "/performance/cycles") if c["name"] == CYCLE_NAME), None)


@safe("performance review cycle (Quality, Pune)")
def review_cycle():
    log = list(kept("review", {}).get("log") or [])
    c = _cycle()
    if c is None:
        tpls = hr("GET", "/performance/templates")
        staff = next(t for t in tpls if t["kind"] == "staff" and t.get("is_active", True))
        worker = next((t for t in tpls if t["kind"] == "worker" and t.get("is_active", True)), None)
        c = hr("POST", "/performance/cycles", json={
            "name": CYCLE_NAME, "period_start": "2026-04-01", "period_end": "2026-11-30",
            "template_id": staff["id"], "worker_template_id": worker["id"] if worker else None,
            "location_ids": [state["sites"]["pune"]], "department_ids": [state["departments"]["Quality"]],
            "worker_type": "all", "joined_before": "2026-09-30", "self_review": True,
            "self_due": "2026-12-04", "manager_due": "2026-12-09", "calibration_due": "2026-12-11",
            "release_due": "2026-12-14"})
        log.append(f"cycle {c['id']} created")
    cid = c["id"]
    keep("review", {"cycle_id": cid})
    if c["status"] == "draft":
        pv = hr("GET", f"/performance/cycles/{cid}/preview")
        keep("review", {"preview": {"count": pv["count"], "workers": pv["workers"],
                                    "people": [x.get("employee_code") for x in pv["people"]],
                                    "excluded": [(x.get("employee_code"), x["reason"]) for x in pv["excluded"]]}})
        hr("POST", f"/performance/cycles/{cid}/launch")
        log.append(f"launched for {pv['count']} ({pv['workers']} shop floor); left out {pv['excluded_count']}")
    forms = {fcode(f): f for f in hr("GET", f"/performance/cycles/{cid}").get("forms") or []}
    keep("review", {"forms": {k: v["id"] for k, v in forms.items()}})
    for code, (ratings, answers) in SELF.items():                   # self reviews
        f = forms.get(code)
        if not f or f["status"] != "self":
            continue
        ok, r = tcall(code, "PUT", f"/performance/forms/{f['id']}/self",
                      json={"ratings": ratings, "answers": answers, "submit": True})
        log.append(f"{code} self review {'sent' if ok else err(r)}")
        if not ok:
            bug(STAGE, f"Self review can't be sent ({code})", {"PUT": f"/performance/forms/{f['id']}/self",
                                                                "json": {"ratings": ratings}}, err(r),
                "the person rates themselves and sends it")
    for f in hr("GET", f"/performance/cycles/{cid}").get("forms") or []:   # the reporting manager reviews
        code = fcode(f)
        if code not in MANAGER or f["status"] not in ("self", "manager"):
            continue
        mgr = manager_code(code)
        ratings, comment, rating, potential = MANAGER[code]
        ok, r = tcall(mgr, "PUT", f"/performance/forms/{f['id']}/manager",
                      json={"ratings": ratings, "comment": comment, "proposed_rating": rating, "potential": potential,
                            "answers": {}, "submit": True})
        log.append(f"{code} manager review by {mgr}: {'proposed ' + str(rating) if ok else err(r)}")
    cal = hr("GET", f"/performance/cycles/{cid}/calibration")
    rows = {fcode(x): x for x in cal["forms"]}
    for code, body in CALIBRATE:                                    # HR with the plant head
        x = rows.get(code)
        if x and x.get("can_calibrate") and x.get("effective_rating") != body["rating"]:
            ok, r = htry("POST", f"/performance/forms/{x['id']}/calibrate", json=body)
            log.append(f"{code} calibrated {x.get('effective_rating')} -> {body['rating'] if ok else err(r)}")
    cal = hr("GET", f"/performance/cycles/{cid}/calibration")
    keep("review", {"calibration": {"distribution": [(d["rating"], d["count"], d["guideline"]) for d in cal["distribution"]],
                                    "warnings": cal["warnings"], "changes": cal["changes"],
                                    "nine_box": {k: [p["name"] for p in v] for k, v in cal["nine_box"].items() if v}}})
    c = hr("GET", f"/performance/cycles/{cid}")
    if c["status"] in ("open", "calibration"):
        open_ = [fcode(f) for f in c.get("forms") or [] if f["status"] in ("self", "manager")]
        r = hr("POST", f"/performance/cycles/{cid}/release", json={"include_incomplete": bool(open_)})
        log.append(f"released {r.get('released')}; left out {r.get('left_out')} not finished {open_}")
    for f in hr("GET", f"/performance/cycles/{cid}").get("forms") or []:   # they read it and acknowledge
        code = fcode(f)
        if code in ACK and f["status"] == "released":
            comment, disagree = ACK[code]
            mine = call(code, "GET", f"/performance/forms/{f['id']}")
            ok, r = tcall(code, "POST", f"/performance/forms/{f['id']}/acknowledge",
                          json={"comment": comment, "disagree": disagree})
            log.append(f"{code} sees rating {mine.get('final_rating')}: {'disagrees' if disagree else 'acknowledges'}"
                       f"{'' if ok else ' FAILED ' + str(err(r))}"
                       + (f" (ticket {(r.get('ack') or {}).get('ticket_id')})" if ok and disagree else ""))
    c = hr("GET", f"/performance/cycles/{cid}")
    if c["status"] == "released":
        c = hr("POST", f"/performance/cycles/{cid}/close")
        log.append("closed")
    p = save(hr("GET", f"/performance/cycles/{cid}/export", raw=True), "performance", "review_cycle_quality_2026.xlsx")
    rows = xlsx_rows(p)
    final = {fcode(f): (f.get("final_rating"), f["status"]) for f in c.get("forms") or []}
    link = hr("GET", "/pay-revisions/review-cycles")
    offered = any(x["id"] == cid for x in link)
    keep("review", {"final": final, "log": log, "status": c["status"], "export_rows": len(rows), "offered": offered})
    mark("review")
    record(STAGE, "performance review cycle (Quality, Pune)", c["status"] == "closed" and offered,
           f"cycle {cid} {c['status']}; final ratings {final}; {'; '.join(log)}; export {len(rows)} rows; "
           f"offered to pay revisions: {offered}", [p])


# ─────────────────────────────────────────────────────────────── 2. job changes

def _changes(eid_: int) -> list[dict]:
    return hr("GET", "/job-changes", params={"status": "all", "employee_id": eid_})


def _find(eid_: int, kind: str, eff: str, status=None) -> dict | None:
    return next((c for c in _changes(eid_) if c["kind"] == kind and c["effective_date"] == eff
                 and (status is None or c["status"] in status)), None)


def _letter(eid_: int, doc_type: str, sub: str, fname: str, as_code: str | None = None) -> tuple[Path | None, str]:
    docs = hr("GET", "/documents", params={"employee_id": eid_, "document_type": doc_type}).get("documents") or []
    if not docs:
        return None, ""
    d = max(docs, key=lambda x: x["id"])
    r = (call(as_code, "GET", f"/documents/download/{d['filename']}", raw=True) if as_code
         else hr("GET", f"/documents/download/{d['filename']}", raw=True))
    p = save(r, sub, fname)
    return p, pdf_text(p)


VIJAY, BALAJI = "P1006", "P1027"
PROMO_EFF, TRANSFER_EFF = "2026-11-01", "2026-12-01"


@safe("promotion with a grade and pay change (from 1 Nov, arrears)")
def promotion():
    e = EMP[VIJAY]
    log = list(kept("promotion", {}).get("log") or [])
    s2 = next(g for g in hr("GET", "/pay-grades") if g["name"].startswith("S2"))
    jc = _find(e, "promotion", PROMO_EFF)
    if jc is None:
        # the manager tries to put the pay in too: pay is HR's
        ok, r = tcall("P1002", "POST", "/job-changes", json={
            "employee_id": e, "kind": "promotion", "effective_date": PROMO_EFF,
            "after": {"designation": "Senior Production Supervisor", "grade_id": s2["id"], "monthly_salary": 50000},
            "reason": "Runs A shift and trains the B / C supervisors"})
        log.append(f"Carol with the pay in it: {'ACCEPTED (HR cancelled it)' if ok else err(r)['status']}")
        if ok:
            bug(STAGE, "A line manager, who never sees pay, can still put a salary figure in a job change",
                {"as": "carol@company.com (manager)", "POST": "/job-changes",
                 "json": {"employee_id": e, "kind": "promotion", "after": {"designation": "Senior Production Supervisor",
                                                                           "grade_id": s2["id"], "monthly_salary": 50000}}},
                {"status": 201, "id": r["id"], "changes_shown_to_her": [(c["field"], c["after_text"]) for c in r["changes"]]},
                "design question: either 403 for pay fields from someone without pay access (pay is proposed by pay "
                "HR, as the pay-revision cycle does with %), or let the manager see the pay they are proposing; today "
                "she sets a number blind and sees it masked as dots")
            hr("POST", f"/job-changes/{r['id']}/cancel")
        jc = call("P1002", "POST", "/job-changes", json={
            "employee_id": e, "kind": "promotion", "effective_date": PROMO_EFF,
            "after": {"designation": "Senior Production Supervisor", "grade_id": s2["id"]},
            "reason": "Agreed in the October plant review: leads A shift, trains the B / C supervisors and owns "
                      "the line-1 OEE project. Promotion from 1 Nov as discussed with him."})
        log.append(f"Carol proposed promotion {jc['id']}")
    pc = _find(e, "pay_change", PROMO_EFF)
    if pc is None:
        out = pay("POST", f"/salary/employees/{e}/ctc", json={
            "ctc_annual": 660000, "effective_date": PROMO_EFF,
            "reason": "Promotion to Senior Production Supervisor (S2): CTC 5.4 L -> 6.6 L"})
        pc = hr("GET", f"/job-changes/{out['job_change_id']}")
        log.append(f"Anusha proposed the new CTC 6.6 L (gross {out['monthly_gross']})")
    for c in (jc, pc):
        if c["status"] == "pending":
            hr("POST", f"/job-changes/{c['id']}/approve")
    jc, pc = hr("GET", f"/job-changes/{jc['id']}"), hr("GET", f"/job-changes/{pc['id']}")
    emp = hr("GET", f"/employees/{e}")
    sal = pay("GET", f"/salary/employees/{e}")
    files, texts = [], {}
    for t in ("promotion_letter", "salary_revision_letter"):
        p, txt = _letter(e, t, "letters", f"{VIJAY}_{t}_2026-11.pdf")
        if p:
            files.append(p)
            texts[t] = txt
    mine = call(VIJAY, "GET", f"/job-changes/employee/{e}")
    keep("promotion", {"promotion": jc["id"], "pay_change": pc["id"], "arrears": pc.get("arrears"),
                       "arrears_total": pc.get("arrears_total"), "log": log})
    good = (jc["status"] == "applied" and pc["status"] == "applied" and emp.get("designation") == "Senior Production Supervisor"
            and (pc.get("arrears_total") or 0) > 0)
    lt = texts.get("promotion_letter", "")
    st = texts.get("salary_revision_letter", "")
    if "Carol Singh" in st.split("Yours sincerely")[-1]:
        bug(STAGE, "Salary revision and promotion letters are signed by the line manager, not HR",
            {"POST": f"/job-changes/{pc['id']}/approve (by the HR Head)", "letter": "salary_revision_letter",
             "employee": VIJAY},
            {"signature_block": st.split("Yours sincerely")[-1].strip()[-120:]},
            "pay letters are signed by HR / the authorised signatory (job_changes.make_letter says 'signed by HR'); "
            "the line manager can't even see pay in the app but is the signatory on the pay letter")
    mine = {"events": len(mine.get("events") or [])} if isinstance(mine, dict) else mine
    record(STAGE, "promotion with a grade and pay change (from 1 Nov, arrears)", good,
           f"{VIJAY} {emp['name']}: {'; '.join(log)}; promotion {jc['status']} ({jc['changes']}), pay change "
           f"{pc['status']} ({[(c['before_text'], c['after_text']) for c in pc['changes']]}); now {emp.get('designation')}, "
           f"gross {sal.get('monthly_salary')}, S2 band {sal.get('band')}; November arrears "
           f"{pc.get('arrears_total')} {pc.get('arrears')} (paid with the next regular payroll); letters "
           f"{[p.name for p in files]}, promotion letter says S2/Senior: {'Senior Production Supervisor' in lt}, "
           f"date 01 November 2026: {'01 November 2026' in lt}; pay letter shows Rs. 50,677.25: {'50,677.25' in st}; "
           f"Vijay sees {mine.get('events')} history events", files)


@safe("rejected job change (manager proposal sent back)")
def rejected_change():
    e = EMP["P1014"]
    jc = _find(e, "promotion", "2026-12-15")
    if jc is None:
        jc = call("P1007", "POST", "/job-changes", json={
            "employee_id": e, "kind": "promotion", "effective_date": "2026-12-15",
            "after": {"designation": "VMC Setter"},
            "reason": "Mahesh sets the VMC himself on most night changeovers; make it official."})
    if jc["status"] == "pending":
        hr("POST", f"/job-changes/{jc['id']}/reject", json={
            "reason": "No setter position on B shift until the second VMC arrives in March. Propose again then, "
                      "with the setter skill test done."})
    jc = hr("GET", f"/job-changes/{jc['id']}")
    seen = call("P1007", "GET", "/job-changes", params={"status": "all"})
    mine = next((c for c in seen if c["id"] == jc["id"]), {})
    record(STAGE, "rejected job change (manager proposal sent back)", jc["status"] == "rejected",
           f"Anil Pawar proposed Mahesh Waghmare as VMC Setter from 15 Dec; HR {jc['status']}: {jc.get('reject_reason')}; "
           f"Anil sees it as {mine.get('status')}")


@safe("transfer Pune -> Hyderabad (shift, factory rules, site)")
def transfer():
    e = EMP[BALAJI]
    log = list(kept("transfer", {}).get("log") or [])
    before = {"emp": hr("GET", f"/employees/{e}"), "shift": hr("GET", f"/shifts/employee/{e}")}
    jc = _find(e, "transfer", TRANSFER_EFF)
    if jc is None:
        jc = call("P1009", "POST", "/job-changes", json={
            "employee_id": e, "kind": "transfer", "effective_date": TRANSFER_EFF,
            "after": {"location_id": state["sites"]["hyd"], "division_id": state["divisions"]["Corporate"],
                      "department": "HR & Admin", "designation": "Facilities Technician (Electrical)",
                      "reporting_manager_id": EMP["H2001"]},
            "reason": "Hyderabad office needs an electrician for the UPS / DG set and the 2nd-floor fit-out; Balaji "
                      "asked to move (family in Hyderabad). Pune covers with Tukaram and the AMC vendor."})
        log.append(f"Prakash proposed transfer {jc['id']}")
    if jc["status"] == "pending":
        hr("POST", f"/job-changes/{jc['id']}/approve")
        log.append("HR approved")
    jc = hr("GET", f"/job-changes/{jc['id']}")
    after = {"emp": hr("GET", f"/employees/{e}"), "shift": hr("GET", f"/shifts/employee/{e}")}
    locs = {x["id"]: x for x in hr("GET", "/locations")}
    site = locs.get(after["emp"].get("location_id"), {})
    findings = list(kept("transfer", {}).get("findings") or [])
    if after["shift"].get("name") == before["shift"].get("name") and after["shift"].get("name") != "General (Shreeji India)":
        findings.append(f"shift stayed '{after['shift'].get('name')}' ({after['shift'].get('start')}-"
                        f"{after['shift'].get('end')}) after the move")
        bug(STAGE, "A transfer to another site leaves the old site's shift (no prompt, no warning)",
            {"POST": f"/job-changes/{jc['id']}/approve", "transfer": "Pune Plant -> Hyderabad Office",
             "employee": BALAJI},
            {"shift_after": {k: after["shift"].get(k) for k in ("name", "start", "end", "assignment")}},
            "the transfer form asks for (or defaults to) the new site's shift from the transfer date, or at least "
            "warns that the person is still rostered on the Pune A shift (06:00) at an office that works 09:00-18:00")
        gen = state["shifts"]["General (Shreeji India)"]
        hr("POST", "/shifts/assign", json={"shift_id": gen, "employee_ids": [e], "start_date": TRANSFER_EFF})
        after["shift"] = hr("GET", f"/shifts/employee/{e}")
        log.append(f"HR put him on {after['shift'].get('name')} from {TRANSFER_EFF}")
    sal = pay("GET", f"/salary/employees/{e}")
    pt = (sal.get("take_home") or {}).get("pt")
    keep("transfer", {"job_change": jc["id"], "log": log, "findings": findings, "site": site.get("name"),
                      "factory": site.get("is_factory"), "state": site.get("state"), "pt": pt})
    good = (jc["status"] == "applied" and after["emp"].get("location_id") == state["sites"]["hyd"]
            and site.get("is_factory") is False)
    record(STAGE, "transfer Pune -> Hyderabad (shift, factory rules, site)", good,
           f"{BALAJI} {after['emp']['name']}: {'; '.join(log)}; job change {jc['status']}; now site {site.get('name')} "
           f"(factory rules {'apply' if site.get('is_factory') else 'no longer apply'}, state {site.get('state')}, PT a "
           f"month {pt}), division {after['emp'].get('division_id')}, department {after['emp'].get('department')}, "
           f"designation {after['emp'].get('designation')}, manager {after['emp'].get('reporting_manager_id')}; shift "
           f"before {before['shift'].get('name')} -> now {after['shift'].get('name')}; findings: {findings or 'none'}")


PROBATION = {"H2013": ("H2012", "confirm", "Experienced CAD engineer (6 years at a tier-1 supplier); the bracket "
                                           "redesign he did in November cut 0.4 kg a part. Confirm early."),
             "P1031": ("P1005", None, None), "P1032": ("P1008", None, None)}
CHECKIN = {"H2013": ({"attendance": 5, "skill": 5, "safety": 4, "behaviour": 5}, "Settled in fast; owns the bracket CAD."),
           "P1031": ({"attendance": 3, "skill": 3, "safety": 4, "behaviour": 4},
                     "Learning dispatch documents; two late days. Pair with Shankar for e-way bills."),
           "P1032": ({"attendance": 2, "skill": 3, "safety": 3, "behaviour": 3},
                     "Absent without information since 25 Nov; see the absconding check.")}


@safe("probation: recent joiners put on probation, check-ins, a confirmation")
def probation():
    log = list(kept("probation", {}).get("log") or [])
    listed = hr("GET", "/probation", params={"view": "all"})
    due = [x for x in listed["items"] if x.get("probation_end") and x["probation_end"] <= "2026-12-31"]
    if not any(x.startswith("on probation before") for x in log):
        log.append(f"on probation before: {listed['counts'].get('all')} (due by 31 Dec: {len(due)})")
    for code in PROBATION:
        v = hr("GET", f"/probation/employees/{EMP[code]}")
        if v.get("status") == "confirmed" and not v.get("decisions"):
            ok, r = htry("POST", f"/probation/employees/{EMP[code]}/start", json={})
            log.append(f"{code} put on probation from joining: {r.get('probation_end') if ok else err(r)}")
    people(fresh=True)
    for code, (mgr, outcome, reason) in PROBATION.items():
        v = hr("GET", f"/probation/employees/{EMP[code]}")
        reviews = v.get("reviews") or []
        for rv in [x for x in reviews if x.get("kind") == "checkin" and x.get("status") == "open"
                   and x.get("due_date") <= TODAY.isoformat()]:
            ratings, comment = CHECKIN[code]
            ok, r = tcall(mgr, "POST", f"/probation/reviews/{rv['id']}/submit", json={"ratings": ratings, "comment": comment})
            log.append(f"{code} day-{rv.get('day_no')} check-in by {mgr}: {'done' if ok else err(r)}")
        dec = next((x for x in reviews if x.get("kind") == "decision" and x.get("status") == "open"), None)
        if outcome and dec:
            ok, r = tcall(mgr, "POST", f"/probation/reviews/{dec['id']}/recommend", json={"outcome": outcome,
                                                                                         "reason": reason})
            log.append(f"{code} {mgr} recommends {outcome}: {'sent to HR' if ok else err(r)}")
            if ok and r.get("status") == "pending_hr":
                hr("POST", f"/probation/decisions/{r['id']}/approve", json={"note": "Confirmed early on the manager's "
                                                                                    "recommendation."})
                log.append(f"{code} confirmation approved by HR")
    files = []
    p, txt = _letter(EMP["H2013"], "confirmation_letter", "letters", "H2013_confirmation_letter.pdf", as_code="H2013")
    if p is None:
        docs = hr("GET", "/documents", params={"employee_id": EMP["H2013"]}).get("documents") or []
        cand = [d for d in docs if "confirm" in (d.get("document_type") or "")]
        log.append(f"confirmation letter types found: {[d.get('document_type') for d in cand] or 'none'}")
    else:
        files.append(p)
    after = hr("GET", "/probation", params={"view": "all"})
    st = {c: people(fresh=True)[EMP[c]].get("employment_status") for c in PROBATION}
    keep("probation", {"log": log, "status": st, "counts": after["counts"]})
    record(STAGE, "probation: recent joiners put on probation, check-ins, a confirmation", st.get("H2013") == "confirmed",
           f"nobody was on probation (the import marked everyone confirmed), so nobody was due; HR put the 3 joiners of "
           f"Oct-Nov on probation from their joining day; {'; '.join(log)}; status now {st}; letter "
           f"{[x.name for x in files]} names him: {'Naveen Kumar' in (txt or '')}", files)


INTERN = "P1034"                     # Omkar Joshi, graduate engineer trainee since 1 Jul


@safe("intern converted to a job offer")
def intern():
    e = EMP[INTERN]
    log = list(kept("intern", {}).get("log") or [])
    i = next((x for x in hr("GET", "/internships", params={"status": "all"}) if x["employee"]["id"] == e), None)
    if i is not None:
        i = hr("GET", f"/internships/{i['id']}")
    if i is None:
        i = hr("POST", "/internships", json={
            "employee_id": e, "track": "intern", "start_date": "2026-07-01", "end_date": "2026-12-31",
            "mentor_id": EMP["P1002"], "stipend": 15000,
            "college": {"name": "College of Engineering Pune (COEP)", "course": "B.Tech Mechanical 2026"},
            "note": "Graduate engineer trainee, 6 months, production engineering."})
        log.append(f"internship {i['id']} recorded (1 Jul - 31 Dec)")
    if not i.get("converted_candidate_id"):
        out = hr("POST", f"/internships/{i['id']}/convert", json={
            "joining_date": "2027-01-01", "designation": "Graduate Engineer - Production",
            "department": "Production", "employment_type": "full_time"})
        log.append(f"converted: joiner {out['candidate_id']}")
        i = hr("GET", f"/internships/{i['id']}")
    cid = i["converted_candidate_id"]
    structures = state["structures"]
    c = hr("GET", f"/candidates/{cid}")
    if c.get("ctc_annual") != 420000:                       # (sending the terms again withdraws a sent offer)
        ok, r = htry("PUT", f"/candidates/{cid}", json={
            "pay_basis": "monthly", "salary_structure_id": structures["Staff (Basic 50 %, HRA, Special)"],
            "ctc_annual": 420000, "shift_id": state["shifts"]["General (Shreeji India)"]})
        log.append(f"offer terms CTC 4.2 L on the staff structure: {'saved' if ok else err(r)}")
        c = hr("GET", f"/candidates/{cid}")
    offers = [x for x in c.get("offers") or [] if x["status"] not in ("withdrawn", "expired", "declined")]
    o = offers[-1] if offers else None
    if o is None:
        ok, o = htry("POST", f"/candidates/{cid}/offer", json={
            "note": "Welcome to the Production team from 1 January 2027. Probation 3 months (your internship counts).",
            "expires_in_days": 10})
        o = o if ok else None
        log.append(f"offer made: {o and o.get('id')}" if ok else f"offer refused {err(o)}")
    files = []
    if o:
        pv = hr("GET", f"/offers/{o['id']}/preview")
        p = folder("letters") / f"{INTERN}_job_offer_preview.html"
        p.write_text(pv["html"], encoding="utf-8")
        files.append(p)
        ok_pdf, rp = htry("GET", f"/offers/{o['id']}/pdf", raw=True)
        if ok_pdf:
            files.append(save(rp, "letters", f"{INTERN}_job_offer.pdf"))
        if o.get("status") == "draft":
            ok, s = htry("POST", f"/offers/{o['id']}/send")
            log.append(f"offer sent: {s.get('message') if ok else err(s)}")
        html = pv["html"]
        log.append(f"offer names him: {'Omkar Joshi' in html}; mentions 01 Jan 2027: "
                   f"{'2027' in html}; CTC 4,20,000 shown: {'4,20,000' in html or '420,000' in html or '420000' in html}")
    c = hr("GET", f"/candidates/{cid}")
    keep("intern", {"internship": i["id"], "candidate": cid, "offer": o and o.get("id"), "log": log})
    set_pending(intern_offer={"candidate": cid, "offer": o and o.get("id"), "who": "P1034 Omkar Joshi",
                              "act": "Omkar accepts the offer from the link sent to his phone (test messaging); on "
                                     "1 Jan 2027 Day 1 converts the internship"})
    record(STAGE, "intern converted to a job offer", bool(o),
           f"{INTERN} Omkar Joshi (GET since 1 Jul; no internship record existed): {'; '.join(log)}; joiner {cid} "
           f"status {c.get('status')}", files)


# ─────────────────────────────────────────────────────────────── 3. statutory bonus as an off-cycle run

BONUS_PCT = 12.0
BONUS_LABEL = "Statutory bonus FY 2026-27 (12 %, Oct-Nov wages)"
BONUS_CHECK = ("P1012", "P1015", "H2006")      # a daily-rated, a factory-structure and an office staff member


def _bonus_expected(code: str, pct: float, row: dict) -> dict:
    e = people()[EMP[code]]
    recs = [r for r in pay("GET", f"/payroll/{EMP[code]}") if r["status"] == "final" and r.get("run_kind", "regular") == "regular"
            and (r["year"], r["month"]) >= (2026, 4)]
    site = {1: "Maharashtra", 2: "Telangana"}.get(e.get("location_id"))
    mw = [m for m in hr("GET", "/compliance/minimum-wages")["rows"]
          if m["state"] == site and m["skill_grade"] == e.get("skill_grade") and m["effective_from"] <= "2027-03-31"]
    mw = max(mw, key=lambda m: m["effective_from"]) if mw else None
    mw_month = (mw["monthly"] or (mw["daily"] or 0) * 26) if mw else 0
    ceiling = max(7000.0, mw_month)
    wages = 0.0
    for r in recs:
        w = float(r.get("basic_salary") or 0) + sum(float(i.get("amount") or 0) for i in (r.get("earning_items") or [])
                                                     if i.get("wage"))
        share = float(r.get("paid_days") or 0) / r["days_in_month"] if r.get("days_in_month") else 1.0
        wages += min(w, ceiling * share)
    bonus = round(max(wages * pct / 100, 100.0), 2) if row["eligible"] and wages > 0 else 0.0
    return {"months": [(r["year"], r["month"]) for r in recs], "ceiling": ceiling, "min_wage": mw and (mw["state"], mw["skill_grade"],
            mw["monthly"] or mw["daily"]), "wages": round(wages, 2), "bonus": bonus}


@safe("statutory bonus: off-cycle run computed, checked by hand, finalised")
def bonus():
    log, files = list(kept("bonus", {}).get("log") or []), []
    for bad in (5, 25):                                       # the Act's 8.33 % - 20 %
        if any(x.startswith(f"bonus % {bad}:") for x in log):
            continue
        ok, r = htry("PUT", f"/org/entities/{state['entities']['india']}", json={"rules": {"bonus_percent": bad}})
        log.append(f"bonus % {bad}: {'ACCEPTED' if ok else 'refused ' + str(err(r)['status'])}")
        if ok:
            bug(STAGE, f"Bonus % {bad} accepted (Payment of Bonus Act: 8.33-20 %)",
                {"PUT": "/org/entities/1", "json": {"rules": {"bonus_percent": bad}}}, r, "422")
    hr("PUT", f"/org/entities/{state['entities']['india']}", json={"rules": {"bonus_percent": BONUS_PCT}})
    if not any(x.startswith("Shreeji India declared") for x in log):
        log.append(f"Shreeji India declared {BONUS_PCT:g} % (board, 28 Nov)")
    rep = pay("GET", "/compliance/bonus", params={"fy": 2026})
    files.append(save(pay("GET", "/compliance/bonus.xlsx", params={"fy": 2026}, raw=True), "payroll",
                      "statutory_bonus_FY2026-27_before_run.xlsx"))
    rows = {CODE.get(r["employee_id"]): r for r in rep["rows"]}
    if not kept("bonus", {}).get("report_before_revision"):
        keep("bonus", {"report_before_revision": {c: (r["eligible"], r["monthly_salary"], r["bonus"])
                                                  for c, r in rows.items()}})
    india = {c for c, r in rows.items() if c and people()[EMP[c]].get("entity_id") == state["entities"]["india"]}
    interns = [c for c in rows if c and people()[EMP[c]].get("employment_type") == "intern" and rows[c]["eligible"]]
    if interns:
        bug(STAGE, "Statutory bonus report marks interns and apprentices eligible (monthly salary shown as 0)",
            {"GET": "/compliance/bonus?fy=2026"},
            {c: {k: rows[c][k] for k in ("name", "monthly_salary", "eligible", "bonus")} for c in interns},
            "apprentices (Apprentices Act) and stipend trainees are not 'employees' under the Payment of Bonus Act "
            "(s. 2(13)): leave them out, or at least read their stipend instead of 0 for the 21,000 test")
    pay_rows = [(c, r) for c, r in rows.items() if c in india and r["eligible"] and r["bonus"] > 0 and c not in interns]
    run = next((x for x in pay("GET", "/payroll/off-cycle") if x["label"] == BONUS_LABEL), None)
    if run is None:
        run = pay("POST", "/payroll/off-cycle", json={
            "kind": "bonus", "label": BONUS_LABEL, "pay_date": "2026-12-05", "entity_id": state["entities"]["india"],
            "notes": "Declared at 12 % by the board on 28 Nov. Oct-Nov wages on this payroll; Apr-Sep was paid "
                     "with the legacy payroll on 30 Oct. Interns / apprentices and agency staff not covered."})
        log.append(f"run {run['id']} created by Anusha")
    run = pay("GET", f"/payroll/off-cycle/{run['id']}")
    if run["status"] == "draft" and not run["lines"]:
        out = pay("POST", f"/payroll/off-cycle/{run['id']}/people", json={"people": [
            {"employee_id": EMP[c], "amount": r["bonus"], "label": "Statutory bonus 12 %"} for c, r in pay_rows]})
        log.append(f"{out['added']} people added, errors {out['errors']}")
    if run["status"] == "draft":
        run = pay("POST", f"/payroll/off-cycle/{run['id']}/compute")
    lines = {CODE.get(x["employee_id"]): x for x in run["lines"]}
    checks, esi_on = list(kept("bonus", {}).get("checks") or []), []
    for code in BONUS_CHECK if not (run["status"] == "final" and checks) else ():   # checked when it was computed
        exp = _bonus_expected(code, BONUS_PCT, rows[code])
        ln = lines.get(code) or {}
        net = round(float(ln.get("gross") or 0) - float(ln.get("employee_pf") or 0) - float(ln.get("esi") or 0)
                    - float(ln.get("tds") or 0), 2)
        checks.append({"code": code, "name": rows[code]["name"], "hand": exp, "app_bonus": rows[code]["bonus"],
                       "app_wages": rows[code]["bonus_wages"], "line": {k: ln.get(k) for k in ("gross", "employee_pf",
                                                                                               "esi", "tds", "net")},
                       "match": abs(exp["bonus"] - rows[code]["bonus"]) < 0.02 and abs(net - float(ln.get("net") or 0)) < 0.02})
    daily = checks[0]                                         # Ramesh: paid by the day, weekly offs unpaid
    recs = [r for r in pay("GET", f"/payroll/{EMP['P1012']}") if r["status"] == "final" and r.get("run_kind") == "regular"]
    full = sum(min(float(r["basic_salary"] or 0), daily["hand"]["ceiling"] * min(1.0, float(r["paid_days"] or 0) / 26))
               for r in recs)
    if full - daily["app_wages"] > 1:
        bug(STAGE, "Bonus wage ceiling cut by calendar days for daily-rated workers (weekly offs counted as absence)",
            {"GET": "/compliance/bonus?fy=2026", "employee": "P1012 Ramesh Bhosale (daily, Rs 780)"},
            {"records": [(r["year"], r["month"], r["basic_salary"], r["paid_days"], r["days_in_month"]) for r in recs],
             "ceiling_a_month": daily["hand"]["ceiling"], "app_bonus_wages": daily["app_wages"],
             "with_a_26_day_month": round(full, 2),
             "bonus_short_at_12pct": round((full - daily["app_wages"]) * BONUS_PCT / 100, 2)},
            "the Act caps the wages at the minimum wage a month (s. 12); a daily-rated worker who worked every "
            "working day (paid 24 of 27 working days, weekly offs unpaid) should be capped at about a full month, "
            "not 24/31 of it: prorate by working days (26), as the minimum wage a month is")
    for c, ln in lines.items():
        if float(ln.get("esi") or 0) > 0:
            esi_on.append((c, ln["gross"], ln["esi"]))
    if esi_on:
        bug(STAGE, "Off-cycle statutory bonus is charged ESI (0.75 %)",
            {"POST": f"/payroll/off-cycle/{run['id']}/compute", "kind": "bonus", "label": BONUS_LABEL},
            {"lines_with_esi": esi_on[:6], "count": len(esi_on)},
            "an annual / statutory bonus is not ESI wages (ESI Act s. 2(22): only additional pay at intervals of two "
            "months or less); a bonus run needs a 'statutory / annual bonus' choice that leaves ESI out (a monthly "
            "incentive keeps it)")
    if run["status"] == "draft":
        run = pay("POST", f"/payroll/off-cycle/{run['id']}/finalise")
        log.append(f"finalised: {run['totals']}")
    files.append(save(pay("GET", f"/payroll/off-cycle/{run['id']}.xlsx", raw=True), "payroll",
                      f"offcycle_{run['id']}_statutory_bonus.xlsx"))
    rb = pay("GET", f"/payroll/off-cycle/{run['id']}/bank.csv", raw=True)
    files.append(save(rb, "payroll", f"offcycle_{run['id']}_statutory_bonus_NEFT.csv"))
    bank_lines = rb.text.strip().splitlines()[1:]
    keep("bonus", {"run": run["id"], "status": run["status"], "totals": run["totals"], "checks": checks, "log": log,
                   "esi_on": len(esi_on), "bank_rows": len(bank_lines)})
    set_pending(bonus_run={"offcycle": run["id"], "label": BONUS_LABEL, "net": run["totals"]["net"],
                           "act": "pay it with a payment batch (2-step code in the browser) on or before 5 Dec"})
    record(STAGE, "statutory bonus: off-cycle run computed, checked by hand, finalised",
           run["status"] == "final" and all(c["match"] for c in checks),
           f"{'; '.join(log)}; report FY 2026-27: {sum(1 for r in rep['rows'] if r['eligible'])} eligible of "
           f"{len(rep['rows'])} (21,000 test on Basic + DA; wages capped at max(7,000, minimum wage)); run {run['id']} "
           f"{run['status']} {run['totals']}; hand checks {checks}; ESI charged on {len(esi_on)} lines; bank file "
           f"{len(bank_lines)} rows", files)


# ─────────────────────────────────────────────────────────────── 1. the pay revision cycle

REV_NAME = "Annual increment 2026-27 - Pune Plant & Hyderabad Office"
MATRIX = {"1": {"below_mid": 0, "at_or_above_mid": 0}, "2": {"below_mid": 3, "at_or_above_mid": 2},
          "3": {"below_mid": 8, "at_or_above_mid": 6}, "4": {"below_mid": 11, "at_or_above_mid": 9},
          "5": {"below_mid": 15, "at_or_above_mid": 12}}
# code: (proposer: "mgr" = the reporting manager, "HR" = the HR Head; "rate" / "pct" / "guide"; value; comment; extra)
PROPOSALS = {
    "P1012": ("mgr", "rate", 840, "Skilled CNC operator, 7 years: up to the Chakan CNC median", {}),
    "P1013": ("mgr", "pct", 8, "Steady output on the Ace bracket cell", {}),
    "P1015": ("mgr", "pct", 7, "Good on die changes; one quality escape in August", {}),
    "P1019": ("mgr", "pct", 12, "Sets lines 1 and 2 on his own: Senior CNC Setter",
              {"new_designation": "Senior CNC Setter"}),
    "P1022": ("mgr", "rate", 700, "Trained on the torque station; moves to the skilled assembly rate", {}),
    "P1014": ("mgr", "rate", 815, "Covers VMC setting on nights", {}),
    "P1016": ("mgr", "rate", 870, "No weld rejects since July", {}),
    "P1020": ("mgr", "pct", 0, "Nine days absent without leave in Oct-Nov", {}),
    "P1023": ("mgr", "rate", 690, "Doing well on line 3 after a year", {}),
    "P1017": ("mgr", "rate", 895, "Only TIG welder for the stainless line; hard to replace", {}),
    "P1018": ("mgr", "rate", 735, "Reliable on nights", {}),
    "P1021": ("mgr", "rate", 745, "Learning the cylindrical grinder too", {}),
    "P1006": ("mgr", "pct", 0, "Promoted from 1 Nov with a new CTC: nothing more this cycle", {}),
    "P1007": ("mgr", "pct", 7, "B-shift OEE up 4 points", {}),
    "P1008": ("mgr", "pct", 6, "Night-shift absenteeism still high", {}),
    "P1010": ("mgr", "guide", None, "Meets expectations: the matrix figure", {}),
    "P1033": ("mgr", "pct", 10, "Led the MRP roll-out", {}),
    "P1024": ("mgr", "guide", None, "Outstanding after calibration", {}),
    "P1025": ("mgr", "guide", None, "Meets expectations", {}),
    "P1026": ("mgr", "guide", None, "Calibrated to meets; strong CMM skills", {}),
    "P1009": ("mgr", "pct", 8, "Breakdown hours down 18 %", {}),
    "P1028": ("mgr", "rate", 850, "Took over the compressor room", {}),
    "P1029": ("mgr", "pct", 6, "Stock accuracy 98.7 %", {}),
    "P1030": ("mgr", "rate", 750, "Licence renewed; no incidents", {}),
    "P1002": ("mgr", "pct", 9, "Plant output up 11 % with the same headcount", {}),
    "P1003": ("mgr", "pct", 8, "Kept the press line running through the monsoon", {}),
    "P1004": ("mgr", "guide", None, "Exceeds expectations: IATF audit and PPM", {}),
    "P1005": ("mgr", "pct", 7, "Dispatch on time 97 %", {}),
    "P1027": ("HR", "pct", 8, "Moved to Hyderabad facilities on 1 Dec", {}),
    "P1001": ("HR", "pct", 10, "Board-approved for the Plant Head", {}),
    "H2002": ("HR", "pct", 8, "Board-approved", {}),
    "H2007": ("HR", "pct", 7, "Board-approved", {}),
    "H2009": ("HR", "pct", 9, "Board-approved: sales up 14 %", {}),
    "H2012": ("HR", "pct", 8, "Board-approved", {}),
    "H2006": ("HR", "pct", 10, "Ran the October payroll go-live", {}),
    "H2003": ("mgr", "pct", 8, "Closed the half-year books on time", {}),
    "H2004": ("mgr", "pct", 9, "Below the market for the role", {}),
    "H2005": ("mgr", "pct", 9, "New payroll and statutory filings with no penalty", {}),
    "H2008": ("mgr", "pct", 8, "Laptop refresh for 40 people", {}),
    "H2010": ("mgr", "pct", 7, "Met 92 % of target", {}),
    "H2011": ("mgr", "pct", 12, "Grew the Tata account 30 %", {}),
}
SEND_BACK = {"P1020": ("HR: 0 % needs the attendance warning on file - there is none. Propose at least 4 % and issue "
                       "the warning letter.", ("mgr", "pct", 4, "Agreed with HR: 4 %; attendance warning issued 1 Dec", {})),
             "H2011": ("HR: 12 % is over the 9 % cap for unrated staff. Use 9 % and a one-time bonus if you want to "
                       "reward the Tata account.", ("mgr", "pct", 9, "9 % plus a one-time bonus for the Tata account",
                                                    {"bonus": 15000, "bonus_month": "2026-12"}))}


def _rev() -> dict | None:
    return next((r for r in hr("GET", "/pay-revisions") if r["name"] == REV_NAME), None)


def _propose(rid: int, ln: dict, plan: tuple, as_code: str | None) -> tuple[bool, object]:
    who_, kind, val, comment, extra = plan
    body = {"comment": comment, **extra}
    if kind == "rate":
        body["new_pay"] = val
    elif kind == "pct":
        body["proposed_pct"] = val
    else:
        body["proposed_pct"] = ln.get("suggested_pct") if ln.get("suggested_pct") is not None else 6
    if as_code:
        return tcall(as_code, "PUT", f"/pay-revisions/{rid}/lines/{ln['id']}", json=body)
    return htry("PUT", f"/pay-revisions/{rid}/lines/{ln['id']}", json=body)


def _lines(rid: int, as_code: str | None = None) -> dict[str, dict]:
    v = call(as_code, "GET", f"/pay-revisions/{rid}") if as_code else hr("GET", f"/pay-revisions/{rid}")
    return {ln["employee"]["employee_code"]: ln for ln in v.get("lines") or []}


@safe("pay revision cycle (1 Dec 2026): proposals, send-backs, approval")
def pay_revision():
    log = list(kept("revision", {}).get("log") or [])
    review = kept("review", {}).get("cycle_id")
    rev = _rev()
    if rev is None:
        rev = hr("POST", "/pay-revisions", json={
            "name": REV_NAME, "entity_id": state["entities"]["india"], "effective_date": "2026-12-01",
            "budget_kind": "percent", "budget_value": 8.0,
            "filters": {"location_ids": [state["sites"]["pune"], state["sites"]["hyd"]], "joined_before": "2026-10-01"},
            "exclude_notice": True, "review_cycle_id": review, "matrix": MATRIX})
        log.append(f"revision {rev['id']} drafted: {rev['summary']['people']} people, budget 8 %")
    rid = rev["id"]
    keep("revision", {"id": rid, "log": log})
    if rev["status"] == "draft":
        rev = hr("POST", f"/pay-revisions/{rid}/open")
        log.append("opened to managers")
    lines = _lines(rid)
    keep("revision", {"people": sorted(lines), "rated": {c: (ln["rating"], ln["suggested_pct"], (ln.get("market") or {})
                                                              .get("position_text")) for c, ln in lines.items()
                                                          if ln.get("rating")}})
    excluded = [c for c in ("P1011", "P1031", "P1032", "H2013", "P1034", "P1035", "H2014", "P1036", "P1038")
                if c in lines]
    if rev["status"] == "open":
        fails = []
        for code, plan in PROPOSALS.items():
            ln = lines.get(code)
            if ln is None or ln.get("proposed_at"):
                continue
            mgr = manager_code(code) if plan[0] == "mgr" else None
            ok, r = _propose(rid, ln, plan, mgr if mgr and mgr != "H2001" else None)
            if not ok:
                fails.append((code, mgr, err(r)))
        ln = lines.get("H2001")                              # the HR Head's own line: someone else notes it
        if ln and not ln.get("comment"):
            ptry("PUT", f"/pay-revisions/{rid}/lines/{ln['id']}", json={
                "comment": "HR Head: decided by the board with the CXO review in January"})
        log.append(f"managers / HR proposed; failures {fails or 'none'}")
        for f in fails:
            bug(STAGE, f"Manager can't propose a pay revision line ({f[0]})", {"as": f[1], "PUT": "/pay-revisions/../lines/.."},
                f[2], "the reporting manager proposes for a direct report while the cycle is open")
        hr("POST", f"/pay-revisions/{rid}/review")
        log.append("sent to HR review")
        lines = _lines(rid)
        for code, (note, _) in SEND_BACK.items():              # HR's notes on two lines, then back to managers
            if code in lines:
                htry("PUT", f"/pay-revisions/{rid}/lines/{lines[code]['id']}", json={"comment": note})
        hr("POST", f"/pay-revisions/{rid}/back")
        log.append(f"HR sent it back for {list(SEND_BACK)}")
        rev = hr("GET", f"/pay-revisions/{rid}")
    if rev["status"] == "open":
        lines = _lines(rid)
        for code, (_, plan) in SEND_BACK.items():
            ok, r = _propose(rid, lines[code], plan, manager_code(code))
            log.append(f"{code} revised by {manager_code(code)}: {plan[2]} %{' + bonus' if plan[4] else ''}"
                       f"{'' if ok else ' FAILED ' + str(err(r))}")
        hr("POST", f"/pay-revisions/{rid}/review")
        rev = hr("GET", f"/pay-revisions/{rid}")
    files = [save(hr("GET", f"/pay-revisions/{rid}/export", raw=True), "payroll", "pay_revision_worksheet.xlsx")]
    if rev["status"] == "review":
        bonus_before = {CODE.get(r["employee_id"]): r["eligible"] for r in pay("GET", "/compliance/bonus",
                                                                                params={"fy": 2026})["rows"]}
        keep("revision", {"bonus_eligible_before": bonus_before, "summary_at_approval": rev["summary"]})
        ok, r = htry("POST", f"/pay-revisions/{rid}/approve")
        if not ok:
            bug(STAGE, "Pay revision can't be approved", {"POST": f"/pay-revisions/{rid}/approve"}, err(r),
                "HR approves the reviewed revision")
            raise r
        log.append(f"approved by the HR Head: {r['status']}")
        rev = r
    rev = hr("GET", f"/pay-revisions/{rid}")
    lines = _lines(rid)
    keep("revision", {"log": log, "status": rev["status"], "summary": rev["summary"]})
    # the new pay in force from 1 Dec: records, structures, letters, arrears
    checks, files2, texts = [], [], {}
    for code in ("P1012", "P1010", "P1019", "H2005", "H2011", "P1024"):
        ln = lines.get(code)
        if not ln:
            continue
        e = hr("GET", f"/employees/{EMP[code]}")
        now = e.get("pay_rate") if ln["pay_basis"] == "daily" else e.get("monthly_salary")
        jc = hr("GET", f"/job-changes/{ln['job_change_id']}") if ln.get("job_change_id") else {}
        sal = pay("GET", f"/salary/employees/{EMP[code]}")
        gross = (sal.get("breakup") or {}).get("gross")
        t = "promotion_letter" if ln.get("new_designation") else "salary_revision_letter"
        p, txt = _letter(EMP[code], t, "letters", f"{code}_{t}_2026-12.pdf", as_code=code)
        if p:
            files2.append(p)
            texts[code] = txt
        amount = f"{float(ln['new_pay']):,.2f}" if ln.get("new_pay") is not None else "?"
        checks.append({"code": code, "new_pay": ln.get("new_pay"), "record_now": now, "gross_now": gross,
                       "jc": (jc.get("kind"), jc.get("status"), jc.get("effective_date"), jc.get("arrears_total")),
                       "letter": p.name if p else None, "letter_amount": amount in (txt or ""),
                       "letter_date": "01 December 2026" in (txt or ""), "employee_downloaded": bool(p),
                       "applied": jc.get("status") == "applied" and abs(float(now or 0) - float(ln.get("new_pay") or 0)) < 0.01})
    bonus_after = {CODE.get(r["employee_id"]): r["eligible"] for r in pay("GET", "/compliance/bonus",
                                                                           params={"fy": 2026})["rows"]}
    before = kept("revision", {}).get("bonus_eligible_before") or {}
    dropped = [c for c, v in before.items() if v and not bonus_after.get(c)]
    if dropped:
        bug(STAGE, "A December increment takes away the whole year's statutory bonus (eligibility on today's pay)",
            {"GET": "/compliance/bonus?fy=2026", "after": f"pay revision {rid} approved, effective 1 Dec 2026"},
            {"eligible_before_now_not": dropped},
            "eligibility is month by month: Oct-Nov (Basic + DA under 21,000) stay in the bonus; only the months "
            "from the raise (over 21,000) drop out. Today the report reads only the current pay")
    told = [x for x in call("H2011", "GET", "/notifications/me").get("notifications") or []
            if "bonus" in f"{x.get('title')} {x.get('message')}".lower()]
    if not told and "15,000" not in texts.get("H2011", ""):
        bug(STAGE, "A pay-revision one-time bonus is not told to the person when the line also raises pay",
            {"PUT": f"/pay-revisions/{rid}/lines/<H2011>", "json": {"proposed_pct": 9, "bonus": 15000,
                                                                    "bonus_month": "2026-12"},
             "then": f"POST /pay-revisions/{rid}/approve"},
            {"ravi_notifications": "only 'Pay change: from 01 Dec 2026' and the letter", "letter_mentions_15000": False},
            "the salary revision letter (or a notification) says 'one-time bonus INR 15,000 with the December 2026 "
            "salary'; pay_revision.approve only tells people whose line has a bonus and no pay change")
    pt = texts.get("P1019", "")
    if "communicated to you separately" in pt and "Your revised pay from" in pt:
        bug(STAGE, "Promotion letter with a pay rise says the pay 'will be communicated separately' and then states it",
            {"letter": "promotion_letter", "employee": "P1019 (pay revision line with a new designation)"},
            {"text": "Your revised compensation and benefits, if any, will be communicated to you separately. "
                     "Your revised pay from 01 December 2026 is Rs. 26,549.54 per month."},
            "drop the 'communicated separately' sentence when the letter carries the new pay")
    rated = {c: (ln["rating"], ln["suggested_pct"], ln["proposed_pct"], (ln.get("market") or {}).get("position_text"))
             for c, ln in lines.items() if ln.get("rating")}
    applied = [c for c in checks if c["applied"]]
    keep("revision", {"checks": checks, "bonus_dropped": dropped, "rated": rated})
    record(STAGE, "pay revision cycle (1 Dec 2026): proposals, send-backs, approval",
           rev["status"] in ("approved", "applied") and len(applied) == len(checks),
           f"{'; '.join(log)}; status {rev['status']}; {rev['summary']}; people left out (joined after 1 Oct, notice, "
           f"interns, agency) present by mistake: {excluded or 'none'}; rating -> guideline (rating, guideline %, "
           f"proposed %, market): {rated}; new pay in force: {checks}; bonus eligibility lost by the raise: "
           f"{dropped or 'none'}", files + files2)


# ─────────────────────────────────────────────────────────────── 4. salary hold and release

HOLD = "P1032"                       # Ajay Bhalerao, production helper (joined 3 Nov)


@safe("salary hold and release (December)")
def salary_hold():
    eid_ = EMP[HOLD]
    log = list(kept("hold", {}).get("log") or [])
    tried = ptry("POST", "/payroll/holds", json={"employee_id": eid_, "kind": "hold", "from_month": "2026-11",
                                                  "reason": "Absconding check"})
    if not any(x.startswith("hold on November") for x in log):
        log.append(f"hold on November (final): {'ACCEPTED' if tried[0] else err(tried[1])['status']}")
    if tried[0]:
        bug(STAGE, "A salary hold can be put on a month whose payroll is final", {"POST": "/payroll/holds",
                                                                                   "from_month": "2026-11"},
            tried[1], "409: November is final")
        pay("DELETE", f"/payroll/holds/{tried[1]['id']}")
    h = next((x for x in pay("GET", "/payroll/holds", params={"active": False})
              if x["employee_id"] == eid_ and x["from"] == "2026-12"), None)
    if h is None:
        h = pay("POST", "/payroll/holds", json={
            "employee_id": eid_, "kind": "hold", "from_month": "2026-12",
            "reason": "Absent without information since 25 Nov; phone switched off. Absconding check: letter sent to "
                      "the home address (Jalna) on 1 Dec. Pay held until he reports or the 10-day notice ends."})
        log.append(f"hold {h['id']} placed by Anusha: {h['span']}")
    active = pay("GET", "/payroll/holds")
    listed = next((x for x in active if x["id"] == h["id"]), None)
    if not any(x.startswith("listed as active") for x in log):
        log.append(f"listed as active: {bool(listed)} (held total {listed and listed.get('held_total')})")
    if not h.get("released_at"):
        h = hr("POST", f"/payroll/holds/{h['id']}/release", json={
            "note": "Reported back on 1 Dec evening with a doctor's certificate (typhoid, at home in Jalna, 25-30 Nov). "
                    "Leave without pay for those days; December pay to go out normally."})
        log.append(f"released by the HR Head: {h.get('span')}")
    active = pay("GET", "/payroll/holds")
    r = pay("GET", "/payroll/holds/released.csv", params={"start": "2026-12-01", "end": "2026-12-01"}, raw=True)
    p = save(r, "payroll", "released_salaries_2026-12-01.csv")
    lines = r.text.strip().splitlines()
    hist = next((x for x in pay("GET", "/payroll/holds", params={"active": False}) if x["id"] == h["id"]), {})
    keep("hold", {"hold": h["id"], "log": log, "history": hist})
    record(STAGE, "salary hold and release (December)",
           not tried[0] and hist.get("released_at") and not any(x["id"] == h["id"] for x in active),
           f"{HOLD} {name(HOLD)}: {'; '.join(log)}; after release active holds {len(active)}, history shows "
           f"{hist.get('span')} released {hist.get('released_at')} by {hist.get('released_by')}; released-salaries file "
           f"for today has {len(lines) - 1} rows (December not computed yet, so nothing was held: the December run "
           "will pay him as usual)", [p])


# ─────────────────────────────────────────────────────────────── 6. TimeGuard: the open November exceptions

NOV = {"start": "2026-11-01", "end": "2026-11-30"}


def _hours(text: str) -> float | None:
    import re
    m = re.search(r"(\d+(?:\.\d+)?)\s*h", text or "")
    return float(m.group(1)) if m else None


NOTES = {"4th missed out-punch this month: supervisor warned; WhatsApp reminder set for shift end",
         "Gate register shows the exit at shift end; out-punch missed at the turnstile",
         "Under an hour past the shift: handover, not overtime (not paid)",
         "Not approved before the shift ended: not paid; supervisor reminded to raise OT in time",
         "Supervisor told to stop at 10 h a day / 60 h a week; rotation changed from 7 Dec",
         "Counselled by the supervisor; late marks after the 3rd counted as per the attendance policy",
         "Camera offline (PoE switch); IT replaced it; the day taken from the gate register",
         "Supplier visit approved by the manager (gate pass on file)",
         "Stayed back for the customer audit, agreed with the supervisor", "Checked: nothing wrong"}


def _verdict(x: dict, seen: Counter, approved_ot: set) -> tuple[str, str]:
    rule, k = x["rule"], (x["employee_id"], x["rule"])
    seen[k] += 1
    if rule == "missing_checkout":
        if seen[k] >= 4:
            return "actioned", "4th missed out-punch this month: supervisor warned; WhatsApp reminder set for shift end"
        return "ok", "Gate register shows the exit at shift end; out-punch missed at the turnstile"
    if rule == "unapproved_ot":
        if (x["employee_id"], x["date"]) in approved_ot:
            return "ok", "Overtime approved for this day"
        h = _hours(x.get("detail") or "")
        if h is not None and h <= 1:
            return "ok", "Under an hour past the shift: handover, not overtime (not paid)"
        return "actioned", "Not approved before the shift ended: not paid; supervisor reminded to raise OT in time"
    if rule == "factory_limit":
        return "actioned", "Supervisor told to stop at 10 h a day / 60 h a week; rotation changed from 7 Dec"
    if rule == "repeated_lateness":
        return "actioned", "Counselled by the supervisor; late marks after the 3rd counted as per the attendance policy"
    if rule == "camera_down":
        return "actioned", "Camera offline (PoE switch); IT replaced it; the day taken from the gate register"
    if rule == "outside_geofence":
        return "ok", "Supplier visit approved by the manager (gate pass on file)"
    if rule == "off_shift":
        return "ok", "Stayed back for the customer audit, agreed with the supervisor"
    return "ok", "Checked: nothing wrong"


@safe("TimeGuard November exceptions decided")
def timeguard():
    before = hr("GET", "/timeguard/exceptions", params={**NOV, "status": "open"})
    kinds = Counter(x["rule"] for x in before["exceptions"])
    approved_ot = {(o["employee_id"], o["date"]) for o in hr("GET", "/overtime", params={
        "scope": "team", **NOV, "status": "approved"})}
    seen, done_, refused, by = Counter(), Counter(), defaultdict(list), Counter()
    for x in sorted(before["exceptions"], key=lambda e: (e["employee_id"], e["date"])):
        st, note = _verdict(x, seen, approved_ot)
        code = CODE.get(x["employee_id"])
        mgr = manager_code(code) if code else None
        body = {"key": x["key"], "employee_id": x["employee_id"], "status": st, "note": note}
        ok, r = (tcall(mgr, "POST", "/timeguard/review", json=body) if mgr and mgr != "H2001"
                 else (False, None))
        actor = mgr
        if not ok:                                   # HR decides those without a manager login (or refused)
            ok, r = htry("POST", "/timeguard/review", json=body)
            actor = "HR"
        if ok:
            done_[(x["rule"], st)] += 1
            by[actor] += 1
        else:
            refused[x["rule"]].append({"key": x["key"], "status": err(r)["status"], "detail": err(r)["detail"]})
    for rule, rows in refused.items():
        bug(STAGE, f"TimeGuard: '{rule}' exceptions can't be marked OK / actioned (400 Unknown exception)",
            {"POST": "/timeguard/review", "json": {"key": rows[0]["key"], "employee_id": "...", "status": "actioned",
                                                    "note": "..."}},
            {"status": rows[0]["status"], "detail": rows[0]["detail"], "refused": len(rows)},
            "every exception the list shows can be reviewed: routers/timeguard.py KEY_PREFIXES lacks "
            "'factory:', 'unapproved_ot:', 'camdown:', 'sync:', 'ban:', so the page's OK / Actioned buttons fail")
    after = hr("GET", "/timeguard/exceptions", params={**NOV, "status": "open"})
    summ = hr("POST", "/timeguard/summary", json=NOV, timeout=200)
    p = folder("timeguard") / "november_summary.txt"
    p.write_text(f"TimeGuard November 2026 ({'AI' if summ.get('ai') else 'rule-based'}), {summ.get('count')} open\n\n"
                 + str(summ.get("summary")), encoding="utf-8")
    allx = hr("GET", "/timeguard/exceptions", params={**NOV, "status": "all"})
    mine = Counter()                                  # all of this stage's verdicts (re-runs included)
    who_ = Counter()
    for x in allx["exceptions"]:
        rv = x.get("review") or {}
        if rv.get("note") in NOTES:
            mine[f"{x['rule']}/{rv['status']}"] += 1
            who_[rv.get("by")] += 1
    res = {"stage6_decided_total": dict(mine), "stage6_by": dict(who_),
           "open_before": before["count"], "by_rule": dict(kinds),
           "decided": {f"{k[0]}/{k[1]}": v for k, v in done_.items()}, "by": dict(by),
           "refused": {k: len(v) for k, v in refused.items()}, "open_after": after["count"],
           "open_after_by_rule": dict(Counter(x["rule"] for x in after["exceptions"])), "all": allx["count"],
           "summary_ai": summ.get("ai")}
    keep("timeguard", res)
    mark("timeguard")
    record(STAGE, "TimeGuard November exceptions decided", sum(mine.values()) > 0 and not refused,
           f"stage 6 verdicts in all {sum(mine.values())}: {dict(mine)} by {dict(who_)}; this run: "
           f"{before['count']} open before {dict(kinds)}; decided {res['decided']} (by {dict(by)}); refused "
           f"{res['refused']}; open after {after['count']} {res['open_after_by_rule']}; summary "
           f"{'AI' if summ.get('ai') else 'rule-based'}: {str(summ.get('summary'))[:300]!r}", [p])


# ─────────────────────────────────────────────────────────────── 7. privacy: my data, the audit log, sessions

DSAR = "P1025"                       # Vaishali Raut: disputes her review rating and wants everything held on her


@safe("privacy: copy of my data (DSAR)")
def privacy_request():
    s = (kept("privacy", {}) or {}).get(DSAR) or {}
    tid = s.get("ticket")
    if not tid:
        cats = call(DSAR, "GET", "/help/categories")
        cat = next((c for c in cats if c["name"].strip().lower() == "hr"), cats[0])
        t = call(DSAR, "POST", "/help/tickets", data={
            "category_id": str(cat["id"]), "subject": "Copy of all my personal data",
            "description": "Under the DPDP Act I want a copy of all the personal data the company keeps about me: "
                           "attendance and late marks, salary, my review and its rating.", "priority": "normal"})
        tid = t["id"]
        keep("privacy", {DSAR: {"ticket": tid, "number": t.get("number")}})
    t = hr("GET", f"/help/tickets/{tid}")
    if t["status"] not in ("resolved", "closed"):
        hr("POST", f"/help/tickets/{tid}/messages", data={
            "body": "Hi Vaishali, you can download everything we hold about you yourself: Privacy -> Download my data "
                    "(a ZIP). If anything in it is wrong, ask for a correction from My profile. Your review "
                    "disagreement is a separate ticket that Meenal and HR will answer this week."})
    me = call(DSAR, "GET", "/privacy/me")
    p = folder("privacy") / f"{DSAR}_my_data.zip"
    if REDO or not p.exists() or not s.get("export"):              # 3 downloads a day: once is enough
        p = save(call(DSAR, "GET", "/privacy/me/export", raw=True), "privacy", f"{DSAR}_my_data.zip")
    z = zipfile.ZipFile(p)
    names = z.namelist()
    blob = " ".join(z.read(n).decode("utf-8", "replace") for n in names if n.endswith((".json", ".txt")))
    others = [n for n in ("Ramesh Bhosale", "Amol Jagtap", "Sachin Kale", "Swati Khandagale") if n in blob]
    payroll = json.loads(z.read("payroll.json")) if "payroll.json" in names else {}
    att = json.loads(z.read("attendance.json")) if "attendance.json" in names else {}
    reqs = json.loads(z.read("requests.json")) if "requests.json" in names else {}
    if t["status"] not in ("resolved", "closed"):
        hr("POST", f"/help/tickets/{tid}/status", json={"status": "resolved", "note": "Employee downloaded the export"})
    gaps = []
    if not att.get("punches"):
        gaps.append("no punches")
    if "Bus strike" not in blob and "final_rating" not in blob and "self_answers" not in blob:
        gaps.append("her performance review (rating 3, her self review, the manager's comments and her disagreement)")
    if not any("pay_revision" in k for k in reqs) and "Annual increment" not in blob:
        gaps.append("the pay-revision line (only the resulting job change)")
    if gaps and any("performance" in g for g in gaps):
        bug(STAGE, "'Download my data' leaves out the person's performance reviews and ratings",
            {"GET": "/privacy/me/export", "as": f"{DSAR} (reviewed in the Quality cycle, rating 3, disagreed)"},
            {"zip_files": names, "requests_json_keys": sorted(reqs)},
            "a DPDP / GDPR access request covers the review: self review, manager ratings and comments, final "
            "rating, calibration changes about her, acknowledgement (services/privacy.my_data_sections has no "
            "ReviewForm / CalibrationChange)")
    keep("privacy", {DSAR: {"ticket": tid, "export": {"files": names, "bytes": p.stat().st_size,
                                                      "payslips": len(payroll.get("payslips") or []),
                                                      "days": len(att.get("days") or []),
                                                      "punches": len(att.get("punches") or []),
                                                      "others_named": others, "gaps": gaps}}})
    record(STAGE, "privacy: copy of my data (DSAR)", not others and "Vaishali Raut" in blob,
           f"{DSAR} Vaishali Raut asked on ticket {tid}; HR answered and resolved it; she downloaded {p.name} "
           f"({p.stat().st_size} bytes): {names}; payslips {len(payroll.get('payslips') or [])}, attendance days "
           f"{len(att.get('days') or [])}, punches {len(att.get('punches') or [])}; other people named: "
           f"{others or 'none'}; missing: {gaps or 'nothing'}; exports left today before {me.get('exports_left_today')}. "
           "There is no HR-side request register or export for someone who can't sign in (self-service only)", [p])


AUDIT_ACTIONS = ("pay_revision_created", "pay_revision_open", "pay_revision_review", "pay_revision_back",
                 "pay_revision_approved", "job_change_proposed", "job_change_approved", "job_change_rejected",
                 "job_change_applied", "probation_decided", "internship_job_offer", "review_cycle_launched",
                 "performance_calibrated", "review_cycle_released", "offcycle_created", "offcycle_finalised",
                 "salary_hold_created", "salary_hold_released", "timeguard_reviewed", "my_data_exported",
                 "shift_assigned", "session_revoked")


@safe("audit log of today's changes")
def audit():
    seen, rows = Counter(), []
    for a in AUDIT_ACTIONS:
        got = hr("GET", "/audit/logs", params={"action": a, "date_from": "2026-12-01", "date_to": "2026-12-01",
                                               "limit": 200})
        seen[a] = got["total"]
        rows += got["logs"]
    applied = [x for x in rows if x["action"] == "job_change_applied"]
    with_values = [x for x in applied if (x.get("details") or {}).get("before") is not None
                   and (x.get("details") or {}).get("after")]
    p = folder("privacy") / "audit_2026-12-01_people_pay.json"
    p.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    sample = [(x["action"], x["performed_by"], (x.get("details") or {}).get("employee_id"),
               (x.get("details") or {}).get("before"), (x.get("details") or {}).get("after")) for x in applied[:3]]
    keep("audit", {"counts": dict(seen)})
    record(STAGE, "audit log of today's changes", seen["pay_revision_approved"] > 0 and seen["job_change_applied"] > 0
           and len(with_values) == len(applied),
           f"today's entries by action {dict((k, v) for k, v in seen.items() if v)}; job changes applied "
           f"{len(applied)}, with before / after {len(with_values)}; e.g. {sample}", [p])


@safe("sign-in sessions: list and sign one out")
def sessions():
    import httpx
    from scripts.demo_company.common import _url
    email, pw = who("P1010")
    c = httpx.Client(timeout=60)
    toks = []
    for ua in ("Mozilla/5.0 (Linux; Android 14; SM-A356E) Chrome/131 Mobile", "Mozilla/5.0 (Windows NT 10.0) Edge/131"):
        r = c.post(_url("/auth/login"), json={"email": email, "password": pw}, headers={"User-Agent": ua})
        toks.append(r.json())
    old, new = toks
    h = {"Authorization": f"Bearer {new['access_token']}"}
    listed = c.get(_url("/security/sessions"), headers=h).json()
    target = next((s for s in listed if not s.get("current") and "Android" in str(s)), None) or \
        next((s for s in listed if not s.get("current")), None)
    ended = c.delete(_url(f"/security/sessions/{target['id']}"), headers=h).json() if target else None
    after = c.get(_url("/security/sessions"), headers=h).json()
    reuse = c.post(_url("/auth/refresh"), json={"refresh_token": old["refresh_token"]})
    still = c.get(_url("/auth/me"), headers=h).status_code
    hr_view = hr("GET", f"/security/employees/{EMP['P1010']}")
    p = folder("privacy") / "sessions_alice.json"
    p.write_text(json.dumps({"before": listed, "ended": ended, "after": after}, indent=1, default=str), encoding="utf-8")
    ok = bool(ended) and reuse.status_code == 401 and still == 200 and len(after) == len(listed) - 1
    record(STAGE, "sign-in sessions: list and sign one out", ok,
           f"Alice signed in on a phone and a laptop: {len(listed)} live sessions "
           f"{[(s.get('id'), s.get('device'), s.get('current')) for s in listed]}; ended the phone one {ended}; "
           f"{len(after)} left; the phone's refresh now {reuse.status_code}; laptop session still works ({still}); "
           f"HR sees {hr_view.get('sessions')} sessions for her, {len(hr_view.get('sign_ins') or [])} sign-ins listed", [p])


# ─────────────────────────────────────────────────────────────── what is left for people (state.json "pending")

def handover():
    d = _mine()["data"]
    rv = d.get("review") or {}
    dispute = next((x for x in rv.get("log") or [] if x.startswith("P1025") and "ticket" in x), None)
    tg = d.get("timeguard") or {}
    rev = d.get("revision") or {}
    promo = d.get("promotion") or {}
    set_pending(
        review_dispute={"cycle": rv.get("cycle_id"), "who": "P1025 Vaishali Raut", "ticket": dispute,
                        "act": "Meenal and HR answer her disagreement (bus-strike late marks, CMM down); "
                               "re-rate only through a new cycle"} if dispute else None,
        timeguard_open={"month": "2026-11", "open": tg.get("open_after"), "by_rule": tg.get("open_after_by_rule"),
                        "act": "can't be closed: the review API refuses these kinds (see bug)"} if tg.get("open_after") else None,
        probation_checkins={"P1032": "Ajay Bhalerao day-30 check-in due 3 Dec (Santosh More)",
                            "P1031": "Vikas Dhumal day-60 check-in due 4 Dec (Ganesh Jadhav)"},
        december_payroll={"revision": rev.get("id"), "act": "the December run (not run here) should pay: the new "
                          "pay of 41 people from 1 Dec; Vijay Shinde's November arrears "
                          f"{promo.get('arrears_total')}; Ravi Teja's one-time bonus 15,000; Balaji Gore on Telangana PT; "
                          "Ajay Bhalerao normally (hold released)"})


# ─────────────────────────────────────────────────────────────── main

FEATURES = {"market": [market], "review": [review_cycle],
            "jobs": [promotion, rejected_change, transfer, probation, intern],
            "bonus": [bonus], "hold": [salary_hold], "revision": [pay_revision], "timeguard": [timeguard],
            "privacy": [privacy_request, sessions, audit]}


def main():
    wanted = [a for a in sys.argv[1:] if not a.startswith("--")] or list(FEATURES)
    msg = hr("GET", "/messaging/settings")
    acct = pay("GET", "/payouts/accounts", params={"entity_id": 1})
    record(STAGE, "safety: messaging test, no payout provider", msg.get("provider") == "test" and acct.get("provider") == "none",
           f"messaging provider {msg.get('provider')}; payout provider {acct.get('provider')}")
    if msg.get("provider") != "test":
        raise SystemExit("messaging is not on the test provider: stopping")
    for k in wanted:
        print(f"\n=== {k}")
        for fn in FEATURES[k]:
            fn()
    handover()
    print(json.dumps({"pending": list((load_state().get("pending") or {}).keys())}, indent=1))


if __name__ == "__main__":
    main()
