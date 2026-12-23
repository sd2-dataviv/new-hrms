from html import escape as _h_escape
from calendar import monthrange
from datetime import date
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.payroll import PayrollRecord
from app.services import location_service, timeguard


def _h(v) -> str:
    return _h_escape(str(v))   # 37 B3: names and text go into the HTML email as text


def check_timeguard_yesterday(db: Session) -> tuple[date, list[dict]]:
    """Everyone's open TimeGuard exceptions from yesterday (the default office's day)."""
    from datetime import timedelta
    loc = location_service.default_location(db)
    tz = loc.timezone if loc else location_service.FALLBACK_TIMEZONE
    today = location_service.now_in(tz).date()
    yesterday = today - timedelta(days=1)
    return yesterday, timeguard.find_exceptions(db, None, yesterday, yesterday, today, "open")


def _timeguard_email(items: list[dict], day: date) -> str:
    rows = "".join(
        f"<tr><td>{_h(e['severity'])}</td><td>{_h(e['employee_name'])}</td><td>{_h(e['title'])}</td><td>{_h(e['detail'])}</td></tr>"
        for e in items[:100])
    return (f"<h2>TimeGuard: {len(items)} attendance exception(s) on {day:%d %b %Y}</h2>"
            f"<table border='1' cellpadding='6' cellspacing='0'><tr><th>Severity</th><th>Employee</th>"
            f"<th>Exception</th><th>Detail</th></tr>{rows}</table>"
            f"<p>Review them on the Timesheets page (Exceptions) before payroll.</p>")


# ── Email sender ─────────────────────────────────────────────────────────────

def _send_email(to_email: str, subject: str, html_body: str, attachments: list | None = None) -> bool:
    """The one e-mail sender (roadmap 57: the server from System Console -> Settings, else SMTP_* in .env).
    attachments: [(filename, bytes, mime type)], e.g. a timesheet .xlsx."""
    from app.services import central_settings
    c = central_settings.smtp()
    if not (c["host"] and c["user"] and c["password"]):
        print(f"[ALERT] Email skipped (SMTP not configured): {subject}")
        return False
    if not to_email:
        print(f"[ALERT] Email skipped (no recipient): {subject}")
        return False
    try:
        msg = MIMEMultipart("mixed" if attachments else "alternative")
        msg["Subject"] = subject
        msg["From"] = f"{c['from_name']} <{c['user']}>"
        msg["To"] = to_email
        msg.attach(MIMEText(html_body, "html"))
        for filename, data, mime in attachments or []:
            from email.mime.application import MIMEApplication
            part = MIMEApplication(data, _subtype=mime.split("/", 1)[1])
            part.add_header("Content-Disposition", "attachment", filename=filename)
            msg.attach(part)

        server = central_settings.connect(c)
        try:
            server.sendmail(c["user"], to_email, msg.as_string())
        finally:
            server.quit()
        print(f"[ALERT] Email sent → {to_email}: {subject}")
        return True
    except Exception as e:
        print(f"[ALERT] Email failed: {e}")
        return False


# ── Individual alert checkers ────────────────────────────────────────────────

def check_absent_today(db: Session) -> list[dict]:
    today = date.today()
    all_employees = db.query(Employee).filter(Employee.is_active == True, Employee.role == "employee").all()
    logged_ids = {
        r[0]
        for r in db.query(AttendanceLog.employee_id)
        .filter(AttendanceLog.date == today)
        .all()
    }
    return [
        {"id": e.id, "name": e.name, "department": e.department or "—"}
        for e in all_employees
        if e.id not in logged_ids
    ]


