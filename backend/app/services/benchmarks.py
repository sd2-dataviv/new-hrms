"""
Roadmap 28 Q: salary benchmarking (pay HR only).

  upload(db, hr, file, ...)        a market sheet (Excel / CSV): job code / title, level, region, P10-P90
  suggest_maps / save_maps / save_regions   survey jobs -> our designations (and grades), regions -> sites
  market_for(db, designation, location_id, grade_id)   the matching rate, aged to today (latest source wins)
  roles(db, ...)                   by role (designation x site / grade): our P25 / median / P75, the band, the
                                   compa-ratio, the market, our median as % of the market's, the legal minimum
  people / sites / attrition / equity / offer_check / revision_market / roles_xlsx

Pay is compared as a month (daily x 26, hourly x 208), or as the yearly CTC when the market file is on CTC.
Equity hides any group smaller than the minimum (default 5).
"""
from __future__ import annotations

import io
import json
import re
from datetime import date, datetime, timedelta
from statistics import median

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.benchmark import MarketMap, MarketRate, MarketSource, RegionMap
from app.models.employee import Employee

KEY = "benchmarks"
DEFAULTS = {"ageing_pct": 8.0, "min_group": 5, "revision_market_guideline": False}
HEADERS = {
    "job_code": ["job code", "code", "survey code", "role code", "job id"],
    "job_title": ["job title", "title", "role", "job", "position", "designation", "job name"],
    "level": ["level", "grade", "band", "career level"],
    "region": ["region", "city", "location", "zone", "state"],
    "p10": ["p10", "10th", "10th percentile", "percentile 10"],
    "p25": ["p25", "25th", "25th percentile", "percentile 25", "q1", "lower quartile"],
    "p50": ["p50", "median", "50th", "50th percentile", "percentile 50"],
    "p75": ["p75", "75th", "75th percentile", "percentile 75", "q3", "upper quartile"],
    "p90": ["p90", "90th", "90th percentile", "percentile 90"],
}


def _err(loc: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", loc], "msg": msg, "type": "value_error"}])


def settings_of(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {**DEFAULTS, **{k: saved[k] for k in DEFAULTS if k in saved}}


def save_settings(db: Session, data: dict) -> dict:
    s = settings_of(db)
    if data.get("ageing_pct") is not None:
        v = float(data["ageing_pct"])
        if not 0 <= v <= 50:
            raise _err("ageing_pct", "0 to 50 % a year")
        s["ageing_pct"] = v
    if data.get("min_group") is not None:
        v = int(data["min_group"])
        if not 3 <= v <= 50:
            raise _err("min_group", "3 to 50 people")
        s["min_group"] = v
    if data.get("revision_market_guideline") is not None:
        s["revision_market_guideline"] = bool(data["revision_market_guideline"])
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=json.dumps(s)))
    else:
        row.value = json.dumps(s)
    db.commit()
    return s


def _norm(v) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(v or "").lower()).strip()


def job_key(code, title) -> str:
    return (_norm(code) or _norm(title))[:160]


# ─────────────────────────────────────────────────────────────── the market sheet

