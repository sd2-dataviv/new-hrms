"""
Phase 15 D: pay revision cycles (the annual increment).

  create / update        HR, in draft: who is in it (entity, sites, departments, grades, joined before a day;
                         people serving notice left out), the budget (an amount a month, or a % of the people's
                         pay now), the review cycle whose ratings to use (15 B), the merit matrix
  build_lines            one line per person: pay now, grade and compa-ratio, rating, the guideline %
                         (matrix[rating][below_mid | at_or_above_mid])
  set_line               a manager for their direct reports (cycle open), HR for anyone (draft / open / review):
                         a % or a new amount, a promotion (grade / designation), a one-time bonus and its month
  open / review / back / approve
                         approving makes one approved job change per changed line (source "revision", the cycle's
                         date): applied now if the date has come (arrears if months are already paid), else on the
                         day by job_changes.run_daily; letters for each
  export                 the worksheet as Excel
  bonus_for / stamp_bonus  payroll: a one-time bonus is paid once, with its chosen month (or the next one computed)
"""
from __future__ import annotations

import logging
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.job import DEFAULT_MATRIX, JobChange, PayGrade, PayRevision, PayRevisionLine
from app.services import job_changes as jobs

log = logging.getLogger(__name__)
_err = jobs._err
EXCLUDED_BASES = ("piece", "stipend", "unpaid")       # no salary to revise (piece rates, internships)
STATUS_LABELS = {"draft": "Draft", "open": "Managers proposing", "review": "HR review", "approved": "Approved",
                 "applied": "Applied"}


# ─────────────────────────────────────────────────────────────── ratings (15 B)

def ratings(db: Session, cycle_id: int | None) -> dict[int, int]:
    """{employee_id: final rating} from a review cycle; nothing if 15 B is not there (or the cycle has none)."""
    if not cycle_id:
        return {}
    try:
        from app.services import performance
        got = performance.final_ratings(db, cycle_id) or {}
        return {int(k): int(v) for k, v in got.items() if v is not None}
    except (ImportError, AttributeError):
        return {}
    except Exception as e:  # noqa: BLE001
        log.warning("ratings of review cycle %s not read: %s", cycle_id, e)
        return {}


def released_cycles(db: Session) -> list[dict]:
    try:
        from app.services import performance
        return list(performance.released_cycles(db) or [])
    except (ImportError, AttributeError):
        return []
    except Exception as e:  # noqa: BLE001
        log.warning("review cycles not read: %s", e)
        return []


# ─────────────────────────────────────────────────────────────── settings

def clean_matrix(m: dict | None) -> dict:
    out = {}
    src = m or DEFAULT_MATRIX
    for r in ("1", "2", "3", "4", "5"):
        row = src.get(r) if isinstance(src, dict) else None
        if row is None and isinstance(src, dict):
            row = src.get(int(r)) if int(r) in src else None
        row = row or DEFAULT_MATRIX[r]
        vals = {}
        for k in ("below_mid", "at_or_above_mid"):
            try:
                v = float(row.get(k, DEFAULT_MATRIX[r][k]))
            except (TypeError, ValueError, AttributeError):
                raise _err(f"matrix.{r}.{k}", "A percentage, e.g. 6") from None
            if v < 0 or v > 100:
                raise _err(f"matrix.{r}.{k}", "Between 0 and 100 %")
            vals[k] = round(v, 2)
        out[r] = vals
    return out


def suggest(matrix: dict, rating: int | None, compa: float | None) -> float | None:
    """The guideline %: the rating's row, below the band's mid-point or at / above it (no grade: at / above)."""
    if rating is None:
        return None
    row = (matrix or DEFAULT_MATRIX).get(str(int(rating)))
    if not row:
        return None
    return float(row["below_mid"] if compa is not None and compa < 1 else row["at_or_above_mid"])


def _entity_map(db: Session):
    from app.models.location import Location
    from app.services import org_scope
    loc_ent = dict(db.query(Location.id, Location.entity_id).execution_options(skip_scope=True))
    default_loc = db.query(Location.id).execution_options(skip_scope=True).filter(
        Location.is_default == True).scalar()  # noqa: E712
    dflt = org_scope.default_entity(db)

    def of(e: Employee):
        return loc_ent.get(e.location_id or default_loc) or (dflt.id if dflt else None)
    return of


def _currency_of_entity(db: Session, entity_id: int | None) -> str:
    from app.models.org import LegalEntity
    from app.services import org_scope
    ent = db.get(LegalEntity, entity_id) if entity_id else org_scope.default_entity(db)
    return (ent.currency if ent else "INR") or "INR"


