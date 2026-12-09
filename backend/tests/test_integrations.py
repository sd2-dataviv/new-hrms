"""Phase 8 B and 8 C: integrations and the factory dashboard.

The payroll journal (balanced, cost centres, Tally's signs, the GL CSV, 3 decimals),
webhook addresses (no loopback / metadata), signing, delivery with retries (a fake
HTTP transport: nothing leaves the machine), and the factory dashboard (present,
late, absent, leave, overtime cost, cameras, a manager's team).

    pytest tests/test_integrations.py -v
"""
import hashlib
import hmac
import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core import database
from app.models.attendance import AttendanceLog
from app.models.device import Camera
from app.models.employee import Employee
from app.models.integrations import Webhook, WebhookDelivery
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.payroll import PayrollRecord
from app.services import accounting, factory_dashboard, location_service, secretbox, webhooks
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def no_real_http(monkeypatch):
    """Nothing in these tests may reach a real address."""
    def refuse(*a, **k):
        raise AssertionError("a test tried to reach a real address")
    monkeypatch.setattr(httpx.Client, "send", refuse)
    monkeypatch.setattr(webhooks, "RETRY_DELAYS", (0, 0, 0))
    now = datetime(2026, 11, 10, 15, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def entity(db, country="IN", currency="INR", pack="india"):
    e = LegalEntity(name=f"ABC {country}", country=country, currency=currency, timezone="Asia/Kolkata",
                    weekend_days=[6], payroll_pack=pack, registration={}, is_default=True, rules={})
    db.add(e)
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = e.id
    db.commit()
    return e


def record(db, emp, **f):
    base = dict(employee_id=emp.id, month=10, year=2026, active_hours=0, expected_hours=0, basic_salary=0, hra=0,
                overtime_pay=0, gross_salary=0, bonus=0, employee_pf=0, employer_pf=0, esi=0, tds=0, deductions=0,
                tax=0, leave_deduction=0, lop_days=0, net_salary=0, status="final")
    r = PayrollRecord(**{**base, **f})
    db.add(r)
    db.commit()
    return r


# ── the journal ───────────────────────────────────────────────────────────────

def test_the_payroll_journal_balances_with_cost_centres(db):
    ent = entity(db)
    ravi, asha = make_employee(db, "Ravi"), make_employee(db, "Asha")
    ravi.department, asha.department = "Production", "Stores"
    db.commit()
    record(db, ravi, basic_salary=18000, hra=7200, overtime_pay=1500, gross_salary=26700, employee_pf=2160,
           employer_pf=2160, esi=0, tds=0, professional_tax=200, deductions=300, loan_recovery=1000,
           net_salary=26700 - 2160 - 200 - 300 - 1000)
    record(db, asha, basic_salary=12000, hra=4800, gross_salary=16800, employee_pf=1440, employer_pf=1440,
           esi=126, lwf_employee=6, lwf_employer=12, net_salary=16800 - 1440 - 126 - 6)
    record(db, make_employee(db, "Draft"), gross_salary=999, net_salary=999, status="draft")
    j = accounting.journal(db, ent, 2026, 10)
    assert j["records"] == 2 and j["drafts"] == 1 and j["balanced"]
    by = {(l["ledger_key"], l["cost_centre"]): l for l in j["lines"]}
    assert by[("salaries", "Production")]["debit"] == 25200 and by[("overtime", "Production")]["debit"] == 1500
    assert by[("salaries", "Stores")]["debit"] == 16800
    assert by[("employer_contributions", "")]["debit"] == 2160 + 1440 + 12
    assert by[("pf_payable", "")]["credit"] == 2160 * 2 + 1440 * 2
    assert by[("salary_payable", "")]["credit"] == 23040 + 15228
    assert by[("loans", "")]["credit"] == 1000 and by[("other_deductions", "")]["credit"] == 300
    assert j["total_debit"] == j["total_credit"] == 25200 + 1500 + 16800 + 3612

    xml = accounting.tally_xml(j)
    assert "<VOUCHERNUMBER>PAY-2026-10-" in xml and "<DATE>20261031</DATE>" in xml
    assert "<LEDGERNAME>Salaries &amp; Wages</LEDGERNAME>\n       <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>\n" \
           "       <AMOUNT>-42000.00</AMOUNT>" in xml                     # debits negative, cost centres added up
    assert "<LEDGERNAME>Salaries Payable</LEDGERNAME>\n       <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>\n" \
           "       <AMOUNT>38268.00</AMOUNT>" in xml
    rows = accounting.gl_csv(j).strip().split("\n")
    assert rows[0].startswith("Date,Journal no,Account") and rows[-1].startswith(",,TOTAL,,,47112.00,47112.00,INR")


def test_ledger_names_and_three_decimals(db):
    ent = entity(db, "KW", "KWD", "kuwait")
    accounting.save_ledgers(db, {"salaries": "5100 Wages", "nonsense": "x", "pf_payable": "  "})
    assert accounting.ledgers(db)["salaries"] == "5100 Wages" and accounting.ledgers(db)["pf_payable"] == "PF Payable"
    emp = make_employee(db, "Fahad")
    record(db, emp, basic_salary=650.125, gross_salary=750.125, social_employee=78.763, social_employer=86.264,
           net_salary=round(750.125 - 78.763, 3), currency="KWD")
    j = accounting.journal(db, ent, 2026, 10)
    assert j["balanced"] and j["dp"] == 3
    assert any(l["ledger"] == "5100 Wages" and l["debit"] == 750.125 for l in j["lines"])
    xml = accounting.tally_xml(j)
    assert "<AMOUNT>-750.125</AMOUNT>" in xml and "<AMOUNT>-86.264</AMOUNT>" in xml   # wages; employer share


# ── webhooks ──────────────────────────────────────────────────────────────────

def test_webhook_addresses(monkeypatch):
    assert webhooks.check_url("https://erp.factory.com/hooks/hr") == "https://erp.factory.com/hooks/hr"
    for private in ("http://10.0.4.20:8080/hrms", "http://192.168.1.5/", "http://172.20.0.3/", "http://100.64.1.1/",
                    "http://[fd00::1]/", "http://[::ffff:10.0.0.5]/"):
        with pytest.raises(webhooks.BadUrl):
            webhooks.check_url(private)
    monkeypatch.setattr(webhooks.settings, "WEBHOOK_ALLOW_PRIVATE", True, raising=False)
    assert webhooks.check_url("http://10.0.4.20:8080/hrms")                       # an on-premise ERP, when allowed
    for bad in ("ftp://x.com/a", "https://localhost/x", "http://127.0.0.1:9000/", "http://169.254.169.254/latest",
                "https://user:pw@erp.com/", "erp.com/hook", "http://[::1]/"):
        with pytest.raises(webhooks.BadUrl):
            webhooks.check_url(bad)


def _hook(db, events=("punch.created",), url="https://erp.factory.com/hooks"):
    h = Webhook(name="ERP", url=url, events=list(events), secret_enc=secretbox.seal("whsec_test"), is_active=True)
    db.add(h)
    db.commit()
    return h


def _fake(monkeypatch, db, answers):
    """Deliveries through a fake transport: each answer is a status code or an exception."""
    seen = []

    def handler(request):
        seen.append(request)
        a = answers[min(len(seen), len(answers)) - 1]
        if isinstance(a, Exception):
            raise a
        return httpx.Response(a)
    monkeypatch.setattr(webhooks, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(httpx.Client, "send", httpx.Client.__dict__.get("_send_real", httpx.Client.send), raising=False)
    monkeypatch.setattr(database, "SessionLocal", lambda: Session(bind=db.get_bind()))
    monkeypatch.setattr(webhooks.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 0))])
    return seen


