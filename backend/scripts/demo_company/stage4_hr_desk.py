"""
Stage 4: the HR desk on 1 Dec 2026 - close November for payroll and clear the review queues (a test stack, API only).

  .venv/Scripts/python -m scripts.demo_company.stage4_hr_desk               all areas (done steps are skipped)
  .venv/Scripts/python -m scripts.demo_company.stage4_hr_desk tax letters   only these
  ... --redo                                                                run them again even if done

Areas: attendance, tax, vault, money (expenses, advances), bills, helpdesk, people (benefits, assets, feedback,
1:1, award, survey, feed), letters, reports. Each item's current status is read before acting.
Never runs payroll, payout / payment batches, exits or the AI assistant. Messaging stays on the test provider.
Files: FILES_DIR/letters, FILES_DIR/reports, FILES_DIR/tax. Results: results/stage4.json, bugs: results/bugs.json.
"""
from __future__ import annotations

import csv
import re
import io
import json
import sys
import traceback
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
from pypdf import PdfReader

from scripts.demo_company.common import (ADMIN, PASSWORD, ApiError, bug, folder, items, load_state, login, record,
                                         req, save_state, try_req)

STAGE = "stage4"
REDO = "--redo" in sys.argv
state = load_state()
EMP: dict[str, int] = state.get("employees", {})
CODE = {v: k for k, v in EMP.items()}
DEMO = {"H2001": ADMIN, "P1002": ("carol@company.com", "employee123"), "P1010": ("alice@company.com", "employee123"),
        "P1011": ("bob@company.com", "employee123")}
MINE = folder("results") / "stage4_state.json"
LETTERS = folder("letters")
REPORTS = folder("reports")
ENTITY_HEAD = {  # entity id -> (legal name, address words that must be on the letterhead)
    1: ("Shreeji Auto Components Pvt. Ltd.", ["Chakan", "MIDC"]),
    2: ("Shreeji Auto Components FZE", ["Jebel Ali"]),
    3: ("Nexora Software Solutions Pvt. Ltd.", ["Marathahalli", "Bengaluru"]),
}
FORBIDDEN = ["acmetech", "acme tech", "cyber towers", "acme technologies"]
# Anusha (pay HR) turned on the sign-in code (MFA) on 30 Nov: pay HR steps run as the HR Head
PAY_HR = ADMIN


# ─────────────────────────────────────────────────────────────── helpers

def who(code: str) -> tuple:
    if code in DEMO:
        return DEMO[code]
    lg = (state.get("logins") or {}).get(code)
    if not lg:
        raise ApiError("LOGIN", code, 0, f"no login recorded for {code}")
    return lg["login"], PASSWORD


def call(code: str, method: str, path: str, **kw):
    return req(method, path, as_=who(code), **kw)


def tcall(code: str, method: str, path: str, **kw):
    try:
        return True, call(code, method, path, **kw)
    except ApiError as e:
        return False, e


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
    disk["stage4"] = m["data"]
    save_state(disk)


def done(key: str):
    return None if REDO else _mine()["done"].get(key)


def mark(key: str, val=True) -> None:
    m = _mine()
    m["done"][key] = val
    _keep(m)


def keep(key: str, val):
    """Save under data[key]; for a dict, "acted" lists add up over re-runs and empty values keep the old ones."""
    m = _mine()
    prev = m["data"].get(key)
    val = json.loads(json.dumps(val, default=str))
    if isinstance(val, dict) and isinstance(prev, dict):
        val = {**prev, **{k: v for k, v in val.items() if v or k not in prev}}
        if isinstance(prev.get("acted"), list) and isinstance(val.get("acted"), list) and val["acted"] is not prev["acted"]:
            new = [x for x in val["acted"] if x not in prev["acted"]]
            val["acted"] = prev["acted"] + new
    m["data"][key] = val
    _keep(m)
    return json.loads(json.dumps(val, default=str))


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


def err(e) -> dict:
    return {"status": getattr(e, "status", None), "detail": getattr(e, "detail", str(e))}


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


def save(r, sub: Path, name: str) -> Path:
    p = sub / name
    p.write_bytes(r.content)
    return p


_people: dict[int, dict] = {}


def people() -> dict[int, dict]:
    if not _people:
        for e in req("GET", "/employees"):
            _people[e["id"]] = e
    return _people


def manager_code(code: str) -> str | None:
    m = people()[EMP[code]].get("reporting_manager_id")
    return CODE.get(m) if m else None


# ─────────────────────────────────────────────────────────────── 1. attendance complete for November

LEAVE_NOTES = {"N4004": "Enjoy the graduation - Rohit covers the sprint demo on the 11th.",
               "N4007": "OK - hand the design files for the Q1 release to Ananya before you go."}


@safe("leaves decided (Oct-Dec)")
def leaves():
    pend = req("GET", "/leaves/pending")
    log = []
    for lv in pend:
        code = CODE.get(lv["employee_id"])
        if lv["status"] == "pending":
            mgr = manager_code(code) if code else None
            if mgr and mgr != "H2001":
                ok, r = tcall(mgr, "PUT", f"/leaves/{lv['id']}/approve", json={})
                if not ok:
                    bug(STAGE, f"Manager cannot approve the leave of a direct report ({code})",
                        {"as": mgr, "PUT": f"/leaves/{lv['id']}/approve"}, err(r), "the reporting manager approves")
                    r = req("PUT", f"/leaves/{lv['id']}/approve", json={})
                    log.append((code, lv["id"], "approved by HR (manager failed)", r.get("status")))
                else:
                    log.append((code, lv["id"], f"approved by {mgr}", r.get("status")))
            else:
                r = req("PUT", f"/leaves/{lv['id']}/approve", json={})
                log.append((code, lv["id"], "approved by HR", r.get("status")))
    for lv in req("GET", "/leaves/pending"):                 # manager-approved ones that need HR
        if lv["status"] == "pending_hr":
            r = req("PUT", f"/leaves/{lv['id']}/approve", json={})
            log.append((CODE.get(lv["employee_id"]), lv["id"], "HR approved (pending_hr)", r.get("status")))
    left = req("GET", "/leaves/pending")
    status = {}
    for code, lv in (state.get("pending", {}).get("leaves") or {}).items():
        h = items(req("GET", f"/leaves/history/{EMP[code]}"))
        x = next((y for y in h if y["id"] == lv["id"]), None)
        status[code] = x and x["status"]
    kk = keep("leaves", {"acted": log, "tracked": status})
    log, status = kk["acted"], kk["tracked"]
    set_pending(leaves={c: {**v, "status": status.get(c)} for c, v in (load_state()["pending"].get("leaves") or {}).items()
                        if status.get(c) in ("pending", "pending_hr")} or None)
    record(STAGE, "leaves decided (Oct-Dec)", not left,
           f"acted on {len(log)}: {log}; still pending {len(left)}; tracked leaves now {Counter(status.values())} "
           f"(30 Nov browser decisions: D3006 rejected, rest approved)")


@safe("attendance corrections and overtime")
def corrections_overtime():
    cp = items(req("GET", "/attendance/corrections", params={"scope": "team", "status": "pending", "limit": 500}))
    log = []
    for c in cp:                                            # none expected; decided in the browser on 30 Nov
        code = CODE.get(c["employee_id"])
        mgr = manager_code(code)
        ok, r = tcall(mgr, "POST", f"/attendance/corrections/{c['id']}/approve",
                      json={"note": "Checked with the gate register"}) if mgr else (False, None)
        if not ok:
            req("POST", f"/attendance/corrections/{c['id']}/approve", json={"note": "Checked with the gate register"})
        log.append((code, c["id"], "approved"))
    allc = Counter()
    for st in ("approved", "rejected", "pending"):
        allc[st] = len(items(req("GET", "/attendance/corrections", params={"scope": "team", "status": st, "limit": 500})))
    op = req("GET", "/overtime", params={"scope": "team", "status": "pending"})
    for o in op:
        code = CODE.get(o["employee_id"])
        mgr = manager_code(code)
        ok, r = tcall(mgr, "POST", f"/overtime/{o['id']}/approve", json={"note": "Planned OT"}) if mgr else (False, None)
        if not ok:
            req("POST", f"/overtime/{o['id']}/approve", json={"note": "Planned OT"})
        log.append((code, o["id"], "OT approved"))
    ot = Counter(x["status"] for x in req("GET", "/overtime", params={"scope": "team", "start": "2026-10-01",
                                                                      "end": "2026-12-31"}))
    log = keep("corrections_overtime", {"acted": log, "corrections": dict(allc), "overtime": dict(ot)})["acted"]
    set_pending(corrections=None, overtime=None)
    record(STAGE, "attendance corrections and overtime", allc["pending"] == 0 and ot.get("pending", 0) == 0,
           f"acted now {log or 'none (all decided in the browser on 30 Nov)'}; corrections {dict(allc)}; "
           f"overtime Oct-Dec {dict(ot)}")


