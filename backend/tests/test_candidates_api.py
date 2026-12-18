"""Phase 11 B over HTTP: joiners, offers, and the candidate's link (no login).

    HR_API_URL=http://localhost:8031 pytest tests/test_candidates_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_candidates_api.py

Messaging is set to the "test" provider for the run (the code is readable in the
message log) and put back afterwards.
"""
import random
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, outbox_code
from signing import SIG, offer_signed_http  # noqa: E402  28 O: a drawn signature

TAG = uuid.uuid4().hex[:6]


def phone():
    return f"+9198{random.randint(10_000_000, 99_999_999)}"


@pytest.fixture
def hr(client, admin_token):
    h = auth(admin_token)
    before = client.get("/api/messaging/settings", headers=h).json()
    assert client.put("/api/messaging/settings", headers=h, json={"provider": "test"}).status_code == 200
    site = client.get("/api/locations", headers=h).json()
    site = (site if isinstance(site, list) else site.get("locations", []))[0]
    yield {"h": h, "site": site}
    client.put("/api/messaging/settings", headers=h, json={"provider": before.get("provider", "test")})


def add(client, hr, **extra):
    body = {"name": f"Ravi {TAG} Kumar", "phone": phone(), "location_id": hr["site"]["id"], "designation": "Welder",
            "pay_basis": "daily", "pay_rate": 650, "joining_date": str(date.today() + timedelta(days=12)), **extra}
    r = client.post("/api/candidates", headers=hr["h"], json=body)
    assert r.status_code == 201, r.text
    return r.json()


def last_code(client, hr, cid):
    return outbox_code("candidate_otp", cid)


def test_adding_joiners_is_checked(client, hr, alice_token):
    h = hr["h"]
    assert client.get("/api/candidates", headers=auth(alice_token)).status_code == 403
    bad = client.post("/api/candidates", headers=h, json={"name": "X", "phone": "12", "location_id": hr["site"]["id"],
                                                           "designation": "W", "pay_basis": "monthly",
                                                           "joining_date": str(date.today())})
    assert bad.status_code == 422 and {e["field"] for e in bad.json()["errors"]} >= {"name", "designation"}
    nopay = client.post("/api/candidates", headers=h, json={"name": "Asha Rao", "phone": phone(), "designation": "Fitter",
                                                             "location_id": hr["site"]["id"], "pay_basis": "monthly",
                                                             "joining_date": str(date.today())})
    assert nopay.status_code == 422 and nopay.json()["errors"][0]["field"] == "monthly_salary"
    c = add(client, hr)
    assert c["status"] == "selected" and c["phone"].startswith("+91") and c["version"]
    dup = client.post("/api/candidates", headers=h, json={"name": "Someone Else", "phone": c["phone"].replace("+91", "0"),
                                                           "location_id": hr["site"]["id"], "designation": "Helper",
                                                           "pay_basis": "daily", "pay_rate": 500,
                                                           "joining_date": str(date.today())})
    assert dup.status_code == 409 and dup.json()["code"] == "duplicate_candidate"
    chk = client.get(f"/api/candidates/check?phone={c['phone'][-10:]}", headers=h).json()
    assert [x["id"] for x in chk["candidates"]] == [c["id"]]
    lst = client.get(f"/api/candidates?status=open&q={TAG}", headers=h).json()
    assert [x["id"] for x in lst["items"]] == [c["id"]] and lst["counts"]["selected"] >= 1

    stale = client.put(f"/api/candidates/{c['id']}", headers={**h, "If-Match": "0" * 16}, json={"designation": "Fitter"})
    assert stale.status_code == 412 and stale.json()["code"] == "edit_conflict"
    ok = client.put(f"/api/candidates/{c['id']}", headers={**h, "If-Match": c["version"]}, json={"designation": "Fitter"})
    assert ok.status_code == 200 and ok.json()["designation"] == "Fitter"
    assert client.post(f"/api/candidates/{c['id']}/drop", headers=h, json={"reason": " "}).status_code == 422
    assert client.post(f"/api/candidates/{c['id']}/drop", headers=h, json={"reason": "No show"}).json()["status"] == "dropped"


