"""
Entity-scoped HR access, enforced for every query of a request (Phase 6 A); §66 phase 6: a scope row may also
name a department and / or a site (all of a row's conditions apply together; rows add up).

An HR Head with HRScope rows sees only the employees of those entities (or
divisions): once get_current_user has signed them in, apply(db, user) puts the
ids they may see on the session, and the do_orm_execute hook below adds
"employee id in (those)" to every ORM SELECT on Employee and on every table
with an employee_id (attendance, punches, payroll, leave, documents, ...), plus
their entities' sites and kiosks. So lists, reports, analytics, AI assistant
tools and new screens are all scoped without each router doing it.

Group HR (an HR Head with no rows), managers and employees are not changed
here: their own rules (team, self) apply as before. A query that must see
everyone (e.g. "is this e-mail already used?") opts out with
.execution_options(skip_scope=True).
"""
from dataclasses import dataclass

from sqlalchemy import and_, event, or_
from sqlalchemy.orm import Session, with_loader_criteria

from app.core.database import Base
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import Division, HRScope, LegalEntity

SCOPE_KEY = "org_scope"


@dataclass
class Scope:
    entity_ids: frozenset
    employee_ids: set          # grows when this HR Head adds someone (see _check_writes)
    location_ids: set
    label: str
    default_in: bool = False   # staff with no site are in this scope
    rows: tuple = ()           # §66 phase 6: RowRule per scope row (who a new employee may be)


@dataclass(frozen=True)
class RowRule:
    entity_id: int
    division_id: int | None
    department_id: int | None
    location_id: int | None
    sites: frozenset           # the row's sites: its own, else its company's
    no_site: bool              # people with no site belong to it (the default site's company / the default site)

    @property
    def legacy_division(self) -> bool:
        """A division alone, as before §66 phase 6: the division's people wherever their site is."""
        return bool(self.division_id and not self.department_id and not self.location_id)

    def takes(self, location_id, division_id, department_id) -> bool:
        site_ok = location_id in self.sites if location_id else self.no_site
        if self.legacy_division:
            return site_ok
        return (site_ok and (not self.division_id or division_id in (None, self.division_id))
                and (not self.department_id or department_id in (None, self.department_id)))


def default_entity(db: Session) -> LegalEntity | None:
    return (db.query(LegalEntity).execution_options(skip_scope=True)
            .filter(LegalEntity.is_default == True).first())  # noqa: E712


def entity_of_location(db: Session, loc: Location | None) -> LegalEntity | None:
    if loc is not None and loc.entity_id:
        return db.get(LegalEntity, loc.entity_id)
    return default_entity(db)


def letterhead(ent: LegalEntity | None) -> dict:
    """A letter's company block: the entity's own name, address and registration (CIN, email, phone,
    website as keys of its registration), else the COMPANY_* settings."""
    from app.core.config import settings
    reg = {str(k).strip().lower(): str(v).strip() for k, v in ((ent.registration or {}) if ent else {}).items() if v}

    def pick(setting: str, *keys: str) -> str:
        return next((reg[k] for k in keys if reg.get(k)), "") or (getattr(settings, setting) or "")
    return {"name": ((ent.legal_name or ent.name) if ent else None) or settings.COMPANY_NAME,
            "address": ((ent.address or "") if ent else "") or settings.COMPANY_ADDRESS or "",
            "email": pick("COMPANY_EMAIL", "email", "e-mail", "hr email"),
            "phone": pick("COMPANY_PHONE", "phone", "tel", "telephone"),
            "website": pick("COMPANY_WEBSITE", "website", "web"),
            "cin": pick("COMPANY_CIN", "cin")}


def initials(company: dict) -> str:
    """A letter reference's prefix from the company name: Shreeji Auto Components Pvt. Ltd. -> SAC."""
    skip = {"pvt", "private", "ltd", "limited", "llc", "fze", "fzco", "inc", "co", "the", "and", "of", "&"}
    words = [w.strip(".,()") for w in str(company.get("name") or "").split()]
    out = "".join(w[0] for w in words if w and w.lower().strip(".") not in skip and w[0].isalnum()).upper()
    return out[:4] or "HR"