@safe("comp-off claims")
def comp_offs():
    rows = req("GET", "/leaves/comp-off", params={"scope": "team", "status": "pending"})
    log = []
    for c in rows:
        code = CODE.get(c["employee_id"])
        mgr = manager_code(code)
        ot = [o for o in req("GET", "/overtime", params={"scope": "team", "start": c["worked_date"], "end": c["worked_date"]})
              if o["employee_id"] == c["employee_id"] and o["status"] == "approved"]
        if ot or code == "P1028":
            note = (f"Not approved: {c['worked_date']} is already paid as overtime ({sum(o['hours'] for o in ot)} h approved)"
                    if ot else "Not approved: the 10 Nov compressor overhaul was a regular half shift during the Diwali "
                               "shutdown roster, not a holiday worked")
            ok, r = tcall(mgr, "POST", f"/leaves/comp-off/{c['id']}/reject", json={"note": note})
            if not ok:
                bug(STAGE, "Manager cannot reject a direct report's comp-off claim",
                    {"as": mgr, "POST": f"/leaves/comp-off/{c['id']}/reject"}, err(r), "the manager decides")
                r = req("POST", f"/leaves/comp-off/{c['id']}/reject", json={"note": note})
            log.append((code, c["id"], "rejected", mgr, note))
        else:
            note = "Approved - Sunday CNC batch for Mahindra; use it before the expiry date"
            ok, r = tcall(mgr, "POST", f"/leaves/comp-off/{c['id']}/approve", json={"note": note})
            if not ok:
                bug(STAGE, "Manager cannot approve a direct report's comp-off claim",
                    {"as": mgr, "POST": f"/leaves/comp-off/{c['id']}/approve"}, err(r), "the manager decides")
                r = req("POST", f"/leaves/comp-off/{c['id']}/approve", json={"note": note})
            log.append((code, c["id"], "approved", mgr))
    allc = Counter(x["status"] for x in req("GET", "/leaves/comp-off", params={"scope": "team"}))
    log = keep("comp_off", {"acted": log, "all": dict(allc)})["acted"]
    set_pending(comp_off=None if not allc.get("pending") else {})
    record(STAGE, "comp-off claims", not allc.get("pending"),
           f"decided {len(log)}: {log}; all comp-off credits now {dict(allc)}")


@safe("TimeGuard exceptions (November) reviewed")
def timeguard():
    ex = req("GET", "/timeguard/exceptions", params={"start": "2026-11-01", "end": "2026-11-30", "status": "open"})
    kinds = Counter(x["key"].split(":")[0] for x in ex["exceptions"])
    if done("timeguard"):
        record(STAGE, "TimeGuard exceptions (November) reviewed", True,
               f"already reviewed: {kept('timeguard')}; open now {ex['count']} {dict(kinds)}")
        return
    approved_ot = {(o["employee_id"], o["date"]) for o in req("GET", "/overtime", params={
        "scope": "team", "start": "2026-11-01", "end": "2026-11-30", "status": "approved"})}
    reviewed = Counter()
    for x in ex["exceptions"]:
        k = x["key"].split(":")[0]
        if k in ("ot", "lateout") or (k == "unapproved_ot" and (x["employee_id"], x["date"]) in approved_ot):
            st, note = "ok", "Overtime approved for this day"
        elif k == "factory" and reviewed[k] < 15:
            st, note = "actioned", "Supervisor told to stop the shift at 10 h; rotation changed for next week"
        elif k == "camdown":
            st, note = "actioned", "Camera rebooted by IT; attendance taken from the gate register"
        elif k == "noout" and reviewed[k] < 20:
            st, note = "ok", "Gate register shows the exit; out-punch missed at the turnstile"
        else:
            continue
        ok, r = try_req("POST", "/timeguard/review", json={"key": x["key"], "employee_id": x["employee_id"], "status": st,
                                                          "note": note})
        if ok:
            reviewed[k] += 1
    after = req("GET", "/timeguard/exceptions", params={"start": "2026-11-01", "end": "2026-11-30", "status": "open"})
    res = {"open_before": dict(kinds), "reviewed": dict(reviewed), "open_after": after["count"],
           "open_after_by_kind": dict(Counter(x["key"].split(":")[0] for x in after["exceptions"]))}
    keep("timeguard", res)
    mark("timeguard")
    record(STAGE, "TimeGuard exceptions (November) reviewed", sum(reviewed.values()) > 0,
           f"{ex['count']} open before {dict(kinds)}; reviewed {dict(reviewed)}; open after {after['count']} "
           f"{res['open_after_by_kind']}")


@safe("timesheets signed (Oct leftovers + November)")
def timesheets():
    out = {}
    for month in (10, 11):
        rows = req("GET", "/timesheets", params={"year": 2026, "month": month})["rows"]
        unsigned = [r for r in rows if not r["signed"]]
        pc = sum(r["pending_corrections"] for r in rows)
        groups = defaultdict(list)
        for r in unsigned:
            code = CODE.get(r["employee_id"])
            mgr = manager_code(code) if code else None
            if code == "H2001":
                mgr = "D3005"                                # another HR person (Rania) signs the HR Head
            groups[mgr].append(r["employee_id"])
        signed, notes = 0, []
        for mgr, ids in groups.items():
            note = (f"{'October' if month == 10 else 'November'} checked against the gate log and leave register"
                    if mgr else "Signed by HR (no reporting manager)")
            ok, r = tcall(mgr, "POST", "/timesheets/sign", json={"year": 2026, "month": month, "employee_ids": ids,
                                                                "note": note}) if mgr else \
                try_req("POST", "/timesheets/sign", json={"year": 2026, "month": month, "employee_ids": ids, "note": note})
            if not ok and mgr:
                notes.append(f"{mgr}: {r.status} {r.detail}")
                ok, r = try_req("POST", "/timesheets/sign", json={"year": 2026, "month": month, "employee_ids": ids,
                                                                 "note": f"Signed by HR for {mgr}"})
            if ok:
                signed += r["signed"]
            else:
                notes.append(f"HR: {r.status} {r.detail}")
        after = req("GET", "/timesheets", params={"year": 2026, "month": month})["rows"]
        left = [CODE.get(r["employee_id"]) for r in after if not r["signed"]]
        out[f"2026-{month:02d}"] = {"people": len(rows), "unsigned_before": len(unsigned), "signed_now": signed,
                                    "signers": {k or "HR": len(v) for k, v in groups.items()},
                                    "pending_corrections": pc, "left": left, "notes": notes}
    keep("timesheets", out)
    left = {k: v["left"] for k, v in out.items() if v["left"]}
    if "H2001" in left.get("2026-11", []):
        left["act"] = ("The HR Head's own November timesheet: another HR person signs it - Anusha (sign-in code, "
                       "browser); Rania is UAE-scoped (404 for employee 1)")
    set_pending(timesheets=left or None)
    record(STAGE, "timesheets signed (Oct leftovers + November)", not any(v["left"] for v in out.values()),
           json.dumps(out, default=str))


# ─────────────────────────────────────────────────────────────── 2. tax proofs

TAX_DECISIONS = {  # proof id -> (status, accepted amount or None, note)
    6: ("rejected", None, "Receipt is unreadable - the premium amount and the policy number are cut off. Please "
                          "upload the full premium receipt for your parents' policy."),
    4: ("rejected", None, "This LIC receipt is for the premium paid in March 2026 (FY 2025-26). Please upload the "
                          "2026-27 premium receipt."),
    2: ("accepted", 45000, "PPF passbook shows Rs 45,000 deposited so far this year; the rest can be proven by 31 Jan."),
}


def _comp(decl: dict) -> dict:
    c = decl.get("computation") or {}
    ch = c.get("chosen") or decl.get("regime")
    r = (c.get("regimes") or {}).get(ch) or {}
    return {"regime": ch, "monthly_tds": r.get("monthly_tds"), "annual_tax": r.get("annual_tax"),
            "taxable": r.get("taxable"), "deductions": r.get("deductions"), "better": c.get("better")}


