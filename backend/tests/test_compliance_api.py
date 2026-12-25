"""Phase 6 B over HTTP: India factory compliance.

    HR_API_URL=http://localhost:8031 pytest tests/test_compliance_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_compliance_api.py

Makes its own factory entity (India), a site in a test state, and a worker;
March 2025 is used for their attendance and pay, so nothing collides with
the demo staff. Overtime requests use Alice (Carol's direct report) in 2031.
"""
import random
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, do_login, free_weekday, run_sql, unique_name

MONTH, YEAR = 3, 2025


def _digits(n: int) -> str:
    return "".join(random.choice("0123456789") for _ in range(n)).replace("0", "1", 1)


@pytest.fixture(scope="module")
def factory(client, admin_token):
    h = auth(admin_token)
    tag = uuid.uuid4().hex[:6]
    state = f"QA State {tag}"
    ent = client.post("/api/org/entities", headers=h, json={"name": f"QA Factory {tag}", "country": "IN",
                                                            "rules": {"factory": True, "finalise_checker": False}})
    assert ent.status_code == 201, ent.text
    assert ent.json()["factory"] and ent.json()["rules"]["ot_multiplier_min"] == 2.0
    site = client.post("/api/locations", headers=h, json={"name": unique_name("QA Plant"), "timezone": "Asia/Kolkata",
                                                          "entity_id": ent.json()["id"], "state": state,
                                                          "is_factory": True})
    assert site.status_code == 201 and site.json()["state"] == state and site.json()["is_factory"], site.text
    worker = client.post("/api/employees", headers=h, json={
        "name": f"Ravi {tag}", "email": f"ravi.{tag}@company.com", "password": "Welcome@123", "role": "employee",
        "designation": "Operator", "monthly_salary": 26000, "location_id": site.json()["id"],
        "skill_grade": "skilled", "join_date": "2019-01-01"})
    assert worker.status_code == 201, worker.text
    w = worker.json()
    assert w["skill_grade"] == "skilled" and w["join_date"].startswith("2019-01-01")
    made = {"rates": [], "wages": []}
    yield {"entity": ent.json(), "site": site.json(), "worker": w, "state": state, "tag": tag, "made": made}
    for rid in made["rates"]:
        client.delete(f"/api/compliance/rates/{rid}", headers=h)
    for mid in made["wages"]:
        client.delete(f"/api/compliance/minimum-wages/{mid}", headers=h)
    client.put(f"/api/employees/{w['id']}", headers=h, json={"is_active": False})
    client.put(f"/api/locations/{site.json()['id']}", headers=h, json={"is_active": False})
    client.put(f"/api/org/entities/{ent.json()['id']}", headers=h, json={"is_active": False})


def _log(client, h, emp_id, day, start, end):
    r = client.post("/api/attendance/log", headers=h, json={
        "employee_id": emp_id, "date": day, "login_time": f"{day}T{start}:00", "logout_time": f"{day}T{end}:00"})
    assert r.status_code == 200, r.text


def _pay(client, h, emp_id):
    r = client.post(f"/api/payroll/compute/{emp_id}/{MONTH}/{YEAR}", headers=h, json={})
    assert r.status_code == 200, r.text
    return r.json()


def test_entity_rules_are_validated(client, admin_token, factory):
    h = auth(admin_token)
    eid = factory["entity"]["id"]
    assert client.put(f"/api/org/entities/{eid}", headers=h, json={"rules": {"bonus_percent": 25}}).status_code == 422
    assert client.put(f"/api/org/entities/{eid}", headers=h, json={"rules": {"nonsense": 1}}).status_code == 422
    r = client.put(f"/api/org/entities/{eid}", headers=h, json={"rules": {"max_daily_hours": 9.5}})
    assert r.status_code == 200 and r.json()["rules"]["max_daily_hours"] == 9.5 and r.json()["rules"]["factory"]
    client.put(f"/api/org/entities/{eid}", headers=h, json={"rules": {"max_daily_hours": 10}})
    uae = client.post("/api/org/entities", headers=h, json={"name": unique_name("QA FZE"), "country": "AE"}).json()
    assert client.put(f"/api/org/entities/{uae['id']}", headers=h, json={"rules": {"factory": True}}).status_code == 400
    client.put(f"/api/org/entities/{uae['id']}", headers=h, json={"is_active": False})