def entity_of(db: Session, employee: Employee) -> LegalEntity | None:
    """The employee's entity: their site's, else the default site's, else the default entity."""
    from app.services import location_service
    return entity_of_location(db, location_service.location_for(db, employee))


def is_group_hr(db: Session, user: Employee) -> bool:
    return user.role == "admin" and not db.query(HRScope.id).execution_options(skip_scope=True).filter(
        HRScope.employee_id == user.id).first()


def _in_entities(db: Session, entity_ids: set) -> tuple:
    """(SQL condition "the employee belongs to one of these entities", their site ids).
    Staff with no site belong to the default site's entity (or the default entity)."""
    loc_ids = [i for (i,) in db.query(Location.id).execution_options(skip_scope=True)
               .filter(Location.entity_id.in_(entity_ids or [-1]))]
    default_loc = (db.query(Location).execution_options(skip_scope=True)
                   .filter(Location.is_default == True).first())  # noqa: E712
    ent = default_entity(db)
    no_site_entity = (default_loc.entity_id if default_loc is not None and default_loc.entity_id
                      else ent.id if ent is not None else None)
    cond = Employee.location_id.in_(loc_ids or [-1])
    if no_site_entity in entity_ids:
        cond = or_(cond, Employee.location_id.is_(None))
    return cond, loc_ids


def _default_site_id(db: Session) -> int | None:
    row = db.query(Location.id).execution_options(skip_scope=True).filter(Location.is_default == True).first()  # noqa: E712
    return row[0] if row else None


def _row_rule(db: Session, r, default_site: int | None) -> tuple:
    """(the SQL condition for one scope row's people, its RowRule). Department and site narrow the company
    (§66 phase 6); a division alone keeps its old meaning."""
    ent_cond, ent_sites = _in_entities(db, {r.entity_id})
    no_site_entity = default_site in ent_sites if default_site else False
    dep, loc = getattr(r, "department_id", None), getattr(r, "location_id", None)
    if r.division_id and not dep and not loc:
        rule = RowRule(r.entity_id, r.division_id, None, None, frozenset(ent_sites), no_site_entity)
        return Employee.division_id == r.division_id, rule
    parts = [ent_cond]
    if r.division_id:
        parts.append(Employee.division_id == r.division_id)
    if dep:
        parts.append(Employee.department_id == dep)
    sites, no_site = ent_sites, no_site_entity
    if loc:
        sites = [loc] if loc in ent_sites else []
        no_site = bool(no_site_entity and loc == default_site)
        parts.append(or_(Employee.location_id == loc, Employee.location_id.is_(None)) if no_site
                     else Employee.location_id == loc)
    return and_(*parts), RowRule(r.entity_id, r.division_id, dep, loc, frozenset(sites), no_site)


def row_label(r, names: dict) -> str:
    """"Shreeji India" or "Shreeji India · Pune Plant · Production" (names: {(kind, id): name})."""
    bits = [names.get(("entity", r.entity_id)) or f"Company {r.entity_id}"]
    for kind, key in (("division", "division_id"), ("location", "location_id"), ("department", "department_id")):
        v = getattr(r, key, None)
        if v:
            bits.append(names.get((kind, v)) or f"#{v}")
    return " · ".join(bits)


def scope_names(db: Session) -> dict:
    from app.models.department import Department
    out = {("entity", e.id): e.name for e in db.query(LegalEntity).execution_options(skip_scope=True)}
    out.update({("division", d.id): d.name for d in db.query(Division).execution_options(skip_scope=True)})
    out.update({("location", x.id): x.name for x in db.query(Location).execution_options(skip_scope=True)})
    out.update({("department", d.id): d.name for d in db.query(Department).execution_options(skip_scope=True)})
    return out


def compute(db: Session, user: Employee) -> Scope | None:
    """None = no entity limit (Group HR, or not an HR Head)."""
    if user.role != "admin":
        return None
    rows = db.query(HRScope).execution_options(skip_scope=True).filter(HRScope.employee_id == user.id).all()
    if not rows:
        return None
    default_site = _default_site_id(db)
    conds, rules = [], []
    for r in rows:
        cond, rule = _row_rule(db, r, default_site)
        conds.append(cond)
        rules.append(rule)
    entity_ids = {r.entity_id for r in rows}
    loc_ids = set().union(*(rule.sites for rule in rules))
    ids = {i for (i,) in db.query(Employee.id).execution_options(skip_scope=True).filter(or_(*conds))} | {user.id}
    names = scope_names(db)
    label = ", ".join(sorted({row_label(r, names) for r in rows}))
    return Scope(frozenset(entity_ids), ids, loc_ids, label, default_site in loc_ids, tuple(rules))