def _check_eff(db: Session, eff: date, ent_id) -> None:
    """Within a year of today, and not in a month whose payroll is final."""
    from app.models.location import Location
    from app.models.payroll import PayrollRecord
    t = jobs.today()
    if abs((eff - t).days) > 366:
        raise _err("effective_date", "Within a year of today")
    q = (db.query(PayrollRecord.id).execution_options(skip_scope=True)
         .filter(PayrollRecord.year == eff.year, PayrollRecord.month == eff.month, PayrollRecord.status == "final",
                 PayrollRecord.run_kind == "regular"))
    if ent_id:
        q = (q.join(Employee, Employee.id == PayrollRecord.employee_id)
             .join(Location, Location.id == Employee.location_id).filter(Location.entity_id == ent_id))
    if q.first() is not None:
        raise _err("effective_date", f"Payroll for {eff:%b %Y} is final: pick a later month")


def _clean(db: Session, data: dict, rev: PayRevision | None) -> dict:
    from app.models.org import LegalEntity
    out = {}
    name = str(data.get("name") if "name" in data else (rev.name if rev else "")).strip()[:120]
    if len(name) < 3:
        raise _err("name", "A name, e.g. Annual increment 2027")
    out["name"] = name
    ent_id = data.get("entity_id", rev.entity_id if rev else None) or None
    if ent_id and db.get(LegalEntity, ent_id) is None:
        raise _err("entity_id", "That company was not found")
    out["entity_id"] = ent_id
    eff = data.get("effective_date", rev.effective_date if rev else None)
    if isinstance(eff, str):
        try:
            eff = date.fromisoformat(eff[:10])
        except ValueError:
            eff = None
    if not isinstance(eff, date):
        raise _err("effective_date", "From which day the new pay applies")
    if rev is None or "effective_date" in data and eff != rev.effective_date:
        _check_eff(db, eff, ent_id)
    out["effective_date"] = eff
    kind = data.get("budget_kind", rev.budget_kind if rev else "percent")
    if kind not in ("percent", "amount"):
        raise _err("budget_kind", "A % of their pay, or an amount")
    out["budget_kind"] = kind
    try:
        val = float(data.get("budget_value", rev.budget_value if rev else 0) or 0)
    except (TypeError, ValueError):
        raise _err("budget_value", "A number") from None
    if not val == val or val < 0 or val > (100 if kind == "percent" else 1e10):    # NaN, negative or too big
        raise _err("budget_value", "Between 0 and 100 %" if kind == "percent" else "0 to 10,00,00,00,000")
    out["budget_value"] = val
    f = data.get("filters", rev.filters if rev else None) or {}
    filters = {"location_ids": [int(x) for x in f.get("location_ids") or [] if str(x).strip()],
               "departments": [str(x).strip() for x in f.get("departments") or [] if str(x).strip()],
               "grade_ids": [int(x) for x in f.get("grade_ids") or [] if str(x).strip()]}
    jb = f.get("joined_before")
    if jb:
        try:
            filters["joined_before"] = date.fromisoformat(str(jb)[:10]).isoformat()
        except ValueError:
            raise _err("filters.joined_before", "A date") from None
    out["filters"] = filters
    out["exclude_notice"] = bool(data.get("exclude_notice", rev.exclude_notice if rev else True))
    rc = data.get("review_cycle_id", rev.review_cycle_id if rev else None)
    out["review_cycle_id"] = int(rc) if rc not in (None, "") else None
    out["matrix"] = clean_matrix(data.get("matrix", rev.matrix if rev else None))
    out["currency"] = _currency_of_entity(db, ent_id)
    return out


def create(db: Session, hr: Employee, data: dict) -> PayRevision:
    if hr.role != "admin":
        raise HTTPException(403, "HR runs pay revisions")
    vals = _clean(db, data, None)
    rev = PayRevision(status="draft", created_by=hr.id, **vals)
    db.add(rev)
    db.commit()
    build_lines(db, rev)
    from app.services.audit_service import log_action
    log_action(db, "pay_revision_created", hr.id, {"revision_id": rev.id, "name": rev.name},
               resource_type="pay_revision", resource_id=rev.id)
    return rev


def update(db: Session, hr: Employee, rev: PayRevision, data: dict) -> PayRevision:
    if hr.role != "admin":
        raise HTTPException(403, "HR runs pay revisions")
    if rev.status not in ("draft", "open", "review"):
        raise HTTPException(409, "An approved revision can't be changed")
    vals = _clean(db, data, rev)
    if rev.status != "draft":                 # once open: only the budget and the matrix
        vals = {k: v for k, v in vals.items() if k in ("name", "budget_kind", "budget_value", "matrix")}
    for k, v in vals.items():
        setattr(rev, k, v)
    db.commit()
    if rev.status == "draft":
        build_lines(db, rev)
    else:
        refresh(db, rev)
    return rev


