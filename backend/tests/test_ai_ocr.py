"""Roadmap 30 A: AI OCR (photo and scanned resumes) with the vision model mocked.

    pytest tests/test_ai_ocr.py -v
"""
import io
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.models.job  # noqa: F401
from app.models.recruit import Applicant
from app.services import ai_ocr, careers, resume_parse
from app.services import recruit_applicants as apps_svc
from app.services import recruit_channels as ch
from test_punches import db, make_employee  # noqa: F401  (fixture)
from test_recruit_bc import _quiet, setup  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit

VISION = [{"name": "gemma4:31b", "params_b": 30.7, "parameter_size": "30.7B", "capabilities": ["vision"], "thinking": True},
          {"name": "gemma4:26b", "params_b": 25.8, "parameter_size": "25.8B", "capabilities": ["vision"], "thinking": True},
          {"name": "qwen3.5:9b", "params_b": 9.0, "parameter_size": "9.0B", "capabilities": ["vision"], "thinking": True}]
RESUME = ("RESUME\nName: Sunil Pawar\nPhone: +91 98765 43210\nEmail: sunil.p@example.com\nReligion: Hindu\n"
          "Date of birth: 01-01-1995\nExperience: 4 years CNC operator (Fanuc)\nExpected salary: 22000 per month")


def image(w=600, h=400, mode="RGB", fmt="PNG") -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new(mode, (w, h), "white" if mode != "RGBA" else (255, 255, 255, 0)).save(buf, fmt)
    return buf.getvalue()


def scanned_pdf(pages=1) -> bytes:
    from fpdf import FPDF
    pdf = FPDF()
    for _ in range(pages):
        pdf.add_page()
        pdf.image(io.BytesIO(image(800, 1000, fmt="JPEG")), x=10, y=10, w=180)
    return bytes(pdf.output())


@pytest.fixture
def ocr(monkeypatch):
    """The vision model mocked: OCR text per call, and no background threads."""
    state = {"text": RESUME, "error": None, "calls": 0, "queued": []}

    def read(db, data, filename):
        state["calls"] += 1
        if state["error"]:
            raise state["error"]
        return ai_ocr.Ocr(state["text"], "gemma4:26b", 1, 2.5)
    monkeypatch.setattr(ai_ocr, "read", read)
    monkeypatch.setattr(resume_parse, "queue", lambda db, aid, fid: state["queued"].append((aid, fid)))
    return state


def ai_fields(monkeypatch, seen, payload):
    from app.services import ai_model

    def chat(db, **kw):
        seen.append(kw["messages"][1]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])
    monkeypatch.setattr(ai_model, "chat", chat)


# ─────────────────────────────────────────────── images and the model

def test_pages_of_makes_jpegs_in_size():
    small = ai_ocr.pages_of(image(300, 200, "RGBA"), "a.png")
    big = ai_ocr.pages_of(image(4000, 3000, fmt="JPEG"), "b.jpg")
    webp = ai_ocr.pages_of(image(1200, 900, fmt="WEBP"), "c.webp")
    from PIL import Image
    for pages, side in ((small, ai_ocr.MIN_SIDE), (big, ai_ocr.MAX_SIDE), (webp, 1200)):
        assert len(pages) == 1 and pages[0][:2] == b"\xff\xd8"
        assert max(Image.open(io.BytesIO(pages[0])).size) == side


def test_pages_of_scanned_pdf_and_bad_files(monkeypatch):
    assert len(ai_ocr.pages_of(scanned_pdf(1), "s.pdf")) == 1
    assert len(ai_ocr.pages_of(scanned_pdf(7), "s.pdf")) == ai_ocr.MAX_PAGES
    with pytest.raises(ai_ocr.OcrBadFile):
        ai_ocr.pages_of(b"\xff\xd8\xff not a photo", "x.jpg")
    with pytest.raises(ai_ocr.OcrBadFile):
        ai_ocr.pages_of(b"MZ", "x.exe")
    monkeypatch.setattr(ai_ocr, "MAX_PIXELS", 1000)
    with pytest.raises(ai_ocr.OcrBadFile, match="too large"):
        ai_ocr.pages_of(image(100, 100), "x.png")