def check_high_attrition(db: Session) -> list[dict]:
    employees = db.query(Employee).filter(Employee.is_active == True).all()
    high_risk = []
    for emp in employees:
        logs = db.query(AttendanceLog).filter(AttendanceLog.employee_id == emp.id).all()
        records = (
            db.query(PayrollRecord)
            .filter(PayrollRecord.employee_id == emp.id, PayrollRecord.run_kind == "regular")
            .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc())
            .limit(3)
            .all()
        )
        total_active = sum(l.active_minutes for l in logs)
        total_tracked = sum(l.active_minutes + l.idle_minutes for l in logs)
        productivity = (total_active / total_tracked * 100) if total_tracked > 0 else 0
        days = len(logs)
        attendance_rate = min((days / 22) * 100, 100)
        vals = [p.active_hours / p.expected_hours * 100 for p in records if p.expected_hours > 0]
        utilization = sum(vals) / len(vals) if vals else 0.0

        risk = 0
        if days == 0:
            risk = 80
        else:
            if productivity < 30:      risk += 40
            elif productivity < 50:    risk += 25
            elif productivity < 70:    risk += 10
            if attendance_rate < 50:   risk += 35
            elif attendance_rate < 75: risk += 20
            elif attendance_rate < 90: risk += 5
            if utilization < 30:       risk += 25
            elif utilization < 50:     risk += 15
            elif utilization < 70:     risk += 5

        if min(risk, 100) >= 60:
            high_risk.append({
                "name": emp.name,
                "department": emp.department or "—",
                "risk_score": min(risk, 100),
                "productivity": round(productivity, 1),
                "attendance_rate": round(attendance_rate, 1),
            })

    return sorted(high_risk, key=lambda x: x["risk_score"], reverse=True)


def check_payroll_pending(db: Session) -> list[dict]:
    today = date.today()
    _, last_day = monthrange(today.year, today.month)
    # only alert in last 3 days of month
    if today.day < last_day - 2:
        return []

    employees = db.query(Employee).filter(
        Employee.is_active == True, Employee.role == "employee"
    ).all()

    pending = []
    for emp in employees:
        exists = db.query(PayrollRecord).filter(
            PayrollRecord.employee_id == emp.id,
            PayrollRecord.month == today.month,
            PayrollRecord.year == today.year,
            PayrollRecord.run_kind == "regular",
        ).first()
        if not exists:
            pending.append({"name": emp.name, "department": emp.department or "—"})
    return pending


def check_low_productivity(db: Session) -> list[dict]:
    today = date.today()
    rows = (
        db.query(
            AttendanceLog.employee_id,
            func.sum(AttendanceLog.active_minutes).label("active"),
            func.sum(AttendanceLog.idle_minutes).label("idle"),
        )
        .filter(
            extract("month", AttendanceLog.date) == today.month,
            extract("year", AttendanceLog.date) == today.year,
        )
        .group_by(AttendanceLog.employee_id)
        .all()
    )
    low = []
    for emp_id, active, idle in rows:
        total = (active or 0) + (idle or 0)
        if total == 0:
            continue
        score = (active or 0) / total * 100
        if score < 30:
            emp = db.query(Employee).filter(Employee.id == emp_id).first()
            if emp:
                low.append({
                    "name": emp.name,
                    "department": emp.department or "—",
                    "productivity": round(score, 1),
                })
    return sorted(low, key=lambda x: x["productivity"])


# ── Email builders ───────────────────────────────────────────────────────────

def _absent_email(absent: list[dict], today: date) -> str:
    rows = "".join(
        f"<tr><td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['name'])}</td>"
        f"<td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['department'])}</td></tr>"
        for e in absent
    )
    return f"""
    <h2 style='color:#4f46e5'>Daily Attendance Alert — {today.strftime('%d %b %Y')}</h2>
    <p><strong>{len(absent)} employee(s)</strong> absent today:</p>
    <table style='border-collapse:collapse;width:100%;font-size:14px'>
      <tr style='background:#f3f4f6'>
        <th style='padding:8px;text-align:left'>Employee</th>
        <th style='padding:8px;text-align:left'>Department</th>
      </tr>
      {rows}
    </table>
    <p style='color:#6b7280;font-size:12px;margin-top:16px'>
      Please follow up with absent employees. — HR Manager AI
    </p>"""


