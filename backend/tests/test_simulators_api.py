"""Phase 9 over HTTP: the HRMS against simulated outside parties, so it can be tried
before the client's real accounts and devices exist.

  - a ZKTeco / eSSL machine (tools/simulators/zk_device.py: the ADMS push protocol)
  - a CCTV camera's face model (tools/simulators/cctv_face_model.py)
  - the WhatsApp Cloud API and Twilio (the test stack's mock providers: META_GRAPH_URL /
    TWILIO_API_URL point at the stub; nothing reaches the real services)
  - the Hindi / Arabic payslip PDF

    HR_API_URL=http://localhost:8031 pytest tests/test_simulators_api.py
"""
import os
import uuid
from datetime import datetime, timedelta

import httpx
import pytest

from conftest import BASE_URL, auth, do_login, root_auth, unique_name, use_test_messaging
from tools.simulators.cctv_face_model import FaceModel
from tools.simulators.zk_device import ZKDevice

STUB = os.getenv("FACE_STUB_URL", "http://localhost:9031")
SECRET = os.getenv("E2E_WEBHOOK_SECRET", "e2e-webhook-secret")
TAG = uuid.uuid4().hex[:6]
SETTINGS = "/api/system/settings/messaging"           # roadmap 57: providers and keys are the system root's


@pytest.fixture(scope="module")
def site(client, admin_token):
    h = auth(admin_token)
    s = client.post("/api/locations", headers=h, json={"name": unique_name("QA Sim Site"), "timezone": "Asia/Kolkata"})
    assert s.status_code == 201, s.text
    made = []

    def person(name, **kw):
        r = client.post("/api/employees", headers=h, json={
            "name": f"{name} {TAG}", "email": f"{name.lower()}.{TAG}@company.com", "password": "Welcome@123",
            "role": "employee", "designation": "Operator", "location_id": s.json()["id"], "monthly_salary": 20000,
            "join_date": "2020-01-01", **kw})
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()
    yield {"h": h, "site": s.json(), "person": person}
    use_test_messaging(client, channel="whatsapp")
    for i in made:
        client.put(f"/api/employees/{i}", headers=h, json={"is_active": False, "device_user_id": None})
    client.put(f"/api/locations/{s.json()['id']}", headers=h, json={"is_active": False})


def test_a_simulated_zkteco_machine(client, site):
    h = site["h"]
    pin = f"9{TAG[:5]}".replace("a", "1").replace("b", "2").replace("c", "3").replace("d", "4").replace("e", "5").replace("f", "6")
    worker = site["person"]("Zaid", device_user_id=pin)
    dev = ZKDevice(BASE_URL, f"SIM{TAG.upper()}", client=httpx.Client(timeout=10), crlf=True)
    opts = dev.handshake()
    assert opts["ServerVer"] == "2.4.1" and opts["Realtime"] == "1" and "ATTLOGStamp" in opts
    machine = next(m for m in client.get("/api/devices/biometric", headers=h).json() if m["serial"] == dev.sn)
    assert machine["is_active"] is False                                         # waits for HR
    assert dev.push([(pin, datetime.now().replace(microsecond=0), "in", "face")]) == 1     # counted, not recorded yet
    on = client.put(f"/api/devices/biometric/{machine['id']}", headers=h,
                    json={"is_active": True, "location_id": site["site"]["id"], "direction": "both", "kind": "essl"})
    assert on.status_code == 200, on.text
    yday = (datetime.now() - timedelta(days=1)).replace(microsecond=0)
    n = dev.push([(pin, yday.replace(hour=8, minute=58, second=0), "in", "face"),
                  (pin, yday.replace(hour=17, minute=31, second=0), "out", "finger"),
                  ("000000", yday.replace(hour=9, minute=0, second=0), "in", "card")])    # an unknown PIN
    assert n == 3
    day = client.get(f"/api/attendance/daily-punches?date={yday:%Y-%m-%d}", headers=h).json()["punches"]
    row = next(x for x in day if x["employee_id"] == worker["id"])
    assert (row["check_in"], row["check_out"]) == ("08:58", "17:31")
    assert dev.heartbeat("Ver 6.60,12,0,1,192.168.1.20") == [] and dev.ping() == "OK"
    assert dev.command_result("101", "INFO") == "OK" and dev.push_operlog(pin, "Zaid") == "OK"
    client.put(f"/api/devices/biometric/{machine['id']}", headers=h, json={"is_active": False})


def test_a_simulated_cctv_camera(client, site):
    h = site["h"]
    worker = site["person"]("Yusuf")
    cam = client.post("/api/devices/cameras", headers=h, json={
        "name": f"Sim gate {TAG}", "location_id": site["site"]["id"], "direction": "entry",
        "url": "rtsp://admin:secret123@10.0.0.50:554/Streaming/Channels/101"})
    assert cam.status_code == 201, cam.text
    model = FaceModel(BASE_URL, SECRET, client=httpx.Client(timeout=10))
    r = model.seen(worker["email"], cam.json()["model_camera_id"], name=worker["name"])
    assert r.status_code == 200 and r.json()["punch"] == "check_in" and r.json()["camera"] == cam.json()["name"], r.text
    stranger = model.seen(f"visitor.{TAG}@outside.com", cam.json()["model_camera_id"])
    assert stranger.json()["recorded"] is False
    assert any(u["email"] == f"visitor.{TAG}@outside.com" for u in client.get("/api/devices/unmatched", headers=h).json())
    bad = FaceModel(BASE_URL, "wrong-secret", client=httpx.Client(timeout=10)).seen(worker["email"], "x")
    assert bad.status_code == 401
    client.delete(f"/api/devices/cameras/{cam.json()['id']}", headers=h)