# ─────────────────────────────────────────────────────────────── lines

def eligible(db: Session, rev: PayRevision) -> list[Employee]:
    from app.models.exit import OPEN, ExitCase
    from app.services.india_compliance import to_date
    f = rev.filters or {}
    q = db.query(Employee).filter(Employee.is_active == True, Employee.agency_id.is_(None))  # noqa: E712
    if f.get("location_ids"):
        q = q.filter(Employee.location_id.in_(f["location_ids"]))
    if f.get("departments"):
        q = q.filter(Employee.department.in_(f["departments"]))
    if f.get("grade_ids"):
        q = q.filter(Employee.grade_id.in_(f["grade_ids"]))
    people = q.order_by(Employee.department, Employee.name).all()
    cut = date.fromisoformat(f["joined_before"]) if f.get("joined_before") else None
    leaving = set()
    if rev.exclude_notice:
        leaving = {i for (i,) in db.query(ExitCase.employee_id).filter(ExitCase.status.in_(OPEN))}
    from app.services.discipline import increment_stopped    # 43 B: an increment stopped as a penalty
    leaving |= increment_stopped(db)
    ent_of = _entity_map(db)
    out = []
    for e in people:
        if (e.pay_basis or "monthly") in EXCLUDED_BASES:
            continue
        if e.id in leaving or (rev.exclude_notice and e.employment_status == "notice"):
            continue
        joined = to_date(e.join_date)
        if cut and joined and joined >= cut:
            continue
        if rev.entity_id and ent_of(e) != rev.entity_id:
            continue
        if _currency_of_entity(db, ent_of(e)) != rev.currency:       # one currency per cycle
            continue
        out.append(e)
    return out


def _current(e: Employee) -> float:
    return float((e.monthly_salary if (e.pay_basis or "monthly") == "monthly" else e.pay_rate) or 0)


def _market_guide(db: Session):
    """28 Q: with the company setting on, the guideline's "below the mid" means below the market P50."""
    from app.services import benchmarks
    if not benchmarks.settings_of(db).get("revision_market_guideline"):
        return None
    cache: dict = {}

    def ratio(e: Employee) -> float | None:
        m = benchmarks.revision_market(db, e, cache)
        if not m:
            return None
        pay = benchmarks.pay_of(db, e, m["basis"])
        return round(pay / m["p50"], 3) if pay and m["p50"] else None
    return ratio


def _fill(line: PayRevisionLine, e: Employee, rev: PayRevision, grade_map: dict, rated: dict, market=None) -> None:
    line.pay_basis = e.pay_basis or "monthly"
    line.current_pay = _current(e)
    line.grade_id = e.grade_id
    g = grade_map.get(e.grade_id)
    b = jobs.band_check(g, jobs.monthly_equiv(line.pay_basis, e.monthly_salary, e.pay_rate))
    line.compa_ratio = b["compa_ratio"]
    line.rating = rated.get(e.id)
    against = market(e) if market else None
    line.suggested_pct = suggest(rev.matrix, line.rating, against if against is not None else line.compa_ratio)
    if line.proposed_pct is not None and line.current_pay:           # the pay changed since: keep the %
        line.new_pay = round(line.current_pay * (1 + line.proposed_pct / 100), 2)


def build_lines(db: Session, rev: PayRevision) -> None:
    """(Re)make the lines for who is in the cycle now; a person staying keeps their proposal."""
    people = eligible(db, rev)
    grade_map = {g.id: g for g in db.query(PayGrade)}
    rated = ratings(db, rev.review_cycle_id)
    market = _market_guide(db)
    have = {ln.employee_id: ln for ln in rev.lines}
    keep = {e.id for e in people}
    for emp_id, ln in have.items():
        if emp_id not in keep:
            db.delete(ln)
    for e in people:
        ln = have.get(e.id)
        if ln is None:
            ln = PayRevisionLine(revision_id=rev.id, employee_id=e.id)
            db.add(ln)
        _fill(ln, e, rev, grade_map, rated, market)
    db.commit()
    db.refresh(rev)