def test_factory_payroll_rules(client, admin_token, factory):
    """Overtime only when approved (2x), the hour limits, PT and LWF by state,
    the minimum wage, deductions and a loan instalment."""
    h = auth(admin_token)
    w = factory["worker"]
    pt = client.post("/api/compliance/rates", headers=h, json={
        "kind": "pt", "state": factory["state"], "effective_from": "2024-04-01",
        "data": {"slabs": [{"upto": 5000, "amount": 0}, {"upto": None, "amount": 200}]}})   # 2 days' pay: ~8,200
    assert pt.status_code == 201, pt.text
    lwf = client.post("/api/compliance/rates", headers=h, json={
        "kind": "lwf", "state": factory["state"], "effective_from": "2024-04-01",
        "data": {"employee": 10, "employer": 20, "months": [3]}})
    assert lwf.status_code == 201, lwf.text
    factory["made"]["rates"] += [pt.json()["id"], lwf.json()["id"]]
    bad = client.post("/api/compliance/rates", headers=h, json={"kind": "pt", "state": factory["state"],
                                                                "effective_from": "2024-05-01", "data": {"slabs": []}})
    assert bad.status_code == 400
    mw = client.post("/api/compliance/minimum-wages", headers=h, json={
        "state": factory["state"], "skill_grade": "skilled", "monthly": 30000, "effective_from": "2024-10-01"})
    assert mw.status_code == 201, mw.text
    factory["made"]["wages"].append(mw.json()["id"])

    _log(client, h, w["id"], "2025-03-03", "10:00", "19:00")
    _log(client, h, w["id"], "2025-03-04", "09:00", "21:30")          # 12.5 h: overtime, over the daily limit
    assert client.post("/api/compliance/deductions", headers=h, json={
        "employee_id": w["id"], "year": YEAR, "month": MONTH, "kind": "fine", "amount": 50}).status_code == 422
    d = client.post("/api/compliance/deductions", headers=h, json={
        "employee_id": w["id"], "year": YEAR, "month": MONTH, "kind": "canteen", "amount": 300})
    assert d.status_code == 201, d.text
    loan = client.post("/api/compliance/loans", headers=h, json={
        "employee_id": w["id"], "kind": "advance", "amount": 1000, "instalment": 500, "start_year": YEAR,
        "start_month": MONTH})
    assert loan.status_code == 201, loan.text

    p = _pay(client, h, w["id"])
    assert p["unapproved_ot_hours"] > 0 and p["overtime_pay"] == 0
    assert p["below_min_wage"] is True and p["min_wage"] == 30000
    assert p["professional_tax"] == 200 and (p["lwf_employee"], p["lwf_employer"]) == (10, 20)
    assert p["loan_recovery"] == 500 and any(i["kind"] == "canteen" for i in p["deduction_items"])
    text = " ".join(p["warnings"])
    assert "not approved before" in text and "Below the minimum wage" in text and "Factories Act limits" in text

    # Approved overtime is paid, at least twice the rate. Through the API only within 62 days: added in the database here
    late = client.post("/api/overtime", headers=h, json={"employee_id": w["id"], "date": "2025-03-04", "hours": 4,
                                                          "reason": "Dispatch"})
    assert late.status_code == 422 and late.json()["errors"][0]["field"] == "date"
    run_sql("insert into overtime_approvals (employee_id, date, hours, reason, status, decided_at, created_at) "
            f"values ({int(w['id'])}, '2025-03-04', 4, 'Dispatch', 'approved', now(), now())")
    p = _pay(client, h, w["id"])
    assert p["unapproved_ot_hours"] == 0 and p["overtime_pay"] > 0 and p["overtime_hours"] > 0
    assert p["loan_recovery"] == 500                                   # computing again: the same instalment
    limits = client.get(f"/api/compliance/factory-limits?year={YEAR}&month={MONTH}", headers=h).json()
    row = next(r for r in limits["rows"] if r["employee_id"] == w["id"])
    assert any(b["rule"] == "daily_hours" for b in row["breaches"]) and not row["unapproved_ot"]


