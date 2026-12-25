"""Roadmap 29 B-C: requisitions, vacancies (template, band), applicants (merge, resume parsing), stage moves
with the candidate told, the talent pool, retention, manager access and the API.

    pytest tests/test_recruit_bc.py -v
"""
import io
import json
import sys
import zipfile
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.models.job  # noqa: F401
from app.models.job import PayGrade
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.recruit import Applicant, Application, RecruitMessage
from app.services import recruit_applicants as apps_svc
from app.services import recruit_core as rc
from app.services import recruit_vacancies as vac_svc
from app.services import talent_pool
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _quiet(monkeypatch, tmp_path):
    """No AI, no embeddings, no real messages; files in a temp folder."""
    sent = []
    from app.services import ai_model, messaging

    def no_ai(*a, **k):
        raise ai_model.AIUnavailable("off")
    monkeypatch.setattr(ai_model, "chat", no_ai)
    monkeypatch.setattr(talent_pool, "embed", lambda db, texts, timeout=None: None)
    monkeypatch.setattr(messaging, "notify_phone", lambda db, phone, country, event, **kw: sent.append((phone, kw)))
    monkeypatch.setattr(rc, "FILES_DIR", str(tmp_path / "applicants"))
    from app.services import resume_parse
    monkeypatch.setattr(resume_parse, "queue", lambda db, aid, fid: None)
    monkeypatch.setitem(sys.modules, "app.services.recruit_interviews", None)    # 29 E not there: no booking link
    return sent


def ai_answer(monkeypatch, payload):
    from app.services import ai_model
    content = payload if isinstance(payload, str) else json.dumps(payload)
    monkeypatch.setattr(ai_model, "chat", lambda db, **kw: SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]))


def setup(db):
    ent = LegalEntity(name="Shreeji", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", is_default=True)
    db.add(ent)
    db.flush()
    loc = db.query(Location).first()
    loc.entity_id = ent.id
    db.commit()
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hrtwo", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    return ent, loc, hr, hr2, boss


def vacancy(db, hr, loc, **kw):
    data = {"location_id": loc.id, "designation": "CNC Operator", "title": "CNC Operator",
            "skills": [{"name": "CNC", "weight": 3, "keywords": ["fanuc"]}, {"name": "Welding", "weight": 1}],
            "questions": [{"text": "Can you work night shift?", "kind": "yes_no", "knockout": {"op": "eq", "value": "yes"}}],
            "pay_min": 18000, "pay_target": 22000, "pay_max": 26000, **kw}
    return vac_svc.vacancy_save(db, hr, data)


def pdf_bytes(text: str) -> bytes:
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for line in text.splitlines():
        pdf.cell(0, 7, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def docx_bytes(paragraphs: list[str]) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                                          'package/2006/content-types"/>')
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="{ns}"><w:body>{body}'
                                        f'</w:body></w:document>')
    return buf.getvalue()


# ─────────────────────────────────────────────── requisitions and vacancies

def test_requisition_lifecycle_and_raiser_cannot_approve_own(db):
    ent, loc, hr, hr2, boss = setup(db)
    r = vac_svc.requisition_save(db, boss, {"location_id": loc.id, "designation": "Welder", "headcount": 3,
                                            "job_description": "Welds frames."})
    assert r.number == "RQ-0001" and r.entity_id == ent.id and r.status == "draft"
    with pytest.raises(HTTPException) as e:
        vac_svc.requisition_act(db, boss, r, "approve")                 # a manager can't approve
    assert e.value.status_code == 403
    vac_svc.requisition_act(db, boss, r, "submit")
    with pytest.raises(HTTPException) as e:
        vac_svc.requisition_save(db, boss, {"headcount": 4}, r)         # only a draft changes
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        vac_svc.requisition_act(db, hr, r, "reject")                    # a reason is needed
    assert e.value.status_code == 422
    vac_svc.requisition_act(db, hr, r, "approve")
    assert r.status == "approved" and r.decided_by == hr.id
    own = vac_svc.requisition_save(db, hr, {"location_id": loc.id, "designation": "Fitter",
                                            "job_description": "Fits parts."})
    assert own.number == "RQ-0002"
    vac_svc.requisition_act(db, hr, own, "submit")
    with pytest.raises(HTTPException) as e:
        vac_svc.requisition_act(db, hr, own, "approve")                 # another HR person decides
    assert e.value.status_code == 403
    vac_svc.requisition_act(db, hr2, own, "reject", "No budget")
    assert own.status == "rejected" and own.decision_note == "No budget"
    items = vac_svc.inbox_items(db, hr2)
    assert not [i for i in items if i["kind"] == "requisition"]          # nothing left waiting