def clean_items(db: Session, items) -> list[tuple]:
    """Scope items ({entity_id, division_id, department_id, location_id}) checked: each part must exist and
    belong to the company. Returns unique (entity, division, department, location) tuples."""
    from fastapi import HTTPException

    from app.models.department import Department
    out = []
    for s in items:
        get = s.get if isinstance(s, dict) else lambda k, _s=s: getattr(_s, k, None)
        ent_id, div_id, dep_id, loc_id = (get("entity_id"), get("division_id"), get("department_id"),
                                          get("location_id"))
        ent = db.get(LegalEntity, ent_id) if ent_id else None
        if ent is None:
            raise HTTPException(404, "Entity not found")
        if div_id is not None:
            d = db.get(Division, div_id)
            if d is None or d.entity_id != ent.id:
                raise HTTPException(400, "That division is not part of that entity")
        if dep_id is not None and db.get(Department, dep_id) is None:
            raise HTTPException(400, "That department does not exist")
        if loc_id is not None:
            loc = db.get(Location, loc_id)
            owner = entity_of_location(db, loc) if loc is not None else None
            if loc is None or owner is None or owner.id != ent.id:
                raise HTTPException(400, "That site is not part of that entity")
        t = (ent.id, div_id, dep_id, loc_id)
        if t not in out:
            out.append(t)
    return out


def apply(db: Session, user: Employee) -> Scope | None:
    scope = compute(db, user)
    if scope is None:
        db.info.pop(SCOPE_KEY, None)
    else:
        db.info[SCOPE_KEY] = scope
    return scope


def current(db: Session) -> Scope | None:
    return db.info.get(SCOPE_KEY)


def _employee_tables():
    """Every mapped class with an employee_id column (attendance, payroll, leave, ...)."""
    out = []
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        # joiners go by site (their employee_id is empty until Day 1); contract alerts by their own rule
        if "employee_id" in mapper.columns and cls is not HRScope and cls.__name__ not in (
                "Journey", "ContractAlert", "Candidate", "JoinerDocument"):
            out.append(cls)
    return out


_EMPLOYEE_TABLES: list = []