def test_choose_pinned_preferred_largest_none(db, monkeypatch):
    models = list(VISION)
    monkeypatch.setattr(ai_ocr, "vision_models", lambda db, force=False: models)
    assert ai_ocr.choose(db) == (VISION[1], None)                       # gemma4:26b first
    ai_ocr.save_pinned(db, "qwen3.5:9b")
    assert ai_ocr.choose(db)[0]["name"] == "qwen3.5:9b"
    ai_ocr.save_pinned(db, "gone:1b")
    model, warning = ai_ocr.choose(db)
    assert model["name"] == "gemma4:26b" and "gone:1b" in warning
    models[:] = [VISION[0], {**VISION[2], "name": "llava:7b", "params_b": 7.0}]
    assert ai_ocr.choose(db)[0]["name"] == "gemma4:31b"                 # no preferred: the largest
    models[:] = []
    with pytest.raises(ai_ocr.OcrNoModel):
        ai_ocr.choose(db)


def test_read_cleans_and_uses_one_turn(db, monkeypatch):
    monkeypatch.setattr(ai_ocr, "choose", lambda db, force=False: (VISION[1], None))
    answers = iter(["```\nName:  Sunil\n\n\nPhone: 98765 43210\n```", "NO_TEXT"])
    seen = []

    def ask(url, key, model, jpeg, *chat):
        seen.append((model["name"], jpeg[:2]))
        assert not ai_ocr._turn.acquire(blocking=False)                 # one OCR at a time
        return next(answers)
    monkeypatch.setattr(ai_ocr, "_ask", ask)
    got = ai_ocr.read(db, scanned_pdf(2), "scan.pdf")
    assert got.text == "Name: Sunil\nPhone: 98765 43210" and got.pages == 2 and got.model == "gemma4:26b"
    assert seen == [("gemma4:26b", b"\xff\xd8")] * 2
    assert ai_ocr._turn.acquire(blocking=False)
    ai_ocr._turn.release()


def test_ask_sends_image_and_think_off(monkeypatch):
    sent = {}

    class R:
        status_code = 200

        def json(self):
            return {"message": {"content": "hello"}}

    def post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, body=json, headers=headers)
        return R()
    monkeypatch.setattr(ai_ocr.httpx, "post", post)
    assert ai_ocr._ask("http://ai", "k", VISION[1], b"\xff\xd8jpeg") == "hello"
    assert sent["url"] == "http://ai/api/chat" and sent["body"]["think"] is False
    assert sent["body"]["messages"][1]["images"] and "DATA" in sent["body"]["messages"][0]["content"]
    assert sent["headers"] == {"Authorization": "Bearer k"}

    def down(*a, **k):
        raise ai_ocr.httpx.ConnectError("no")
    monkeypatch.setattr(ai_ocr.httpx, "post", down)
    with pytest.raises(ai_ocr.OcrUnavailable):
        ai_ocr._ask("http://ai", "", VISION[2], b"x")


# ─────────────────────────────────────────────── resumes