def _attrition_email(high_risk: list[dict], today: date) -> str:
    rows = "".join(
        f"<tr><td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['name'])}</td>"
        f"<td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['department'])}</td>"
        f"<td style='padding:8px;border-bottom:1px solid #eee;color:#dc2626'>{_h(e['risk_score'])}</td>"
        f"<td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['productivity'])}%</td>"
        f"<td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['attendance_rate'])}%</td></tr>"
        for e in high_risk
    )
    return f"""
    <h2 style='color:#dc2626'>⚠️ Attrition Risk Alert — {today.strftime('%d %b %Y')}</h2>
    <p><strong>{len(high_risk)} employee(s)</strong> at HIGH attrition risk:</p>
    <table style='border-collapse:collapse;width:100%;font-size:14px'>
      <tr style='background:#f3f4f6'>
        <th style='padding:8px;text-align:left'>Employee</th>
        <th style='padding:8px;text-align:left'>Department</th>
        <th style='padding:8px;text-align:left'>Risk Score</th>
        <th style='padding:8px;text-align:left'>Productivity</th>
        <th style='padding:8px;text-align:left'>Attendance</th>
      </tr>
      {rows}
    </table>
    <p style='color:#6b7280;font-size:12px;margin-top:16px'>
      Recommended: Schedule 1:1 meetings with high risk employees. — HR Manager AI
    </p>"""


def _payroll_email(pending: list[dict], today: date) -> str:
    rows = "".join(
        f"<tr><td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['name'])}</td>"
        f"<td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['department'])}</td></tr>"
        for e in pending
    )
    month_name = today.strftime("%B %Y")
    return f"""
    <h2 style='color:#d97706'>💰 Payroll Pending — {month_name}</h2>
    <p><strong>{len(pending)} employee(s)</strong> ka payroll abhi process nahi hua:</p>
    <table style='border-collapse:collapse;width:100%;font-size:14px'>
      <tr style='background:#f3f4f6'>
        <th style='padding:8px;text-align:left'>Employee</th>
        <th style='padding:8px;text-align:left'>Department</th>
      </tr>
      {rows}
    </table>
    <p style='color:#6b7280;font-size:12px;margin-top:16px'>
      Please process payroll before month end. — HR Manager AI
    </p>"""


def _low_productivity_email(low: list[dict], today: date) -> str:
    rows = "".join(
        f"<tr><td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['name'])}</td>"
        f"<td style='padding:8px;border-bottom:1px solid #eee'>{_h(e['department'])}</td>"
        f"<td style='padding:8px;border-bottom:1px solid #eee;color:#dc2626'>{_h(e['productivity'])}%</td></tr>"
        for e in low
    )
    return f"""
    <h2 style='color:#7c3aed'>📊 Low Productivity Alert — {today.strftime('%B %Y')}</h2>
    <p><strong>{len(low)} employee(s)</strong> ki productivity 30% se kum hai:</p>
    <table style='border-collapse:collapse;width:100%;font-size:14px'>
      <tr style='background:#f3f4f6'>
        <th style='padding:8px;text-align:left'>Employee</th>
        <th style='padding:8px;text-align:left'>Department</th>
        <th style='padding:8px;text-align:left'>Productivity</th>
      </tr>
      {rows}
    </table>
    <p style='color:#6b7280;font-size:12px;margin-top:16px'>
      Please review and take necessary action. — HR Manager AI
    </p>"""


# ── Main runner ──────────────────────────────────────────────────────────────

