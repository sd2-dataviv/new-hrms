from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.models.hr_policy import HRPolicy, PolicyAck
from app.schemas.hr_policy import HRPolicyCreate, HRPolicyResponse, HRPolicyUpdate
from app.services.audit_service import log_action

router = APIRouter(prefix="/hr-policies", tags=["HR Policies"])
CONTENT = ("policy_name", "description", "effective_date")
NOT_SEARCHED = {"policy", "policies", "rule", "rules", "the", "our", "for", "and", "what", "company"}


def _words(search: str | None) -> list[str]:
    """The words of a search, without the ones every policy question has."""
    import re
    return [w for w in re.findall(r"\w+", (search or "").lower()) if len(w) > 1 and w not in NOT_SEARCHED][:6]


# ── List (everyone can read active policies) ──────────────────────────────────

@router.get("", response_model=List[HRPolicyResponse])
def list_policies(
    category: Optional[str] = Query(None),
    search:   Optional[str] = Query(None),
    active_only: bool       = Query(True),
    db: Session             = Depends(get_db),
    current_user: Employee  = Depends(get_current_user),
):
    q = db.query(HRPolicy)
    if active_only:
        q = q.filter(HRPolicy.is_active == True)  # noqa: E712
    if category:
        q = q.filter(HRPolicy.category == category)
    words = _words(search)
    if words:
        def has(w):
            return or_(HRPolicy.policy_name.ilike(f"%{w}%"), HRPolicy.description.ilike(f"%{w}%"))
        # every word ("carry-forward" finds "Carry Forward"); none has all of them: any of them
        rows = q.filter(*map(has, words)).order_by(HRPolicy.category, HRPolicy.policy_name).all() \
            or q.filter(or_(*map(has, words))).order_by(HRPolicy.category, HRPolicy.policy_name).all()
    else:
        rows = q.order_by(HRPolicy.category, HRPolicy.policy_name).all()
    if current_user.role != "admin":
        from app.services import vault
        rows = [p for p in rows if p.published_at is not None and not (p.audience or {}).get("access_only")
                and vault._audience_ok(db, p, current_user)]                # 39 BUG-07: drafts are HR's
    return rows


# ── Create (admin only) ───────────────────────────────────────────────────────

def _same_name(db: Session, name: str, not_id: int | None = None) -> None:
    q = db.query(HRPolicy.id).filter(func.lower(HRPolicy.policy_name) == name.strip().lower())
    if not_id is not None:
        q = q.filter(HRPolicy.id != not_id)
    if q.first() is not None:
        raise HTTPException(status_code=422, detail=[{"loc": ["body", "policy_name"], "type": "duplicate",
                                                      "msg": "A policy with this name already exists"}])


@router.post("", response_model=HRPolicyResponse, status_code=201)
def create_policy(
    payload: HRPolicyCreate,
    db: Session            = Depends(get_db),
    current_user: Employee = Depends(require_admin),
    request: Request       = None,
):
    _same_name(db, payload.policy_name)
    policy = HRPolicy(**payload.model_dump())
    db.add(policy)
    db.commit()
    db.refresh(policy)
    log_action(db, "hr_policy_created", current_user.id, {"name": policy.policy_name, "category": policy.category},
               request=request, resource_type="hr_policy", resource_id=policy.id)
    return policy


# ── Update (admin only) ───────────────────────────────────────────────────────

@router.put("/{policy_id}", response_model=HRPolicyResponse)
def update_policy(
    policy_id: int,
    payload: HRPolicyUpdate,
    db: Session            = Depends(get_db),
    current_user: Employee = Depends(require_admin),
    request: Request       = None,
):
    policy = db.query(HRPolicy).filter(HRPolicy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    changes = payload.model_dump(exclude_unset=True)
    if changes.get("policy_name"):
        _same_name(db, changes["policy_name"], policy.id)
    content = any(k in CONTENT and v != getattr(policy, k) for k, v in changes.items())
    for field, value in changes.items():
        setattr(policy, field, value)

    db.commit()
    if content and policy.published_at is not None and policy.is_active:
        from app.services import vault
        vault.republish(db, current_user, policy)                           # 39 BUG-08: a new version
    db.refresh(policy)
    log_action(db, "hr_policy_changed", current_user.id, {"name": policy.policy_name, "fields": sorted(changes)},
               request=request, resource_type="hr_policy", resource_id=policy.id)
    return policy


# ── Delete (admin only) ───────────────────────────────────────────────────────

@router.delete("/{policy_id}", status_code=204)
def delete_policy(
    policy_id: int,
    db: Session            = Depends(get_db),
    current_user: Employee = Depends(require_admin),
    request: Request       = None,
):
    policy = db.query(HRPolicy).filter(HRPolicy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    acks = db.query(PolicyAck.id).execution_options(skip_scope=True).filter(PolicyAck.policy_id == policy.id).count()
    if acks:                                       # the acceptances are evidence: switched off, never deleted
        policy.is_active = False
        db.commit()
        log_action(db, "hr_policy_archived", current_user.id, {"name": policy.policy_name, "acceptances": acks},
                   request=request, resource_type="hr_policy", resource_id=policy.id)
        return JSONResponse({"archived": True, "acceptances": acks}, status_code=200)
    name = policy.policy_name
    db.delete(policy)
    db.commit()
    log_action(db, "hr_policy_deleted", current_user.id, {"name": name}, request=request,
               resource_type="hr_policy", resource_id=policy_id)