def _rows(file_name: str, data: bytes) -> list[list]:
    name = (file_name or "").lower()
    if name.endswith(".csv"):
        import csv
        return list(csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace"))))
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise _err("file", "Not an Excel file we can read: save it as .xlsx or .csv") from None
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    raise _err("file", "An .xlsx or .csv file")


def _num(v) -> float | None:
    if v in (None, ""):
        return None
    try:
        return round(float(str(v).replace(",", "").strip()), 2)
    except ValueError:
        return None


def upload(db: Session, hr, file_name: str, data: bytes, name: str, as_of: date, currency: str = "INR",
           basis: str = "monthly", ageing_pct: float | None = None) -> dict:
    if len((name or "").strip()) < 3:
        raise _err("name", "The source, e.g. \"Aon 2026, manufacturing, West India\"")
    if basis not in ("monthly", "ctc_year"):
        raise _err("basis", "Monthly fixed pay, or the yearly CTC")
    if as_of > date.today():
        raise _err("as_of", "Not a future date")
    rows = _rows(file_name, data)
    header_at, cols = None, {}
    for i, r in enumerate(rows[:10]):
        found = {}
        for j, v in enumerate(r):
            n = _norm(v)
            for key, names in HEADERS.items():
                if key not in found and (n == key.replace("_", " ") or n in names):
                    found[key] = j
        if "p50" in found and ("job_title" in found or "job_code" in found):
            header_at, cols = i, found
            break
    if header_at is None:
        raise _err("file", "No header row with a job (code or title) and a median / P50 column")
    src = MarketSource(name=name.strip()[:150], as_of=as_of, currency=(currency or "INR").upper()[:3], basis=basis,
                       ageing_pct=ageing_pct, file_name=(file_name or "")[:200], uploaded_by=getattr(hr, "id", None))
    db.add(src)
    db.flush()
    n, skipped = 0, []
    for i, r in enumerate(rows[header_at + 1:], start=header_at + 2):
        def cell(k):
            return r[cols[k]] if k in cols and cols[k] < len(r) else None
        title, code = cell("job_title"), cell("job_code")
        p50 = _num(cell("p50"))
        if not (title or code):
            continue
        ps = {k: _num(cell(k)) for k in ("p10", "p25", "p75", "p90")}
        order = [x for x in (ps["p10"], ps["p25"], p50, ps["p75"], ps["p90"]) if x is not None]
        if p50 is None or p50 <= 0 or order != sorted(order):
            skipped.append(i)
            continue
        db.add(MarketRate(source_id=src.id, job_key=job_key(code, title), job_code=str(code or "")[:60] or None,
                          job_title=str(title or "")[:150] or None, level=str(cell("level") or "")[:60] or None,
                          region=str(cell("region") or "")[:80] or None, p50=p50, **ps))
        n += 1
    if not n:
        db.rollback()
        raise _err("file", "No rows with a job and a median (P10 ≤ P25 ≤ P50 ≤ P75 ≤ P90)")
    db.commit()
    return {"source_id": src.id, "rows": n, "skipped_rows": skipped[:50], "suggested": suggest_maps(db, src)}


def suggest_maps(db: Session, src: MarketSource) -> list[dict]:
    """Survey jobs whose title matches one of our designations exactly (no map yet)."""
    ours = {_norm(d): d for (d,) in db.query(Employee.designation).filter(Employee.designation.isnot(None)).distinct()}
    mapped = {m.job_key for m in db.query(MarketMap.job_key)}
    out, seen = [], set()
    for r in db.query(MarketRate).filter(MarketRate.source_id == src.id):
        if r.job_key in mapped or r.job_key in seen:
            continue
        seen.add(r.job_key)
        hit = ours.get(_norm(r.job_title))
        out.append({"job_key": r.job_key, "job_title": r.job_title, "job_code": r.job_code, "designation": hit})
    return out


def save_maps(db: Session, hr, items: list[dict]) -> int:
    """A survey job maps to one or more of our designations (e.g. the A, B and C shift supervisors): an item's
    `designations` list, or several items for the same job. A job's earlier maps are replaced once. Returns
    the jobs mapped."""
    by_key: dict[str, dict] = {}
    for it in items or []:
        key = str(it.get("job_key") or "").strip()[:160]
        if not key:
            continue
        names = it.get("designations") if isinstance(it.get("designations"), list) else [it.get("designation")]
        row = by_key.setdefault(key, {"names": [], "grade_id": None})
        row["names"] += [str(n).strip()[:100] for n in names if n and str(n).strip()]
        row["grade_id"] = row["grade_id"] or it.get("grade_id") or None
    n = 0
    for key, row in by_key.items():
        for old in db.query(MarketMap).filter(MarketMap.job_key == key):
            db.delete(old)
        for name in dict.fromkeys(row["names"]):
            db.add(MarketMap(job_key=key, designation=name, grade_id=row["grade_id"], created_by=getattr(hr, "id", None)))
        n += bool(row["names"])
    db.commit()
    return n


def save_regions(db: Session, items: list[dict]) -> int:
    for r in db.query(RegionMap):
        db.delete(r)
    n = 0
    for it in items or []:
        if it.get("region") and it.get("location_ids"):
            db.add(RegionMap(region=str(it["region"])[:80], location_ids=[int(x) for x in it["location_ids"]]))
            n += 1
    db.commit()
    return n


def _age(src: MarketSource, s: dict, on: date) -> float:
    pct = src.ageing_pct if src.ageing_pct is not None else s["ageing_pct"]
    years = max(0.0, (on - src.as_of).days / 365.0)
    return (1 + float(pct) / 100) ** years


def market_for(db: Session, designation: str | None, location_id: int | None = None, grade_id: int | None = None,
               on: date | None = None, _cache: dict | None = None) -> dict | None:
    """The market rate for a role at a site, aged to `on`: the latest active source with a mapped job; the region
    mapped to the site first, else a row with no region."""
    if not designation:
        return None
    key = (_norm(designation), location_id, grade_id)
    if _cache is not None and key in _cache:
        return _cache[key]
    on = on or date.today()
    s = settings_of(db)
    maps = [m for m in db.query(MarketMap) if _norm(m.designation) == key[0]]
    maps = [m for m in maps if m.grade_id in (None, grade_id)] or maps
    out = None
    if maps:
        keys = [m.job_key for m in maps]
        regions = {r.region.lower() for r in db.query(RegionMap) if location_id and location_id in (r.location_ids or [])}
        for src in db.query(MarketSource).filter(MarketSource.is_active == True).order_by(MarketSource.as_of.desc(),  # noqa: E712
                                                                                         MarketSource.id.desc()):
            rates = db.query(MarketRate).filter(MarketRate.source_id == src.id, MarketRate.job_key.in_(keys)).all()
            pick = next((r for r in rates if (r.region or "").lower() in regions), None) or \
                next((r for r in rates if not r.region), None) or (rates[0] if rates and not regions else None)
            if pick is None:
                continue
            f = _age(src, s, on)
            vals = {k: round(getattr(pick, k) * f, 2) if getattr(pick, k) is not None else None
                    for k in ("p10", "p25", "p50", "p75", "p90")}
            out = {**vals, "source": src.name, "as_of": src.as_of.isoformat(), "basis": src.basis,
                   "currency": src.currency, "aged_pct": round((f - 1) * 100, 1), "region": pick.region,
                   "job": pick.job_title or pick.job_code, "level": pick.level}
            break
    if _cache is not None:
        _cache[key] = out
    return out


def position(pay: float | None, m: dict | None) -> str | None:
    if pay is None or not m:
        return None
    if m.get("p25") is not None and pay < m["p25"]:
        return "below_p25"
    if pay < m["p50"]:
        return "p25_p50"
    if m.get("p75") is None or pay <= m["p75"]:
        return "p50_p75"
    return "above_p75"


POSITION_TEXT = {"below_p25": "Below the market P25", "p25_p50": "Between P25 and the median",
                 "p50_p75": "Between the median and P75", "above_p75": "Above the market P75"}


# ─────────────────────────────────────────────────────────────── our pay

def pay_of(db: Session, e: Employee, basis: str = "monthly") -> float | None:
    from app.services import job_changes
    monthly = job_changes.monthly_equiv(e.pay_basis, e.monthly_salary, e.pay_rate)
    if basis == "ctc_year":
        try:
            from app.services import salary_structure
            got = salary_structure.breakup_of(db, e)
            if got is not None:
                return round(got[0].ctc_annual, 2)
        except Exception:  # noqa: BLE001
            pass
        return round(monthly * 12, 2) if monthly else None
    return round(monthly, 2) if monthly else None


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo), 2)