def test_statutory_details_and_month_files(client, admin_token, factory):
    h = auth(admin_token)
    w = factory["worker"]
    assert client.put(f"/api/compliance/employees/{w['id']}/statutory", headers=h,
                      json={"uan": "12345"}).status_code == 422
    assert client.put(f"/api/compliance/employees/{w['id']}/statutory", headers=h,
                      json={"bank_ifsc": "HDFC123"}).status_code == 422
    uan, acct = _digits(12), _digits(12)
    r = client.put(f"/api/compliance/employees/{w['id']}/statutory", headers=h, json={
        "uan": uan, "esic_ip": _digits(10), "pan": "ABCDE1234F", "bank_name": "HDFC Bank", "bank_account": acct,
        "bank_ifsc": "hdfc0001234", "payment_mode": "bank"})
    assert r.status_code == 200 and r.json()["bank_ifsc"] == "HDFC0001234", r.text
    # The worker sees their own, masked
    tok = do_login(client, (w["email"], "Welcome@123"))["access_token"]
    mine = client.get(f"/api/compliance/employees/{w['id']}/statutory", headers=auth(tok)).json()
    assert mine["uan"] == uan and mine["bank_account"].endswith(acct[-4:]) and acct not in mine["bank_account"]
    assert client.put(f"/api/compliance/employees/{w['id']}/statutory", headers=auth(tok),
                      json={"uan": _digits(12)}).status_code == 403

    rec = _pay(client, h, w["id"])
    assert rec["status"] == "draft"
    files = client.get(f"/api/compliance/files?year={YEAR}&month={MONTH}", headers=h).json()
    assert w["id"] not in [x["employee_id"] for x in files["below_min_wage"]] and files["drafts"] >= 1   # drafts: not in
    assert client.post("/api/payroll/finalise", headers=h, json={"record_ids": [rec["id"]]}).json()["finalised"] == 1
    files = client.get(f"/api/compliance/files?year={YEAR}&month={MONTH}", headers=h).json()
    assert files["payroll_records"] >= 1 and files["pf"]["in_file"] >= 1
    assert w["id"] not in [x["employee_id"] for x in files["pf"]["missing_uan"]]
    assert w["id"] in [x["employee_id"] for x in files["below_min_wage"]]
    one = f"&entity_id={factory['entity']['id']}"
    ecr = client.get(f"/api/compliance/pf-ecr.txt?year={YEAR}&month={MONTH}{one}", headers=h)
    assert ecr.status_code == 200 and f"{uan}#~#RAVI {factory['tag'].upper()}#~#" in ecr.text
    line = next(l for l in ecr.text.splitlines() if l.startswith(uan)).split("#~#")
    assert len(line) == 11 and int(line[4]) == min(int(line[3]), 15000)   # EPS wages: up to the ceiling
    neft = client.get(f"/api/compliance/bank-file.csv?year={YEAR}&month={MONTH}", headers=h)
    assert neft.status_code == 410 and neft.json()["code"] == "moved_to_batches"     # Phase 7: payment batches only
    none = client.get(f"/api/compliance/esic.xlsx?year={YEAR}&month={MONTH}{one}", headers=h)
    assert none.status_code == 409 and none.json()["code"] == "nothing_to_file"      # above the ESI ceiling
    for path in ("cash-register.xlsx", "registers.xlsx"):
        x = client.get(f"/api/compliance/{path}?year={YEAR}&month={MONTH}{one}", headers=h)
        assert x.status_code == 200 and x.content[:2] == b"PK", path
    assert client.get("/api/compliance/bonus?fy=2024", headers=h).status_code == 200