def refresh(db: Session, rev: PayRevision) -> None:
    """Ratings, grades and guidelines again (people stay)."""
    grade_map = {g.id: g for g in db.query(PayGrade)}
    rated = ratings(db, rev.review_cycle_id)
    market = _market_guide(db)
    for ln in rev.lines:
        if ln.employee is not None:
            _fill(ln, ln.employee, rev, grade_map, rated, market)
    db.commit()


def can_edit_line(db: Session, user: Employee, rev: PayRevision, line: PayRevisionLine) -> bool:
    from app.core.dependencies import is_manager_of
    if line.employee_id == user.id:
        return False                                       # nobody sets their own
    if user.role == "admin":
        return rev.status in ("draft", "open", "review")
    return rev.status == "open" and is_manager_of(user, line.employee_id, db)


def set_line(db: Session, user: Employee, rev: PayRevision, line: PayRevisionLine, data: dict) -> PayRevisionLine:
    if line.revision_id != rev.id:
        raise HTTPException(404, "Line not found")
    if not can_edit_line(db, user, rev, line):
        if line.employee_id == user.id:
            raise HTTPException(403, "Someone else proposes your own pay")
        raise HTTPException(403 if rev.status in ("draft", "open", "review") else 409,
                            "Managers propose for their team while the cycle is open; HR until it is approved")
    cur = float(line.current_pay or 0)
    dp = jobs._dp(rev.currency)
    if "new_pay" in data and data["new_pay"] not in (None, ""):
        try:
            new = round(float(data["new_pay"]), dp)
        except (TypeError, ValueError):
            raise _err("new_pay", "The new pay, a number") from None
        if new <= 0 or new > 100_000_000:
            raise _err("new_pay", "More than 0")
        line.new_pay = new
        line.proposed_pct = round((new / cur - 1) * 100, 2) if cur else None
    elif "proposed_pct" in data:
        raw = data["proposed_pct"]
        if raw in (None, ""):
            line.proposed_pct = line.new_pay = None
        else:
            try:
                pct = round(float(raw), 2)
            except (TypeError, ValueError):
                raise _err("proposed_pct", "A percentage, e.g. 6") from None
            if pct < -50 or pct > 200:
                raise _err("proposed_pct", "Between -50 and 200 %")
            line.proposed_pct = pct
            line.new_pay = round(cur * (1 + pct / 100), dp)
    if "new_grade_id" in data:
        gid = data["new_grade_id"] or None
        if gid:
            g = db.get(PayGrade, int(gid))
            if g is None or not g.is_active:
                raise _err("new_grade_id", "That pay grade was not found, or is not in use")
        line.new_grade_id = int(gid) if gid else None
    if "new_designation" in data:
        d = str(data["new_designation"] or "").strip()[:100]
        if d and len(d) < 2:
            raise _err("new_designation", "The new designation")
        line.new_designation = d or None
    if "bonus" in data:
        raw = data["bonus"]
        if raw in (None, "", 0, "0"):
            line.bonus = line.bonus_year = line.bonus_month = None
        else:
            try:
                b = round(float(raw), dp)
            except (TypeError, ValueError):
                raise _err("bonus", "An amount") from None
            if b < 0 or b > 100_000_000:
                raise _err("bonus", "0 or more")
            ym = str(data.get("bonus_month") or "")
            try:
                y, m = int(ym[:4]), int(ym[5:7])
                date(y, m, 1)
            except ValueError:
                raise _err("bonus_month", "The payroll month that pays it") from None
            t = jobs.today()
            if y * 12 + m < t.year * 12 + t.month:
                raise _err("bonus_month", "This month or later")
            line.bonus, line.bonus_year, line.bonus_month = b, y, m
    if "comment" in data:
        line.comment = (str(data["comment"] or "").strip()[:300]) or None
    line.proposed_by, line.proposed_at = user.id, datetime.utcnow()
    db.commit()
    return line


# ─────────────────────────────────────────────────────────────── views and the budget

def _monthly(basis: str, pay: float | None) -> float:
    if pay is None:
        return 0.0
    v = jobs.monthly_equiv(basis, pay, pay)
    return float(v or 0)


def changed(line: PayRevisionLine) -> bool:
    e = line.employee
    pay = line.new_pay is not None and abs(float(line.new_pay) - float(line.current_pay or 0)) >= 0.005
    grade = line.new_grade_id is not None and line.new_grade_id != (e.grade_id if e else line.grade_id)
    desig = bool(line.new_designation) and line.new_designation != (e.designation if e else None)
    return pay or grade or desig


