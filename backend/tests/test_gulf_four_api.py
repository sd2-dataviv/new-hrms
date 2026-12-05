"""Phase 6 D over HTTP: Qatar, Kuwait, Oman and Bahrain.

    HR_API_URL=http://localhost:8031 pytest tests/test_gulf_four_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_gulf_four_api.py

Makes a Kuwaiti and a Qatari entity with a site and staff; their pay is for
April 2025, clear of everyone else's data.
"""
import uuid

import pytest

from conftest import auth, unique_name

MONTH, YEAR = 4, 2025
DAYS = [f"2025-04-{d:02d}" for d in (1, 2, 3, 7, 8, 9, 10, 14)]       # Mon-Thu: not a Gulf weekend


@pytest.fixture(scope="module")
def four(client, admin_token):
    h = auth(admin_token)
    tag = uuid.uuid4().hex[:6]
    made = {"employees": [], "sites": [], "entities": []}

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
                "role": "employee", "designation": "Operator", "location_id": site["id"],
                "monthly_salary": kw.pop("salary", 6000), "join_date": "2019-04-01", **kw}
        r = client.post("/api/employees", headers=h, json=body)
        assert r.status_code == 201, r.text
        made["employees"].append(r.json()["id"])
        return r.json()

    kw, kw_site = entity("KW")
    qa, qa_site = entity("QA", wps_payer_id="12345", wps_payer_bank="QNB", wps_payer_iban="QA58DOHB00001234567890ABCDEFG")
    fahad = person(kw_site, "Fahad", nationality="KW", salary=650.125)
    hamad = person(qa_site, "Hamad", nationality="QA", salary=20000)
    yield {"h": h, "kw": kw, "qa": qa, "fahad": fahad, "hamad": hamad}
    for eid in made["employees"]:
        client.put(f"/api/employees/{eid}", headers=h, json={"is_active": False})
    for sid in made["sites"]:
        client.put(f"/api/locations/{sid}", headers=h, json={"is_active": False})
    for eid in made["entities"]:
        client.put(f"/api/org/entities/{eid}", headers=h, json={"is_active": False})


def _month(client, h, emp_id):
    for d in DAYS:
        r = client.post("/api/attendance/log", headers=h, json={"employee_id": emp_id, "date": d,
                                                                "login_time": f"{d}T10:00:00", "logout_time": f"{d}T19:00:00"})
        assert r.status_code == 200, r.text


def _pay(client, h, emp_id):
    r = client.post(f"/api/payroll/compute/{emp_id}/{MONTH}/{YEAR}", headers=h, json={})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_four_countries_have_their_rules(client, four):
    h = four["h"]
    by = {c["code"]: c for c in client.get("/api/org/countries", headers=h).json()}
    for code, pack in (("QA", "qatar"), ("KW", "kuwait"), ("OM", "oman"), ("BH", "bahrain")):
        assert by[code]["pack"] == pack and by[code]["rules"]["eosb_formula"] == "tiers"
    assert four["kw"]["payroll_pack"] == "kuwait" and four["kw"]["currency"] == "KWD"
    bad = client.put(f"/api/org/entities/{four['kw']['id']}", headers=h,
                     json={"rules": {"si_items": [{"label": "X", "applies": "everyone"}]}})
    assert bad.status_code == 422
    ok = client.put(f"/api/org/entities/{four['kw']['id']}", headers=h,
                    json={"rules": {"eosb_cap_months": 18, "eosb_tiers": [{"years": 5, "days": 15}, {"years": None, "days": 26}]}})
    assert ok.status_code == 200 and ok.json()["rules"]["eosb_tiers"][1]["days"] == 26, ok.text