def test_full_and_final(client, admin_token, factory):
    h = auth(admin_token)
    w = factory["worker"]
    body = {"employee_id": w["id"], "last_working_day": "2025-03-31", "reason": "resignation",
            "notice_shortfall_days": 2, "extra_items": [{"label": "Uniform not returned", "amount": -250}]}
    p = client.post("/api/compliance/settlements/preview", headers=h, json=body).json()
    items = {i["code"]: i for i in p["items"]}
    assert items["salary"]["amount"] == 0 and "Already in payroll" in items["salary"]["detail"]
    assert items["gratuity"]["amount"] == round(26000 * 15 / 26 * 6, 2)        # 6 y 2 m: 6 years
    assert items["notice"]["amount"] == -round(26000 / 30 * 2, 2)
    loans = [i for c, i in items.items() if c.startswith("loan:")]
    assert len(loans) == 1 and loans[0]["amount"] == -500
    assert p["total"] == round(sum(i["amount"] for i in p["items"]), 2)
    s = client.post("/api/compliance/settlements", headers=h, json=body)
    assert s.status_code == 201 and s.json()["status"] == "draft", s.text
    a = client.post(f"/api/compliance/settlements/{s.json()['id']}/approve", headers=h)
    assert a.status_code == 200 and a.json()["status"] == "approved", a.text
    assert client.post(f"/api/compliance/settlements/{s.json()['id']}/approve", headers=h).status_code == 400
    assert client.post("/api/compliance/settlements", headers=h, json=body).status_code == 409
    left = client.get(f"/api/compliance/loans?employee_id={w['id']}", headers=h).json()
    assert all(l["status"] == "closed" and l["balance"] == 0 for l in left)
    x = client.get(f"/api/compliance/settlements/{s.json()['id']}.xlsx", headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_contractor_challans(client, admin_token):
    h = auth(admin_token)
    a = client.post("/api/agencies", headers=h, json={"name": unique_name("QA Agency"), "licence_no": "CLRA/123",
                                                      "licence_expiry": "2025-01-31"})
    assert a.status_code == 201, a.text
    try:
        rows = client.get(f"/api/compliance/challans?year={YEAR}&month={MONTH}", headers=h).json()["rows"]
        row = next(r for r in rows if r["agency_id"] == a.json()["id"])
        assert row["licence"] == "expired" and row["pf"] is None
        up = client.post("/api/compliance/challans", headers=h,
                         data={"agency_id": a.json()["id"], "year": YEAR, "month": MONTH, "kind": "pf",
                               "challan_no": "TRRN123"},
                         files={"file": ("pf.pdf", b"%PDF-1.4 test challan", "application/pdf")})
        assert up.status_code == 201, up.text
        bad = client.post("/api/compliance/challans", headers=h,
                          data={"agency_id": a.json()["id"], "year": YEAR, "month": MONTH, "kind": "esi"},
                          files={"file": ("x.exe", b"MZ", "application/octet-stream")})
        assert bad.status_code == 400
        rows = client.get(f"/api/compliance/challans?year={YEAR}&month={MONTH}", headers=h).json()["rows"]
        row = next(r for r in rows if r["agency_id"] == a.json()["id"])
        assert row["pf"]["challan_no"] == "TRRN123"
        f = client.get(f"/api/compliance/challans/{up.json()['id']}/file", headers=h)
        assert f.status_code == 200 and f.content.startswith(b"%PDF")
        assert client.delete(f"/api/compliance/challans/{up.json()['id']}", headers=h).status_code == 204
    finally:
        client.put(f"/api/agencies/{a.json()['id']}", headers=h, json={"is_active": False})


def test_overtime_requests(client, alice_token, bob_token, alice_id, admin_id):
    """Alice asks; Carol (her manager) approves; employees can't decide or see others'."""
    carol = do_login(client, ("carol@company.com", "employee123"))["access_token"]
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert client.post("/api/overtime", headers=auth(alice_token),
                       json={"date": yesterday, "hours": 2}).status_code == 422       # the reason is missing
    day = free_weekday(client, alice_token, alice_id, date.today() + timedelta(days=random.randint(2, 25)))
    r = client.post("/api/overtime", headers=auth(alice_token), json={"date": day.isoformat(), "hours": 2,
                                                                       "reason": "dispatch"})
    assert r.status_code == 201 and r.json()["status"] == "pending", r.text
    ot = r.json()
    try:
        assert client.post(f"/api/overtime/{ot['id']}/approve", headers=auth(alice_token)).status_code == 403
        assert client.get("/api/overtime?scope=team", headers=auth(bob_token)).status_code == 403
        assert ot["id"] not in [x["id"] for x in client.get("/api/overtime?scope=mine", headers=auth(bob_token)).json()]
        assert ot["id"] in [x["id"] for x in client.get("/api/overtime?scope=team&status=pending",
                                                         headers=auth(carol)).json()]
        a = client.post(f"/api/overtime/{ot['id']}/approve", headers=auth(carol), json={"note": "ok"})
        assert a.status_code == 200 and a.json()["status"] == "approved", a.text
        assert client.post(f"/api/overtime/{ot['id']}/reject", headers=auth(carol)).status_code == 400
        # The HR Head is not Carol's report: she can't approve hours for them
        assert client.post("/api/overtime", headers=auth(carol), json={
            "employee_id": admin_id, "date": day.isoformat(), "hours": 1, "reason": "dispatch"}).status_code == 403
    finally:
        c = client.post(f"/api/overtime/{ot['id']}/cancel", headers=auth(alice_token))
        assert c.status_code == 200 and c.json()["status"] == "cancelled", c.text


@pytest.mark.hr_only
def test_compliance_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    assert client.get("/api/compliance/minimum-wages", headers=h).status_code == 200
    rates = client.get("/api/compliance/rates?kind=pt", headers=h).json()
    assert any(r["state"] == "Maharashtra" for r in rates)                 # the seeded starting values
    assert client.get(f"/api/compliance/files?year={YEAR}&month={MONTH}", headers=h).status_code == 200
    assert client.get("/api/overtime?scope=team", headers=h).status_code == 200