def test_events_are_queued_signed_and_retried(db, monkeypatch):
    queued = []
    monkeypatch.setattr(webhooks._pool, "submit", lambda fn, i: queued.append(i))
    hook = _hook(db)
    _hook(db, events=("leave.decided",))
    assert webhooks.emit(db, "punch.created", {"employee_id": 7}) == 1 and len(queued) == 1
    assert webhooks.emit(db, "employee.created", {"employee_id": 7}) == 0
    with pytest.raises(ValueError):
        webhooks.emit(db, "nonsense", {})
    # The real HTTP send is refused by the guard above, so deliveries use a fake transport
    import httpx as _h
    real_send = _h.Client.__dict__["send"] if "send" in _h.Client.__dict__ else None
    assert real_send is not None
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response([503, 500, 200][len(seen) - 1])
    monkeypatch.setattr(webhooks, "client_factory",
                        lambda: _Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(database, "SessionLocal", lambda: Session(bind=db.get_bind()))
    monkeypatch.setattr(webhooks.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 0))])
    webhooks.deliver(queued[0])
    d = db.get(WebhookDelivery, queued[0])
    db.refresh(d)
    assert (d.ok, d.status_code, d.attempts) == (True, 200, 3) and d.delivered_at is not None
    body = seen[-1].content
    assert seen[-1].headers["X-HRMS-Signature"] == "sha256=" + hmac.new(b"whsec_test", body, hashlib.sha256).hexdigest()
    assert seen[-1].headers["X-HRMS-Event"] == "punch.created"
    assert json.loads(body)["data"] == {"employee_id": 7}
    db.refresh(hook)
    assert hook.last_status == "200" and hook.failures == 0