def test_vacancy_from_requisition_copies_template_and_band_from_grade(db):
    ent, loc, hr, hr2, boss = setup(db)
    g = PayGrade(name="G3", currency="INR", min_pay=20000, mid_pay=24000, max_pay=30000)
    db.add(g)
    db.commit()
    t = vac_svc.template_save(db, hr, {"name": "Welder", "designation": "Welder", "description": "Weld MIG",
                                       "skills": [{"name": "MIG", "weight": 4}],
                                       "questions": [{"text": "Years of welding?", "kind": "number",
                                                      "knockout": {"op": "gte", "value": 2}}],
                                       "rounds": [{"name": "Trade test", "kind": "trade_test", "minutes": 45}]})
    r = vac_svc.requisition_save(db, boss, {"location_id": loc.id, "designation": "Welder", "headcount": 2,
                                            "job_description": "Welds frames.",
                                            "template_id": t.id, "grade_id": g.id})
    with pytest.raises(HTTPException):
        vac_svc.vacancy_from_requisition(db, hr, r, {})                 # not approved yet
    vac_svc.requisition_act(db, boss, r, "submit")
    vac_svc.requisition_act(db, hr, r, "approve")
    v = vac_svc.vacancy_from_requisition(db, hr, r, {})
    assert v.code == "V-0001" and v.openings == 2 and v.description == "Welds frames."   # §70: the approved JD
    assert v.questions[0]["knockout"] == {"op": "gte", "value": 2.0} and v.questions[0]["required"]
    assert v.rounds[0]["kind"] == "trade_test" and v.skills[0]["name"] == "MIG"
    assert (v.pay_min, v.pay_target, v.pay_max) == (20000, 24000, 30000) and v.currency == "INR"
    assert v.hiring_manager_id == boss.id
    with pytest.raises(HTTPException) as e:
        vac_svc.vacancy_from_requisition(db, hr, r, {})
    assert e.value.status_code == 409
    b = vac_svc.band(db, v)
    assert b["grade"]["name"] == "G3" and b["defaults"]["pay_target"] == 24000 and "check" in b
    vac_svc.vacancy_status(db, hr, v, "open")
    assert v.opens_on == date.today()
    vac_svc.vacancy_status(db, hr, v, "filled")
    assert r.status == "filled"


def test_questions_are_checked(db):
    with pytest.raises(HTTPException) as e:
        vac_svc.validate_questions([{"text": "Night shift?", "kind": "essay"}])
    assert e.value.detail[0]["loc"] == ["body", "questions", 0, "kind"]
    with pytest.raises(HTTPException):
        vac_svc.validate_questions([{"text": "Years?", "kind": "number", "knockout": {"op": "in", "value": 2}}])
    with pytest.raises(HTTPException):
        vac_svc.validate_questions([{"text": "Shift?", "kind": "choice", "options": ["A", "B"],
                                     "knockout": {"op": "eq", "value": "C"}}])
    q = vac_svc.validate_questions([{"text": "Valid passport?", "kind": "yes_no", "i18n": {"hi": "पासपोर्ट?"},
                                     "knockout": {"op": "eq", "value": "YES"}},
                                    {"text": "Valid passport?", "kind": "text"}])
    assert q[0]["id"] != q[1]["id"] and q[0]["knockout"]["value"] == "yes" and q[0]["i18n"] == {"hi": "पासपोर्ट?"}
    with pytest.raises(HTTPException):
        vac_svc.validate_questions([{"text": "Shift?", "i18n": {"fr": "x"}}])