def _sent(path):
    return httpx.get(f"{STUB}/mock/{path}/sent").json()


def test_whatsapp_cloud_api_through_the_mock(client, site):
    h = site["h"]
    worker = site["person"]("Kiran", phone="+919800011111")
    client.put(f"/api/employees/{worker['id']}", headers=h, json={"language": "hi"})
    s = client.put(SETTINGS, headers=root_auth(), json={
        "provider": "meta", "channel": "whatsapp", "meta": {"phone_number_id": "109876543210", "api_version": "v26.0"},
        "meta_token": "test-meta-token"})
    assert s.status_code == 200, s.text
    r = client.post("/api/messaging/test", headers=h, json={"employee_id": worker["id"]})
    assert r.status_code == 200 and r.json()["status"] == "sent", r.text
    sent = [m for m in _sent("meta") if m["to"] == "919800011111"]
    # roadmap 23: the test message is Meta's own pre-approved "hello_world" (en_US, no values), so it works
    # before any hrms_* template is approved; the log keeps the employee's language for its text
    assert sent and sent[-1]["template"] == "hello_world" and sent[-1]["language"] == "en_US"
    assert sent[-1]["version"] == "v26.0" and sent[-1]["params"] == []
    assert r.json()["template"] == "hello_world" and r.json()["language"] == "hi"
    client.put(SETTINGS, headers=root_auth(), json={"meta_token": "expired-token"})
    r = client.post("/api/messaging/test", headers=h, json={"employee_id": worker["id"]})
    assert r.json()["status"] == "failed" and "Meta 190" in (r.json().get("error") or ""), r.text


def test_twilio_through_the_mock(client, site):
    h = site["h"]
    worker = site["person"]("Leela", phone="+919800022222")
    sid = "AC" + "0" * 32
    content = "HX" + "a" * 32
    root = root_auth()
    s = client.put(SETTINGS, headers=root, json={
        "provider": "twilio", "channel": "whatsapp", "twilio_token": "test-twilio-token",
        "twilio": {"account_sid": sid, "from_whatsapp": "+14155238886", "from_sms": "+15005550006",
                   "content_sids": {"test:en": content}}})
    assert s.status_code == 200, s.text
    bad = client.put(SETTINGS, headers=root, json={"twilio": {"content_sids": {"test:en": "nope"}}})
    assert bad.status_code == 422
    r = client.post("/api/messaging/test", headers=h, json={"employee_id": worker["id"]})
    assert r.status_code == 200 and r.json()["status"] == "sent", r.text
    m = [x for x in _sent("twilio") if x["To"] == "whatsapp:+919800022222"][-1]
    assert m["ContentSid"] == content and '"1"' in m["ContentVariables"] and "Body" not in m   # a template
    client.put("/api/messaging/settings", headers=h, json={"channel": "sms"})          # HR's own choice
    r = client.post("/api/messaging/test", headers=h, json={"employee_id": worker["id"]})
    assert r.json()["status"] == "sent"
    sms = [x for x in _sent("twilio") if x["To"] == "+919800022222"][-1]
    assert sms["From"] == "+15005550006" and sms["Body"]
    client.put(SETTINGS, headers=root, json={"twilio_token": "wrong"})
    r = client.post("/api/messaging/test", headers=h, json={"employee_id": worker["id"]})
    assert r.json()["status"] == "failed" and "Twilio 20003" in (r.json().get("error") or "")


def test_the_hindi_and_arabic_payslip_pdf(client, site):
    h = site["h"]
    worker = site["person"]("Suresh")
    client.put(f"/api/employees/{worker['id']}", headers=h, json={"language": "hi"})
    for d in ("2025-05-05", "2025-05-06", "2025-05-07"):
        client.post("/api/attendance/log", headers=h, json={"employee_id": worker["id"], "date": d,
                                                           "login_time": f"{d}T10:00:00", "logout_time": f"{d}T19:00:00"})
    rec = client.post(f"/api/payroll/compute/{worker['id']}/5/2025", headers=h, json={}).json()
    tok = auth(do_login(client, (worker["email"], "Welcome@123"))["access_token"])
    assert client.get(f"/api/payroll/record/{rec['id']}/payslip.pdf", headers=tok).status_code == 404   # a draft
    client.post("/api/payroll/finalise", headers=h, json={"record_ids": [rec["id"]]})
    mine = client.get(f"/api/payroll/record/{rec['id']}/payslip.pdf", headers=tok)
    assert mine.status_code == 200 and mine.content[:5] == b"%PDF-" and b"NotoSansDevanagari" in mine.content
    assert mine.headers["content-disposition"].endswith('_2025_05_hi.pdf"')
    ar = client.get(f"/api/payroll/record/{rec['id']}/payslip.pdf?lang=ar", headers=h)
    assert ar.status_code == 200 and b"NotoNaskhArabic" in ar.content
    other = site["person"]("Other")
    otok = auth(do_login(client, (other["email"], "Welcome@123"))["access_token"])
    assert client.get(f"/api/payroll/record/{rec['id']}/payslip.pdf", headers=otok).status_code in (403, 404)