def _people(db: Session, entity_id: int | None = None) -> list[Employee]:
    from app.services import org_scope
    out = []
    for e in db.query(Employee).filter(Employee.is_active == True, Employee.agency_id.is_(None)):  # noqa: E712
        if (e.employment_type or "") == "intern":
            continue
        if entity_id:
            ent = org_scope.entity_of(db, e)
            if ent is None or ent.id != entity_id:
                continue
        out.append(e)
    return out


def _site_name(db: Session, e: Employee) -> tuple[int | None, str]:
    from app.services import location_service
    loc = location_service.location_for(db, e)
    return (loc.id, loc.name) if loc else (None, "—")


def roles(db: Session, entity_id: int | None = None, by: str = "site", on: date | None = None) -> list[dict]:
    from app.models.job import PayGrade
    from app.services import job_changes
    on = on or date.today()
    grades = {g.id: g for g in db.query(PayGrade)}
    cache: dict = {}
    groups: dict[tuple, list[Employee]] = {}
    for e in _people(db, entity_id):
        if not e.designation:
            continue
        sid, _ = _site_name(db, e)
        k = (e.designation, sid if by == "site" else e.grade_id)
        groups.setdefault(k, []).append(e)
    out = []
    for (desig, part), people in sorted(groups.items(), key=lambda kv: (kv[0][0].lower(), str(kv[0][1]))):
        sample = people[0]
        loc_id = part if by == "site" else _site_name(db, sample)[0]
        grade_id = sample.grade_id if by == "site" else part
        m = market_for(db, desig, loc_id, grade_id, on, cache)
        basis = m["basis"] if m else "monthly"
        pays = [p for p in (pay_of(db, e, basis) for e in people) if p]
        months = [p for p in (pay_of(db, e) for e in people) if p]
        compas = [c for c in (job_changes.band_check(grades.get(e.grade_id), pay_of(db, e))["compa_ratio"]
                              for e in people) if c]
        mins = [x for x in (min_headroom(db, e, on) for e in people) if x]
        g = grades.get(grade_id)
        med = _pct(pays, 0.5)
        out.append({
            "designation": desig, "site": _site_name(db, sample)[1] if by == "site" else None,
            "location_id": loc_id if by == "site" else None,
            "grade": g.name if g else None, "grade_id": grade_id, "people": len(people), "basis": basis,
            "p25": _pct(pays, 0.25), "median": med, "p75": _pct(pays, 0.75),
            "band": {"min": g.min_pay, "mid": g.mid_pay, "max": g.max_pay} if g else None,
            "compa_median": round(median(compas), 3) if compas else None,
            "market": m, "vs_market_pct": round(med / m["p50"] * 100, 1) if (m and med) else None,
            "below_p25": sum(1 for p in pays if m and m.get("p25") and p < m["p25"]),
            "legal_minimum": min(x[0] for x in mins) if mins else None,
            "min_headroom": round(min(x[1] for x in mins), 2) if mins else None,
            "monthly_median": _pct(months, 0.5)})
    return out