def test_ai_draft_and_its_fallback(db, monkeypatch):
    ent, loc, hr, *_ = setup(db)
    vac_svc.template_save(db, hr, {"name": "CNC", "designation": "CNC Operator", "description": "Run CNC lathes",
                                   "skills": [{"name": "CNC", "weight": 3}]})
    v = vacancy(db, hr, loc, skills=[], questions=[])
    d = vac_svc.draft(db, v)
    assert d["source"] == "template" and d["description"] == "Run CNC lathes"
    ai_answer(monkeypatch, "```json\n" + json.dumps({
        "description": "Operate Fanuc CNC machines on rotating shifts.",
        "skills": [{"name": "Fanuc", "weight": 4}],
        "questions": [{"text": "Can you work nights?", "kind": "yes_no", "knockout": {"op": "eq", "value": "yes"}},
                      {"text": "What is your religion?", "kind": "text"}]}) + "\n```")
    d = vac_svc.draft(db, v)
    assert d["source"] == "ai" and d["skills"][0]["name"] == "Fanuc"
    assert [q["text"] for q in d["questions"]] == ["Can you work nights?"]          # a protected trait is dropped


# ─────────────────────────────────────────────── applicants

def test_applicant_create_and_duplicate_merge(db):
    ent, loc, hr, *_ = setup(db)
    v = vacancy(db, hr, loc)
    out = apps_svc.create(db, hr, {"name": "Sunil Pawar", "phone": "9876543210", "consent": True,
                                   "vacancy_id": v.id, "answers": {"can_you_work_night_shift": "yes"}})
    assert not out["merged"] and out["applicant"]["phone"] == "+919876543210" and out["application_id"]
    assert "embedding" not in out["applicant"]
    again = apps_svc.create(db, hr, {"name": "Sunil P", "phone": "+91 98765-43210", "city": "Pune"})
    assert again["merged"] and again["applicant"]["id"] == out["applicant"]["id"] and again["applicant"]["city"] == "Pune"
    chk = apps_svc.check(db, "09876543210", None)
    assert chk["applicant"]["id"] == out["applicant"]["id"]
    other = apps_svc.create(db, hr, {"name": "Ravi", "phone": "9811111111"})
    a2 = db.get(Applicant, other["applicant"]["id"])
    with pytest.raises(HTTPException) as e:
        apps_svc.update(db, hr, a2, {"phone": "9876543210"})
    assert e.value.status_code == 409


def test_resume_pdf_parsed_by_ai_and_docx_by_regex_when_ai_is_down(db, monkeypatch):
    ent, loc, hr, *_ = setup(db)
    a = db.get(Applicant, apps_svc.create(db, hr, {"name": "Unknown", "phone": "9822222222"})["applicant"]["id"])
    seen = {}

    def fake_chat(db, **kw):
        seen["prompt"] = kw["messages"][1]["content"]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
            "name": "Asha Kale", "email": "asha@example.com", "experience_years": "6", "skills": ["CNC", "Fanuc"],
            "employers": [{"name": "Tata", "title": "Operator"}], "notice_days": 30, "religion": "x",
            "confidence": 0.9})))])
    from app.services import ai_model
    monkeypatch.setattr(ai_model, "chat", fake_chat)
    pdf = pdf_bytes("Asha Kale\nasha@example.com +91 98222 22222\nDate of Birth: 01-01-1990\n"
                    "6 years CNC operator at Tata\nSkills: CNC, Fanuc")
    f, res = apps_svc.add_file(db, hr, a, "asha.pdf", pdf)
    assert res["status"] == "parsed" and res["method"] == "ai" and res["confidence"] == 0.9
    assert "Date of Birth" not in seen["prompt"] and "Asha Kale" in seen["prompt"]       # protected line cut
    assert a.name == "Asha Kale" and a.experience_years == 6 and a.skills == ["CNC", "Fanuc"]
    assert "religion" not in a.parsed["fields"]
    assert f.path.startswith(rc.FILES_DIR) and open(f.path, "rb").read()[:8] == b"HRMSENC1"   # encrypted
    # HR checks; a later parse keeps what HR checked
    apps_svc.mark_checked(db, hr, a, {"experience_years": 7})
    assert a.parse_status == "checked" and a.experience_years == 7

    def down(*_a, **_k):
        raise ai_model.AIUnavailable("off")
    monkeypatch.setattr(ai_model, "chat", down)
    b = db.get(Applicant, apps_svc.create(db, hr, {"name": "Imran", "email": "imran@x.com"})["applicant"]["id"])
    doc = docx_bytes(["Imran Shaikh", "Phone: +971 50 123 4567", "imran.s@example.org",
                      "Welder with 4 years of experience"])
    _, res = apps_svc.add_file(db, hr, b, "imran.docx", doc)
    assert res["method"] == "regex" and res["status"] == "parsed" and b.experience_years == 4
    assert res["fields"]["phone"] == "+971501234567" and "did not answer" in res["note"]
    assert b.parse_confidence < rc.settings_of(db)["low_confidence"]                      # goes to HR
    _, res = apps_svc.add_file(db, hr, b, "photo.jpg", b"\xff\xd8\xff fake")
    assert res["status"] == "pending" and "photo" in res["note"].lower()            # 30 A: AI OCR in the background
    with pytest.raises(HTTPException):
        apps_svc.add_file(db, hr, b, "virus.exe", b"MZ")
    with pytest.raises(HTTPException):
        apps_svc.add_file(db, hr, b, "big.pdf", b"x" * (apps_svc.MAX_FILE + 1))