class _Client(httpx.Client):
    """An httpx client whose send isn't the guarded one (the fake transport answers)."""
    def send(self, request, **kw):
        return self._transport.handle_request(request)


def test_a_refused_delivery_is_not_retried_and_the_test_ping(db, monkeypatch):
    hook = _hook(db)
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(401)
    monkeypatch.setattr(webhooks, "client_factory", lambda: _Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(webhooks.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 0))])
    r = webhooks.send_test(db, hook, "Admin")
    assert r == {"ok": False, "status_code": 401, "error": "HTTP 401"} and len(seen) == 1
    db.refresh(hook)
    assert hook.failures == 1 and hook.last_status == "401"
    # a name that now points at this machine is refused at send time (DNS rebinding)
    monkeypatch.setattr(webhooks.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("127.0.0.1", 0))])
    r = webhooks.send_test(db, hook, "Admin")
    assert not r["ok"] and "not allowed" in r["error"] and len(seen) == 1


# ── the factory dashboard ─────────────────────────────────────────────────────

def _day(db, emp, d, start=(9, 50), end=None, late=False, ot=0):
    db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(*start)),
                         logout_time=datetime.combine(d, time(*end)) if end else None, is_late=late,
                         overtime_minutes=ot))
    db.commit()


def test_the_factory_dashboard(db):
    entity(db)
    day = date(2026, 11, 10)                                  # a Tuesday
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    on_time, late, away, leave = (make_employee(db, n, manager=boss) for n in ("Ontime", "Latey", "Away", "Leavey"))
    for e in (on_time, late, away, leave):
        e.monthly_salary = 36500                              # hourly = 36500 x 12 / 365 / 8 = 150
    db.commit()
    _day(db, on_time, day, end=(21, 0), ot=120)
    _day(db, on_time, day - timedelta(days=1), end=(20, 0), ot=60)
    _day(db, late, day, start=(10, 45), late=True)
    db.add(LeaveRequest(employee_id=leave.id, leave_type="casual", start_date=day, end_date=day, days_requested=1,
                        status="approved", reason="x"))
    site = db.query(Location).filter_by(name="Head Office").one()
    db.add_all([Camera(name="Gate 1", location_id=site.id, state="running", is_active=True, model_camera_id="g1"),
                Camera(name="Gate 2", location_id=site.id, state="error", is_active=True, model_camera_id="g2",
                       offline_since=datetime(2026, 11, 10, 6))])
    db.commit()
    d = factory_dashboard.dashboard(db, boss, day)
    t = d["totals"]
    assert (t["staff"], t["present"], t["late"], t["on_leave"], t["absent"]) == (4, 2, 1, 1, 1)
    assert t["present_percent"] == 50.0
    assert (t["ot_hours_today"], t["ot_hours_month"]) == (2.0, 3.0)
    # money only with the pay area: the manager sees the hours (2026-12-08 sweep M17)
    assert d["ot_cost_month"] == [] and d["ot_cost_hidden"] is True
    assert factory_dashboard.dashboard(db, hr, day)["ot_cost_month"] == [
        {"currency": "INR", "amount": 675.0, "actual": 0.0, "estimate": 675.0}]   # 3 h x 150 x 1.5
    # once Ontime's October... November payroll is computed, its overtime pay is the actual figure
    record(db, on_time, month=11, year=2026, overtime_pay=500, status="draft")
    d2 = factory_dashboard.dashboard(db, hr, day)
    assert d2["ot_cost_month"] == [{"currency": "INR", "amount": 500.0, "actual": 500.0, "estimate": 0.0}]
    assert [a["name"] for a in d["absent_list"]] == ["Away"] and d["late_list"][0]["login_time"] == "10:45"
    s = d["sites"][0]
    assert s["cameras"] == {"total": 2, "online": 1, "offline": ["Gate 2"]}
    assert d["safety"]["days_since_lost_time"] is None
    # HR sees everyone in scope (the HR Head and the manager too)
    assert factory_dashboard.dashboard(db, hr, day)["totals"]["staff"] == 6