def summary(rev: PayRevision, lines: list[PayRevisionLine], share_of: list[PayRevisionLine] | None = None) -> dict:
    """The budget (for these lines; an amount budget shared by pay) against what is proposed."""
    all_lines = share_of if share_of is not None else lines
    pay_now = sum(_monthly(ln.pay_basis, ln.current_pay) for ln in lines)
    all_now = sum(_monthly(ln.pay_basis, ln.current_pay) for ln in all_lines)
    if rev.budget_kind == "percent":
        budget = pay_now * float(rev.budget_value or 0) / 100
    else:
        budget = float(rev.budget_value or 0) * (pay_now / all_now if all_now else 0)
    used = sum(_monthly(ln.pay_basis, ln.new_pay) - _monthly(ln.pay_basis, ln.current_pay)
               for ln in lines if ln.new_pay is not None)
    bonus = sum(float(ln.bonus or 0) for ln in lines)
    dp = jobs._dp(rev.currency)
    return {"people": len(lines), "proposed": sum(1 for ln in lines if ln.new_pay is not None or ln.bonus),
            "pay_now": round(pay_now, dp), "budget": round(budget, dp), "used": round(used, dp),
            "left": round(budget - used, dp), "used_pct": round(used / budget * 100, 1) if budget else None,
            "over_budget": used > budget + 0.005, "bonus_total": round(bonus, dp), "currency": rev.currency}


def line_view(db: Session, rev: PayRevision, ln: PayRevisionLine, viewer: Employee, grade_map: dict,
              over_budget: bool, market_cache: dict | None = None) -> dict:
    e = ln.employee
    g = grade_map.get(ln.grade_id)
    ng = grade_map.get(ln.new_grade_id) or g
    warnings = []
    if ln.proposed_pct is not None and ln.suggested_pct is not None and ln.proposed_pct > ln.suggested_pct + 0.005:
        warnings.append({"code": "above_guideline",
                         "text": f"Above the guideline ({ln.suggested_pct:g} % for rating {ln.rating})"})
    if ln.new_pay is not None:
        b = jobs.band_check(ng, _monthly(ln.pay_basis, ln.new_pay))
        if b["outside"]:
            warnings.append({"code": "outside_band", "text": b["text"]})
    if over_budget and ln.new_pay is not None and float(ln.new_pay) > float(ln.current_pay or 0):
        warnings.append({"code": "over_budget", "text": "The cycle is over its budget"})
    if rev.review_cycle_id and ln.rating is None:
        warnings.append({"code": "no_rating", "text": "No final rating in the review cycle"})
    new_band = jobs.band_check(ng, _monthly(ln.pay_basis, ln.new_pay)) if ln.new_pay is not None else None
    return {"id": ln.id, "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code,
                                      "department": e.department, "designation": e.designation,
                                      "manager_id": e.reporting_manager_id} if e else None,
            "pay_basis": ln.pay_basis, "current_pay": ln.current_pay,
            "grade": {"id": g.id, "name": g.name, "min_pay": g.min_pay, "mid_pay": g.mid_pay, "max_pay": g.max_pay} if g else None,
            "compa_ratio": ln.compa_ratio, "rating": ln.rating, "suggested_pct": ln.suggested_pct,
            "proposed_pct": ln.proposed_pct, "new_pay": ln.new_pay,
            "increase": round(float(ln.new_pay) - float(ln.current_pay or 0), 3) if ln.new_pay is not None else None,
            "new_compa_ratio": new_band["compa_ratio"] if new_band else None,
            "new_grade_id": ln.new_grade_id, "new_designation": ln.new_designation,
            "bonus": ln.bonus, "bonus_month": f"{ln.bonus_year}-{ln.bonus_month:02d}" if ln.bonus_year else None,
            "bonus_paid": f"{ln.bonus_paid_year}-{ln.bonus_paid_month:02d}" if ln.bonus_paid_year else None,
            "comment": ln.comment, "warnings": warnings, "job_change_id": ln.job_change_id,
            "proposed_at": ln.proposed_at.isoformat() + "Z" if ln.proposed_at else None,
            "can_edit": can_edit_line(db, viewer, rev, ln),
            "market": _line_market(db, e, market_cache)}


def _line_market(db: Session, e: Employee | None, cache: dict | None) -> dict | None:
    if cache is None or e is None:
        return None
    from app.services import benchmarks
    try:
        return benchmarks.revision_market(db, e, cache)
    except Exception:  # noqa: BLE001
        return None


def visible_lines(db: Session, viewer: Employee, rev: PayRevision) -> list[PayRevisionLine]:
    if viewer.role == "admin":
        return list(rev.lines)
    from app.core.dependencies import team_member_ids
    team = set(team_member_ids(viewer, db))
    return [ln for ln in rev.lines if ln.employee_id in team]


