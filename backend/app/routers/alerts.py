from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import ALERT_RUN
from app.core.dependencies import require_permission
from app.models.employee import Employee
from app.services.alert_service import (
    check_absent_today,
    check_high_attrition,
    check_low_productivity,
    check_payroll_pending,
    check_timeguard_yesterday,
    run_all_alerts,
)

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.get("/preview")
def preview_alerts(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(ALERT_RUN)),
):
    """Preview what alerts would fire right now — no emails sent."""
    from datetime import date
    today = date.today()
    return {
        "date": str(today),
        "absent_today": check_absent_today(db),
        "high_attrition_risk": check_high_attrition(db),
        "payroll_pending": check_payroll_pending(db),
        "low_productivity": check_low_productivity(db),
        "timeguard_yesterday": check_timeguard_yesterday(db)[1],
    }


@router.post("/run")
def run_alerts_now(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(ALERT_RUN)),
):
    """Manually trigger all alerts right now (emails sent if SMTP configured)."""
    results = run_all_alerts(db)
    return {"status": "done", "results": results}