# ── Phase 8 D ─────────────────────────────────────────────────────────────────

def test_tally_cost_centres(db):
    ent = entity(db)
    a, b = make_employee(db, "Ravi"), make_employee(db, "Asha")
    a.department, b.department = "Production", "Stores"
    db.commit()
    record(db, a, basic_salary=10000, gross_salary=10000, net_salary=10000)
    record(db, b, basic_salary=6000, gross_salary=6000, net_salary=6000)
    j = accounting.journal(db, ent, 2026, 10)
    plain = accounting.tally_xml(j)
    assert "COSTCENTREALLOCATIONS" not in plain
    accounting.save_ledgers(db, {}, {"tally_cost_centres": True, "cost_category": "Departments"})
    o = accounting.options(db)
    assert o == {"tally_cost_centres": True, "cost_category": "Departments"}
    xml = accounting.tally_xml(j, o["tally_cost_centres"], o["cost_category"])
    assert "<CATEGORY>Departments</CATEGORY>" in xml
    assert "<NAME>Production</NAME>\n         <AMOUNT>-10000.00</AMOUNT>" in xml
    assert "<NAME>Stores</NAME>\n         <AMOUNT>-6000.00</AMOUNT>" in xml
    assert xml.count("<CATEGORYALLOCATIONS.LIST>") == 1                 # only the salaries ledger is split


def test_queued_events_go_only_after_a_commit(db, monkeypatch):
    sent = []
    monkeypatch.setattr(webhooks._pool, "submit", lambda fn, *a: sent.append(a))
    _hook(db, events=("device.offline",))
    webhooks.queue(db, "device.offline", {"id": 1})
    assert sent == []
    db.rollback()                                                       # rolled back: dropped
    webhooks.queue(db, "device.offline", {"id": 2})
    db.commit()
    assert sent == [("device.offline", {"id": 2})]
    webhooks.queue(db, "safety.reported", {"id": 3})                    # nobody wants it: not queued
    db.commit()
    assert len(sent) == 1


def test_factory_dashboard_night_shift_is_not_absent_before_it_starts(db):
    from app.models.shift import Shift, ShiftAssignment
    entity(db)
    day = date(2026, 11, 10)                                  # 15:00 there (the clock above)
    boss = make_employee(db, "Boss", role="manager")
    night_worker, away = make_employee(db, "Nightly", manager=boss), make_employee(db, "Away", manager=boss)
    night = Shift(name="C shift", start_time=time(22), end_time=time(6), grace_minutes=10, lunch_start=time(1),
                  lunch_end=time(2), checkout_from=time(4), half_day_minutes=240, overtime_after_minutes=480,
                  overtime_multiplier=2.0, holiday_ot_multiplier=2.0, weekly_offs=[6], is_default=False, is_active=True)
    db.add(night)
    db.flush()
    db.add(ShiftAssignment(employee_id=night_worker.id, shift_id=night.id, start_date=date(2026, 11, 1)))
    db.commit()
    t = factory_dashboard.dashboard(db, boss, day)["totals"]
    assert (t["absent"], t["not_started"]) == (1, 1)          # Away is absent; the night shift starts at 22:00
    assert t["present_percent"] == 0.0
