"""AI-4 (2026-11-26): AI Insights for HR (how the assistant is doing, each question's steps) and the
evaluation cases HR adds from a 👎. The questions are people's words: only HR with ai.insights sees them (60: full
HR, or a custom role with its AI Insights switch; HR over some companies sees only their people); opening one is
audited."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai import tracing
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.permissions import AI_INSIGHTS, permissions_for_user
from app.models.ai_trace import AiEvalCase
from app.models.employee import Employee
from app.services.audit_service import log_action

router = APIRouter(prefix="/ai", tags=["AI insights"])


def _hr(user: Employee = Depends(get_current_user)) -> Employee:
    if AI_INSIGHTS not in permissions_for_user(user):
        raise HTTPException(status_code=403, detail="Only HR with AI Insights access can see this. Ask your HR Head.")
    return user


@router.get("/insights")
def insights(days: int = Query(7, ge=1, le=90), db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    return tracing.insights(db, days)


@router.get("/traces")
def traces(days: int = Query(7, ge=1, le=90), only: str | None = Query(None, pattern="^(down|problems|apps)$"),
           limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    return tracing.traces(db, days, only, limit)


@router.get("/traces/{trace_id}")
def trace(trace_id: str, request: Request, db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    t = tracing.trace(db, trace_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Trace not found (traces are kept a limited time)")
    log_action(db, "ai_trace_opened", user.id, {"trace": trace_id, "of": t["employee"]["id"]}, request=request,
               resource_type="ai", resource_id=trace_id)
    return t


class EvalCaseBody(BaseModel):
    expect_tools: list[str] | None = None
    must_include: list[str] | None = None
    note: str | None = None


@router.post("/traces/{trace_id}/eval-case", status_code=201)
def to_eval_case(trace_id: str, body: EvalCaseBody, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(_hr)):
    case = tracing.to_eval_case(db, user.id, trace_id, body.expect_tools, body.must_include, body.note)
    if case is None:
        raise HTTPException(status_code=404, detail="Only an assistant question can become a check")
    log_action(db, "ai_eval_case_added", user.id, {"case": case.id, "trace": trace_id}, request=request)
    return {"id": case.id}


@router.get("/eval-cases")
def eval_cases(db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    return [{"id": c.id, "question": c.question, "role": c.role, "expect_tools": c.expect_tools,
             "must_include": c.must_include, "note": c.note, "trace_id": c.trace_id, "created_at": c.created_at}
            for c in db.query(AiEvalCase).order_by(AiEvalCase.created_at.desc()).all()]


@router.delete("/eval-cases/{case_id}")
def delete_eval_case(case_id: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(_hr)):
    c = db.get(AiEvalCase, case_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Check not found")
    db.delete(c)
    db.commit()
    log_action(db, "ai_eval_case_removed", user.id, {"case": case_id}, request=request)
    return {"ok": True}
