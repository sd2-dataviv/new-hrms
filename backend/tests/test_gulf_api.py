"""Phase 6 C over HTTP: UAE and Saudi payroll.

    HR_API_URL=http://localhost:8031 pytest tests/test_gulf_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_gulf_api.py

Makes a UAE and a Saudi entity with a site and staff each; their pay is for
March 2025, clear of everyone else's data.
"""
import uuid
from datetime import date

import pytest

from conftest import auth, do_login, unique_name

MONTH, YEAR = 3, 2025
DAYS = [f"2025-03-{d:02d}" for d in (3, 4, 5, 6, 10, 11, 12, 13)]       # Mon-Thu: not a Gulf weekend


@pytest.fixture(scope="module")
def gulf(client, admin_token):
    h = auth(admin_token)
    tag = uuid.uuid4().hex[:6]
    made = {"employees": [], "sites": [], "entities": [], "shifts": []}

    def entity(country, **rules):
        r = client.post("/api/org/entities", headers=h, json={"name": f"QA {country} {tag}", "country": country,
                                                              "rules": rules})
        assert r.status_code == 201, r.text
        made["entities"].append(r.json()["id"])
        s = client.post("/api/locations", headers=h, json={"name": unique_name(f"QA Site {country}"),
                                                           "timezone": r.json()["timezone"], "entity_id": r.json()["id"]})
        assert s.status_code == 201, s.text
        made["sites"].append(s.json()["id"])
        return r.json(), s.json()

    def person(site, name, **kw):
        body = {"name": f"{name} {tag}", "email": f"{name.lower()}.{tag}@company.com", "password": "Welcome@123",
                "role": kw.pop("role", "employee"), "designation": "Operator", "location_id": site["id"],
                "monthly_salary": kw.pop("salary", 9000), "join_date": "2020-03-01", **kw}
        r = client.post("/api/employees", headers=h, json=body)
        assert r.status_code == 201, r.text
        made["employees"].append(r.json()["id"])
        return {**r.json(), "password": "Welcome@123"}

    uae, uae_site = entity("AE", wps_employer_id="1234567890123", wps_bank_routing_code="123456789")
    ksa, ksa_site = entity("SA")
    ahmed = person(uae_site, "Ahmed", nationality="AE", skill_grade="skilled")
    sami = person(uae_site, "Sami", nationality="IN", outdoor=True)
    faisal = person(ksa_site, "Faisal", nationality="SA", salary=8000)
    yield {"h": h, "tag": tag, "uae": uae, "ksa": ksa, "uae_site": uae_site, "ahmed": ahmed, "sami": sami,
           "faisal": faisal, "made": made}
    for sid in made["shifts"]:
        client.put(f"/api/shifts/{sid}", headers=h, json={"is_active": False})
    for eid in made["employees"]:
        client.put(f"/api/employees/{eid}", headers=h, json={"is_active": False})
    for sid in made["sites"]:
        client.put(f"/api/locations/{sid}", headers=h, json={"is_active": False})
    for eid in made["entities"]:
        client.put(f"/api/org/entities/{eid}", headers=h, json={"is_active": False})


def _month(client, h, emp_id, end="19:00"):
    for d in DAYS:
        r = client.post("/api/attendance/log", headers=h, json={"employee_id": emp_id, "date": d,
                                                                "login_time": f"{d}T10:00:00", "logout_time": f"{d}T{end}:00"})
        assert r.status_code == 200, r.text


def _pay(client, h, emp_id):
    r = client.post(f"/api/payroll/compute/{emp_id}/{MONTH}/{YEAR}", headers=h, json={})
    assert r.status_code == 200, r.text
    return r.json()


def test_country_rules_defaults_and_validation(client, gulf):
    h = gulf["h"]
    countries = {c["code"]: c for c in client.get("/api/org/countries", headers=h).json()}
    assert countries["AE"]["rules"]["ot_multiplier"] == 1.25 and countries["SA"]["rules"]["ot_formula"] == "ksa"
    assert gulf["uae"]["rules"]["social_insurance"] == "gpssa" and gulf["uae"]["rules"]["wps_employer_id"] == "1234567890123"
    eid = gulf["uae"]["id"]
    bad = [{"midday_ban": {"from": "6-15", "to": "09-15", "start": "12:30", "end": "15:00"}},
           {"ramadan_periods": [{"start": "2027-02-08", "end": "2027-04-30"}]},
           {"wps_employer_id": "12"}, {"ramadan_applies": "muslims"}]
    for rules in bad:
        assert client.put(f"/api/org/entities/{eid}", headers=h, json={"rules": rules}).status_code == 422, rules
    r = client.put(f"/api/org/entities/{eid}", headers=h,
                   json={"rules": {"ramadan_periods": [{"start": "2027-02-08", "end": "2027-03-09"}], "hijri": True}})
    assert r.status_code == 200 and r.json()["rules"]["hijri"] and r.json()["rules"]["ot_multiplier"] == 1.25