def test_move_tells_the_candidate_in_their_language(db, _quiet):
    ent, loc, hr, *_ = setup(db)
    v = vacancy(db, hr, loc)
    a1 = apps_svc.create(db, hr, {"name": "Asha Kale", "phone": "9833333333", "language": "hi",
                                  "pool_consent": True, "vacancy_id": v.id})
    a2 = apps_svc.create(db, hr, {"name": "Ravi Rao", "phone": "9844444444", "vacancy_id": v.id})
    app1 = db.get(Application, a1["application_id"])
    app2 = db.get(Application, a2["application_id"])
    r = apps_svc.move_and_tell(db, hr, app1, "rejected", "no night shift", tell=True, reason_code="requirements")
    assert r["told"] and app1.told_at and "जानकारी हम रखेंगे" in _quiet[-1][1]["message"]     # rejected_pool, Hindi
    apps_svc.move_and_tell(db, hr, app2, "shortlisted", tell=True)
    assert _quiet[-1][1]["message"].startswith("Good news, Ravi") and "{link}" not in _quiet[-1][1]["message"]
    apps_svc.move_and_tell(db, hr, app2, "rejected", tell=True, reason_code="not_shortlisted")
    assert "keep your details" not in _quiet[-1][1]["message"]
    assert db.query(RecruitMessage).filter(RecruitMessage.application_id == app2.id, RecruitMessage.author == "hr").count() == 2
    a = db.get(Applicant, a2["applicant"]["id"])
    assert a.delete_after is not None                                   # nothing open: retention runs


# ─────────────────────────────────────────────── talent pool

def _pool(db, hr):
    people = [("Asha", "9850000001", ["CNC", "Fanuc"], 6, True), ("Ravi", "9850000002", ["Welding"], 3, True),
              ("Imran", "9850000003", ["CNC"], 1, False), ("Neha", "9850000004", ["Accounts"], 5, True)]
    out = {}
    for name, phone, skills, yrs, consent in people:
        out[name] = db.get(Applicant, apps_svc.create(db, hr, {"name": name, "phone": phone, "skills": skills,
                                                              "experience_years": yrs, "pool_consent": consent,
                                                              "city": "Pune"})["applicant"]["id"])
    return out