def min_headroom(db: Session, e: Employee, on: date) -> tuple[float, float] | None:
    """(the legal minimum a month, the wages over it a month): wages are Basic + DA on a structure; a day rate x 26."""
    from app.services import india_compliance, salary_structure
    mw = india_compliance.minimum_wage_check(db, e, on)
    if mw is None:
        return None
    if mw.basis == "a month":
        return mw.amount, round(salary_structure.wages_monthly(db, e, on) - mw.amount, 2)
    paid = float(e.pay_rate or 0) * (1 if e.pay_basis == "daily" else 8)
    return round(mw.amount * 26, 2), round((paid - mw.amount) * 26, 2)


def people(db: Session, designation: str, location_id: int | None = None, grade_id: int | None = None,
           on: date | None = None) -> list[dict]:
    from app.models.job import PayGrade
    from app.services import job_changes
    on = on or date.today()
    grades = {g.id: g for g in db.query(PayGrade)}
    out = []
    for e in _people(db):
        if _norm(e.designation) != _norm(designation):
            continue
        sid, sname = _site_name(db, e)
        if location_id and sid != location_id or grade_id and e.grade_id != grade_id:
            continue
        m = market_for(db, e.designation, sid, e.grade_id, on)
        pay = pay_of(db, e, m["basis"] if m else "monthly")
        joined = e.join_date.date() if isinstance(e.join_date, datetime) else e.join_date
        last_rise = _last_rise(db, e)
        out.append({"employee_id": e.id, "name": e.name, "code": e.employee_code, "site": sname,
                    "grade": grades[e.grade_id].name if e.grade_id in grades else None, "pay": pay,
                    "basis": m["basis"] if m else "monthly",
                    "compa_ratio": job_changes.band_check(grades.get(e.grade_id), pay_of(db, e))["compa_ratio"],
                    "position": position(pay, m), "position_text": POSITION_TEXT.get(position(pay, m)),
                    "years": round((on - joined).days / 365, 1) if joined else None,
                    "last_rise": last_rise})
    return sorted(out, key=lambda r: (r["pay"] or 0))


