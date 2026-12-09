"""Task assignment and tracking.

Authorisation model:
  * Admins assign, edit, cancel and see every task.
  * Employees see ONLY tasks assigned to them, and may move their own task
    between pending / in_progress / completed.

`/tasks/me` takes no employee id — like /analytics/me it reads the subject from
the JWT, so there is no parameter to tamper with.
"""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StrictInt, field_validator
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.permissions import TASK_ASSIGN, TEAM_TASK_ASSIGN
from app.core.dependencies import (
    ensure_self_or_admin,
    get_current_user,
    is_manager_of,
    require_permission,
)
from app.models.employee import Employee
from app.models.task import ASSIGNEE_SETTABLE, TASK_PRIORITIES, TASK_STATUSES, Task
from app.services.audit_service import log_action
from app.services.notification_service import notify

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def _words(v: str | None) -> str | None:
    if v is not None and not v.strip():
        raise ValueError("Write the task")
    return v.strip() if v is not None else v


class TaskCreate(BaseModel):
    employee_id: StrictInt                                  # true / "5" are not a person
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    priority: str = "medium"
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def title_words(cls, v):
        return _words(v)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    priority: str | None = None
    due_date: date | None = None
    status: str | None = None

    @field_validator("title")
    @classmethod
    def title_words(cls, v):
        return _words(v)


class StatusUpdate(BaseModel):
    status: str


def _serialise(t: Task) -> dict:
    return {
        "id": t.id,
        "title": t.title,
        "description": t.description,
        "status": t.status,
        "priority": t.priority,
        "due_date": t.due_date.isoformat() if t.due_date else None,
        "is_overdue": t.is_overdue,
        "employee_id": t.employee_id,
        "assignee": t.assignee.name if t.assignee else None,
        "assigned_by": t.assigner.name if t.assigner else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    }


def _stats(tasks: list[Task]) -> dict:
    total = len(tasks)
    completed = sum(1 for t in tasks if t.status == "completed")
    return {
        "total": total,
        "pending": sum(1 for t in tasks if t.status == "pending"),
        "in_progress": sum(1 for t in tasks if t.status == "in_progress"),
        "completed": completed,
        "overdue": sum(1 for t in tasks if t.is_overdue),
        "completion_rate": round(completed / total * 100, 1) if total else 0.0,
    }


def _sql_stats(q) -> dict:
    """_stats counted in the database: the page shows at most `limit` rows, the numbers cover them all."""
    today = datetime.utcnow().date()
    open_late = case((Task.due_date.isnot(None) & Task.status.notin_(("completed", "cancelled")) & (Task.due_date < today), 1),
                     else_=0)
    row = q.with_entities(func.count(Task.id), func.sum(case((Task.status == "pending", 1), else_=0)),
                          func.sum(case((Task.status == "in_progress", 1), else_=0)),
                          func.sum(case((Task.status == "completed", 1), else_=0)), func.sum(open_late)).one()
    total, pending, doing, completed, overdue = (int(x or 0) for x in row)
    return {"total": total, "pending": pending, "in_progress": doing, "completed": completed, "overdue": overdue,
            "completion_rate": round(completed / total * 100, 1) if total else 0.0}


# ── Employee: my tasks ───────────────────────────────────────────────────────

