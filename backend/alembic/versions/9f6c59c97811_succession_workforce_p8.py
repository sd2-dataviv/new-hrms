"""§66 phase 8 (§74): succession planning (critical roles, successors, talent reviews) and the history behind the
workforce reports (employment events, application stage events), with both histories rebuilt for the past
(2026-12-25)

Revision ID: 9f6c59c97811
Revises: c4e6a8b0d2f4

The rebuild reads plain rows (no app code): employment events from each employee, their applied job changes
(rehires give earlier stints), confirmations, exits and internship conversions; stage events from the
`application_stage` audit lines. The pure helpers below are unit-tested (tests/test_workforce_history.py).
"""
from datetime import date, datetime, timedelta
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '9f6c59c97811'
down_revision: Union[str, None] = 'c4e6a8b0d2f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# as app.models.workforce: the job change fields kept (department is a name there)
JOB_KEYS = ("designation", "department", "location_id", "division_id", "reporting_manager_id", "grade_id")
DONE_EXITS = ("approved", "completed")
INTERNSHIP_ENDED = ("completed", "ended_early")


def _emp_fk(name: str, nullable: bool = True, ondelete: str = 'SET NULL') -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey('employees.id', ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        'employment_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        _emp_fk('employee_id', nullable=False, ondelete='CASCADE'),
        sa.Column('effective_date', sa.Date(), nullable=False),
        sa.Column('kind', sa.String(12), nullable=False),
        sa.Column('after', sa.JSON(), nullable=False),
        sa.Column('before', sa.JSON(), nullable=True),
        sa.Column('source', sa.String(12), nullable=False),
        sa.Column('ref_type', sa.String(20), nullable=True),
        sa.Column('ref_id', sa.Integer(), nullable=True),
        sa.Column('note', sa.String(300), nullable=True),
        _emp_fk('recorded_by'),
        sa.Column('recorded_at', sa.DateTime(), nullable=False),
        sa.Column('replaced_by_id', sa.Integer(), sa.ForeignKey('employment_events.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('replaced_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_employment_events_id', 'employment_events', ['id'])
    op.create_index('ix_employment_events_employee_id', 'employment_events', ['employee_id'])
    op.create_index('ix_employment_events_person_day', 'employment_events', ['employee_id', 'effective_date'])

    op.create_table(
        'application_stage_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('application_id', sa.Integer(), sa.ForeignKey('applications.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('vacancy_id', sa.Integer(), nullable=True),
        sa.Column('entity_id', sa.Integer(), nullable=True),
        sa.Column('from_stage', sa.String(12), nullable=True),
        sa.Column('to_stage', sa.String(12), nullable=False),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('source', sa.String(8), nullable=False),
    )
    for ix in ('id', 'application_id', 'vacancy_id', 'entity_id'):
        op.create_index(f'ix_application_stage_events_{ix}', 'application_stage_events', [ix])
    op.create_index('ix_application_stage_events_app_at', 'application_stage_events', ['application_id', 'at'])

    op.create_table(
        'critical_roles',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('legal_entities.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(100), nullable=False),
        sa.Column('department_id', sa.Integer(), sa.ForeignKey('departments.id', ondelete='SET NULL'), nullable=True),
        sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='SET NULL'), nullable=True),
        _emp_fk('holder_id'),
        sa.Column('why', sa.String(500), nullable=True),
        sa.Column('impact', sa.String(6), nullable=False),
        sa.Column('risk', sa.String(6), nullable=False),
        sa.Column('risk_note', sa.String(300), nullable=True),
        _emp_fk('owner_id'),
        sa.Column('status', sa.String(8), nullable=False),
        sa.Column('retired_reason', sa.String(300), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        _emp_fk('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    for ix in ('id', 'entity_id', 'department_id', 'holder_id', 'status'):
        op.create_index(f'ix_critical_roles_{ix}', 'critical_roles', [ix])

    op.create_table(
        'successors',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('role_id', sa.Integer(), sa.ForeignKey('critical_roles.id', ondelete='CASCADE'), nullable=False),
        _emp_fk('employee_id', nullable=False, ondelete='CASCADE'),
        sa.Column('readiness', sa.String(12), nullable=False),
        sa.Column('sort', sa.Integer(), nullable=False),
        sa.Column('development', sa.String(1000), nullable=True),
        sa.Column('status', sa.String(10), nullable=False),
        _emp_fk('proposed_by'),
        sa.Column('proposed_at', sa.DateTime(), nullable=False),
        _emp_fk('decided_by'),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('decision_note', sa.String(500), nullable=True),
        sa.Column('removed_reason', sa.String(300), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    for ix in ('id', 'role_id', 'employee_id', 'status'):
        op.create_index(f'ix_successors_{ix}', 'successors', [ix])
    op.create_index('uq_successor_live', 'successors', ['role_id', 'employee_id'], unique=True,
                    postgresql_where=sa.text("status IN ('proposed', 'approved')"))

    op.create_table(
        'talent_reviews',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('legal_entities.id', ondelete='SET NULL'), nullable=True),
        sa.Column('department_ids', sa.JSON(), nullable=False),
        sa.Column('role_ids', sa.JSON(), nullable=False),
        sa.Column('review_cycle_id', sa.Integer(), sa.ForeignKey('review_cycles.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('held_on', sa.Date(), nullable=False),
        sa.Column('status', sa.String(6), nullable=False),
        _emp_fk('owner_id'),
        sa.Column('notes', sa.Text(), nullable=True),
        _emp_fk('created_by'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        _emp_fk('closed_by'),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_talent_reviews_id', 'talent_reviews', ['id'])
    op.create_index('ix_talent_reviews_status', 'talent_reviews', ['status'])

    op.create_table(
        'talent_review_decisions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('review_id', sa.Integer(), sa.ForeignKey('talent_reviews.id', ondelete='CASCADE'), nullable=False),
        sa.Column('role_id', sa.Integer(), sa.ForeignKey('critical_roles.id', ondelete='CASCADE'), nullable=False),
        sa.Column('successor_id', sa.Integer(), sa.ForeignKey('successors.id', ondelete='SET NULL'), nullable=True),
        _emp_fk('employee_id'),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('from_value', sa.String(20), nullable=True),
        sa.Column('to_value', sa.String(20), nullable=True),
        sa.Column('note', sa.String(500), nullable=True),
        _emp_fk('decided_by'),
        sa.Column('decided_at', sa.DateTime(), nullable=False),
    )
    for ix in ('id', 'review_id', 'role_id'):
        op.create_index(f'ix_talent_review_decisions_{ix}', 'talent_review_decisions', [ix])

    bind = op.get_bind()
    n = _employment_backfill(bind)
    m = _stage_backfill(bind)
    print(f"[§74] employment history rebuilt: {n} events; application stage history: {m} events")


# ─────────────────────────────────────────────────────────────── pure helpers (unit-tested)

def day_of(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def job_values(raw: dict, dept_by_name: dict, entity_of) -> dict:
    """A job change's {field: value} → event keys (department by name → id and name; site → its company)."""
    out = {}
    for k in JOB_KEYS:
        if k not in raw:
            continue
        v = raw[k]
        if k == "department":
            out["department_id"] = dept_by_name.get(v) if v else None
            out["department"] = v or None
        elif k == "location_id":
            out["location_id"] = v
            out["entity_id"] = entity_of(v)
        else:
            out[k] = v
    return out


def employment_events(emp: dict, changes: list, exits: list, internships: list, seen: tuple, today: date,
                      dept_by_name: dict, entity_of, never: bool = False) -> list:
    """One employee's history rebuilt: [{effective_date, kind, after, source, ref_type, ref_id, note}] in date
    order, folding to today's record. `changes`: applied job changes in date order; `exits`: their exit cases;
    `internships`: {id, status, actual_end}; `seen`: (first, last) attendance day; `never`: an access request
    (pending or refused): never on the rolls. On the rolls = active and not exited."""
    current = {"entity_id": entity_of(emp.get("location_id")), "location_id": emp.get("location_id"),
               "division_id": emp.get("division_id"), "department_id": emp.get("department_id"),
               "department": emp.get("department"), "designation": emp.get("designation"),
               "grade_id": emp.get("grade_id"), "reporting_manager_id": emp.get("reporting_manager_id"),
               "employment_type": emp.get("employment_type") or "full_time",
               "employment_status": emp.get("employment_status") or "confirmed",
               "employed": emp.get("is_active") is not False
               and (emp.get("employment_status") or "confirmed") != "exited"}
    if never:
        return [{"effective_date": day_of(emp.get("join_date")) or today, "kind": "hire", "source": "backfill",
                 "ref_type": None, "ref_id": None, "note": "Access request: never on the rolls",
                 "after": {**current, "employed": False}}]
    conversions = [i for i in internships if i.get("status") == "converted"]
    ended = [i for i in internships if i.get("status") in INTERNSHIP_ENDED and day_of(i.get("actual_end"))]
    first_seen, last_seen = seen if seen else (None, None)
    rehires = [c for c in changes if c.get("kind") == "rehire"]
    notes = []
    joined = day_of(emp.get("join_date"))
    first_join = day_of((rehires[0].get("before") or {}).get("join_date")) if rehires else joined
    if first_join is None:
        dates = [d for d in [first_seen, *(day_of(c.get("effective_date")) for c in changes)] if d]
        first_join = min(dates) if dates else today
        notes.append("No known joining day")
    # job fields at the first joining: today's walked back through every applied change
    start = {k: current[k] for k in ("location_id", "division_id", "department_id", "department", "designation",
                                     "grade_id", "reporting_manager_id")}
    for c in reversed(changes):
        back = job_values({k: v for k, v in (c.get("before") or {}).items() if k in (c.get("after") or {})},
                          dept_by_name, entity_of)
        back.pop("entity_id", None)
        start.update(back)
    start["entity_id"] = entity_of(start.get("location_id"))
    probation_at_join = bool((emp.get("confirmed_on") and joined and day_of(emp["confirmed_on"]) > joined)
                             or (current["employment_status"] == "probation" and not emp.get("confirmed_on")))
    first_type = "intern" if conversions else current["employment_type"]
    out = [{"effective_date": first_join, "kind": "hire", "order": 0, "source": "backfill", "ref_type": None,
            "ref_id": None, "note": "; ".join(notes) or None,
            "after": {**start, "employment_type": first_type,
                      "employment_status": "probation" if probation_at_join and not rehires else "confirmed",
                      "employed": True}}]
    for c in changes:
        day = day_of(c.get("effective_date"))
        if day is None:
            continue
        after = job_values(c.get("after") or {}, dept_by_name, entity_of)
        if c.get("kind") == "rehire":
            lwd = day_of((c.get("before") or {}).get("last_working_day"))
            leave = (lwd + timedelta(days=1)) if lwd else day
            out.append({"effective_date": min(leave, day), "kind": "leave", "order": 1, "source": "backfill",
                        "ref_type": "job_change", "ref_id": c.get("id"), "note": None if lwd else
                        "No known last working day of the earlier stint",
                        "after": {"employed": False, "employment_status": "exited"}})
            out.append({"effective_date": day, "kind": "rehire", "order": 2, "source": "backfill",
                        "ref_type": "job_change", "ref_id": c.get("id"), "note": None,
                        "after": {**after, "employed": True, "employment_status":
                                  "probation" if probation_at_join else "confirmed"}})
        elif after:
            out.append({"effective_date": day, "kind": "change", "order": 3, "source": "job_change",
                        "ref_type": "job_change", "ref_id": c.get("id"), "note": None, "after": after})
    for i in conversions:
        end = day_of(i.get("actual_end"))
        if end and current["employment_type"] != "intern":
            out.append({"effective_date": end + timedelta(days=1), "kind": "type", "order": 4, "source": "backfill",
                        "ref_type": "internship", "ref_id": i.get("id"), "note": None,
                        "after": {"employment_type": current["employment_type"]}})
    confirmed = day_of(emp.get("confirmed_on"))
    if probation_at_join and confirmed and current["employment_status"] != "probation":
        out.append({"effective_date": confirmed, "kind": "status", "order": 5, "source": "backfill",
                    "ref_type": None, "ref_id": None, "note": None, "after": {"employment_status": "confirmed"}})
    stint = joined or first_join
    done = [x for x in exits if x.get("status") in DONE_EXITS and day_of(x.get("last_day"))
            and day_of(x["last_day"]) >= stint and not (x.get("confidential") and not x.get("released_at"))]
    case = max(done, key=lambda x: (day_of(x["last_day"]), x.get("id") or 0)) if done else None
    if case is not None and current["employment_status"] in ("notice", "exited"):
        noticed = day_of(case.get("released_at") if case.get("confidential") else case.get("hr_at")) or today
        out.append({"effective_date": min(noticed, day_of(case["last_day"])), "kind": "status", "order": 6,
                    "source": "backfill", "ref_type": "exit", "ref_id": case.get("id"), "note": None,
                    "after": {"employment_status": "notice"}})
    elif current["employment_status"] == "notice":
        out.append({"effective_date": today, "kind": "status", "order": 6, "source": "backfill", "ref_type": None,
                    "ref_id": None, "note": "Notice: start day not known", "after": {"employment_status": "notice"}})
    if not current["employed"]:
        intern_end = max([d for d in (day_of(i["actual_end"]) for i in ended) if d >= stint] or [None],
                         key=lambda d: d or date.min)
        lwd = (day_of(emp.get("last_working_day")) or (day_of(case["last_day"]) if case is not None else None)
               or intern_end)
        note = None
        if lwd is None:
            guess = last_seen or stint
            lwd = max(guess, stint)
            note = (f"No known last working day: dated after the last attendance ({lwd:%d %b %Y})" if last_seen
                    else f"No known last working day: dated on the joining day ({lwd:%d %b %Y})")
        out.append({"effective_date": lwd + timedelta(days=1), "kind": "leave", "order": 7, "source": "backfill",
                    "ref_type": "exit" if case is not None else None, "ref_id": case.get("id") if case else None,
                    "note": note, "after": {"employed": False, "employment_status": current["employment_status"]}})
    out.sort(key=lambda e: (e["effective_date"], e["order"]))
    state = {}
    for e in out:
        state.update(e["after"])
    diff = {k: v for k, v in current.items() if state.get(k) != v and k != "department"}
    if "department_id" in diff:
        diff["department"] = current["department"]
    if diff:
        out.append({"effective_date": max(today, out[-1]["effective_date"]), "kind": "change", "order": 8,
                    "source": "backfill", "ref_type": None, "ref_id": None, "after": diff,
                    "note": "The rebuilt history did not end at today's record: set to it"})
    for e in out:
        e.pop("order", None)
    return out


def stage_events(app: dict, audits: list) -> list:
    """One application's stage history from its audit lines [{at, from, to}] (in time order): [{from_stage,
    to_stage, at, source}]. Moves older than the audit lines leave one `partial` event (kept out of averages)."""
    applied, stage, stage_at = app["applied_at"], app["stage"], app.get("stage_at") or app["applied_at"]
    if audits:
        out = [{"from_stage": None, "to_stage": audits[0].get("from") or "applied", "at": applied,
                "source": "backfill"}]
        prev = out[0]["to_stage"]
        for a in audits:
            if not a.get("to"):
                continue
            broken = bool(a.get("from")) and a["from"] != prev            # a move the audit log missed
            out.append({"from_stage": a.get("from") or prev, "to_stage": a["to"], "at": a["at"],
                        "source": "partial" if broken else "backfill"})
            prev = a["to"]
        if prev != stage:
            out.append({"from_stage": prev, "to_stage": stage, "at": stage_at, "source": "partial"})
        return out
    if stage == "applied" or abs((stage_at - applied).total_seconds()) < 120:
        return [{"from_stage": None, "to_stage": stage, "at": applied, "source": "backfill"}]
    return [{"from_stage": None, "to_stage": stage, "at": stage_at, "source": "partial"}]


# ─────────────────────────────────────────────────────────────── data steps

def _employment_backfill(bind) -> int:
    today = date.today()
    locs = {i: e for i, e in bind.execute(sa.text("SELECT id, entity_id FROM locations"))}
    default_loc = bind.execute(sa.text("SELECT id, entity_id FROM locations WHERE is_default = true")).first()
    default_ent = bind.execute(sa.text("SELECT id FROM legal_entities WHERE is_default = true")).first()

    def entity_of(loc_id):
        e = locs.get(loc_id) if loc_id else None
        if e:
            return e
        if default_loc is not None and default_loc[1]:
            return default_loc[1]
        return default_ent[0] if default_ent is not None else None

    dept_by_name = {n: i for i, n in bind.execute(sa.text("SELECT id, name FROM departments"))}
    changes: dict = {}
    for row in bind.execute(sa.text("SELECT id, employee_id, kind, effective_date, before, after FROM job_changes "
                                    "WHERE status = 'applied' ORDER BY effective_date, id")).mappings():
        changes.setdefault(row["employee_id"], []).append(dict(row))
    exits: dict = {}
    for row in bind.execute(sa.text("SELECT id, employee_id, status, last_day, hr_at, confidential, released_at "
                                    "FROM exit_cases")).mappings():
        exits.setdefault(row["employee_id"], []).append(dict(row))
    conv: dict = {}
    for row in bind.execute(sa.text("SELECT id, employee_id, status, actual_end FROM internships "
                                    "WHERE actual_end IS NOT NULL")).mappings():
        conv.setdefault(row["employee_id"], []).append(dict(row))
    never = {int(r[0]) for r in bind.execute(sa.text(
        "SELECT resource_id FROM audit_logs WHERE action = 'access_rejected' AND resource_type = 'employee' "
        "AND resource_id IS NOT NULL")) if str(r[0]).isdigit()}
    seen = {r[0]: (r[1], r[2]) for r in bind.execute(sa.text(
        "SELECT employee_id, MIN(date), MAX(date) FROM attendance_logs GROUP BY employee_id"))}
    ins = sa.text("INSERT INTO employment_events (employee_id, effective_date, kind, after, before, source, ref_type, "
                  "ref_id, note, recorded_at) VALUES (:e, :d, :k, :a, NULL, :s, :rt, :ri, :n, :t)").bindparams(
        sa.bindparam("a", type_=sa.JSON))
    now = datetime.utcnow()
    count = 0
    cols = ("id, join_date, is_active, employment_type, employment_status, last_working_day, confirmed_on, "
            "location_id, division_id, department_id, department, designation, grade_id, reporting_manager_id, "
            "access_requested_at")
    for emp in bind.execute(sa.text(f"SELECT {cols} FROM employees ORDER BY id")).mappings():
        emp = dict(emp)
        away = not emp["is_active"] and (emp["access_requested_at"] is not None or emp["id"] in never)
        rows = employment_events(emp, changes.get(emp["id"], []), exits.get(emp["id"], []), conv.get(emp["id"], []),
                                 seen.get(emp["id"], (None, None)), today, dept_by_name, entity_of, never=away)
        for r in rows:
            bind.execute(ins, {"e": emp["id"], "d": r["effective_date"], "k": r["kind"], "a": r["after"],
                               "s": r["source"], "rt": r["ref_type"], "ri": r["ref_id"],
                               "n": (r["note"] or None) and r["note"][:300], "t": now})
            count += 1
    return count


def _stage_backfill(bind) -> int:
    audits: dict = {}
    for rid, at, details in bind.execute(sa.text(
            "SELECT resource_id, timestamp, details FROM audit_logs WHERE action = 'application_stage' "
            "AND resource_type = 'application' AND resource_id IS NOT NULL ORDER BY timestamp, id")):
        if not str(rid).strip().isdigit():
            continue
        app_id = int(str(rid).strip())
        d = details if isinstance(details, dict) else {}
        audits.setdefault(app_id, []).append({"at": at, "from": d.get("from"), "to": d.get("to")})
    ins = sa.text("INSERT INTO application_stage_events (application_id, vacancy_id, entity_id, from_stage, "
                  "to_stage, at, source) VALUES (:a, :v, :e, :f, :t, :at, :s)")
    count = 0
    for app in bind.execute(sa.text("SELECT id, vacancy_id, entity_id, stage, applied_at, stage_at "
                                    "FROM applications ORDER BY id")).mappings():
        for r in stage_events(dict(app), audits.get(app["id"], [])):
            bind.execute(ins, {"a": app["id"], "v": app["vacancy_id"], "e": app["entity_id"], "f": r["from_stage"],
                               "t": r["to_stage"], "at": r["at"], "s": r["source"]})
            count += 1
    return count


def downgrade() -> None:
    for ix in ('role_id', 'review_id', 'id'):
        op.drop_index(f'ix_talent_review_decisions_{ix}', table_name='talent_review_decisions')
    op.drop_table('talent_review_decisions')
    op.drop_index('ix_talent_reviews_status', table_name='talent_reviews')
    op.drop_index('ix_talent_reviews_id', table_name='talent_reviews')
    op.drop_table('talent_reviews')
    op.drop_index('uq_successor_live', table_name='successors')
    for ix in ('status', 'employee_id', 'role_id', 'id'):
        op.drop_index(f'ix_successors_{ix}', table_name='successors')
    op.drop_table('successors')
    for ix in ('status', 'holder_id', 'department_id', 'entity_id', 'id'):
        op.drop_index(f'ix_critical_roles_{ix}', table_name='critical_roles')
    op.drop_table('critical_roles')
    op.drop_index('ix_application_stage_events_app_at', table_name='application_stage_events')
    for ix in ('entity_id', 'vacancy_id', 'application_id', 'id'):
        op.drop_index(f'ix_application_stage_events_{ix}', table_name='application_stage_events')
    op.drop_table('application_stage_events')
    op.drop_index('ix_employment_events_person_day', table_name='employment_events')
    op.drop_index('ix_employment_events_employee_id', table_name='employment_events')
    op.drop_index('ix_employment_events_id', table_name='employment_events')
    op.drop_table('employment_events')