@safe("tax proofs verified and TDS projection")
def tax():
    pay_hr = PAY_HR
    lst = req("GET", "/tax/declarations", params={"fy": "2026-27"}, as_=pay_hr)["rows"]
    before = kept("tax_before") or {}
    decided = kept("tax_decided") or []
    touched = {tuple(x) for x in kept("tax_touched") or []}
    for row in lst:
        if not row.get("proofs_pending"):
            continue
        d = req("GET", f"/tax/declarations/{row['id']}", as_=pay_hr)
        code = row["employee"]["employee_code"]
        before.setdefault(code, _comp(d))
        keep("tax_before", before)
        for p in d.get("proofs") or []:
            if p["status"] != "pending":
                continue
            st, amt, note = TAX_DECISIONS.get(p["id"], ("accepted", None, "Checked against the original"))
            body = {"status": st, "note": note}
            if amt is not None:
                body["accepted_amount"] = amt
            ok, r = try_req("POST", f"/tax/proofs/{p['id']}/review", as_=pay_hr, json=body)
            if not ok:
                bug(STAGE, "Pay HR cannot review a tax proof", {"POST": f"/tax/proofs/{p['id']}/review", "json": body},
                    err(r), "the payroll officer (pay HR) accepts / rejects proofs")
                r = req("POST", f"/tax/proofs/{p['id']}/review", json=body)
            decided.append({"proof": p["id"], "who": code, "item": p["item"], "amount": p["amount"], "status": st,
                            "accepted": amt if amt is not None else (p["amount"] if st == "accepted" else 0), "note": note})
            touched.add((code, row["id"]))
        keep("tax_decided", decided)
        keep("tax_touched", sorted(touched))
    after, changed, files = {}, [], []
    for code, did in sorted({tuple(x) for x in touched}):
        d = req("GET", f"/tax/declarations/{did}", as_=pay_hr)
        after[code] = _comp(d)
        b = before.get(code) or {}
        moved = (b.get("monthly_tds"), b.get("taxable")) != (after[code]["monthly_tds"], after[code]["taxable"])
        changed.append((code, "changed" if moved else "same", b.get("taxable"), after[code]["taxable"],
                        b.get("monthly_tds"), after[code]["monthly_tds"]))
        accepted = sum(float(p.get("accepted_amount") or 0) for p in d.get("proofs") or [] if p["status"] == "accepted")
        r = req("GET", f"/tax/statement/{EMP[code]}.pdf", params={"fy": "2026-27"}, as_=pay_hr, raw=True)
        files.append(save(r, folder("tax"), f"{code}_tax_statement_after_proofs.pdf"))
        after[code]["accepted_proofs"] = accepted
    keep("tax_after", after)
    by = Counter(x["status"] for x in decided)
    if files:
        head = pdf_text(files[0])[:200]
        if ENTITY_HEAD[1][0] not in head:
            bug(STAGE, "Tax statement PDF is headed with the entity's short name, not its legal name / address",
                {"GET": f"/tax/statement/{EMP[files[0].name.split('_')[0]]}.pdf?fy=2026-27"},
                {"pdf_first_line": head.splitlines()[0] if head else ""},
                "the legal name (Shreeji Auto Components Pvt. Ltd.) like the letters (org_scope.letterhead), not "
                "'Shreeji India' (tax.py _pdf uses ent.name)")
    hl = req("GET", "/tax/declarations", params={"fy": "2026-27"})
    pend_left = sum(r.get("proofs_pending", 0) for r in hl["rows"])
    dates = hl.get("dates") or {}
    set_pending(tax_proofs=None if not pend_left else pend_left)
    moved = [c for c in changed if c[1] == "changed"]
    record(STAGE, "tax proofs verified and TDS projection", pend_left == 0 and by.get("rejected", 0) >= 1,
           f"{len(decided)} proofs reviewed (as the HR Head: Anusha has a sign-in code) {dict(by)} "
           f"(rejected: P1001 80D parents 50,000 unreadable, P1010 LIC 32,400 wrong year; partial: P1033 PPF "
           f"60,000 -> 45,000); projection (code, moved?, taxable before -> after, monthly TDS before -> after): "
           f"{changed}; {len(moved)} changed - by design the declared amounts count until the proof window closes "
           f"(proof window {dates.get('proof_start')} .. {dates.get('proof_end')}), so a rejected proof (Rajesh's "
           f"50,000 80D) still lowers his December TDS; proofs still pending {pend_left}", files)


# ─────────────────────────────────────────────────────────────── 3. vault

VAULT_REJECT = {7: "The visa copy is blurry and the visa expires on 22 Dec 2026. Please upload a clear copy of the "
                   "renewed visa once it is stamped."}


@safe("vault documents verified + expiring soon")
def vault():
    q = items(req("GET", "/vault/queue"))
    log = []
    for d in q:
        if d.get("status") != "pending":
            continue
        code = d["employee"]["employee_code"]
        hr = who("D3005") if code.startswith("D") else ADMIN
        if d["id"] in VAULT_REJECT:
            ok, r = try_req("POST", f"/vault/documents/{d['id']}/reject", as_=hr, json={"reason": VAULT_REJECT[d["id"]]})
            act = "rejected"
        else:
            ok, r = try_req("POST", f"/vault/documents/{d['id']}/verify", as_=hr)
            act = "verified"
        if not ok:
            bug(STAGE, f"Entity HR cannot {act[:-1]} a vault document of their entity",
                {"as": hr[0], "doc": d["id"], "kind": d["kind"]}, err(r), "UAE HR decides Dubai documents")
            req("POST", f"/vault/documents/{d['id']}/{'reject' if act == 'rejected' else 'verify'}",
                json={"reason": VAULT_REJECT.get(d["id"])} if act == "rejected" else None)
        log.append((code, d["id"], d["kind"], act, hr[0]))
    left = items(req("GET", "/vault/queue"))
    exp = req("GET", "/org/expiring", params={"days": 60})
    soon = [(x.get("employee_name"), x.get("kind"), x.get("expiry_date"), x.get("days_left")) for x in exp]
    p = REPORTS / "vault_expiring_60_days.json"
    p.write_text(json.dumps(exp, indent=1, default=str), encoding="utf-8")
    log = keep("vault", {"acted": log, "expiring_60d": soon})["acted"]
    set_pending(vault_documents=[{"document": d["id"], "who": d["employee"]["employee_code"], "kind": d["kind"]}
                                 for d in left if d.get("status") == "pending"] or None)
    by = Counter(x[3] for x in log)
    has_visa = any("Ramesh Nair" == s[0] for s in soon)
    record(STAGE, "vault documents verified + expiring soon", not [d for d in left if d.get("status") == "pending"],
           f"decided {len(log)} {dict(by)}: {log}; queue left {len(left)}; expiring within 60 days {len(soon)}: {soon}"
           + ("" if has_visa else " (Ramesh Nair's visa expiring 22 Dec is NOT in /org/expiring - vault documents not counted)"),
           [p])
    if not has_visa:
        bug(STAGE, "Expiring-documents list (/org/expiring) ignores vault documents",
            {"GET": "/org/expiring?days=60"}, {"rows": soon},
            "Ramesh Nair's UAE visa (vault, expires 2026-12-22) and residence ID should be listed as expiring soon")


# ─────────────────────────────────────────────────────────────── 4. expenses and salary advances

HR_CUT = {8: "Customer lunch for 4 on 25 Nov: allowed at Rs 500 a head (Rs 2,000) under the client-entertainment "
             "rule; the rest is not reimbursable."}