def test_kuwait_payroll_in_fils_with_pifss(client, four):
    h, fahad = four["h"], four["fahad"]
    r = client.post(f"/api/gulf/employees/{fahad['id']}/allowances", headers=h,
                    json={"kind": "housing", "amount": 100, "effective_from": "2025-01-01"})
    assert r.status_code == 201, r.text
    _month(client, h, fahad["id"])
    p = _pay(client, h, fahad["id"])
    assert p["currency"] == "KWD" and p["hra"] == 0 and p["tds"] == p["employee_pf"] == 0
    assert (p["social_employee"], p["social_employer"]) == (round(750.125 * 0.105, 3), round(750.125 * 0.115, 3))
    assert not any("not built yet" in w for w in p["warnings"])
    client.post("/api/payroll/finalise", headers=h, json={"record_ids": [p["id"]]})
    client.put(f"/api/compliance/employees/{fahad['id']}/statutory", headers=h, json={
        "wps_person_id": "290010112345", "iban": "KW81CBKU0000000000001234560101"})
    f = client.get(f"/api/gulf/bank-salary.csv?entity_id={four['kw']['id']}&year={YEAR}&month={MONTH}", headers=h)
    assert f.status_code == 200 and "KWD" in f.text and "290010112345" in f.text, f.text
    c = client.get(f"/api/gulf/contributions.xlsx?entity_id={four['kw']['id']}&year={YEAR}&month={MONTH}", headers=h)
    assert c.status_code == 200 and c.content[:2] == b"PK"
    pre = client.post("/api/compliance/settlements/preview", headers=h, json={
        "employee_id": fahad["id"], "last_working_day": "2025-04-30", "reason": "termination"}).json()
    by = {i["code"]: i for i in pre["items"]}
    assert pre["currency"] == "KWD" and "gratuity" not in by
    assert by["eosb"]["amount"] == 0 and "pension" in by["eosb"]["detail"]          # a Kuwaiti: PIFSS instead


def test_qatar_wps_file(client, four):
    h, hamad = four["h"], four["hamad"]
    st = client.put(f"/api/compliance/employees/{hamad['id']}/statutory", headers=h, json={
        "wps_person_id": "28463400001", "iban": "QA30QNBA000000000123456789012", "bank_routing_code": "QNB"})
    assert st.status_code == 200, st.text
    _month(client, h, hamad["id"])
    p = _pay(client, h, hamad["id"])
    assert p["currency"] == "QAR" and (p["social_employee"], p["social_employer"]) == (1400, 2800)   # GRSIA 7 / 14 %
    client.post("/api/payroll/finalise", headers=h, json={"record_ids": [p["id"]]})
    files = client.get(f"/api/gulf/files?year={YEAR}&month={MONTH}", headers=h).json()
    mine = next(e for e in files["entities"] if e["entity_id"] == four["qa"]["id"])
    assert [f["path"] for f in mine["files"]] == ["qatar-sif", "contributions.xlsx"]
    assert mine["payroll_records"] == 1 and not mine["missing"] and not mine["setup_missing"]
    sif = client.get(f"/api/gulf/qatar-sif?entity_id={four['qa']['id']}&year={YEAR}&month={MONTH}", headers=h)
    assert sif.status_code == 200 and sif.headers["content-disposition"].startswith('attachment; filename="SIF_12345_QNB_')
    lines = sif.text.strip().splitlines()          # CRLF line ends (RFC 4180)
    assert lines[1].startswith("12345,") and ",202504," in lines[1] and lines[1].endswith(",1,1")   # 1 record, SIF v1
    assert lines[3].startswith("000001,28463400001,,Hamad ")
    for wrong in ("oman-sif", "wps-sif", "mudad.xlsx"):
        assert client.get(f"/api/gulf/{wrong}?entity_id={four['qa']['id']}&year={YEAR}&month={MONTH}",
                          headers=h).status_code == 400


def test_employees_cannot_download_gulf_files(client, four, alice_token):
    a = auth(alice_token)
    for path in ("qatar-sif", "bank-salary.csv", "contributions.xlsx"):
        assert client.get(f"/api/gulf/{path}?entity_id={four['qa']['id']}&year={YEAR}&month={MONTH}",
                          headers=a).status_code == 403


@pytest.mark.hr_only
def test_the_four_countries_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    by = {c["code"]: c for c in client.get("/api/org/countries", headers=h).json()}
    assert by["BH"]["rules"]["eosb_via_insurance"] is True and by["QA"]["pack"] == "qatar"
    assert client.get(f"/api/gulf/files?year={YEAR}&month={MONTH}", headers=h).status_code == 200