@event.listens_for(Session, "do_orm_execute")
def _scope_queries(state):
    if not state.is_select or state.execution_options.get("skip_scope"):
        return
    scope = state.session.info.get(SCOPE_KEY)
    if scope is None:
        return
    if not _EMPLOYEE_TABLES:
        _EMPLOYEE_TABLES.extend(_employee_tables())
    ids, locs, ents = tuple(sorted(scope.employee_ids)), tuple(sorted(scope.location_ids)), tuple(scope.entity_ids)
    from app.models.device import BiometricDevice, Camera, DeviceOutage, UnmatchedFace
    from app.models.shopfloor import ProductionLine, SafetyIncident
    from app.models.kiosk import KioskDevice
    from app.models.shift import Shift
    from app.models.candidate import Candidate          # Phase 11 B: joiners by site
    options = [with_loader_criteria(Employee, lambda cls: cls.id.in_(ids), include_aliases=True),
               with_loader_criteria(Location, lambda cls: cls.id.in_(locs), include_aliases=True),
               with_loader_criteria(KioskDevice, lambda cls: cls.location_id.in_(locs), include_aliases=True),
               # Phase 7 A: cameras, machines, their outages and unmatched faces by site
               *[with_loader_criteria(m, lambda cls: cls.location_id.in_(locs), include_aliases=True)
                 for m in (Camera, BiometricDevice, DeviceOutage, UnmatchedFace, ProductionLine, SafetyIncident,
                           Candidate)],
               with_loader_criteria(LegalEntity, lambda cls: cls.id.in_(ents), include_aliases=True),
               with_loader_criteria(Division, lambda cls: cls.entity_id.in_(ents), include_aliases=True),
               with_loader_criteria(Shift, lambda cls: or_(cls.entity_id.is_(None), cls.entity_id.in_(ents)),
                                    include_aliases=True)]
    options += [with_loader_criteria(t, lambda cls: cls.employee_id.in_(ids), include_aliases=True)
                for t in _EMPLOYEE_TABLES]
    # stage 7: company-level rows (runs, batches, dues) by entity; the audit log by who did it
    from app.models.audit_log import AuditLog
    from app.models.dues import StatutoryDue
    from app.models.payout import PayoutBatch
    from app.models.payroll import OffCycleRun, PayrollRun
    options += [with_loader_criteria(m, lambda cls: cls.entity_id.in_(ents), include_aliases=True)
                for m in (PayrollRun, OffCycleRun, PayoutBatch, StatutoryDue)]
    from app.models.incentive import IncentivePlan, IncentiveRun   # Phase 7: plans by company (none = all)
    from app.models.payout import PayoutResponse
    from sqlalchemy import select as _select
    options.append(with_loader_criteria(IncentivePlan, lambda cls: or_(cls.entity_id.is_(None), cls.entity_id.in_(ents)),
                                        include_aliases=True))
    options.append(with_loader_criteria(IncentiveRun, lambda cls: cls.plan_id.in_(
        _select(IncentivePlan.id).where(or_(IncentivePlan.entity_id.is_(None), IncentivePlan.entity_id.in_(ents)))),
        include_aliases=True))
    options.append(with_loader_criteria(PayoutResponse, lambda cls: cls.batch_id.in_(
        _select(PayoutBatch.id).where(PayoutBatch.entity_id.in_(ents))), include_aliases=True))
    options.append(with_loader_criteria(AuditLog, lambda cls: cls.performed_by.in_(ids), include_aliases=True))
    # 29: hiring rows by company; templates with no company are for all
    from app.models.gate import MaterialPass, Visitor     # 33: by site
    options += [with_loader_criteria(m, lambda cls: cls.location_id.in_(locs), include_aliases=True)
                for m in (Visitor, MaterialPass)]
    from app.models import cctv as V                      # 68: CCTV setup and alerts by site, sources by company
    options += [with_loader_criteria(m, lambda cls: cls.location_id.in_(locs), include_aliases=True)
                for m in (V.CctvZone, V.CctvCamera, V.CctvCameraOutage, V.CctvRule, V.CctvAlert, V.CctvEvent)]
    options.append(with_loader_criteria(V.CctvSource, lambda cls: cls.entity_id.in_(ents), include_aliases=True))
    from app.models.asset import Asset                    # sweep: assets by site (no site: the default site's)
    if scope.default_in:
        options.append(with_loader_criteria(Asset, lambda cls: or_(cls.location_id.in_(locs), cls.location_id.is_(None)),
                                            include_aliases=True))
    else:
        options.append(with_loader_criteria(Asset, lambda cls: cls.location_id.in_(locs), include_aliases=True))
    from app.models import supplies as SP                 # §76: stores and their rows by site; the rest by company
    SupplyStore = SP.SupplyStore
    options.append(with_loader_criteria(SupplyStore, lambda cls: cls.location_id.in_(locs), include_aliases=True))
    options += [with_loader_criteria(m, lambda cls: cls.store_id.in_(
        _select(SupplyStore.id).where(SupplyStore.location_id.in_(locs))), include_aliases=True)
        for m in (SP.SupplyStockLevel, SP.SupplyLedger, SP.SupplyRequest, SP.SupplyAdjustment)]
    options += [with_loader_criteria(m, lambda cls: cls.entity_id.in_(ents), include_aliases=True)
                for m in (SP.SupplySupplier, SP.SupplyItem, SP.SupplyOrder, SP.SupplyBudget, SP.SupplyOrderCounter)]
    from app.models import recruit as R
    options += [with_loader_criteria(m, lambda cls: cls.entity_id.in_(ents), include_aliases=True)
                for m in (R.Requisition, R.Vacancy, R.Applicant, R.Application, R.RecruitMessage, R.MeeraSession,
                          R.InterviewSlot, R.Interview, R.WalkInDrive, R.ChannelAccount, R.ChannelPost, R.Referral,
                          R.ShortlistRequest, R.PanelSheet)]
    options.append(with_loader_criteria(R.JobTemplate, lambda cls: or_(cls.entity_id.is_(None), cls.entity_id.in_(ents)),
                                        include_aliases=True))
    # Phase 11 C: a journey is an employee's, or (before Day 1) a joiner's at one of the HR's sites
    from sqlalchemy import select

    from app.models.journey import Journey
    from app.models.preboarding import JoinerDocument
    options += [with_loader_criteria(
        m, lambda cls: or_(cls.employee_id.in_(ids),
                           cls.candidate_id.in_(select(Candidate.id).where(Candidate.location_id.in_(locs)))),
        include_aliases=True) for m in (Journey, JoinerDocument)]   # Phase 5: a joiner's documents the same way
    # sweep: work orders by site; contract alerts by worker, order site, site or contractor in scope
    from app.models.contract_labour import ContractAlert, ContractWorkOrder
    site_refs = tuple(f"site:{i}" for i in locs)
    options.append(with_loader_criteria(ContractWorkOrder, lambda cls: cls.location_id.in_(locs), include_aliases=True))
    options.append(with_loader_criteria(ContractAlert, lambda cls: or_(
        cls.employee_id.in_(ids),
        cls.work_order_id.in_(select(ContractWorkOrder.id).where(ContractWorkOrder.location_id.in_(locs))),
        cls.ref.in_(site_refs),
        and_(cls.employee_id.is_(None), cls.work_order_id.is_(None), or_(
            cls.agency_id.in_(select(Employee.agency_id).where(Employee.id.in_(ids), Employee.agency_id.isnot(None))),
            cls.agency_id.in_(select(ContractWorkOrder.agency_id).where(ContractWorkOrder.location_id.in_(locs)))))),
        include_aliases=True))
    # 36 C: wage checks by site; a contractor's ECR / ESI files when the contractor works in scope
    from app.models.contract_labour import ContractStatutoryFile, ContractWageCheck
    options.append(with_loader_criteria(ContractWageCheck, lambda cls: cls.location_id.in_(locs), include_aliases=True))
    options.append(with_loader_criteria(ContractStatutoryFile, lambda cls: or_(
        cls.agency_id.in_(select(Employee.agency_id).where(Employee.id.in_(ids), Employee.agency_id.isnot(None))),
        cls.agency_id.in_(select(ContractWorkOrder.agency_id).where(ContractWorkOrder.location_id.in_(locs)))),
        include_aliases=True))
    state.statement = state.statement.options(*options)