@safe("expense claims finished (paid with November payroll)")
def expenses():
    log = []
    for c in req("GET", "/expenses/claims", params={"scope": "all", "status": "submitted"}):
        code = CODE.get((c.get("employee") or {}).get("id") or c.get("employee_id"))
        mgr = manager_code(code)
        note = {"P1011": "OK - customer visit to Chakan supplier", "P1010": "Approved, gauge calibration trip",
                "D3002": "Approved - Sharjah client visits", "D3008": "OK, site visit fuel and parking",
                "H2008": "Approved - spare SSD bought for the Hyderabad server"}.get(code, "Approved")
        ok, r = tcall(mgr, "POST", f"/expenses/claims/{c['id']}/manager/approve", json={"note": note})
        if not ok:
            bug(STAGE, "Manager cannot approve a direct report's expense claim",
                {"as": mgr, "POST": f"/expenses/claims/{c['id']}/manager/approve"}, err(r), "the manager approves")
            continue
        log.append((code, c["id"], f"manager {mgr} approved", r.get("status")))
    for c in req("GET", "/expenses/claims", params={"scope": "all", "status": "pending_hr"}):
        full = req("GET", f"/expenses/claims/{c['id']}")
        code = CODE.get((full.get("employee") or {}).get("id") or full.get("employee_id"))
        hr = who("D3005") if code and code.startswith("D") else ADMIN
        body = {"note": "Approved - paid with the November salary", "pay_now": False}
        if c["id"] in HR_CUT:
            food = [ln for ln in full.get("lines") or [] if (ln.get("category") or "").lower() in ("food", "meals", "meal")]
            big = max(food, key=lambda ln: float(ln.get("amount") or 0)) if food else None
            if big:
                cut = min(float(big.get("base_amount") or big.get("amount") or 0), 2000.0)
                body["lines"] = [{"line_id": big["id"], "approved_amount": cut, "note": HR_CUT[c["id"]]}]
            body["note"] = HR_CUT[c["id"]]
        ok, r = try_req("POST", f"/expenses/claims/{c['id']}/hr/approve", as_=hr, json=body)
        if not ok:
            if hr != ADMIN:
                bug(STAGE, "UAE HR cannot approve a Dubai expense claim",
                    {"as": hr[0], "POST": f"/expenses/claims/{c['id']}/hr/approve"}, err(r), "entity HR approves")
            ok, r = try_req("POST", f"/expenses/claims/{c['id']}/hr/approve", json=body)
        if not ok:
            bug(STAGE, "HR cannot approve an expense claim", {"POST": f"/expenses/claims/{c['id']}/hr/approve",
                                                              "json": body}, err(r), "HR approves (with a cut)")
            continue
        log.append((code, c["id"], f"HR approved{' with a cut' if 'lines' in body else ''}", r.get("status"),
                    r.get("total"), r.get("approved_total"), r.get("pay_now")))
    rows = req("GET", "/expenses/claims", params={"scope": "all"})
    by = Counter(x["status"] for x in rows)
    waiting = [(x["id"], x.get("approved_total"), x.get("currency"), x.get("payroll_month"), x.get("pay_now"))
               for x in rows if x["status"] == "approved"]
    log = keep("expenses", {"acted": log, "by_status": dict(by), "approved_for_payroll": waiting})["acted"]
    set_pending(expense_claims_submitted=None, expense_claims_pending_hr=None,
                expense_claims_for_nov_payroll=[{"claim": w[0], "approved": w[1], "currency": w[2]} for w in waiting])
    record(STAGE, "expense claims finished (paid with November payroll)",
           not by.get("submitted") and not by.get("pending_hr") and all(not w[4] for w in waiting),
           f"acted {len(log)}: {log}; all claims {dict(by)}; approved, waiting for the November payroll: {waiting}")


@safe("salary advances decided")
def advances():
    pay_hr = PAY_HR
    log = []
    for a in items(req("GET", "/advances", params={"status": "requested"})):
        code = CODE.get((a.get("employee") or {}).get("id") or a.get("employee_id"))
        if code == "P1015":
            ok, r = try_req("POST", f"/advances/{a['id']}/approve", as_=pay_hr, json={})
            act = "approved (recovered in the November payroll)"
        else:
            reason = ("Not approved: the advance policy covers medical and family emergencies only. Please speak to "
                      "Rania (UAE HR) if your father's treatment needs urgent help.")
            ok, r = try_req("POST", f"/advances/{a['id']}/reject", as_=pay_hr, json={"reason": reason})
            act = "rejected: " + reason
            if not ok:
                ok, r = try_req("POST", f"/advances/{a['id']}/reject", as_=who("D3005"), json={"reason": reason})
        if not ok:
            if "approve" in act and r.status == 409:
                bug(STAGE, "A salary advance asked on 30 Nov can't be approved on 1 Dec (limit re-checked for the new month)",
                    {"POST": f"/advances/{a['id']}/approve", "json": {}, "as": "admin@company.com (pay HR)",
                     "advance": {"id": a["id"], "who": f"{code} {a.get('name')}", "year": a.get("year"),
                                 "month": a.get("month"), "amount": a.get("amount"), "working": a.get("working")}},
                    err(r), "the limit is checked for the advance's own month (Nov: Rs 8,000 room, 29 paid days); "
                            "an advance asked on the last day of a month can still be approved before that month's "
                            "payroll, or the screen says it lapsed and the person asks again")
                log.append((code, a["id"], a.get("amount"), f"approve refused: {r.detail}", "requested"))
            else:
                bug(STAGE, "Pay HR cannot decide a salary advance", {"advance": a["id"], "who": code}, err(r),
                    "pay HR approves / rejects")
            continue
        log.append((code, a["id"], a.get("amount"), act, r.get("status")))
    rows = items(req("GET", "/advances"))
    by = Counter(x["status"] for x in rows)
    log = keep("advances", {"acted": log, "by_status": dict(by)})["acted"]
    left = [{"advance": x["id"], "who": f"{x.get('code')} {x.get('name')}", "amount": x.get("amount"),
             "act": "approve refused on 1 Dec (month rolled over) - see bug"} for x in rows if x["status"] == "requested"]
    set_pending(salary_advances=left or None)
    record(STAGE, "salary advances decided", not left,
           f"{log}; all advances {dict(by)} (nothing paid outside payroll)")


# ─────────────────────────────────────────────────────────────── 5. vendor bills

@safe("vendor bills (maker-checker)")
def bills():
    rows = items(req("GET", "/payees/bills"))
    by = Counter(x["status"] for x in rows)
    log = []
    for b in rows:
        if b["status"] in ("entered", "pending", "draft", "submitted", "pending_approval"):
            ok, r = try_req("POST", f"/payees/bills/{b['id']}/approve")
            log.append((b["id"], b["number"], "approved" if ok else err(r)))
    same = [b["id"] for b in rows if b.get("approved_by") and b.get("approved_by") == b.get("created_by")]
    rows = items(req("GET", "/payees/bills"))
    after = Counter(x["status"] for x in rows)
    keep("bills", {"before": dict(by), "acted": log, "after": dict(after)})
    set_pending(payee_bills_to_approve=None, payee_bills_approved_unpaid=[
        {"bill": b["id"], "number": b["number"], "net": b["net"]} for b in rows if b["status"] == "approved"] or None)
    record(STAGE, "vendor bills (maker-checker)", not same,
           f"bills by status {dict(by)}; approved now {log or 'none - all 11 were approved and paid in the browser on 30 Nov'}; "
           f"entered by Anusha (43), approved by the HR Head (1): same person on any bill: {same or 'none'}; "
           f"no payment batch created here")


# ─────────────────────────────────────────────────────────────── 6. helpdesk

REPLIES = {
    2: ("H2001", "Your UAN / PF member ID was keyed as MHPUN0987654000-0012 instead of -0021. Corrected in your profile; "
                 "the December payslip will show the right ID. Your PF balance is not affected.", "resolved"),
    4: ("H2001", "Faizan rolled back KB5048-test update and updated the Intel RST driver remotely. Please restart once; "
                 "if the blue screen comes back, bring the laptop to IT on the 2nd floor.", "resolved"),
    5: ("H2001", "Checked: 2 CL were deducted for 14-15 Oct but you had applied only for 14 Oct. The extra day is "
                 "credited back - your CL balance is now 5.", "resolved"),
    8: ("H2001", "New safety shoes (size 8) issued from the stores against your old pair. Collect them from Ganesh "
                 "Jadhav at the stores counter during the A shift.", "resolved"),
    10: ("H2001", "The daily wage revision (Rs 610 -> Rs 640 from 1 Oct) was approved after the October payroll was "
                  "closed. The arrears for October (26 days x Rs 30 = Rs 780) will be paid with the November salary.",
         "resolved"),
    11: ("D3005", "Your visa renewal is submitted to GDRFA (application 201/2026/xxxx). The medical is booked for "
                  "8 Dec at Al Karama; Emirates ID biometrics will follow. Please upload the new visa in Documents "
                  "once it is stamped.", "resolved"),
    12: ("H2001", "Your contractor ID card is printed. Collect it from the security cabin at Gate 1 with your Aadhaar; "
                  "the gate pass is linked to your face attendance.", "resolved"),
}