def check_expiring_documents(db: Session, days: int = 30) -> list[dict]:
    """Staff ID documents (passport, visa, Emirates ID / Iqama, work permit, ...)
    that have expired or expire within `days` (Phase 6 A)."""
    from datetime import date, timedelta

    from app.models.org import ID_DOCUMENT_LABELS, EmployeeIdDocument
    today = date.today()
    rows = (db.query(EmployeeIdDocument, Employee).join(Employee, Employee.id == EmployeeIdDocument.employee_id)
            .filter(Employee.is_active == True, EmployeeIdDocument.expiry_date.isnot(None),  # noqa: E712
                    EmployeeIdDocument.expiry_date <= today + timedelta(days=days))
            .order_by(EmployeeIdDocument.expiry_date).all())
    return [{"name": e.name, "kind": ID_DOCUMENT_LABELS.get(d.kind, d.kind), "expiry": d.expiry_date.isoformat(),
             "days_left": (d.expiry_date - today).days} for d, e in rows]


def _documents_email(items: list[dict]) -> str:
    rows = "".join(f"<tr><td>{_h(i['name'])}</td><td>{_h(i['kind'])}</td><td>{_h(i['expiry'])}</td>"
                   f"<td>{'EXPIRED' if i['days_left'] < 0 else str(i['days_left']) + ' days'}</td></tr>" for i in items)
    return (f"<h3>Staff documents expiring</h3><table border='1' cellpadding='4' cellspacing='0'>"
            f"<tr><th>Name</th><th>Document</th><th>Expiry</th><th>Left</th></tr>{rows}</table>")


def run_all_alerts(db: Session) -> dict:
    today = date.today()
    hr_email = settings.HR_ALERT_EMAIL
    results = {}

    # 1. Absent employees
    absent = check_absent_today(db)
    results["absent"] = {"count": len(absent), "data": absent}
    if absent:
        _send_email(
            hr_email,
            f"HR Alert — {len(absent)} Employees Absent Today ({today.strftime('%d %b')})",
            _absent_email(absent, today),
        )

    # 2. High attrition risk
    high_risk = check_high_attrition(db)
    results["high_risk"] = {"count": len(high_risk), "data": high_risk}
    if high_risk:
        _send_email(
            hr_email,
            f"⚠️ Attrition Alert — {len(high_risk)} High Risk Employees",
            _attrition_email(high_risk, today),
        )

    # 3. Payroll pending (only last 3 days of month)
    pending = check_payroll_pending(db)
    results["payroll_pending"] = {"count": len(pending), "data": pending}
    if pending:
        _send_email(
            hr_email,
            f"💰 Payroll Pending — {len(pending)} Employees ({today.strftime('%B %Y')})",
            _payroll_email(pending, today),
        )

    # 4. Low productivity (only on Mondays)
    low_prod = []
    if today.weekday() == 0:  # Monday
        low_prod = check_low_productivity(db)
        results["low_productivity"] = {"count": len(low_prod), "data": low_prod}
        if low_prod:
            _send_email(
                hr_email,
                f"📊 Weekly: {len(low_prod)} Employees with Low Productivity",
                _low_productivity_email(low_prod, today),
            )
    else:
        results["low_productivity"] = {"count": 0, "data": [], "note": "Only runs on Mondays"}

    # 5. TimeGuard: yesterday's open attendance exceptions
    tg_day, tg = check_timeguard_yesterday(db)
    results["timeguard"] = {"count": len(tg), "date": str(tg_day), "data": tg}
    if tg:
        _send_email(
            hr_email,
            f"🛡️ TimeGuard — {len(tg)} attendance exception(s) on {tg_day.strftime('%d %b')}",
            _timeguard_email(tg, tg_day),
        )

    # 6. Staff documents (visa, residence ID, work permit, passport, ...) expiring within 30 days
    docs = check_expiring_documents(db, 30)
    results["expiring_documents"] = {"count": len(docs), "data": docs}
    if docs:
        _send_email(hr_email, f"🪪 {len(docs)} staff document(s) expired or expiring within 30 days",
                    _documents_email(docs))

    print(f"[ALERTS] Run complete: absent={len(absent)}, high_risk={len(high_risk)}, "
          f"payroll_pending={len(pending)}, low_productivity={len(low_prod)}")
    return results