def _last_rise(db: Session, e: Employee) -> str | None:
    try:
        from app.models.job import JobChange
        jc = (db.query(JobChange).filter(JobChange.employee_id == e.id, JobChange.status == "applied")
              .order_by(JobChange.effective_date.desc()).first())
        return jc.effective_date.isoformat() if jc and jc.effective_date else None
    except Exception:  # noqa: BLE001
        return None


def sites(db: Session, designation: str) -> list[dict]:
    rows = [r for r in roles(db, by="site") if _norm(r["designation"]) == _norm(designation)]
    return [{"site": r["site"], "location_id": r["location_id"], "people": r["people"], "median": r["median"],
             "market_p50": (r["market"] or {}).get("p50"), "vs_market_pct": r["vs_market_pct"]} for r in rows]


def attrition(db: Session, months: int = 12, on: date | None = None) -> list[dict]:
    """Leavers of the last `months` by role, with their pay position against the market when they left."""
    from app.models.exit import ExitCase
    on = on or date.today()
    since = on - timedelta(days=int(months * 30.4))
    by: dict[str, dict] = {}
    for x in db.query(ExitCase).filter(ExitCase.last_day.isnot(None), ExitCase.last_day >= since,
                                       ExitCase.last_day <= on, ExitCase.status.in_(("approved", "completed"))):
        e = db.get(Employee, x.employee_id)
        if e is None or not e.designation:
            continue
        sid, _ = _site_name(db, e)
        m = market_for(db, e.designation, sid, e.grade_id, x.last_day)
        pos = position(pay_of(db, e, m["basis"] if m else "monthly"), m)
        r = by.setdefault(e.designation, {"designation": e.designation, "leavers": 0, "below_p25": 0, "p25_p50": 0,
                                          "p50_p75": 0, "above_p75": 0, "no_market": 0})
        r["leavers"] += 1
        r[pos or "no_market"] += 1
    return sorted(by.values(), key=lambda r: -r["leavers"])


def equity(db: Session, by: str = "role") -> dict:
    """Women's and men's median pay (monthly), like for like (role x grade) and raw; groups under the minimum
    hidden. by: role / site / employment_type."""
    s = settings_of(db)
    k_min = int(s["min_group"])
    groups: dict[tuple, dict[str, list]] = {}
    allw, allm = [], []
    for e in _people(db):
        g = (e.gender or "").lower()
        if g not in ("female", "male"):
            continue
        pay = pay_of(db, e)
        if not pay:
            continue
        (allw if g == "female" else allm).append(pay)
        if by == "site":
            key = (_site_name(db, e)[1],)
        elif by == "employment_type":
            key = (e.employment_type or "—",)
        else:
            key = (e.designation or "—", e.grade_id)
        groups.setdefault(key, {"female": [], "male": []})[g].append(pay)
    rows, hidden = [], 0
    for key, v in sorted(groups.items(), key=lambda kv: str(kv[0])):
        if len(v["female"]) < k_min or len(v["male"]) < k_min:
            hidden += 1
            continue
        w, m = median(v["female"]), median(v["male"])
        rows.append({"group": " · ".join(str(x) for x in key if x is not None), "women": len(v["female"]),
                     "men": len(v["male"]), "women_median": round(w, 2), "men_median": round(m, 2),
                     "gap_pct": round((m - w) / m * 100, 1) if m else None})
    raw = None
    if len(allw) >= k_min and len(allm) >= k_min:
        w, m = median(allw), median(allm)
        raw = {"women": len(allw), "men": len(allm), "women_median": round(w, 2), "men_median": round(m, 2),
               "gap_pct": round((m - w) / m * 100, 1) if m else None}
    return {"by": by, "min_group": k_min, "rows": rows, "hidden_groups": hidden, "overall": raw}