@safe("helpdesk replies, reopen, SLA")
def helpdesk():
    q = items(req("GET", "/help/tickets", params={"scope": "queue"}))
    log = []
    for t in q:
        if t["status"] not in ("open", "in_progress", "waiting"):
            continue
        hr_code, text, end = REPLIES.get(t["id"], ("H2001", "Done - please check and let us know.", "resolved"))
        hr = who(hr_code)
        if t["id"] == 4:
            if not t.get("assignee"):
                try_req("POST", f"/help/tickets/{t['id']}/assign", json={"assignee_id": EMP["H2008"]})
            ok0, r0 = tcall("H2008", "POST", f"/help/tickets/{t['id']}/messages",
                            data={"body": text, "internal": "false"})
            if not ok0:                                     # the IT category has no owners set up: HR answers
                why = err(r0)
                req("POST", f"/help/tickets/{t['id']}/messages", data={"body": text, "internal": "false"})
                log.append((t["id"], "IT category has no owner (Faizan can't be assigned / reply); HR replied", why))
        else:
            if t["status"] == "open":
                try_req("POST", f"/help/tickets/{t['id']}/status", as_=hr, json={"status": "in_progress",
                                                                                 "note": "Looking into it"})
            req("POST", f"/help/tickets/{t['id']}/messages", as_=hr, data={"body": text, "internal": "false"})
        ok, r = try_req("POST", f"/help/tickets/{t['id']}/status", as_=hr, json={"status": end, "note": "Resolved"})
        if not ok:
            ok, r = try_req("POST", f"/help/tickets/{t['id']}/status", json={"status": end, "note": "Resolved"})
        log.append((t["id"], t["number"], t["subject"], "replied + " + (end if ok else f"status failed {err(r)}")))
    # the employee reopens one; HR answers and resolves it again
    reopen = kept("helpdesk_reopen")
    if not reopen:
        t5 = req("GET", "/help/tickets/5")
        if t5["status"] == "resolved":
            ok, r = tcall("P1022", "POST", "/help/tickets/5/status",
                          json={"status": "reopen", "note": "The app still shows CL 4, not 5. Please check again."})
            step = {"reopen": ok and r.get("status"), "reopen_err": None if ok else err(r)}
            if ok:
                tcall("P1022", "POST", "/help/tickets/5/messages",
                      data={"body": "Screenshot: Leaves page shows Casual 4 available.", "internal": "false"})
                req("POST", "/help/tickets/5/messages", data={
                    "body": "Sorry - the credit was saved for 2027 by mistake. Corrected for 2026; the Leaves page now "
                            "shows CL 5. Please refresh the app.", "internal": "false"})
                r2 = req("POST", "/help/tickets/5/status", json={"status": "resolved", "note": "Balance corrected"})
                step["resolved_again"] = r2.get("status")
                ok3, r3 = tcall("P1022", "POST", "/help/tickets/5/rate", json={"rating": 4, "comment": "Fixed, thank you"})
                step["rated"] = ok3 if ok3 else err(r3)
            keep("helpdesk_reopen", step)
            reopen = step
    t5 = req("GET", "/help/tickets/5")
    q2 = items(req("GET", "/help/tickets", params={"scope": "queue"}))
    breach = items(req("GET", "/help/tickets", params={"scope": "queue", "breaching": "true"}))
    rep = req("GET", "/help/report", params={"start": "2026-11-01", "end": "2026-12-01"})
    p = REPORTS / "helpdesk_report_nov2026.json"
    p.write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    by = Counter(x["status"] for x in q2)
    log = keep("helpdesk", {"acted": log, "reopen": reopen, "by_status": dict(by)})["acted"]
    set_pending(helpdesk_tickets=[{"ticket": x["id"], "status": x["status"]} for x in q2
                                  if x["status"] in ("open", "in_progress", "waiting")] or None)
    record(STAGE, "helpdesk replies, reopen, SLA",
           not by.get("open") and not by.get("in_progress") and t5.get("reopened", 0) >= 1,
           f"replied/resolved {len(log)}: {[x[:2] + x[3:] for x in log]}; ticket 5 reopened by Sunita "
           f"{t5.get('reopened')}x -> {t5['status']} (rating {t5.get('rating')}); queue by status {dict(by)}; "
           f"breaching view {len(breach)}; report keys {list(rep)[:10]}", [p])


# ─────────────────────────────────────────────────────────────── 7. people side

@safe("benefit changes decided")
def benefits():
    pay_hr = PAY_HR
    log = []
    for c in items(req("GET", "/benefits/changes", params={"status": "requested"}, as_=pay_hr)):
        code = CODE.get((c.get("employee") or {}).get("id") or c.get("employee_id"))
        if code == "H2004":
            reason = ("Please add your mother's Aadhaar as age proof - the insurer needs it for parents above 55 - "
                      "and submit again before 15 Dec.")
            ok, r = try_req("POST", f"/benefits/changes/{c['id']}/reject", as_=pay_hr, json={"reason": reason})
            log.append((code, c["id"], "rejected", reason if ok else err(r)))
        else:
            ok, r = try_req("POST", f"/benefits/changes/{c['id']}/approve", as_=pay_hr)
            log.append((code, c["id"], "approved" if ok else err(r)))
    left = items(req("GET", "/benefits/changes", params={"status": "requested"}))
    log = keep("benefits", {"acted": log})["acted"]
    set_pending(benefit_changes=[{"change": c["id"]} for c in left] or None)
    record(STAGE, "benefit changes decided", not left and all(isinstance(x[2], str) for x in log),
           f"{log}; left {len(left)}")


@safe("assets acknowledged / back from repair")
def assets():
    log = []
    for aid, code in ((5, "H2014"), (21, "P1029")):
        a = req("GET", f"/assets/{aid}")
        if a["status"] == "assigned" and not a.get("acknowledged_at"):
            ok, r = tcall(code, "POST", f"/assets/{aid}/acknowledge")
            log.append((a["tag"], code, "acknowledged" if ok else err(r)))
            if not ok:
                bug(STAGE, "Asset holder cannot acknowledge receipt", {"as": code, "POST": f"/assets/{aid}/acknowledge"},
                    err(r), "the holder confirms receipt")
    a = req("GET", "/assets/18")
    if a["status"] == "in_repair":
        r = req("POST", "/assets/18/repair-back", json={"cost": 650, "condition": "good",
                                                        "note": "Chuck and carbon brushes replaced by Bosch service, Pune"})
        log.append((a["tag"], "HR", "back from repair", r.get("status")))
    st = {aid: (lambda x: (x["tag"], x["status"], bool(x.get("acknowledged_at"))))(req("GET", f"/assets/{aid}"))
          for aid in (5, 21, 18)}
    al = req("GET", "/assets/alerts")
    log = keep("assets", {"acted": log, "now": st})["acted"]
    set_pending(assets=None)
    record(STAGE, "assets acknowledged / back from repair",
           st[5][2] and st[21][2] and st[18][1] != "in_repair",
           f"{log}; now {st}; alerts {({k: len(v) if isinstance(v, list) else v for k, v in al.items()} if isinstance(al, dict) else len(al))}")


