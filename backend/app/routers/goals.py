"""Goals, KPIs and training targets.

Access model mirrors tasks:
  * Admins assign to anyone; managers assign to their direct reports.
  * Employees see only their own, and may update PROGRESS but not status —
    self-declaring a goal "achieved" would make every performance metric
    built on this table worthless.
"""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status as http_status
from pydantic import BaseModel, Field, StrictInt, field_validator, model_validator
from sqlalchemy.orm import Session, joinedload, load_only

from app.core.database import get_db
from app.core.dependencies import (
    ensure_self_or_admin,
    get_current_user,
    is_manager_of,
    require_permission,
    team_member_ids,
)
from app.core.permissions import ANALYTICS_ORG_READ, TEAM_ANALYTICS_READ, TEAM_TASK_ASSIGN
from app.models.employee import Employee
from app.models.goal import GOAL_CATEGORIES, GOAL_STATUSES, Goal
from app.services import kpi_updates
from app.services.audit_service import log_action
from app.services.notification_service import notify

router = APIRouter(prefix="/goals", tags=["Goals & KPIs"])


def _title(v: str | None) -> str | None:
    if v is not None and not v.strip():
        raise ValueError("Write the goal")
    return v.strip() if v is not None else v


class GoalCreate(BaseModel):
    employee_id: StrictInt
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    category: str = "performance"
    target_value: float = 100.0
    unit: str | None = Field(None, max_length=30)
    weight: float = Field(default=1.0, gt=0, le=10)
    start_date: date | None = None
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def title_words(cls, v):
        return _title(v)

    @model_validator(mode="after")
    def dates(self):
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValueError("The due date is before the start date")
        return self


class ProgressUpdate(BaseModel):
    current_value: float = Field(ge=0)
    comment: str | None = Field(None, max_length=500)      # 43 C: kept with the update


class GoalUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    target_value: float | None = Field(None, gt=0)
    weight: float | None = Field(default=None, gt=0, le=10)
    due_date: date | None = None
    status: str | None = None

    @field_validator("title")
    @classmethod
    def title_words(cls, v):
        return _title(v)


def _serialise(g: Goal, include_admin: bool = False) -> dict:
    base = {
        "id": g.id,
        "employee_id": g.employee_id,
        "title": g.title,
        "description": g.description,
        "category": g.category,
        "objective_id": g.objective_id,          # Phase 15 C: a key result of this objective
        "target_value": g.target_value,
        "current_value": g.current_value,
        "unit": g.unit,
        "weight": g.weight,
        "progress_percentage": g.progress_percentage,
        "status": g.status,
        "is_overdue": g.is_overdue,
        "start_date": g.start_date.isoformat() if g.start_date else None,
        "due_date": g.due_date.isoformat() if g.due_date else None,
        "achieved_at": g.achieved_at.isoformat() if g.achieved_at else None,
    }
    if include_admin:
        base["employee_name"] = g.employee.name if g.employee else None
        base["assigned_by"] = g.assigner.name if g.assigner else None
    return base


def score(goals: list[Goal]) -> dict:
    """Weighted completion across a set of goals.

    Weighted, not a plain mean: a 5%-weight training item and a 40%-weight
    delivery target should not move the number equally.
    """
    live = [g for g in goals if g.status != "cancelled"]
    if not live:
        return {"total": 0, "achieved": 0, "active": 0, "overdue": 0,
                "completion_rate": 0.0, "weighted_score": 0.0}

    total_weight = sum(g.weight for g in live) or 1.0
    weighted = sum(g.progress_percentage * g.weight for g in live) / total_weight
    achieved = sum(1 for g in live if g.status == "achieved")

    return {
        "total": len(live),
        "achieved": achieved,
        "active": sum(1 for g in live if g.status == "active"),
        "missed": sum(1 for g in live if g.status == "missed"),
        "overdue": sum(1 for g in live if g.is_overdue),
        "completion_rate": round(achieved / len(live) * 100, 1),
        "weighted_score": round(weighted, 1),
    }


# ── Employee: my goals ───────────────────────────────────────────────────────