def test_pool_search_by_embeddings_and_by_keywords(db, monkeypatch):
    ent, loc, hr, *_ = setup(db)
    v = vacancy(db, hr, loc, experience_min=2)
    p = _pool(db, hr)
    res = talent_pool.search(db, hr, vacancy_id=v.id)
    assert res["method"] == "keywords"
    names = [i["name"] for i in res["items"]]
    assert names[0] == "Asha" and "Neha" not in names                   # CNC + Fanuc first; no match left out
    assert any("matches" in w for w in res["items"][0]["why"])
    assert [i["name"] for i in talent_pool.search(db, hr, q="welding")["items"]] == ["Ravi"]
    assert [i["name"] for i in talent_pool.search(db, hr, vacancy_id=v.id, min_experience=5)["items"]] == ["Asha"]

    vecs = {"Asha": [0.2, 1, 0], "Ravi": [1, 0, 0], "Imran": [0.9, 0.1, 0], "Neha": [0, 0, 1]}
    monkeypatch.setattr(talent_pool, "embed", lambda db, texts, timeout=None: [[1, 0, 0] for _ in texts])
    for name, a in p.items():
        a.embedding = {"h": "x", "v": vecs[name]}
    db.commit()
    res = talent_pool.search(db, hr, vacancy_id=v.id)
    assert res["method"] == "embeddings"
    assert [i["name"] for i in res["items"]][:2] == ["Imran", "Ravi"] and "similar profile" in res["items"][0]["why"][0]
    # the refresh job: changed profiles get a new vector
    monkeypatch.setattr(talent_pool, "embed", lambda db, texts, timeout=None: [[0.5, 0.5, 0] for _ in texts])
    assert talent_pool.refresh_embeddings(db) == 4
    assert talent_pool.refresh_embeddings(db) == 0                      # nothing changed since
    assert "embedding" not in apps_svc.applicant_view(db, p["Asha"])


def test_invite_only_people_who_agreed(db, _quiet):
    ent, loc, hr, *_ = setup(db)
    v = vacancy(db, hr, loc)
    p = _pool(db, hr)
    with pytest.raises(HTTPException):
        talent_pool.invite(db, hr, v.id, [p["Asha"].id])                # the job is not open
    vac_svc.vacancy_status(db, hr, v, "open")
    out = talent_pool.invite(db, hr, v.id, [p["Asha"].id, p["Imran"].id])
    assert out["sent"] == [p["Asha"].id] and out["skipped"][0]["id"] == p["Imran"].id
    assert f"/careers/{ent.id}/jobs/{v.code}?src=talent_pool" in _quiet[-1][1]["message"]


# ─────────────────────────────────────────────── retention

def test_retention_notice_then_erase(db, _quiet):
    ent, loc, hr, *_ = setup(db)
    a = db.get(Applicant, apps_svc.create(db, hr, {"name": "Old Timer", "phone": "9860000001"})["applicant"]["id"])
    a.last_activity_at = datetime(2025, 1, 1)
    rc.set_retention(db, a)
    db.commit()
    now = datetime.combine(a.delete_after - timedelta(days=1), datetime.min.time())
    assert apps_svc.run_retention(db, now) == {"noticed": 1, "erased": 0}
    assert a.deletion_notice_at == now and "/careers/link/" in _quiet[-1][1]["message"]
    assert apps_svc.run_retention(db, now + timedelta(hours=30)) == {"noticed": 0, "erased": 0}   # not 48 h yet
    assert apps_svc.run_retention(db, now + timedelta(hours=49)) == {"noticed": 0, "erased": 1}
    assert a.erased_at and a.phone is None and a.name == "Deleted applicant"


# ─────────────────────────────────────────────── access and API