def revision_view(db: Session, rev: PayRevision, viewer: Employee, with_lines: bool = True) -> dict:
    lines = visible_lines(db, viewer, rev)
    s = summary(rev, lines, list(rev.lines))
    out = {"id": rev.id, "name": rev.name, "entity_id": rev.entity_id, "effective_date": rev.effective_date.isoformat(),
           "currency": rev.currency, "budget_kind": rev.budget_kind, "budget_value": rev.budget_value,
           "filters": rev.filters or {}, "exclude_notice": rev.exclude_notice, "review_cycle_id": rev.review_cycle_id,
           "matrix": rev.matrix or DEFAULT_MATRIX, "status": rev.status, "status_label": STATUS_LABELS.get(rev.status),
           "approved_at": rev.approved_at.isoformat() + "Z" if rev.approved_at else None,
           "created_at": rev.created_at.isoformat() + "Z" if rev.created_at else None,
           "summary": s, "is_hr": viewer.role == "admin",
           "total": summary(rev, list(rev.lines)) if viewer.role == "admin" else None}
    if with_lines:
        grade_map = {g.id: g for g in db.query(PayGrade)}
        from app.services import field_security
        mc = {} if field_security.can_see(db, viewer, "monthly_salary") else None     # 28 Q: pay HR only
        out["lines"] = [line_view(db, rev, ln, viewer, grade_map, s["over_budget"], mc) for ln in lines]
        out["grades"] = [jobs.grade_view(g) for g in grade_map.values() if g.is_active]
    return out


def listing(db: Session, viewer: Employee) -> list[dict]:
    q = db.query(PayRevision)
    if viewer.role != "admin":
        q = q.filter(PayRevision.status.in_(("open", "review", "approved", "applied")))
    out = []
    for rev in q.order_by(PayRevision.created_at.desc()).limit(200):
        v = revision_view(db, rev, viewer, with_lines=False)
        if viewer.role == "admin" or v["summary"]["people"]:
            out.append(v)
    return out


# ─────────────────────────────────────────────────────────────── the steps

def _hr_only(user: Employee) -> None:
    if user.role != "admin":
        raise HTTPException(403, "HR runs pay revisions")


def open_(db: Session, hr: Employee, rev: PayRevision) -> PayRevision:
    _hr_only(hr)
    if rev.status != "draft":
        raise HTTPException(409, f"This revision is {STATUS_LABELS.get(rev.status, rev.status).lower()}")
    build_lines(db, rev)
    if not rev.lines:
        raise _err("filters", "Nobody is in this revision: widen who is in it")
    rev.status = "open"
    db.commit()
    managers = {ln.employee.reporting_manager_id for ln in rev.lines if ln.employee} - {None}
    jobs._tell(db, managers, "Pay revision: propose for your team",
               f"{rev.name}: from {rev.effective_date:%d %b %Y}", f"/pay-revisions/{rev.id}", hr.id)
    return rev


def to_review(db: Session, hr: Employee, rev: PayRevision) -> PayRevision:
    _hr_only(hr)
    if rev.status != "open":
        raise HTTPException(409, "Only an open revision goes to HR review")
    rev.status = "review"
    db.commit()
    return rev


def back_to_open(db: Session, hr: Employee, rev: PayRevision) -> PayRevision:
    _hr_only(hr)
    if rev.status != "review":
        raise HTTPException(409, "Only a revision in review goes back to the managers")
    rev.status = "open"
    db.commit()
    return rev


def _after_of(line: PayRevisionLine, e: Employee) -> tuple[str, dict]:
    after = {}
    if line.new_pay is not None and abs(float(line.new_pay) - float(line.current_pay or 0)) >= 0.005:
        after["monthly_salary" if (e.pay_basis or "monthly") == "monthly" else "pay_rate"] = float(line.new_pay)
    if line.new_grade_id is not None and line.new_grade_id != e.grade_id:
        after["grade_id"] = line.new_grade_id
    if line.new_designation and line.new_designation != e.designation:
        after["designation"] = line.new_designation
    kind = "promotion" if ("designation" in after or "grade_id" in after) else "pay_change"
    if kind == "promotion" and "designation" not in after and "monthly_salary" not in after and "pay_rate" not in after:
        kind = "grade_change"
    return kind, after