@router.get("/me")
def my_tasks(
    status_filter: str | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    q = db.query(Task).options(joinedload(Task.assigner)).filter(
        Task.employee_id == current_user.id
    )
    if status_filter:
        q = q.filter(Task.status == status_filter)

    tasks = q.order_by(Task.due_date.asc().nullslast(), Task.created_at.desc()).all()

    # Stats are computed over ALL of this employee's tasks, not the filtered
    # subset — otherwise "completion rate" would change as you click filters.
    everything = (
        tasks if status_filter is None
        else db.query(Task).filter(Task.employee_id == current_user.id).all()
    )

    return {"stats": _stats(everything), "tasks": [_serialise(t) for t in tasks]}


@router.patch("/{task_id}/status")
def update_status(
    task_id: int,
    payload: StatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    is_admin = current_user.role == "admin"
    if not is_admin and task.employee_id != current_user.id:
        # Reuse the ownership logger so tampering here shows up in
        # /audit/security-events alongside every other denied attempt.
        # Managers may move their reports' tasks; everyone else is refused.
        ensure_self_or_admin(task.employee_id, current_user, db, request, "task", allow_manager=True)

    allowed = TASK_STATUSES if is_admin else ASSIGNEE_SETTABLE
    if payload.status not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Status must be one of {', '.join(allowed)}",
        )
    if task.status == "cancelled" and not is_admin:
        raise HTTPException(status_code=409, detail="This task was cancelled: ask whoever gave it to reopen it")

    previous = task.status
    task.status = payload.status
    task.completed_at = datetime.utcnow() if payload.status == "completed" else None
    db.commit()
    db.refresh(task)

    log_action(
        db, "task_status_changed", current_user.id,
        {"task_id": task.id, "from": previous, "to": task.status},
        request=request, resource_type="task", resource_id=task.id,
    )
    return _serialise(task)


# ── Admin: assignment & oversight ────────────────────────────────────────────

@router.post("", status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_TASK_ASSIGN)),
):
    if payload.priority not in TASK_PRIORITIES:
        raise HTTPException(status_code=400, detail=f"Priority must be one of {', '.join(TASK_PRIORITIES)}")

    assignee = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not assignee or not assignee.is_active:
        raise HTTPException(status_code=404, detail="Employee not found")

    # TEAM_TASK_ASSIGN lets a manager assign, but only within their own team —
    # the permission alone would otherwise let them task the whole company.
    if current_user.role != "admin" and not is_manager_of(current_user, payload.employee_id, db):
        raise HTTPException(status_code=403, detail="You can only assign tasks to your direct reports")

    task = Task(
        employee_id=payload.employee_id,
        assigned_by=current_user.id,
        title=payload.title,
        description=payload.description,
        priority=payload.priority,
        due_date=payload.due_date,
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    notify(
        db, assignee.id,
        title="New task assigned",
        message=payload.title,
        category="task", link="/my-tasks",
        created_by=current_user.id,
    )
    log_action(
        db, "task_assigned", current_user.id,
        {"task_id": task.id, "employee_id": assignee.id, "title": task.title},
        request=request, resource_type="task", resource_id=task.id,
    )
    return _serialise(task)


@router.get("")
def list_tasks(
    employee_id: int | None = None,
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TASK_ASSIGN)),
):
    base = db.query(Task)
    if employee_id is not None:
        base = base.filter(Task.employee_id == employee_id)
    if status_filter:
        base = base.filter(Task.status == status_filter)
    tasks = (base.options(joinedload(Task.assignee), joinedload(Task.assigner))
             .order_by(Task.created_at.desc(), Task.id.desc()).offset(offset).limit(limit).all())
    return {"stats": _sql_stats(base), "tasks": [_serialise(t) for t in tasks], "limit": limit, "offset": offset}


@router.put("/{task_id}")
def edit_task(
    task_id: int,
    payload: TaskUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TASK_ASSIGN)),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if payload.status is not None and payload.status not in TASK_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    if payload.priority is not None and payload.priority not in TASK_PRIORITIES:
        raise HTTPException(status_code=400, detail="Invalid priority")

    for field in ("title", "description", "priority", "due_date", "status"):
        value = getattr(payload, field)
        if value is not None:
            setattr(task, field, value)

    if payload.status == "completed" and task.completed_at is None:
        task.completed_at = datetime.utcnow()
    db.commit()
    db.refresh(task)

    log_action(
        db, "task_updated", current_user.id, {"task_id": task.id},
        request=request, resource_type="task", resource_id=task.id,
    )
    return _serialise(task)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TASK_ASSIGN)),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    db.delete(task)
    db.commit()
    log_action(
        db, "task_deleted", current_user.id, {"task_id": task_id},
        request=request, resource_type="task", resource_id=task_id,
    )
    return None