def test_uae_payroll_allowances_gpssa_and_wps(client, gulf):
    h, ahmed = gulf["h"], gulf["ahmed"]
    for kind, amount in (("housing", 3000), ("transport", 500), ("air_ticket", 2400)):
        r = client.post(f"/api/gulf/employees/{ahmed['id']}/allowances", headers=h,
                        json={"kind": kind, "amount": amount, "effective_from": "2025-01-01"})
        assert r.status_code == 201, r.text
    assert client.post(f"/api/gulf/employees/{ahmed['id']}/allowances", headers=h,
                       json={"kind": "bonus", "amount": 1, "effective_from": "2025-01-01"}).status_code == 422
    st = client.put(f"/api/compliance/employees/{ahmed['id']}/statutory", headers=h, json={
        "wps_person_id": "10020030040050", "iban": "AE070331234567890123456", "bank_routing_code": "987654321"})
    assert st.status_code == 200, st.text
    assert client.put(f"/api/compliance/employees/{ahmed['id']}/statutory", headers=h,
                      json={"iban": "not-an-iban"}).status_code == 422
    _month(client, h, ahmed["id"], end="21:00")                # 2 h overtime a day
    p = _pay(client, h, ahmed["id"])
    client.post("/api/payroll/finalise", headers=h, json={"record_ids": [p["id"]]})   # the files use final payroll
    assert p["currency"] == "AED" and p["hra"] == 0 and p["tds"] == p["employee_pf"] == 0
    assert {a["kind"] for a in p["allowance_items"]} == {"housing", "transport"} and p["air_ticket_accrual"] == 200
    assert (p["social_employee"], p["social_employer"]) == (1320, 1500)          # GPSSA on 9,000 + 3,000
    assert p["overtime_pay"] > 0 and not any("not built yet" in w for w in p["warnings"])
    assert p["hijri"] is True                                                    # the entity's "Show Hijri dates"
    files = client.get(f"/api/gulf/files?year={YEAR}&month={MONTH}", headers=h).json()
    mine = next(e for e in files["entities"] if e["entity_id"] == gulf["uae"]["id"])
    assert mine["payroll_records"] == 1 and not mine["missing"] and not mine["setup_missing"]
    sif = client.get(f"/api/gulf/wps-sif?entity_id={gulf['uae']['id']}&year={YEAR}&month={MONTH}", headers=h)
    assert sif.status_code == 200 and ".SIF" in sif.headers["content-disposition"]
    lines = sif.text.strip().split("\n")
    assert lines[0].startswith("EDR,10020030040050,987654321,AE070331234567890123456,2025-03-01,2025-03-31,31,")
    assert lines[-1].startswith("SCR,1234567890123,123456789,") and ",032025,1," in lines[-1] and ",AED," in lines[-1]
    assert client.get(f"/api/gulf/mudad.xlsx?entity_id={gulf['uae']['id']}&year={YEAR}&month={MONTH}",
                      headers=h).status_code == 400


def test_uae_full_and_final(client, gulf):
    h, ahmed = gulf["h"], gulf["ahmed"]
    p = client.post("/api/compliance/settlements/preview", headers=h, json={
        "employee_id": ahmed["id"], "last_working_day": "2025-03-31", "reason": "resignation"}).json()
    by = {i["code"]: i for i in p["items"]}
    assert p["currency"] == "AED" and "gratuity" not in by
    years = ((date(2025, 3, 31) - date(2020, 3, 1)).days + 1) / 365
    assert by["eosb"]["amount"] == round(9000 * 12 / 365 * (21 * 5 + 30 * (years - 5)), 2)
    assert by["air_ticket"]["amount"] == 600                                     # Jan..Mar 2025
    assert by["leave_encashment"]["detail"].startswith("7 earned-leave day(s)")      # Jan..Mar of 30 a year