def offer_check(db: Session, designation: str | None, location_id: int | None, monthly: float | None = None,
                ctc_year: float | None = None, grade_id: int | None = None) -> dict:
    """For an offer / the CTC calculator: the band and the market P25-P75, with a warning (never a block)."""
    from app.models.job import PayGrade
    g = db.get(PayGrade, grade_id) if grade_id else None
    m = market_for(db, designation, location_id, grade_id)
    pay = (ctc_year if m and m["basis"] == "ctc_year" else monthly) if m else monthly
    if m and m["basis"] == "ctc_year" and pay is None and monthly:
        pay = monthly * 12
    pos = position(pay, m)
    warn = None
    if pos == "below_p25":
        warn = f"Below the market P25 ({m['currency']} {m['p25']:,.0f}): the offer may not be accepted"
    elif pos == "above_p75":
        warn = f"Above the market P75 ({m['currency']} {m['p75']:,.0f})"
    if g and monthly:
        if g.min_pay and monthly < g.min_pay:
            warn = (warn + "; " if warn else "") + f"below the {g.name} band's minimum"
        elif g.max_pay and monthly > g.max_pay:
            warn = (warn + "; " if warn else "") + f"above the {g.name} band's maximum"
    return {"market": m, "position": pos, "position_text": POSITION_TEXT.get(pos), "warning": warn,
            "band": {"name": g.name, "min": g.min_pay, "mid": g.mid_pay, "max": g.max_pay} if g else None}


def revision_market(db: Session, e: Employee, cache: dict | None = None) -> dict | None:
    sid, _ = _site_name(db, e)
    m = market_for(db, e.designation, sid, e.grade_id, None, cache)
    if not m:
        return None
    pay = pay_of(db, e, m["basis"])
    return {"p50": m["p50"], "basis": m["basis"], "position": position(pay, m),
            "position_text": POSITION_TEXT.get(position(pay, m)), "source": m["source"]}


def roles_xlsx(db: Session, entity_id: int | None = None, by: str = "site") -> bytes:
    from app.services import excel
    rows = roles(db, entity_id, by)
    book = excel.Book()
    book.sheet("By role", ["Designation", "Site" if by == "site" else "Grade", "People", "Basis", "P25", "Median", "P75",
                           "Compa-ratio median", "Market P25", "Market P50", "Market P75", "Median vs market %",
                           "Below market P25", "Legal minimum", "Headroom over the minimum", "Market source"],
               [[r["designation"], r["site"] if by == "site" else r["grade"], r["people"], r["basis"], r["p25"],
                 r["median"], r["p75"], r["compa_median"], (r["market"] or {}).get("p25"),
                 (r["market"] or {}).get("p50"), (r["market"] or {}).get("p75"), r["vs_market_pct"], r["below_p25"],
                 r["legal_minimum"], r["min_headroom"], (r["market"] or {}).get("source")] for r in rows],
               note="Salary benchmarks (confidential: pay HR)")
    below = []
    for r in rows:
        for p in people(db, r["designation"], r["location_id"] if by == "site" else None,
                        r["grade_id"] if by != "site" else None):
            if p["position"] == "below_p25":
                below.append([p["code"], p["name"], r["designation"], p["site"], p["pay"], p["position_text"]])
    book.sheet("Below market P25", ["Code", "Name", "Designation", "Site", "Pay", "Position"], below)
    return book.bytes()
