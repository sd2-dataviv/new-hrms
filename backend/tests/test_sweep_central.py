"""Pre-tester sweep (2026-12-08): central fixes found by the API fuzz."""
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from app.core import errors
from app.services import excel
from test_punches import db  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def test_excel_cells_drop_control_characters_and_keep_formula_text_as_text():
    wb = Workbook()
    ws = wb.active
    excel._put(ws, 1, 1, "Plan \x01 A")
    excel._put(ws, 1, 2, '=HYPERLINK("http://x","y")')
    buf = BytesIO()
    wb.save(buf)
    back = load_workbook(BytesIO(buf.getvalue())).active
    assert back.cell(1, 1).value == "Plan  A"
    assert back.cell(1, 2).data_type == "s"


class _Orig:
    def __init__(self, code):
        self.pgcode = code


def test_negative_limit_or_offset_is_a_422_not_a_500():
    from sqlalchemy.exc import DataError
    for code in ("2201W", "2201X"):
        exc = DataError("SELECT 1", {}, _Orig(code))
        assert errors.known_db_error(exc)[:2] == (422, "bad_paging")


def test_year_and_month_query_params_are_bounded():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.core.params import Month, Year
    from app.routers import advances, pay_inputs, payouts
    app = FastAPI()

    @app.get("/x")
    def x(year: Year, month: Month):
        return {"ok": True}
    c = TestClient(app)
    assert c.get("/x?year=2026&month=12").status_code == 200
    assert c.get("/x?year=99999&month=1").status_code == 422
    assert c.get("/x?year=2026&month=13").status_code == 422
    for fn in (pay_inputs.month_inputs, pay_inputs.register, advances.not_computed, payouts.reconciliation):
        assert fn.__annotations__["year"] is Year and fn.__annotations__["month"] is Month


def test_timesheet_report_never_mails_outside_the_company(db, monkeypatch):
    from datetime import date
    from app.core.config import settings
    from app.services import alert_service, login_security, timesheet_report
    login_security.save_policy(db, {"allowed_domains": ["x.test"]})
    sent = []
    monkeypatch.setattr(settings, "SMTP_USER", "reports@x.test")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "not-a-real-one")
    monkeypatch.setattr(alert_service, "_send_email",
                        lambda to, subject, body, attachments=None: sent.append(to) or True)
    r = timesheet_report.run(db, name="Week", start=date(2026, 11, 2), end=date(2026, 11, 8),
                             recipients=["ops@x.test", "me@gmail.com"])
    assert sent == ["ops@x.test"] and r.status == "emailed" and "me@gmail.com" in r.error
    only_out = timesheet_report.run(db, name="Week", start=date(2026, 11, 2), end=date(2026, 11, 8),
                                    recipients=["me@gmail.com"])
    assert only_out.status == "not_emailed" and "outside the company" in only_out.error