@safe("feedback request, 1:1 notes, award, feed answer")
def people_side():
    out = {}
    fr = call("P1010", "GET", "/feedback/requests")
    for r in fr.get("to_answer") or []:
        if r["status"] == "pending":
            ok, x = tcall("P1010", "POST", f"/feedback/requests/{r['id']}/answer", json={
                "to_id": r["requester"]["id"], "kind": "praise", "value_tag": "Ownership", "is_public": False,
                "objective_id": (r.get("objective") or {}).get("id"),
                "text": "The CAD library move is going well: the part numbering is clean and the check-in rules are "
                        "clear. Please write a one-page guide for the Quality team before the old server is switched off."})
            out["feedback_answered"] = ok if ok else err(x)
    one = call("P1002", "GET", "/one-on-ones/2")
    if not (one.get("shared_notes") or "").strip():
        call("P1002", "PUT", "/one-on-ones/2", json={
            "shared_notes": "Prep for 3 Dec: PDM migration is 70 % done; Bob's last day is coming up - agree the "
                            "hand-over list of drawings and who takes the CAD library admin rights."})
        call("P1002", "PUT", "/one-on-ones/2/private-notes", json={
            "private_notes": "Ask about a possible rehire later; check the open CAD licence request."})
        tcall("P1002", "POST", "/one-on-ones/2/items", json={"kind": "action", "text": "Hand-over list of open drawings",
                                                             "owner_id": EMP["P1011"]})
        tcall("P1011", "POST", "/one-on-ones/2/items", json={"kind": "agenda", "text": "Who gets the PDM admin rights?"})
    one = call("P1002", "GET", "/one-on-ones/2")
    out["one_on_one"] = {"status": one.get("status"), "notes": bool(one.get("shared_notes")),
                         "items": len(one.get("items") or one.get("agenda") or [])}
    aw = next(a for a in req("GET", "/awards") if a["id"] == 1)
    if aw["status"] == "open":
        w = req("POST", "/awards/1/winner", json={
            "nominee_id": EMP["P1012"], "citation": "For stopping CNC-03 on a loose chuck guard and reporting the near "
                                                    "miss - safety before output."})
        out["award"] = {"winner": "P1012 Ramesh Bhosale", "post": w.get("post_id"), "document": w.get("document_id")}
    aw = next(a for a in req("GET", "/awards") if a["id"] == 1)
    out["award_now"] = {"status": aw["status"], "winner": (aw.get("winner") or {}).get("name") if isinstance(
        aw.get("winner"), dict) else aw.get("winner"), "post": aw.get("post_id"), "document": aw.get("document_id")}
    post = req("GET", "/feed/posts/4")
    mine = [c for c in post.get("comments") or [] if c["author"]["id"] == EMP["H2001"]]
    if not mine:
        req("POST", "/feed/posts/4/comments", json={
            "text": "@Kavitha Yes - the policy covers either your parents or your parents-in-law (not both). Add them on "
                    "the Benefits page with the relation 'Father-in-law' / 'Mother-in-law' before 15 Dec."})
    post = req("GET", "/feed/posts/4")
    out["feed_comments"] = [(c["author"]["name"], c["text"][:60]) for c in post.get("comments") or []]
    out = keep("people_side", out)
    set_pending(feedback_request=None, award_open=None, feed_question=None,
                one_on_one_upcoming={"id": 2, "who": "Carol with Bob, 3 Dec 16:00", "notes": "prep notes added"})
    ok = out.get("award_now", {}).get("status") != "open" and len(out["feed_comments"]) >= 2 and \
        out["one_on_one"]["notes"]
    record(STAGE, "feedback request, 1:1 notes, award, feed answer", ok, json.dumps(out, default=str))


SURVEY_ANSWERS = {"P1013": [4, 4, 3, 4, "Night shift canteen closes too early."],
                  "P1014": [4, 3, 3, 3, "VMC coolant smell - need better extraction."],
                  "P1015": [5, 4, 4, 4, ""], "P1016": [3, 4, 3, 3, "Welding masks are old."],
                  "P1018": [4, 4, 4, 4, ""], "P1022": [4, 5, 4, 5, "Thank you for the creche tie-up."],
                  "P1024": [5, 4, 4, 5, ""], "P1027": [4, 4, 3, 4, "Need an insulated tool kit."],
                  "P1029": [4, 3, 3, 4, "Stores needs a second forklift on Mondays."],
                  "P1030": [3, 3, 3, 3, "Forklift battery charging point is too far."]}


@safe("survey closed and results read")
def survey():
    s = req("GET", "/surveys/admin/1")
    got = []
    if s["status"] == "open":
        for code, vals in SURVEY_ANSWERS.items():
            ok, sv = tcall(code, "GET", "/surveys/1")
            if not ok:
                got.append((code, f"read {sv.status}"))
                continue
            ans = {}
            for q, v in zip(sv.get("questions") or [], vals):
                if v == "" and not q.get("required"):
                    continue
                ans[str(q["id"])] = v
            ok, r = tcall(code, "POST", "/surveys/1/answer", json={"answers": ans})
            got.append((code, True if ok else f"{r.status} {str(r.detail)[:80]}"))
        req("POST", "/surveys/admin/1/close", json={"stop_repeat": True})
    res = req("GET", "/surveys/admin/1/results")
    x = req("GET", "/surveys/admin/1/export", raw=True)
    p = save(x, REPORTS, "pune_pulse_nov2026_results_closed.xlsx")
    rows = xlsx_rows(p)
    pj = REPORTS / "pune_pulse_nov2026_results.json"
    pj.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    qsum = []
    for q in res.get("questions") or []:
        qsum.append((q.get("text", "")[:40], q.get("average") or q.get("avg") or q.get("score"), q.get("count") or q.get("n")))
    got = keep("survey", {"answers": got, "invited": res.get("invited"), "answered": res.get("answered"),
                          "rate": res.get("rate")})["answers"]
    set_pending(survey_open=None)
    s = req("GET", "/surveys/admin/1")
    record(STAGE, "survey closed and results read", s["status"] != "open" and (res.get("answered") or 0) >= 10,
           f"new answers {got}; closed: {s['status']}; invited {res.get('invited')} answered {res.get('answered')} "
           f"rate {res.get('rate')}%; per question {qsum}; export {len(rows)} rows", [p, pj])


# ─────────────────────────────────────────────────────────────── 8. letters

LETTER_PLAN = [  # code, type, extra fields, publish to the employee
    ("P1033", "employment_verification_letter", {"note": "For the HDFC home-loan application"}, True),
    ("P1012", "experience_letter", {}, False),
    ("P1016", "warning_letter", {"subject": "Warning: welding without the face shield",
                                 "message": "On 24 November 2026 at 15:40 you were seen MIG welding on Line 2 without your "
                                            "face shield, after a verbal warning on 12 November. This breaks the plant "
                                            "safety rule 4.2. Any repeat will lead to disciplinary action."}, False),
    ("H2010", "salary_revision_letter", {"effective_date": "01 January 2027", "revised_salary": "46000",
                                         "note": "Annual revision 2027"}, False),
    ("P1019", "promotion_letter", {"new_position": "Senior CNC Setter", "effective_date": "01 January 2027"}, False),
    ("N4003", "employment_verification_letter", {"note": "Visa application - Schengen"}, True),
    ("N4005", "confirmation_letter", {}, False),
    ("D3002", "employment_verification_letter", {"note": "Salary certificate for the bank"}, True),
    ("D3003", "experience_letter", {}, False),
]


def _letter_check(p: Path, entity: int, code: str) -> tuple[bool, list[str]]:
    text = pdf_text(p)
    low = " ".join(text.split()).lower()
    legal, words = ENTITY_HEAD[entity]
    problems = []
    if legal.lower() not in low:
        problems.append(f"missing '{legal}'")
    problems += [f"missing '{w}'" for w in words if w.lower() not in low]
    problems += [f"contains '{f}'" for f in FORBIDDEN if f in low]
    others = [n for e, (n, _) in ENTITY_HEAD.items() if e != entity and n.lower() in low]
    problems += [f"shows another entity '{n}'" for n in others]
    if "acme" in low:
        problems.append("contains 'acme'")
    nm = people()[EMP[code]]["name"]
    if nm.split()[0].lower() not in low:
        problems.append(f"employee name {nm} missing")
    return not problems, problems