def approve(db: Session, hr: Employee, rev: PayRevision, request=None, on: date | None = None) -> PayRevision:
    _hr_only(hr)
    if rev.status != "review":
        raise HTTPException(409, "Send it to HR review first")
    todo = [ln for ln in rev.lines if ln.employee is not None and changed(ln)]
    if any(ln.employee_id == hr.id for ln in todo):
        raise HTTPException(403, "Another HR person approves this revision: it changes your own pay")
    problems = []
    plans = []
    for ln in todo:
        e = ln.employee
        kind, after = _after_of(ln, e)
        try:
            clean = jobs.clean_after(db, e, after, kind)
            jobs._check_date(db, e, rev.effective_date, clean.keys())
            plans.append((ln, kind, clean))
        except HTTPException as x:
            msg = x.detail[0]["msg"] if isinstance(x.detail, list) else str(x.detail)
            problems.append(f"{e.name}: {msg}")
    if problems:
        raise HTTPException(422, [{"loc": ["body", "lines"], "msg": "; ".join(problems[:10]), "type": "value_error"}])
    now = datetime.utcnow()
    made = []
    for ln, kind, clean in plans:
        cur = jobs.snapshot(ln.employee)
        jc = JobChange(employee_id=ln.employee_id, kind=kind, effective_date=rev.effective_date,
                       before={k: cur.get(k) for k in clean}, after=clean, status="approved", proposed_by=ln.proposed_by,
                       decided_by=hr.id, decided_at=now, source="revision", revision_id=rev.id,
                       reason=(f"{rev.name}" + (f": {ln.comment}" if ln.comment else ""))[:500])
        db.add(jc)
        db.flush()
        ln.job_change_id = jc.id
        made.append(jc)
    rev.status, rev.approved_by, rev.approved_at = "approved", hr.id, now
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "pay_revision_approved", hr.id, {"revision_id": rev.id, "changes": len(made),
                                                   "bonuses": sum(1 for ln in rev.lines if ln.bonus)},
               request=request, resource_type="pay_revision", resource_id=rev.id)
    bonus_of = {ln.job_change_id: ln for ln in rev.lines if ln.bonus and ln.job_change_id}
    for jc in made:                                      # letters, in bulk
        b = bonus_of.get(jc.id)
        if b is not None:
            jc.letter_extra = (f"A one-time bonus of {rev.currency} {b.bonus:,.2f} is paid with the "
                               f"{date(b.bonus_year, b.bonus_month, 1):%B %Y} salary.")
        if jc.kind in jobs.LETTER_KINDS:
            jc.letter_document_id = jobs.make_letter(db, jc.employee, jc, hr, request)
            db.commit()
    t = on or jobs.today()
    for jc in made:
        if jc.effective_date <= t:
            try:
                jobs.apply(db, jc, hr.id, request)
            except HTTPException as x:                   # left approved: run_daily tries again
                db.rollback()
                log.warning("revision %s: change %s not applied: %s", rev.id, jc.id, x.detail)
        else:
            jobs._tell(db, [jc.employee_id], "Pay revision approved",
                       f"From {jc.effective_date:%d %b %Y}: {jobs.summary_text(db, jc)}", "/my-profile", hr.id)
    for ln in rev.lines:
        if ln.bonus:                                     # with a pay change too: it is not in the pay figure
            jobs._tell(db, [ln.employee_id], "One-time bonus approved",
                       f"{rev.currency} {ln.bonus:,.2f} with the {date(ln.bonus_year, ln.bonus_month, 1):%B %Y} salary",
                       "/my-profile", hr.id)
    settle(db)
    db.refresh(rev)
    return rev


def settle(db: Session) -> int:
    """Approved revisions whose changes are all in effect become "applied"."""
    n = 0
    for rev in db.query(PayRevision).filter(PayRevision.status == "approved"):
        pending = db.query(JobChange.id).filter(JobChange.revision_id == rev.id, JobChange.status == "approved").first()
        if pending is None:
            rev.status, rev.applied_at = "applied", datetime.utcnow()
            n += 1
    if n:
        db.commit()
    return n


# ─────────────────────────────────────────────────────────────── payroll: one-time bonus

def bonus_for(db: Session, employee_id: int, year: int, month: int) -> tuple[float, list[int]]:
    """A cycle's one-time bonus paid with this month: stamped to it, or due by it and not paid yet."""
    key = year * 12 + month
    total, ids = 0.0, []
    rows = (db.query(PayRevisionLine).join(PayRevision, PayRevision.id == PayRevisionLine.revision_id)
            .filter(PayRevisionLine.employee_id == employee_id, PayRevisionLine.bonus > 0,
                    PayRevision.status.in_(("approved", "applied"))).all())
    for ln in rows:
        mine = (ln.bonus_paid_year, ln.bonus_paid_month) == (year, month)
        due = ln.bonus_paid_year is None and ln.bonus_year and key >= ln.bonus_year * 12 + ln.bonus_month
        if mine or due:
            total += float(ln.bonus)
            ids.append(ln.id)
    return round(total, 3), ids


