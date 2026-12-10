"""Roadmap 43 C: leaderboards and KPI updates.

  GET    /leaderboards                       the boards the viewer may see
  GET    /leaderboards/me                    "My Rank": each board the viewer is ranked on this period
  GET    /leaderboards/setup                 HR: the measures and the starter boards
  POST   /leaderboards                       HR: a new board
  POST   /leaderboards/starters              HR: add the starter boards not made yet
  GET    /leaderboards/{id}?period=          the ranks (top N and your own place; managers and HR all)
  PUT    /leaderboards/{id}                  HR: change, or switch off (is_active)
  POST   /leaderboards/{id}/post?period=     HR: the top 3 of a closed period to the feed
  POST   /leaderboards/{id}/award            HR: an award straight from the board
  GET    /kpi-updates                        goal, KPI and key result updates of the viewer's people
  GET    /kpi-updates/health                 at risk, and no update in 14 days
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import custom_role_guard, get_current_user
from app.models.employee import Employee
from app.models.leaderboard import Leaderboard
from app.services import kpi_updates, leaderboards as svc
from app.services import perf_measures as pm

router = APIRouter(tags=["Leaderboards"])


def _hr(request: Request, db: Session, user: Employee) -> None:
    if user.role != "admin":
        raise HTTPException(403, "Only HR sets up leaderboards")
    if user.hr_access_role_id:
        custom_role_guard(request, user, db)


def _board(db: Session, bid: int) -> Leaderboard:
    b = db.get(Leaderboard, bid)
    if b is None:
        raise HTTPException(404, "Leaderboard not found")
    return b


class AwardIn(BaseModel):
    employee_id: StrictInt
    period: str | None = Field(None, max_length=10)
    citation: str | None = Field(None, max_length=1000)


@router.get("/leaderboards")
def list_boards(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if user.role == "admin" and user.hr_access_role_id:
        custom_role_guard(request, user, db)
    return svc.list_for(db, user)


@router.get("/leaderboards/me")
def my_ranks(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.my_ranks(db, user)


@router.get("/leaderboards/setup")
def setup(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _hr(request, db, user)
    from app.models.leaderboard import Leaderboard as L
    have = {s for (s,) in db.query(L.starter).filter(L.starter.isnot(None))}
    return {"measures": [{"key": k, **{x: v for x, v in m.items() if x != "scale"}} for k, m in pm.MEASURES.items()],
            "starters": [{"key": k, "name": s["name"], "description": s["description"], "made": k in have}
                         for k, s in svc.STARTERS.items()],
            "min_days": pm.MIN_DAYS}


@router.post("/leaderboards", status_code=201)
def create(body: dict, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _hr(request, db, user)
    return svc.board_meta(svc.save(db, user, body, request=request))


@router.post("/leaderboards/starters", status_code=201)
def add_starters(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    _hr(request, db, user)
    return [svc.board_meta(b) for b in svc.starters(db, user, request)]


@router.get("/leaderboards/{bid}")
def view(bid: int, request: Request, period: str | None = Query(None, max_length=10), db: Session = Depends(get_db),
         user: Employee = Depends(get_current_user)):
    if user.role == "admin" and user.hr_access_role_id:
        custom_role_guard(request, user, db)
    return svc.board_view(db, user, _board(db, bid), period)


@router.put("/leaderboards/{bid}")
def change(bid: int, body: dict, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    _hr(request, db, user)
    b = _board(db, bid)
    if set(body) == {"is_active"}:
        b.is_active = bool(body["is_active"])
        db.commit()
        svc.forget(b.id)
        return svc.board_meta(b)
    return svc.board_meta(svc.save(db, user, {**svc.board_meta(b), **body}, b, request))


@router.post("/leaderboards/{bid}/post")
def post(bid: int, request: Request, period: str = Query(..., max_length=10), db: Session = Depends(get_db),
         user: Employee = Depends(get_current_user)):
    _hr(request, db, user)
    return {"post_id": svc.post_top(db, user, _board(db, bid), period, request)}


@router.post("/leaderboards/{bid}/award", status_code=201)
def award(bid: int, body: AwardIn, request: Request, db: Session = Depends(get_db),
          user: Employee = Depends(get_current_user)):
    _hr(request, db, user)
    a = svc.give_award(db, user, _board(db, bid), body.period, body.employee_id, body.citation, request)
    return {"award_id": a.id, "post_id": a.post_id, "winner_id": a.winner_id}


# ───────────────────────────────────────────────────────── KPI updates

def _filters(department, location_id, manager_id) -> dict:
    return {"department": department, "location_id": location_id, "manager_id": manager_id}


@router.get("/kpi-updates")
def updates(request: Request, department: str | None = Query(None, max_length=100), location_id: int | None = None,
            manager_id: int | None = None, employee_id: int | None = None, days: int = Query(30, ge=1, le=366),
            page: int = Query(1, ge=1), size: int = Query(30, ge=1, le=100),
            db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if user.role == "admin" and user.hr_access_role_id:
        custom_role_guard(request, user, db)
    today = svc.today_of(db, user)
    data = kpi_updates.feed(db, user, today, employee_id=employee_id, days=days, page=page, size=size,
                            **_filters(department, location_id, manager_id))
    return {**data, "options": kpi_updates.options(db, user) if page == 1 else None}


@router.get("/kpi-updates/health")
def health(request: Request, department: str | None = Query(None, max_length=100), location_id: int | None = None,
           manager_id: int | None = None, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if user.role == "admin" and user.hr_access_role_id:
        custom_role_guard(request, user, db)
    return kpi_updates.health(db, user, svc.today_of(db, user), **_filters(department, location_id, manager_id))