def _client(db, who):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import recruit as router_mod
    api = FastAPI()
    api.include_router(router_mod.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def test_manager_sees_only_own_vacancies_and_api_smoke(db, _quiet):
    ent, loc, hr, hr2, boss = setup(db)
    other_boss = make_employee(db, "Otherboss", role="manager")
    worker = make_employee(db, "Worker")
    who = {"u": hr}
    c = _client(db, who)
    assert c.get("/api/recruit/settings").json()["pool_months"] == 12
    assert c.put("/api/recruit/settings", json={"pool_months": 18}).json()["pool_months"] == 18
    t = c.post("/api/recruit/templates", json={"name": "Fitter", "designation": "Fitter",
                                               "questions": [{"text": "ITI fitter?", "kind": "yes_no"}]})
    assert t.status_code == 200, t.text
    bad = c.post("/api/recruit/templates", json={"name": "X1", "designation": "X1",
                                                 "questions": [{"text": "Hmm?", "kind": "essay"}]})
    assert bad.status_code == 422 and bad.json()["detail"][0]["loc"][:2] == ["body", "questions"]
    mine = c.post("/api/recruit/vacancies", json={"location_id": loc.id, "designation": "Fitter",
                                                  "template_id": t.json()["id"], "hiring_manager_id": boss.id})
    assert mine.status_code == 200, mine.text
    vid = mine.json()["id"]
    assert mine.json()["questions"][0]["text"] == "ITI fitter?"
    theirs = c.post("/api/recruit/vacancies", json={"location_id": loc.id, "designation": "Welder",
                                                    "hiring_manager_id": other_boss.id}).json()["id"]
    assert c.post(f"/api/recruit/vacancies/{vid}/status", json={"status": "open"}).json()["status"] == "open"
    assert c.post(f"/api/recruit/vacancies/{vid}/draft").json()["source"] in ("template", "vacancy")
    assert "check" in c.get(f"/api/recruit/vacancies/{vid}/band").json()
    new = c.post("/api/recruit/applicants", json={"name": "Asha Kale", "phone": "9870000001", "consent": True,
                                                  "vacancy_id": vid})
    assert new.status_code == 200, new.text
    aid, app_id = new.json()["applicant"]["id"], new.json()["application_id"]
    assert c.get("/api/recruit/applicants/check", params={"phone": "9870000001"}).json()["applicant"]["id"] == aid
    up = c.post(f"/api/recruit/applicants/{aid}/files",
                files={"file": ("cv.txt", b"Asha Kale\n5 years fitter, ITI", "text/plain")})
    assert up.status_code == 200, up.text
    assert up.json()["parse"]["method"] == "regex" and up.json()["applicant"]["experience_years"] == 5
    fid = up.json()["file"]["id"]
    dl = c.get(f"/api/recruit/applicants/{aid}/files/{fid}")
    assert dl.status_code == 200 and dl.content.startswith(b"Asha Kale")
    assert c.post(f"/api/recruit/applicants/{aid}/parse").status_code == 200
    assert c.post(f"/api/recruit/applicants/{aid}/checked", json={"city": "Pune"}).json()["parse_status"] == "checked"
    assert c.get("/api/recruit/applicants", params={"q": "asha"}).json()["total"] == 1
    assert c.put(f"/api/recruit/applications/{app_id}/answers", json={"answers": {"iti_fitter": "yes"}}).status_code == 200
    mv = c.post(f"/api/recruit/applications/{app_id}/move", json={"stage": "shortlisted", "tell": True})
    assert mv.status_code == 200 and mv.json()["told"] and mv.json()["stage"] == "shortlisted"
    assert c.post(f"/api/recruit/applications/{app_id}/evaluate").json()["result"]["screening"] == "passed"
    assert c.post(f"/api/recruit/applications/{app_id}/owner", json={"owner_id": boss.id}).json()["owner_id"] == boss.id
    assert c.get(f"/api/recruit/vacancies/{vid}/pipeline").json()["counts"]["shortlisted"] == 1
    assert c.post("/api/recruit/pool/search", json={"q": "fitter"}).json()["items"][0]["id"] == aid
    rq = c.post("/api/recruit/requisitions", json={"location_id": loc.id, "designation": "Packer",
                                                   "job_description": "Packs boxes."}).json()
    # the manager: own vacancies and requisitions only; no HR actions
    who["u"] = boss
    assert [v["id"] for v in c.get("/api/recruit/vacancies").json()] == [vid]
    assert c.get(f"/api/recruit/vacancies/{theirs}").status_code == 404
    assert c.get(f"/api/recruit/vacancies/{vid}/pipeline").status_code == 200
    assert c.get(f"/api/recruit/applications/{app_id}").status_code == 200
    assert c.get(f"/api/recruit/applicants/{aid}").json()["notes"] is None
    assert c.post(f"/api/recruit/applications/{app_id}/move", json={"stage": "rejected"}).status_code == 403
    assert c.post("/api/recruit/vacancies", json={"location_id": loc.id, "designation": "X"}).status_code == 403
    assert c.get(f"/api/recruit/requisitions/{rq['id']}").status_code == 404
    mr = c.post("/api/recruit/requisitions", json={"location_id": loc.id, "designation": "Helper",
                                                   "job_description": "Helps."}).json()
    assert c.post(f"/api/recruit/requisitions/{mr['id']}/submit").json()["status"] == "pending"
    assert c.post(f"/api/recruit/requisitions/{mr['id']}/approve").status_code == 403
    assert [r["id"] for r in c.get("/api/recruit/requisitions").json()] == [mr["id"]]
    assert [i["kind"] for i in vac_svc.inbox_items(db, boss)] == []
    who["u"] = other_boss
    assert c.get(f"/api/recruit/applicants/{aid}").status_code == 404
    who["u"] = worker
    assert c.get("/api/recruit/vacancies").status_code == 403
    who["u"] = hr2
    kinds = [i["kind"] for i in vac_svc.inbox_items(db, hr2)]
    assert "requisition" in kinds
    assert c.post(f"/api/recruit/requisitions/{mr['id']}/approve").json()["status"] == "approved"
    v2 = c.post(f"/api/recruit/requisitions/{mr['id']}/vacancy", json={"title": "Helper (day)"}).json()
    assert v2["title"] == "Helper (day)" and v2["hiring_manager_id"] == boss.id
    hr2.hr_role = "assistant"
    db.commit()
    assert c.put("/api/recruit/settings", json={"pool_months": 6}).status_code == 403
    assert c.post(f"/api/recruit/applicants/{aid}/erase").json()["erased"]


def test_needs_hr_applications_in_the_inbox(db):
    ent, loc, hr, hr2, boss = setup(db)
    v = vacancy(db, hr, loc)
    out = apps_svc.create(db, hr, {"name": "Costly", "phone": "9880000001", "expected_pay": 25000,
                                   "vacancy_id": v.id, "answers": {"can_you_work_night_shift": "yes"}})
    app = db.get(Application, out["application_id"])
    assert app.screening == "needs_hr" and app.hr_reason == "out_of_band"
    assert [i["id"] for i in vac_svc.inbox_items(db, hr) if i["kind"] == "application_hr"] == [app.id]
    apps_svc.set_owner(db, hr, app, boss.id)
    assert not [i for i in vac_svc.inbox_items(db, hr) if i["kind"] == "application_hr"]
    assert [i["id"] for i in vac_svc.inbox_items(db, boss) if i["kind"] == "application_hr"] == [app.id]


def test_lookups_for_a_manager(db):
    from app.routers.recruit import lookups
    boss = make_employee(db, "Boss", role="manager")
    mate = make_employee(db, "Mate", manager=boss)
    out = lookups(db=db, user=boss)
    assert out["sites"] and [p["id"] for p in out["people"]] == [mate.id]


def test_hr_uploads_the_careers_logo(db, tmp_path, monkeypatch):
    import asyncio
    import io

    from fastapi import UploadFile

    from app.models.org import LegalEntity
    from app.routers.recruit import upload_logo
    from app.services import careers
    monkeypatch.setattr(careers, "BRANDING_DIR", str(tmp_path))
    hr = make_employee(db, "HR", role="admin")
    ent = LegalEntity(name="Logo Co", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india")
    db.add(ent)
    db.commit()
    png = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]) + b"0" * 50
    out = asyncio.run(upload_logo(ent.id, UploadFile(io.BytesIO(png), filename="l.png"), db=db, user=hr))
    assert out["logo"].endswith(f"/{ent.id}/logo") and careers.logo_bytes(ent)[1] == "image/png"
    with pytest.raises(Exception):
        asyncio.run(upload_logo(ent.id, UploadFile(io.BytesIO(b"<svg/>"), filename="l.svg"), db=db, user=hr))