OUTSIDE = "This employee is outside the entities you manage."
NO_SITE = "Your company has no site yet. Ask the system root (or Group HR) to add a factory first."
CHOOSE_SITE = "Choose the site: you manage more than one."


def scoped_site_ids(db: Session) -> list[int] | None:
    """The active sites of an HR Head limited to some companies whose scope doesn't include the
    default site (a new employee with no site must go to one of them). None when the default site
    is fine (no scope, or it is in scope)."""
    scope = current(db)
    if scope is None or scope.default_in:
        return None
    return [i for (i,) in db.query(Location.id).execution_options(skip_scope=True)
            .filter(Location.id.in_(scope.location_ids or [-1]), Location.is_active == True)  # noqa: E712
            .order_by(Location.id)]


def first_site_id(db: Session) -> int | None:
    """The site for a new employee with no site: None = the default site is fine; their only site;
    -1 = their companies have no active site; -2 = more than one: they must choose (roadmap 22)."""
    sites = scoped_site_ids(db)
    if sites is None:
        return None
    if not sites:
        return -1
    return sites[0] if len(sites) == 1 else -2


@event.listens_for(Session, "before_flush")
def _check_writes(session, flush_context, instances):
    """A scoped HR Head can't change, or add records for, people outside their
    entities (an insert has no SELECT for the read rule to filter)."""
    scope = session.info.get(SCOPE_KEY)
    if scope is None:
        return
    from fastapi import HTTPException
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, Employee):
            if obj.id is None:                       # a new employee: at one of their sites (and department)
                if any(r.department_id or r.location_id for r in scope.rows):
                    ok = any(r.takes(obj.location_id, obj.division_id, obj.department_id) for r in scope.rows)
                else:
                    ok = (obj.location_id in scope.location_ids) if obj.location_id else scope.default_in
            else:
                ok = obj.id in scope.employee_ids
            if not ok:
                raise HTTPException(403, OUTSIDE if obj.id else
                                    "Pick a site of an entity you manage for the new employee.")
        elif isinstance(obj, Location):
            if obj.id is not None and obj.id not in scope.location_ids:
                raise HTTPException(403, "This site is outside the entities you manage.")
            if obj.entity_id is not None and obj.entity_id not in scope.entity_ids:
                raise HTTPException(403, "That entity is outside the ones you manage.")
        else:
            emp_id = getattr(obj, "employee_id", None)
            if emp_id is not None and type(obj) in (_EMPLOYEE_TABLES or _employee_tables())                     and emp_id not in scope.employee_ids:
                raise HTTPException(403, OUTSIDE)