def test_photo_resume_is_read_in_the_background(db, _quiet, ocr, monkeypatch):
    ent, loc, hr, *_ = setup(db)
    a = db.get(Applicant, apps_svc.create(db, hr, {"name": "Unknown", "email": "x@y.com"})["applicant"]["id"])
    f, res = apps_svc.add_file(db, hr, a, "resume.jpg", image(fmt="JPEG"))
    assert res["status"] == "pending" and a.parsed["ocr_wait"] and ocr["queued"] == [(a.id, f.id)]
    assert ocr["calls"] == 0                                             # HR's upload did not wait for the model
    seen = []
    ai_fields(monkeypatch, seen, {"name": "Sunil Pawar", "phone": "+91 98765 43210", "experience_years": 4,
                                  "expected_pay": 22000, "confidence": 0.95})
    res = resume_parse.parse(db, a, f, ocr_now=True)
    assert res["status"] == "parsed" and a.name == "Sunil Pawar" and a.experience_years == 4
    assert a.parse_confidence == resume_parse.OCR_CONF_CAP                # 0.95 * 0.85 capped
    assert a.parsed["ocr"] == {"model": "gemma4:26b", "pages": 1, "seconds": 2.5}
    assert {"phone", "experience_years", "expected_pay"} <= set(a.parsed["check"])
    assert "photo" in a.parsed["note"] and "Sunil Pawar" in a.resume_text
    assert "Religion" not in seen[0] and "Date of birth" not in seen[0] and "Fanuc" in seen[0]


def test_scanned_pdf_goes_to_ocr_text_pdf_does_not(db, _quiet, ocr):
    ent, loc, hr, *_ = setup(db)
    a = db.get(Applicant, apps_svc.create(db, hr, {"name": "Ravi", "email": "r@y.com"})["applicant"]["id"])
    f, res = apps_svc.add_file(db, hr, a, "scan.pdf", scanned_pdf())
    assert res["status"] == "pending"
    assert resume_parse.parse(db, a, f, ocr_now=True)["status"] == "parsed" and ocr["calls"] == 1
    from test_recruit_bc import pdf_bytes
    f2, res = apps_svc.add_file(db, hr, a, "cv.pdf", pdf_bytes("Ravi Kumar\nWelder, 6 years of experience\nravi@x.com"))
    assert res["status"] == "parsed" and ocr["calls"] == 1 and len(ocr["queued"]) == 1


def test_model_down_waits_then_gives_up(db, _quiet, ocr):
    ent, loc, hr, *_ = setup(db)
    a = db.get(Applicant, apps_svc.create(db, hr, {"name": "Imran", "email": "i@y.com"})["applicant"]["id"])
    f, _ = apps_svc.add_file(db, hr, a, "photo.png", image())
    ocr["error"] = ai_ocr.OcrUnavailable("The AI server did not answer (ConnectError).")
    for n in range(1, resume_parse.OCR_TRIES):
        res = resume_parse.parse(db, a, f, ocr_now=True)
        assert res["status"] == "pending" and a.parsed["tries"] == n and "try again" in res["note"]
    res = resume_parse.parse(db, a, f, ocr_now=True)
    assert res["status"] == "failed" and "Read again" in res["note"]
    ocr["error"] = ai_ocr.OcrNoModel("No model on the AI server can read images.")
    res = resume_parse.parse(db, a, f, ocr_now=True)
    assert res["status"] == "failed" and "No model" in res["note"] and "by hand" in res["note"]


def test_bad_photo_and_almost_no_text(db, _quiet, ocr):
    ent, loc, hr, *_ = setup(db)
    a = db.get(Applicant, apps_svc.create(db, hr, {"name": "Amit", "email": "a@y.com"})["applicant"]["id"])
    f, _ = apps_svc.add_file(db, hr, a, "p.jpg", b"\xff\xd8\xff fake")
    ocr["error"] = ai_ocr.OcrBadFile("The file could not be opened as an image (damaged or protected).")
    assert "could not be opened" in resume_parse.parse(db, a, f, ocr_now=True)["note"]
    ocr["error"], ocr["text"] = None, "ok"
    res = resume_parse.parse(db, a, f, ocr_now=True)
    assert res["status"] == "failed" and "almost no text" in res["note"]