@safe("letters generated and letterhead checked")
def letters():
    results, files = [], []
    made = kept("letters") or {}
    for code, kind, extra, publish in LETTER_PLAN:
        eid = EMP[code]
        ent = people()[eid].get("entity_id")
        key = f"{code}-{kind}"
        p = LETTERS / f"{code}_{kind}.pdf"
        if key not in made or not p.exists():
            ok, r = try_req("POST", "/documents/generate", json={"employee_id": eid, "document_type": kind, **extra},
                            raw=True)
            if not ok:
                results.append((code, kind, "generate failed", err(r)))
                bug(STAGE, f"Letter '{kind}' cannot be generated", {"POST": "/documents/generate",
                                                                    "json": {"employee_id": eid, "document_type": kind, **extra}},
                    err(r), "HR generates the letter as a PDF")
                continue
            p.write_bytes(r.content)
            docs = req("GET", "/documents", params={"employee_id": eid, "document_type": kind}).get("documents") or []
            doc = max(docs, key=lambda d: d["id"]) if docs else {}
            made[key] = {"doc": doc.get("id"), "file": str(p), "filename": doc.get("filename"), "entity": ent}
            if publish and doc.get("id"):
                okp, rp = try_req("POST", f"/documents/{doc['id']}/publish")
                made[key]["published"] = okp if okp else err(rp)
            keep("letters", made)
        good, problems = _letter_check(p, ent, code)
        files.append(p)
        results.append((code, kind, f"entity {ent}", "PASS" if good else "FAIL", problems))
    for key, m in made.items():                             # the employee downloads a published letter
        if m.get("published") is True and not m.get("employee_download"):
            code = key.split("-")[0]
            ok, r = tcall(code, "GET", f"/documents/download/{m['filename']}", raw=True)
            if ok:
                p2 = LETTERS / f"{code}_downloaded_by_employee.pdf"
                p2.write_bytes(r.content)
                m["employee_download"] = r.content == Path(m["file"]).read_bytes() or "different bytes"
            else:
                m["employee_download"] = err(r)
    keep("letters", made)
    aw = next((a for a in req("GET", "/awards") if a["id"] == 1), {})
    if aw.get("document_id"):                               # the Safety Star certificate (made by the award)
        docs = req("GET", "/documents", params={"employee_id": EMP["P1012"]}).get("documents") or []
        cert = next((d for d in docs if d["id"] == aw["document_id"]), None)
        if cert:
            ok, r = try_req("GET", f"/documents/download/{cert['filename']}", raw=True)
            if ok:
                p = LETTERS / "P1012_award_certificate_safety_star.pdf"
                p.write_bytes(r.content)
                good, problems = _letter_check(p, 1, "P1012")
                files.append(p)
                results.append(("P1012", "award_certificate", "entity 1", "PASS" if good else "FAIL", problems))
    fails = [x for x in results if x[3] != "PASS"]
    for x in fails:
        if x[2] != "generate failed":
            bug(STAGE, f"Letterhead wrong on {x[1]} ({x[0]})", {"POST": "/documents/generate", "employee": x[0],
                                                               "type": x[1]}, {"problems": x[4]},
                "the entity's own legal name and address; no Acme / Cyber Towers")
    first = pdf_text(LETTERS / "P1033_employment_verification_letter.pdf") if (
        LETTERS / "P1033_employment_verification_letter.pdf").exists() else ""
    ref = next((w for w in first.split() if w.startswith("AT/")), None)
    record(STAGE, "letters generated and letterhead checked", not fails,
           f"{len(results)} letters: " + "; ".join(f"{c} {k} {e}: {v}{(' ' + str(pr)) if pr else ''}"
                                                    for c, k, e, v, pr in results)
           + f"; published + employee download: { {k: v.get('employee_download') for k, v in made.items() if v.get('published')} }"
           + (f"; note: reference number still uses the old prefix '{ref}'" if ref else ""), files)
    content = []                                            # other text checks (not the letterhead verdict)
    for code, kind, _, _ in LETTER_PLAN:
        p = LETTERS / f"{code}_{kind}.pdf"
        if not p.exists():
            continue
        t = " ".join(pdf_text(p).split())
        emp_ids = sorted(set(re.findall(r"Employee ID (\S+)", t)))
        if emp_ids and code not in emp_ids:
            content.append((code, kind, f"Employee ID printed as {emp_ids}, not the code {code}"))
    cert = LETTERS / "P1012_award_certificate_safety_star.pdf"
    if cert.exists() and "Ltd.." in " ".join(pdf_text(cert).split()):
        content.append(("P1012", "award_certificate", "'Shreeji Auto Components Pvt. Ltd..' (double full stop)"))
    keep("letters_content", content)
    record(STAGE, "letters: other text checks", not content, f"{content or 'none'}")
    ids = [c for c in content if "Employee ID" in c[2]]
    if ids:
        bug(STAGE, "Letters print 'Employee ID EMP00nn' (database id) instead of the employee code",
            {"POST": "/documents/generate", "json": {"employee_id": EMP["D3002"], "document_type": "employment_verification_letter"}},
            {"pdf_text": ids[:4]}, "the employee code (D3002, N4003, P1033 ...) that is on the ID card and payslip")
    if any("double" in c[2] for c in content):
        bug(STAGE, "Award certificate text ends the company name with a double full stop",
            {"POST": "/awards/1/winner", "document": "award_certificate"},
            {"pdf_text": "in recognition of outstanding work at Shreeji Auto Components Pvt. Ltd.."},
            "one full stop when the legal name already ends with 'Ltd.'")
    if ref:
        bug(STAGE, "Letter reference numbers use the old 'AT/' (AcmeTech) prefix",
            {"POST": "/documents/generate", "employee": "P1033", "type": "employment_verification_letter"},
            {"ref_no": ref, "code": "backend/app/routers/documents.py: ref_no = f\"AT/{type[:3]}/...\""},
            "a prefix from the entity (e.g. SAC/ for Shreeji, NSS/ for Nexora) or a setting, not the demo 'AT/'")


# ─────────────────────────────────────────────────────────────── 9. reports

def _rb(name: str, definition: dict, fmt="xlsx") -> tuple[Path, int, list[list]]:
    r = req("POST", "/report-builder/run", json={"definition": definition, "name": name, "format": fmt}, raw=True)
    p = REPORTS / f"{name.lower().replace(' ', '_').replace('/', '-')}.{fmt}"
    p.write_bytes(r.content)
    rows = xlsx_rows(p) if fmt == "xlsx" else list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    return p, int(r.headers.get("X-Report-Rows", "0") or 0), rows


def _num(rows, col_name_part: str) -> float:
    head_i = next((i for i, r in enumerate(rows) if len([c for c in r if c is not None]) > 1 and
                   all(isinstance(c, str) for c in r if c is not None) and
                   any(isinstance(c, str) and col_name_part.lower() in c.lower() for c in r)), None)
    if head_i is None:
        return 0.0
    head = rows[head_i]
    j = next(i for i, c in enumerate(head) if isinstance(c, str) and col_name_part.lower() in c.lower())
    tot = 0.0
    for r in rows[head_i + 1:]:
        v = r[j] if j < len(r) else None
        if isinstance(v, (int, float)):
            tot += v
        elif isinstance(v, str):
            try:
                tot += float(v.replace(",", ""))
            except ValueError:
                pass
    return tot


def _leaving_statuses() -> list[str]:
    cat = req("GET", "/report-builder/catalogue")
    emp = next(d for d in cat["datasets"] if d["key"] == "employees")
    opts = next((f.get("options") or [] for f in emp["fields"] if f["key"] == "employment_status"), [])
    return [o for o in opts if any(w in o.lower() for w in ("notice", "exit", "resign", "terminat", "left", "relieved"))]         or ["notice"]