@event.listens_for(Session, "after_flush")
def _grow_scope(session, flush_context):
    """Someone this HR Head just added is in their scope for the rest of the request."""
    scope = session.info.get(SCOPE_KEY)
    if scope is None:
        return
    for obj in session.new:
        if isinstance(obj, Employee) and obj.id is not None:
            scope.employee_ids.add(obj.id)
        elif isinstance(obj, Location) and obj.id is not None and obj.entity_id in scope.entity_ids:
            scope.location_ids.add(obj.id)


def ensure_entity(db: Session, entity_id: int | None) -> int | None:
    """The company a scoped HR Head's run / batch is for: theirs (their only one when not given)."""
    s = current(db)
    if s is None:
        return entity_id
    from fastapi import HTTPException
    if entity_id is None:
        if len(s.entity_ids) == 1:
            return next(iter(s.entity_ids))
        raise HTTPException(422, "Choose the company: you manage more than one.")
    if int(entity_id) not in s.entity_ids:
        raise HTTPException(403, "That company is outside the ones you manage.")
    return int(entity_id)


class unscoped:
    """A company-wide recompute (e.g. the statutory dues) inside a scoped request."""
    def __init__(self, db: Session):
        self.db, self.saved = db, None

    def __enter__(self):
        self.saved = self.db.info.pop(SCOPE_KEY, None)
        return self.db

    def __exit__(self, *exc):
        if self.saved is not None:
            self.db.info[SCOPE_KEY] = self.saved
        return False


def visible_entity_ids(db: Session) -> set | None:
    s = current(db)
    return set(s.entity_ids) if s else None




def hr_covering(db: Session, emp: Employee | None, area: str | None = None) -> list[int]:
    """Active HR whose companies cover this person (group HR always), not the person; with area, only HR allowed there."""
    from app.core.permissions import hr_area_allowed
    ent = entity_of(db, emp) if emp is not None else None
    default_site = _default_site_id(db)
    rows: dict[int, list] = {}
    for r in db.query(HRScope).execution_options(skip_scope=True).all():
        rows.setdefault(r.employee_id, []).append(r)
    out = []
    for h in db.query(Employee).execution_options(skip_scope=True).filter(Employee.role == "admin",
                                                                          Employee.is_active == True):  # noqa: E712
        if emp is not None and h.id == emp.id:
            continue
        if area and not hr_area_allowed(h, area):
            continue
        mine = rows.get(h.id)
        if mine is not None and emp is not None and not any(covers(r, emp, ent, default_site) for r in mine):
            continue
        out.append(h.id)
    return out


def covers(r, emp: Employee, ent: LegalEntity | None, default_site: int | None) -> bool:
    """Does this scope row include this person? (the same rule as compute, for one person)"""
    dep, loc = getattr(r, "department_id", None), getattr(r, "location_id", None)
    # a joiner's stand-in has only `location` and `division_id`
    e_div, e_dep = getattr(emp, "division_id", None), getattr(emp, "department_id", None)
    e_loc = getattr(emp, "location_id", None) or getattr(getattr(emp, "location", None), "id", None)
    if r.division_id and not dep and not loc:
        return r.division_id == e_div
    if ent is None or r.entity_id != ent.id:
        return False
    if r.division_id and e_div != r.division_id:
        return False
    if dep and e_dep != dep:
        return False
    return not loc or e_loc == loc or (e_loc is None and loc == default_site)