def test_hr_checked_fields_stay_while_ocr_runs(db, _quiet, ocr):
    ent, loc, hr, *_ = setup(db)
    a = db.get(Applicant, apps_svc.create(db, hr, {"name": "Neha", "email": "n@y.com"})["applicant"]["id"])
    apps_svc.mark_checked(db, hr, a, {"experience_years": 9})
    f, res = apps_svc.add_file(db, hr, a, "p.jpg", image(fmt="JPEG"))
    assert a.parse_status == "checked" and a.parsed["ocr_wait"]
    resume_parse.parse(db, a, f, ocr_now=True)
    assert a.parse_status == "checked" and a.experience_years == 9 and a.parsed["ocr"]


def test_retry_pending_skips_fresh_ones(db, _quiet, ocr):
    ent, loc, hr, *_ = setup(db)
    old = db.get(Applicant, apps_svc.create(db, hr, {"name": "Old", "email": "o@y.com"})["applicant"]["id"])
    new = db.get(Applicant, apps_svc.create(db, hr, {"name": "New", "email": "w@y.com"})["applicant"]["id"])
    apps_svc.add_file(db, hr, old, "p.jpg", image(fmt="JPEG"))
    apps_svc.add_file(db, hr, new, "p.jpg", image(fmt="JPEG"))
    old.parsed = {**old.parsed, "at": (datetime.utcnow() - timedelta(minutes=20)).isoformat() + "Z"}
    db.commit()
    assert resume_parse.retry_pending(db) == 1
    assert old.parse_status == "parsed" and new.parse_status == "pending" and ocr["calls"] == 1


# ─────────────────────────────────────────────── uploads and settings

def test_photo_types_accepted_everywhere():
    webp = image(fmt="WEBP")
    assert careers.check_resume("me.webp", webp) == (".webp", "image/webp")
    with pytest.raises(HTTPException):
        careers.check_resume("me.webp", b"RIFF0000AVI xxxx")
    ch.validate_resume("cv.jpg", image(fmt="JPEG"))
    ch.validate_resume("cv.png", image())
    with pytest.raises(HTTPException):
        ch.validate_resume("cv.png", b"\xff\xd8 a jpeg named png")
    with pytest.raises(HTTPException):
        ch.validate_resume("cv.gif", b"GIF89a")


def test_ai_settings_ocr_model(db, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from datetime import datetime

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.models.system_user import SystemUser
    from app.routers import ai_settings, system_settings
    from app.services import ai_model, system_root
    hr = make_employee(db, "Hr", role="admin")
    root = SystemUser(name="Root", email="root@example.test", hashed_password="x", is_active=True,
                      created_at=datetime.utcnow())
    db.add(root)
    db.commit()
    monkeypatch.setattr(ai_model, "choose", lambda db, force=False: (_ for _ in ()).throw(ai_model.AIUnavailable("off")))
    monkeypatch.setattr(ai_ocr, "vision_models", lambda db, force=False: VISION)
    api = FastAPI()
    api.include_router(ai_settings.router, prefix="/api")
    api.include_router(system_settings.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: hr
    api.dependency_overrides[system_root.current] = lambda: root
    c = TestClient(api)
    view = c.get("/api/ai/settings").json()["ocr"]
    assert view["active"] == "gemma4:26b" and view["pinned_model"] == "" and "models" not in view    # 57: HR: the state
    assert c.put("/api/ai/settings", json={"ocr_model": "qwen3.5:9b"}).status_code == 403
    view = c.get("/api/system/settings/ai").json()["ocr"]
    assert len(view["models"]) == 3
    r = c.put("/api/system/settings/ai", json={"ocr_model": "llama3.1:8b"})
    assert r.status_code == 400 and "can't read images" in r.json()["detail"]
    r = c.put("/api/system/settings/ai", json={"ocr_model": "qwen3.5:9b"})
    assert r.status_code == 200 and r.json()["ocr"]["active"] == "qwen3.5:9b"
    assert c.put("/api/system/settings/ai", json={"ocr_model": ""}).json()["ocr"]["active"] == "gemma4:26b"