@router.get("/me")
def my_goals(
    category: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    q = db.query(Goal).filter(Goal.employee_id == current_user.id)
    if category:
        q = q.filter(Goal.category == category)
    goals = q.order_by(Goal.due_date.asc().nullslast(), Goal.created_at.desc()).all()

    everything = (
        goals if category is None
        else db.query(Goal).filter(Goal.employee_id == current_user.id).all()
    )
    return {"score": score(everything), "goals": [_serialise(g) for g in goals]}


@router.patch("/{goal_id}/progress")
def update_progress(
    goal_id: int,
    payload: ProgressUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Record progress toward a goal.

    An employee may update their own progress. They may NOT set status —
    reaching the target marks the goal achieved automatically, so the number
    reflects measured work rather than a self-assessment.
    """
    goal = db.query(Goal).filter(Goal.id == goal_id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")
    if goal.employee_id != current_user.id:
        ensure_self_or_admin(goal.employee_id, current_user, db, request, "goal", allow_manager=True)
    if goal.status == "cancelled":
        raise HTTPException(status_code=400, detail="This goal has been cancelled")
    if goal.objective_id is not None:          # an OKR key result: only a check-in on its objective moves it
        raise HTTPException(status_code=409, detail="This is a key result: update it with a check-in on its objective")
    if goal.status == "missed":
        raise HTTPException(status_code=409, detail="This goal is closed as missed")
    if goal.status == "achieved" and not goal.reaches(payload.current_value):
        raise HTTPException(status_code=409, detail="This goal is achieved: ask your manager to reopen it first")

    previous = goal.current_value
    goal.current_value = payload.current_value
    if goal.reaches(goal.current_value) and goal.status == "active":
        goal.status = "achieved"
        goal.achieved_at = datetime.utcnow()
    kpi_updates.record(db, goal, previous, goal.current_value, current_user, payload.comment)
    db.commit()
    db.refresh(goal)

    log_action(
        db, "goal_progress_updated", current_user.id,
        {"goal_id": goal.id, "from": previous, "to": goal.current_value, "status": goal.status},
        request=request, resource_type="goal", resource_id=goal.id,
    )
    return _serialise(goal)


# ── Manager / admin: assignment ──────────────────────────────────────────────

@router.post("", status_code=http_status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_TASK_ASSIGN)),
):
    if payload.category not in GOAL_CATEGORIES:
        raise HTTPException(status_code=400, detail=f"category must be one of {', '.join(GOAL_CATEGORIES)}")
    if payload.target_value <= 0:
        raise HTTPException(status_code=400, detail="target_value must be greater than zero")

    employee = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not employee or not employee.is_active:
        raise HTTPException(status_code=404, detail="Employee not found")
    # Same containment as tasks: the permission allows assignment, the
    # reporting line decides to whom.
    if current_user.role != "admin" and not is_manager_of(current_user, payload.employee_id, db):
        raise HTTPException(status_code=403, detail="You can only set goals for your direct reports")

    goal = Goal(
        employee_id=payload.employee_id,
        assigned_by=current_user.id,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        target_value=payload.target_value,
        unit=payload.unit,
        weight=payload.weight,
        start_date=payload.start_date,
        due_date=payload.due_date,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)

    notify(db, employee.id, title="New goal assigned", message=payload.title,
           category="task", link="/performance?tab=kpi", created_by=current_user.id)
    log_action(db, "goal_assigned", current_user.id,
               {"goal_id": goal.id, "employee_id": employee.id, "title": goal.title},
               request=request, resource_type="goal", resource_id=goal.id)
    return _serialise(goal, True)


@router.put("/{goal_id}")
def edit_goal(
    goal_id: int,
    payload: GoalUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_TASK_ASSIGN)),
):
    goal = db.query(Goal).filter(Goal.id == goal_id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found")
    if current_user.role != "admin" and not is_manager_of(current_user, goal.employee_id, db):
        raise HTTPException(status_code=403, detail="This employee is not one of your direct reports")
    if goal.objective_id:                       # 42: its target, start and direction live on the objective
        raise HTTPException(status_code=409, detail="This is a key result: edit it on its objective")
    if payload.status is not None and payload.status not in GOAL_STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of {', '.join(GOAL_STATUSES)}")

    if payload.due_date and goal.start_date and payload.due_date < goal.start_date:
        raise HTTPException(status_code=422, detail=[{"loc": ["body", "due_date"], "type": "value_error",
                                                      "msg": "The due date is before the start date"}])
    for field in ("title", "description", "target_value", "weight", "due_date", "status"):
        value = getattr(payload, field)
        if value is not None:
            setattr(goal, field, value)
    if payload.status == "achieved" and goal.achieved_at is None:
        goal.achieved_at = datetime.utcnow()
    db.commit()
    db.refresh(goal)

    log_action(db, "goal_updated", current_user.id, {"goal_id": goal.id},
               request=request, resource_type="goal", resource_id=goal.id)
    return _serialise(goal, True)


@router.get("/team")
def team_goals(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_ANALYTICS_READ)),
):
    """Goal performance across a manager's direct reports."""
    ids = team_member_ids(current_user, db)
    if not ids:
        return {"members": []}

    goals = (
        db.query(Goal)
        .options(joinedload(Goal.employee))
        .filter(Goal.employee_id.in_(ids))
        .all()
    )
    grouped: dict[int, list[Goal]] = {i: [] for i in ids}
    for g in goals:
        grouped[g.employee_id].append(g)

    members = []
    for emp in db.query(Employee).filter(Employee.id.in_(ids)).order_by(Employee.name).all():
        members.append({
            "employee_id": emp.id,
            "name": emp.name,
            "score": score(grouped.get(emp.id, [])),
        })
    return {"members": members}


@router.get("")
def all_goals(
    employee_id: int | None = None,
    category: str | None = None,
    goal_status: str | None = Query(None, alias="status"),
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    """Organisation-wide goal register — admin only. One page of goals; the score covers them all."""
    q = db.query(Goal)
    if employee_id is not None:
        q = q.filter(Goal.employee_id == employee_id)
    if category:
        q = q.filter(Goal.category == category)
    if goal_status:
        q = q.filter(Goal.status == goal_status)

    goals = (q.options(joinedload(Goal.employee), joinedload(Goal.assigner))
             .order_by(Goal.created_at.desc(), Goal.id.desc()).offset(offset).limit(limit).all())
    every = q.options(load_only(Goal.weight, Goal.current_value, Goal.target_value, Goal.status, Goal.due_date,
                                Goal.lower_is_better, Goal.start_value)).all()
    return {"score": score(every), "goals": [_serialise(g, True) for g in goals], "limit": limit, "offset": offset}