def test_the_offer_from_letter_to_signed_pdf(client, hr):
    h = hr["h"]
    c = add(client, hr)
    o = client.post(f"/api/candidates/{c['id']}/offer", headers=h, json={"note": "Bring your Aadhaar", "expires_in_days": 5})
    assert o.status_code == 201 and o.json()["status"] == "draft"
    prev = client.get(f"/api/offers/{o.json()['id']}/preview", headers=h).json()
    assert "650 per day" in prev["html"] and c["name"] in prev["html"]
    early = client.post(f"/api/offers/{o.json()['id']}/send", headers=h)       # 48 A5: the company signs first
    assert early.status_code == 409
    offer_signed_http(client, h, c["id"], o.json()["id"])
    s = client.post(f"/api/offers/{o.json()['id']}/send", headers={**h, "Origin": "https://hr.example"})
    assert s.status_code == 200, s.text
    sent = s.json()
    assert "hr.example" not in sent["link"] and "/offer/" in sent["link"] and sent["message"] == "test" and sent["otp_required"]
    token = sent["link"].rsplit("/", 1)[1]
    pub = f"/api/public/offer/{token}"

    info = client.get(pub)                                                    # no login
    assert info.status_code == 200 and info.json()["first_name"] == "Ravi" and "•" in info.json()["phone"]
    assert client.get(f"{pub}/letter").status_code == 401                     # the code first
    assert client.post(f"{pub}/accept", json={"full_name": c["name"], "drawing": SIG}).status_code == 401
    assert client.post(f"{pub}/otp").status_code == 200
    again = client.post(f"{pub}/otp")
    assert again.status_code == 429 and again.headers.get("retry-after")
    wrong = client.post(f"{pub}/verify", json={"code": "000000" if last_code(client, hr, c["id"]) != "000000" else "111111"})
    assert wrong.status_code == 422 and "tries left" in wrong.json()["errors"][0]["message"]
    v = client.post(f"{pub}/verify", json={"code": last_code(client, hr, c["id"])})
    assert v.status_code == 200
    sess = {"X-Link-Session": v.json()["session"]}
    letter = client.get(f"{pub}/letter", headers=sess).json()
    assert "html" not in letter and letter["pages"] >= 1 and "650 per day" in letter["pay"]   # 28 O: view-only
    page = client.get(f"{pub}/letter/pages/0", headers=sess)
    assert page.status_code == 200 and page.content[1:4] == b"PNG" and "no-store" in page.headers["cache-control"]
    bad = client.post(f"{pub}/accept", headers=sess, json={"full_name": "Ravi", "drawing": SIG})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "full_name"
    acc = client.post(f"{pub}/accept", headers=sess, json={"full_name": c["name"].upper(), "drawing": SIG})
    assert acc.status_code == 200 and acc.json()["status"] == "accepted"
    assert client.post(f"{pub}/accept", headers=sess, json={"full_name": c["name"], "drawing": SIG}).status_code == 409

    cand = client.get(f"/api/candidates/{c['id']}", headers=h).json()
    assert cand["status"] == "accepted" and cand["offer"]["signed_name"] == c["name"].upper()
    pdf = client.get(f"/api/offers/{o.json()['id']}/pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert client.get("/api/public/offer/not-a-real-token").status_code == 404


def test_a_changed_offer_replaces_the_old_link(client, hr):
    h = hr["h"]
    c = add(client, hr)
    o = client.post(f"/api/candidates/{c['id']}/offer", headers=h, json={}).json()
    offer_signed_http(client, h, c["id"], o["id"])
    token = client.post(f"/api/offers/{o['id']}/send", headers=h).json()["link"].rsplit("/", 1)[1]
    changed = client.put(f"/api/candidates/{c['id']}", headers=h, json={"pay_rate": 700})
    assert changed.json()["offer_withdrawn"] is True and changed.json()["status"] == "selected"
    gone = client.get(f"/api/public/offer/{token}")
    assert gone.status_code == 410 and "withdrawn" in gone.json()["detail"]
    o2 = client.post(f"/api/candidates/{c['id']}/offer", headers=h, json={}).json()
    assert o2["version"] == 2 and o2["terms"]["pay_rate"] == 700
    offer_signed_http(client, h, c["id"], o2["id"])
    t2 = client.post(f"/api/offers/{o2['id']}/send", headers=h).json()["link"].rsplit("/", 1)[1]
    client.post(f"/api/public/offer/{t2}/otp")
    sess = {"X-Link-Session": client.post(f"/api/public/offer/{t2}/verify",
                                           json={"code": last_code(client, hr, c["id"])}).json()["session"]}
    d = client.post(f"/api/public/offer/{t2}/decline", headers=sess, json={"reason": "Too far from home"})
    assert d.status_code == 200 and client.get(f"/api/candidates/{c['id']}", headers=h).json()["status"] == "declined"


def test_an_intern_joiner_and_an_intern_offered_a_job(client, hr):
    h = hr["h"]
    joins = date.today() + timedelta(days=12)
    no_end = client.post("/api/candidates", headers=h, json={
        "name": f"Isha {TAG} Rao", "phone": phone(), "location_id": hr["site"]["id"], "designation": "Design intern",
        "employment_type": "intern", "pay_basis": "stipend", "monthly_salary": 10000, "joining_date": str(joins)})
    assert no_end.status_code == 422 and no_end.json()["errors"][0]["field"] == "internship_end"
    not_intern = client.post("/api/candidates", headers=h, json={
        "name": f"Isha {TAG} Rao", "phone": phone(), "location_id": hr["site"]["id"], "designation": "Welder",
        "pay_basis": "stipend", "monthly_salary": 10000, "joining_date": str(joins)})
    assert not_intern.status_code == 422 and not_intern.json()["errors"][0]["field"] == "pay_basis"
    c = add(client, hr, name=f"Isha {TAG} Rao", designation="Design intern", employment_type="intern",
            pay_basis="stipend", monthly_salary=10000, pay_rate=None, internship_end=str(joins + timedelta(days=90)),
            college={"name": "COEP Pune", "course": "B.Des"})
    assert c["internship_track"] == "intern" and c["college"] == {"name": "COEP Pune", "course": "B.Des"}
    o = client.post(f"/api/candidates/{c['id']}/offer", headers=h, json={}).json()
    html = client.get(f"/api/offers/{o['id']}/preview", headers=h).json()["html"]
    assert "LETTER OF INTERNSHIP" in html and "stipend of INR 10,000 per month" in html and "Cost to Company" not in html

    # an employee (e.g. an intern) offered a job: not a duplicate of themself; accepting makes them ready
    me = client.post("/api/employees", headers=h, json={"name": f"Kabir {TAG} Shah", "email": f"kabir.{TAG}@company.com",
                                                         "password": "Welcome@123", "role": "employee", "phone": phone(),
                                                         "location_id": hr["site"]["id"], "designation": "Intern"}).json()
    job = add(client, hr, name=me["name"], phone=me["phone"], designation="Junior designer", pay_basis="monthly",
              monthly_salary=26000, pay_rate=None, rejoin_of_id=me["id"])
    assert job["converting"] is True
    o2 = client.post(f"/api/candidates/{job['id']}/offer", headers=h, json={}).json()
    offer_signed_http(client, h, job["id"], o2["id"])
    token = client.post(f"/api/offers/{o2['id']}/send", headers=h).json()["link"].rsplit("/", 1)[1]
    client.post(f"/api/public/offer/{token}/otp")
    s = {"X-Link-Session": client.post(f"/api/public/offer/{token}/verify",
                                        json={"code": last_code(client, hr, job["id"])}).json()["session"]}
    acc = client.post(f"/api/public/offer/{token}/accept", headers=s, json={"full_name": me["name"], "drawing": SIG})
    assert acc.status_code == 200 and acc.json()["ready"] is True and acc.json()["preboarding_link_sent"] is False
    assert client.get(f"/api/candidates/{job['id']}", headers=h).json()["status"] == "ready"
    client.put(f"/api/employees/{me['id']}", headers=h, json={"is_active": False})


@pytest.mark.hr_only
def test_joiners_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/candidates", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/public/offer/not-a-real-token").status_code == 404      # public, even in HR-only mode