@safe("reports and analytics exported")
def reports():
    tpl = {t["key"]: t["definition"] for t in req("GET", "/report-builder/templates")}
    out, files = [], []
    nov = [{"field": "date", "op": "between", "value": ["2026-11-01", "2026-11-30"]}]
    defs = {
        "Headcount by department and site": tpl["headcount"],
        "Late arrivals November 2026": {**tpl["late_by_department"], "filters": nov + [{"field": "late", "op": "is", "value": True}]},
        "Overtime hours by site November 2026": {**tpl["overtime_by_site"],
                                                 "filters": nov + [{"field": "overtime_minutes", "op": "gt", "value": 0}]},
        "Leave taken by type 2026": tpl["leave_by_type"],
        "Payroll cost by department October 2026": {**tpl["payroll_cost"], "filters": [
            {"field": "year", "op": "eq", "value": 2026}, {"field": "month", "op": "eq", "value": 10}]},
        "Open helpdesk tickets by category": tpl["open_tickets"],
        "Attendance November 2026 by site": {"dataset": "attendance", "filters": nov, "group_by": [{"field": "site"}],
                                             "aggregates": [{"fn": "count"}, {"fn": "sum", "field": "worked_hours"},
                                                            {"fn": "count_distinct", "field": "employee_id"}],
                                             "sort": [{"field": "site", "dir": "asc"}]},
        "Leavers and notice 2026": {"dataset": "employees", "match": "any", "fields": [
            "employee_name", "employee_code", "department", "site", "join_date", "last_working_day", "employment_status"],
            "filters": [{"field": "employment_status", "op": "in", "value": _leaving_statuses()},
                        {"field": "employee_active", "op": "is", "value": False}]},
    }
    for name, d in defs.items():
        ok, res = True, None
        try:
            p, n, rows = _rb(name, d)
        except ApiError as e:
            out.append((name, "FAILED", err(e)))
            if "Payroll" in name or "Attendance" in name or "Late" in name or "Overtime" in name:
                bug(STAGE, f"Report builder refuses '{name}'", {"POST": "/report-builder/run", "definition": d}, err(e),
                    "the report runs (the same fields the catalogue offers)")
            continue
        files.append(p)
        summary = {"rows": n}
        if "Headcount" in name:
            summary["people"] = _num(rows, "count")
        if "Overtime" in name:
            summary["ot_hours"] = round(_num(rows, "overtime"), 1)
        if "Leave taken" in name:
            summary["days"] = _num(rows, "days")
        if "Payroll cost" in name:
            hi = next(i for i, r in enumerate(rows) if "Currency" in r)
            h = rows[hi]
            ci, gi, ni = h.index("Currency"), next(i for i, c in enumerate(h) if c and "Gross" in c),                 next(i for i, c in enumerate(h) if c and "Net" in c)
            per = defaultdict(lambda: [0.0, 0.0])
            for r in rows[hi + 1:]:
                if r and r[ci] and isinstance(r[gi], (int, float)):
                    per[r[ci]][0] += r[gi]
                    per[r[ci]][1] += r[ni] or 0
            summary["by_currency"] = {c: {"gross": round(g, 2), "net": round(n, 2)} for c, (g, n) in per.items()}
        if "Attendance" in name:
            summary["records"] = _num(rows, "count")
        out.append((name, p.name, summary))
    pcsv, ncsv, _ = _rb("Headcount by department and site", tpl["headcount"], fmt="csv")
    files.append(pcsv)
    out.append(("Headcount (csv)", pcsv.name, {"rows": ncsv}))
    an = {}
    for path, params in (("/analytics/dashboard", None), ("/analytics/attrition", None),
                         ("/analytics/org/headcount", None), ("/analytics/org/attendance", {"month": 11, "year": 2026}),
                         ("/analytics/org/leave", {"year": 2026})):
        ok, r = try_req("GET", path, params=params)
        an[path] = r if ok else err(r)
    pa = REPORTS / "analytics_snapshot_2026-12-01.json"
    pa.write_text(json.dumps(an, indent=1, default=str), encoding="utf-8")
    files.append(pa)
    r = req("GET", "/reports/timesheet.xlsx", params={"start": "2026-11-01", "end": "2026-11-30"}, raw=True)
    pt = save(r, REPORTS, "timesheet_november_2026.xlsx")
    files.append(pt)
    out.append(("Timesheet November (reports)", pt.name, {"rows": len(xlsx_rows(pt))}))
    ok, r = try_req("GET", "/compliance/registers.xlsx", params={"year": 2026, "month": 10, "entity_id": 1}, raw=True)
    if ok:
        pr = save(r, REPORTS, "factory_registers_october_2026.xlsx")
        files.append(pr)
        out.append(("Statutory registers Oct (India)", pr.name, {"rows": len(xlsx_rows(pr))}))
    # sanity: headcount vs the employee list
    active = sum(1 for e in people().values() if e.get("is_active"))
    hc = next((x[2].get("people") for x in out if x[0].startswith("Headcount by")), None)
    att = an.get("/analytics/attrition")
    keep("reports", {"out": out, "active": active})
    sane = hc == active
    record(STAGE, "reports and analytics exported", sane and not [x for x in out if x[1] == "FAILED"],
           f"{out}; headcount report {hc} vs {active} active employees; attrition "
           f"{json.dumps(att, default=str)[:300]}", files)


# ─────────────────────────────────────────────────────────────── blockers for November payroll

@safe("November payroll readiness")
def readiness():
    issues = []
    lp = req("GET", "/leaves/pending")
    nov_lp = [x for x in lp if x["start_date"] <= "2026-11-30"]
    if nov_lp:
        issues.append(f"{len(nov_lp)} Oct/Nov leaves still pending")
    ts = req("GET", "/timesheets", params={"year": 2026, "month": 11})["rows"]
    uns = [CODE.get(r["employee_id"]) for r in ts if not r["signed"]]
    if uns:
        issues.append(f"November timesheets unsigned: {uns}")
    zero = [CODE.get(r["employee_id"]) for r in ts if not (r["present"] + r["leave"] + r["half_day"])]
    if zero:
        issues.append(f"no November attendance or leave (payroll fails for them, as in October): {zero}")
    pend_ot = [e for e in kept("timeguard", {}).get("open_after_by_kind", {}).items() if e[0] == "unapproved_ot"]
    if pend_ot:
        issues.append(f"unapproved overtime days in November (not paid under the factory rule): {pend_ot[0][1]}")
    cl = Counter(x["status"] for x in req("GET", "/expenses/claims", params={"scope": "all"}))
    if cl.get("submitted") or cl.get("pending_hr"):
        issues.append(f"expense claims not finished {dict(cl)}")
    adv = Counter(x["status"] for x in items(req("GET", "/advances")))
    if adv.get("requested"):
        issues.append(f"advances undecided {adv['requested']}")
    nc = items(req("GET", "/advances/not-computed", params={"year": 2026, "month": 11})) if True else []
    ok, inp = try_req("GET", "/payroll/inputs/sheet.xlsx", params={"year": 2026, "month": 11}, raw=True)
    if ok:
        p = save(inp, REPORTS, "payroll_inputs_sheet_november_2026.xlsx")
        rows = xlsx_rows(p)
    else:
        p, rows = None, []
    no_salary = [e.get("employee_code") for e in people().values()
                 if e.get("is_active") and not (e.get("monthly_salary") or e.get("pay_rate"))]
    if no_salary:
        issues.append(f"active people with no salary / rate: {no_salary}")
    no_bank = []
    for e in people().values():
        if e.get("is_active") and e.get("warnings"):
            no_bank.append((e.get("employee_code"), e["warnings"]))
    tg = kept("timeguard") or {}
    if tg.get("open_after"):
        issues.append(f"TimeGuard November exceptions still open: {tg.get('open_after')} {tg.get('open_after_by_kind')}")
    keep("readiness", {"issues": issues, "advances_not_computed": nc, "inputs_rows": len(rows), "warnings": no_bank})
    record(STAGE, "November payroll readiness", not [i for i in issues if "TimeGuard" not in i],
           f"issues: {issues or 'none'}; advances not computed in Nov: {nc}; payroll inputs sheet rows {len(rows)}; "
           f"employee warnings: {no_bank[:10]}", [p] if p else [])


@safe("finding: sign-in codes in the messaging log")
def otp_log():
    rows = items(req("GET", "/messaging/log"))
    codes = [r for r in rows if "your code to sign in" in (r.get("body") or "")]
    if codes:
        x = codes[0]
        bug(STAGE, "Sign-in (MFA) codes are shown in clear text in the messaging log",
            {"GET": "/messaging/log", "as": "admin@company.com"},
            {"rows_with_codes": len(codes), "example": {"channel": x.get("channel"), "to": x.get("to"),
                                                        "body": "<6 digits> is your code to sign in. ...",
                                                        "created_at": x.get("created_at")}},
            "mask the code in the log (e.g. '•••••• is your code to sign in'); any HR admin can read another HR "
            "person's live code and get past their second step")
    record(STAGE, "finding: sign-in codes in the messaging log", not codes,
           f"{len(codes)} log rows show a live sign-in code in clear text (codes not used)")


# ─────────────────────────────────────────────────────────────── main

FEATURES = {"attendance": [leaves, corrections_overtime, comp_offs, timeguard, timesheets], "tax": [tax],
            "vault": [vault], "money": [expenses, advances], "bills": [bills], "helpdesk": [helpdesk],
            "people": [benefits, assets, people_side, survey], "letters": [letters], "reports": [reports],
            "readiness": [readiness, otp_log]}


def main():
    wanted = [a for a in sys.argv[1:] if not a.startswith("--")] or list(FEATURES)
    msg = req("GET", "/messaging/settings")
    acct = req("GET", "/payouts/accounts", params={"entity_id": 1})
    record(STAGE, "safety: messaging test, no payout provider", msg.get("provider") == "test" and acct.get("provider") == "none",
           f"messaging provider {msg.get('provider')}; payout provider {acct.get('provider')}")
    for k in wanted:
        print(f"\n=== {k}")
        for fn in FEATURES[k]:
            fn()
    print(json.dumps({"pending": list((load_state().get("pending") or {}).keys())}, indent=1))


if __name__ == "__main__":
    main()