def test_saudi_gosi_mudad_and_nationals(client, gulf):
    h, faisal = gulf["h"], gulf["faisal"]
    client.post(f"/api/gulf/employees/{faisal['id']}/allowances", headers=h,
                json={"kind": "housing", "amount": 2000, "effective_from": "2025-01-01"})
    client.put(f"/api/compliance/employees/{faisal['id']}/statutory", headers=h,
               json={"wps_person_id": "1012345678", "iban": "SA0380000000608010167519"})
    _month(client, h, faisal["id"])
    p = _pay(client, h, faisal["id"])
    client.post("/api/payroll/finalise", headers=h, json={"record_ids": [p["id"]]})
    assert p["currency"] == "SAR" and (p["social_employee"], p["social_employer"]) == (975, 1175)
    for path in ("mudad.xlsx", "gosi.xlsx"):
        x = client.get(f"/api/gulf/{path}?entity_id={gulf['ksa']['id']}&year={YEAR}&month={MONTH}", headers=h)
        assert x.status_code == 200 and x.content[:2] == b"PK", path
    rows = {r["entity_id"]: r for r in client.get("/api/org/nationals", headers=h).json()}
    uae, ksa = rows[gulf["uae"]["id"]], rows[gulf["ksa"]["id"]]
    assert (uae["staff"], uae["nationals"], uae["percent"]) == (1, 1, 100.0)    # skilled staff only: Ahmed
    assert ksa["percent"] == 100.0 and ksa["band"] == "Platinum" and ksa["ok"]


def test_the_midday_ban_refuses_the_roster(client, gulf):
    h, sami = gulf["h"], gulf["sami"]
    s = client.post("/api/shifts", headers=h, json={
        "name": unique_name("QA Yard"), "start_time": "07:00", "end_time": "16:00", "grace_minutes": 10,
        "lunch_start": "13:00", "lunch_end": "14:00", "checkout_from": "15:00", "half_day_minutes": 240,
        "overtime_after_minutes": 540, "overtime_multiplier": 1.25, "holiday_ot_multiplier": 1.5,
        "weekly_offs": [5, 6], "entity_id": gulf["uae"]["id"]})
    assert s.status_code == 201, s.text
    gulf["made"]["shifts"].append(s.json()["id"])
    r = client.post("/api/shifts/assign", headers=h, json={"employee_ids": [sami["id"]], "shift_id": s.json()["id"],
                                                           "start_date": "2031-06-20", "end_date": "2031-06-30"})
    assert r.status_code == 400 and "Midday ban" in r.json()["detail"] and sami["name"] in r.json()["detail"]
    r = client.post("/api/shifts/assign", headers=h, json={"employee_ids": [sami["id"]], "shift_id": s.json()["id"],
                                                           "start_date": "2031-10-01", "end_date": "2031-10-31"})
    assert r.status_code == 201, r.text
    for aid in r.json()["assignment_ids"]:
        client.delete(f"/api/shifts/assignments/{aid}", headers=h)


def test_allowances_access(client, gulf):
    h = gulf["h"]
    ahmed, sami = gulf["ahmed"], gulf["sami"]
    tok = do_login(client, (ahmed["email"], ahmed["password"]))["access_token"]
    mine = client.get(f"/api/gulf/employees/{ahmed['id']}/allowances", headers=auth(tok))
    assert mine.status_code == 200 and mine.json()["gulf"] and mine.json()["currency"] == "AED"
    assert client.get(f"/api/gulf/employees/{sami['id']}/allowances", headers=auth(tok)).status_code in (403, 404)
    assert client.post(f"/api/gulf/employees/{ahmed['id']}/allowances", headers=auth(tok),
                       json={"kind": "food", "amount": 100, "effective_from": "2025-01-01"}).status_code == 403
    # A UAE-only HR Head can't see the Saudi worker
    hr = client.post("/api/employees", headers=h, json={
        "name": f"Layla {gulf['tag']}", "email": f"layla.{gulf['tag']}@company.com", "password": "Welcome@123",
        "role": "admin", "designation": "HR", "location_id": gulf["uae_site"]["id"]})
    assert hr.status_code == 201, hr.text
    gulf["made"]["employees"].append(hr.json()["id"])
    try:
        assert client.put(f"/api/org/hr-access/{hr.json()['id']}", headers=h,
                          json={"scopes": [{"entity_id": gulf["uae"]["id"]}]}).status_code == 200
        t = auth(do_login(client, (hr.json()["email"], "Welcome@123"))["access_token"])
        assert client.get(f"/api/gulf/employees/{gulf['faisal']['id']}/allowances", headers=t).status_code == 404
        ids = {e["entity_id"] for e in client.get(f"/api/gulf/files?year={YEAR}&month={MONTH}", headers=t).json()["entities"]}
        assert gulf["ksa"]["id"] not in ids
    finally:
        client.put(f"/api/org/hr-access/{hr.json()['id']}", headers=h, json={"scopes": []})


@pytest.mark.hr_only
def test_gulf_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    assert client.get(f"/api/gulf/files?year={YEAR}&month={MONTH}", headers=h).status_code == 200
    assert client.get("/api/org/nationals", headers=h).status_code == 200
    assert any(c["code"] == "SA" and c["rules"] for c in client.get("/api/org/countries", headers=h).json())