def stamp_bonus(db: Session, employee_id: int, year: int, month: int, ids: list[int]) -> None:
    for ln in db.query(PayRevisionLine).filter(PayRevisionLine.employee_id == employee_id,
                                               PayRevisionLine.bonus_paid_year == year,
                                               PayRevisionLine.bonus_paid_month == month):
        if ln.id not in ids:
            ln.bonus_paid_year = ln.bonus_paid_month = None
    for ln in db.query(PayRevisionLine).filter(PayRevisionLine.id.in_(ids or [-1])):
        ln.bonus_paid_year, ln.bonus_paid_month = year, month


# ─────────────────────────────────────────────────────────────── export and inbox

def export(db: Session, viewer: Employee, rev: PayRevision) -> bytes:
    from app.services import excel
    v = revision_view(db, rev, viewer)
    grades = {g["id"]: g["name"] for g in v["grades"]}
    rows = []
    for ln in v["lines"]:
        e = ln["employee"] or {}
        rows.append([e.get("name"), e.get("employee_code") or "", e.get("department") or "", e.get("designation") or "",
                     (ln["grade"] or {}).get("name", ""), ln["pay_basis"], ln["current_pay"], ln["compa_ratio"],
                     ln["rating"], ln["suggested_pct"], ln["proposed_pct"], ln["new_pay"], ln["increase"],
                     grades.get(ln["new_grade_id"], ""), ln["new_designation"] or "", ln["bonus"], ln["bonus_month"] or "",
                     "; ".join(w["text"] for w in ln["warnings"]), ln["comment"] or "",
                     (ln.get("market") or {}).get("position_text") or ""])
    book = excel.Book()
    book.sheet("Worksheet", ["Name", "Code", "Department", "Designation", "Grade", "Pay basis", "Pay now", "Compa-ratio",
                             "Rating", "Guideline %", "Proposed %", "New pay", "Increase", "New grade", "New designation",
                             "Bonus", "Bonus month", "Warnings", "Comment", "Market position"], rows,
               note=f"{rev.name} · from {rev.effective_date:%d %b %Y} · {rev.currency} · {STATUS_LABELS.get(rev.status)}")
    s = v["summary"]
    book.sheet("Budget", ["Item", "Value"], [["People", s["people"]], ["Proposed", s["proposed"]],
                                             ["Pay now (a month)", s["pay_now"]], ["Budget (a month)", s["budget"]],
                                             ["Used", s["used"]], ["Left", s["left"]], ["Used %", s["used_pct"]],
                                             ["One-time bonuses", s["bonus_total"]]])
    m = v["matrix"]
    book.sheet("Merit matrix", ["Rating", "Below mid-point %", "At / above mid-point %"],
               [[r, m[r]["below_mid"], m[r]["at_or_above_mid"]] for r in sorted(m)])
    return book.bytes()


def inbox_items(db: Session, user: Employee) -> list[dict]:
    from app.services.inbox import _iso
    out = []
    if user.role == "admin":
        for rev in db.query(PayRevision).filter(PayRevision.status == "review").limit(50):
            out.append({"kind": "pay_revision", "id": rev.id, "title": f"Pay revision to review: {rev.name}",
                        "subtitle": f"{len(rev.lines)} people · from {rev.effective_date:%d %b %Y}", "employee": None,
                        "created_at": _iso(rev.created_at), "overdue": False, "link": f"/pay-revisions/{rev.id}",
                        "actions": []})
        return out
    if user.role != "manager":
        return out
    from app.core.dependencies import team_member_ids
    team = set(team_member_ids(user, db))
    if not team:
        return out
    for rev in db.query(PayRevision).filter(PayRevision.status == "open").limit(50):
        mine = [ln for ln in rev.lines if ln.employee_id in team]
        todo = [ln for ln in mine if ln.new_pay is None and not ln.bonus and ln.proposed_at is None]
        if not todo:
            continue
        out.append({"kind": "pay_revision", "id": rev.id, "title": f"Pay revision: {rev.name}",
                    "subtitle": f"{len(todo)} of {len(mine)} in your team to propose · from {rev.effective_date:%d %b %Y}",
                    "employee": None, "created_at": _iso(rev.created_at), "overdue": False,
                    "link": f"/pay-revisions/{rev.id}", "actions": []})
    return out
