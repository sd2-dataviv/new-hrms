"""§75 (§66 phase 9): the outside LMS. The root's connector (checked before saving, the key never shown or sent to
another server), the sync (catalogue changes, completions with their source, duplicates, pages, saved progress,
retries with the cursor kept), matching people and mapped courses, unmatched completions kept and applied later,
an old completion never passing a renewal, the outside course passed only by the LMS, file import, group HR only.
A fake LMS behind httpx.MockTransport: no network.

    pytest tests/test_lms_p9.py -v
"""
import json
from datetime import date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.models.audit_log import AuditLog
from app.models.learning import CourseAssignment
from app.models.lms import LmsCompletion, LmsCourse, LmsSyncRun
from app.models.notification import Notification
from app.services import learning, learning_nudges as nudges, lms, lms_files, lms_rest
from app.services.central_settings import Actor
from test_learning import course, emp, hr  # noqa: F401  (fixture)
from test_org_scope import org  # noqa: F401  (fixture)
from test_punches import db  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit
TODAY = date.today()
BASE = "https://lms.example.org"
KEY = "sv-key-0000-1234"
CFG = {"mode": "rest", "name": "SV University", "base_url": BASE, "auth": "bearer", "match_by": "email"}


class FakeLms:
    def __init__(self):
        self.courses, self.completions, self.page, self.down, self.other_host = [], [], 50, False, None
        self.calls = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.down:
            raise httpx.ConnectError("refused")
        if request.headers.get("authorization") != f"Bearer {KEY}":
            return httpx.Response(401)
        kind = request.url.path.rsplit("/", 1)[-1]
        items = {"courses": self.courses, "completions": self.completions}.get(kind)
        if items is None:
            return httpx.Response(404)
        page = int(request.url.params.get("page", 1))
        body = {"data": items[(page - 1) * self.page: page * self.page]}
        if page * self.page < len(items):
            host = f"https://{self.other_host}" if self.other_host else ""
            body["next"] = f"{host}/api/{kind}?page={page + 1}"
        return httpx.Response(200, json=body)


@pytest.fixture
def fake(monkeypatch):
    f = FakeLms()
    monkeypatch.setattr(lms_rest, "client_factory",
                        lambda: httpx.Client(transport=httpx.MockTransport(f.handler), follow_redirects=False))
    monkeypatch.setattr(lms_rest, "resolve", lambda host, port: [(2, 1, 6, "", ("93.184.216.34", port))])
    return f


def connect(db, hr, fake, **kw):
    fake.courses = fake.courses or [{"id": "C0", "title": "Welcome"}]
    return lms.save(db, Actor(hr), {**CFG, **kw}, KEY)


def c_item(ext, title, url=None, **kw):
    return {"id": ext, "title": title, "url": url or f"{BASE}/course/{ext}", "duration_minutes": 30, **kw}


def done(cid, user, course_ext, days_ago=1, **kw):
    at = (datetime.utcnow() - timedelta(days=days_ago)).replace(microsecond=0).isoformat() + "Z"
    return {"id": cid, "user_email": user, "course_id": course_ext, "completed_at": at, "score": 90,
            "status": "completed", **kw}


def mapped(db, hr, fake, ext="C1", title="POSH Basics"):
    fake.courses = [c_item(ext, title)]
    lms.run_sync(db)
    lc = db.query(LmsCourse).filter_by(external_id=ext).one()
    out = lms.map_course(db, hr, lc, create={"category": "posh"})
    return lc, db.get(learning.Course, out["course_id"])


# ─────────────────────────────────────────────── the root's connector

def test_the_connector_is_checked_before_saving_and_the_key_is_never_shown(db, hr, fake):
    fake.courses = [c_item("C1", "POSH")]
    fake.down = True
    with pytest.raises(AppError) as err:
        lms.save(db, Actor(hr), CFG, KEY)
    assert err.value.status_code == 400 and "Nothing was saved." in err.value.detail
    assert lms.config(db)["mode"] == "off"
    fake.down = False
    view = lms.save(db, Actor(hr), CFG, KEY)
    assert view["mode"] == "rest" and view["secret_set"] and view["secret_hint"] == "…1234"
    assert KEY not in json.dumps(view) and "secret_enc" not in view
    assert KEY not in json.dumps([a.details for a in db.query(AuditLog).all()], default=str)
    assert lms.check(db, Actor(hr), CFG, None)["ok"] is True                     # the saved key, same server
    with pytest.raises(AppError) as err:
        lms.save(db, Actor(hr), {**CFG, "base_url": "https://other.example.org"}, None)
    assert err.value.status_code == 422                                          # a saved key never goes elsewhere
    with pytest.raises(AppError):
        lms.save(db, Actor(hr), {**CFG, "base_url": "http://169.254.169.254"}, KEY)
    assert lms.save(db, Actor(hr), {"mode": "file", "name": "SV University"}, None)["mode"] == "file"


def test_hr_sees_the_state_without_the_address_or_key(db, hr, fake):
    connect(db, hr, fake)
    fake.down = True
    lms.run_sync(db)
    view = lms.hr_view(db, hr)
    assert view["fails"] == 1 and view["last_error"] and view["group_hr"] is True
    assert BASE not in json.dumps(view) and KEY not in json.dumps(view)


# ─────────────────────────────────────────────── the catalogue

def test_the_catalogue_flags_new_changed_and_gone_courses(db, hr, fake):
    connect(db, hr, fake)
    fake.courses = [c_item("C1", "POSH Basics"), c_item("C2", "Fire Safety")]
    run = lms.run_sync(db)
    assert run.ok and run.counts["courses_new"] == 2
    lc1 = db.query(LmsCourse).filter_by(external_id="C1").one()
    c1 = db.get(learning.Course, lms.map_course(db, hr, lc1, create={"category": "posh"})["course_id"])
    assert c1.mandatory is True and [it.url for it in c1.items] == [f"{BASE}/course/C1"]
    fake.courses = [c_item("C1", "POSH Basics 2027", url=f"{BASE}/course/C1-v2"), c_item("C3", "First Aid")]
    run = lms.run_sync(db)
    assert run.counts["courses_new"] == 1 and run.counts["courses_gone"] == 1
    db.refresh(lc1)
    assert [it.url for it in db.get(learning.Course, c1.id).items] == [f"{BASE}/course/C1-v2"]   # same host: followed
    assert lc1.changed == {"title": {"from": "POSH Basics", "to": "POSH Basics 2027"}}
    assert db.query(LmsCourse).filter_by(external_id="C2").one().active is False
    fake.courses = [c_item("C1", "POSH Basics 2027", url="https://evil.example.net/c1"), c_item("C3", "First Aid")]
    lms.run_sync(db)
    db.refresh(lc1)
    assert lc1.changed["url"]["to"] == "https://evil.example.net/c1"
    assert lms.course_link(db, c1.id)["url"] == f"{BASE}/course/C1-v2"            # waits for HR
    lms.apply_change(db, hr, lc1, "url")
    lms.apply_change(db, hr, lc1, "title")
    assert lms.course_link(db, c1.id)["url"] == "https://evil.example.net/c1"
    assert db.get(learning.Course, c1.id).title == "POSH Basics 2027" and db.get(LmsCourse, lc1.id).changed == {}


# ─────────────────────────────────────────────── completions

def test_completions_apply_with_their_source_and_unmatched_ones_wait(db, hr, fake):
    connect(db, hr, fake)
    lc, c = mapped(db, hr, fake)
    ravi = emp(db, "Ravi")
    learning.assign(db, hr, c, [ravi.id], TODAY + timedelta(days=5))
    fake.courses.append(c_item("C9", "Excel"))
    fake.completions = [done("X1", "ravi@example.test", "C1"), done("X2", "nobody@example.test", "C1"),
                        done("X3", "ravi@example.test", "C9")]
    run = lms.run_sync(db)
    assert run.ok and run.counts["applied"] == 1 and run.counts["unmatched"] == 2
    a = db.query(CourseAssignment).filter_by(employee_id=ravi.id, course_id=c.id).one()
    assert (a.status, a.completed_via, a.score) == ("passed", "lms", 90)
    x1 = db.query(LmsCompletion).filter_by(external_key="X1").one()
    assert (x1.status, x1.source, x1.assignment_id) == ("applied", "api", a.id)
    assert db.query(LmsCompletion).filter_by(external_key="X2").one().status == "no_person"
    assert db.query(LmsCompletion).filter_by(external_key="X3").one().status == "not_mapped"
    lc9 = db.query(LmsCourse).filter_by(external_id="C9").one()
    assert lms.map_course(db, hr, lc9, create={"category": "skill"})["applied"] == 1   # waiting one applied
    b = db.query(CourseAssignment).filter_by(employee_id=ravi.id, course_id=lc9.course_id).one()
    assert (b.source, b.status, b.completed_via) == ("lms", "passed", "lms")
    assert [x["status"] for x in lms.completions_view(db, "unmatched")] == ["no_person"]


def test_duplicates_are_dropped_and_two_pages_are_read(db, hr, fake):
    connect(db, hr, fake)
    lc, c = mapped(db, hr, fake)
    people = [emp(db, f"P{i}") for i in range(3)]
    fake.page = 2
    fake.completions = [done(f"K{i}", f"p{i}@example.test", "C1") for i in range(3)] + [done("K0", "p0@example.test",
                                                                                              "C1")]
    run = lms.run_sync(db)
    assert run.ok and run.counts["applied"] == 3 and run.counts["duplicates"] == 1 and run.pages >= 3
    assert lms.run_sync(db).counts.get("applied", 0) == 0                        # read again: nothing new
    assert db.query(CourseAssignment).filter_by(course_id=c.id, status="passed").count() == len(people)


def test_a_next_link_to_another_server_stops_the_read(db, hr, fake):
    connect(db, hr, fake)
    mapped(db, hr, fake)
    emp(db, "Q0")
    fake.page, fake.other_host = 1, "steal.example.net"
    fake.completions = [done("N1", "q0@example.test", "C1"), done("N2", "q0@example.test", "C1", days_ago=2)]
    cursor = lms.state(db).get("cursor")
    run = lms.run_sync(db)
    assert run.ok is False and "another server" in run.error
    assert lms.state(db).get("cursor") == cursor
    assert not any(c.url.host == "steal.example.net" for c in fake.calls)


def test_when_the_lms_is_down_the_sync_retries_and_keeps_the_cursor(db, hr, fake):
    connect(db, hr, fake)
    assert lms.run_sync(db).ok
    st = lms.state(db)
    good, cursor = st["last_ok_at"], st["cursor"]
    fake.down = True
    t0 = datetime.utcnow()
    assert lms.run_sync(db).ok is False
    st = lms.state(db)
    assert st["fails"] == 1 and st["cursor"] == cursor and st["last_ok_at"] == good
    nxt = lms_rest.when(st["next_try_at"])
    assert timedelta(minutes=14) < nxt - t0 < timedelta(minutes=16)
    assert lms.due(db, t0 + timedelta(minutes=5)) is False and lms.due(db, t0 + timedelta(minutes=16)) is True
    lms.run_sync(db)
    assert timedelta(minutes=29) < lms_rest.when(lms.state(db)["next_try_at"]) - t0 < timedelta(minutes=31)
    fake.down = False
    assert lms.run_sync(db).ok and lms.state(db)["fails"] == 0


def test_a_long_read_saves_its_place_and_the_next_run_finishes(db, hr, fake, monkeypatch):
    connect(db, hr, fake)
    lms.run_sync(db)
    mapped(db, hr, fake)
    for i in range(2):
        emp(db, f"R{i}")
    monkeypatch.setattr(lms, "PAGES_PER_RUN", 1)
    fake.page = 1
    fake.completions = [done("L1", "r0@example.test", "C1"), done("L2", "r1@example.test", "C1")]
    cursor = lms.state(db).get("cursor")
    run = lms.run_sync(db)
    assert run.ok and lms.state(db)["resume"]["pos"] == {"url": f"{BASE}/api/completions?page=2"}
    assert lms.state(db).get("cursor") == cursor and lms.due(db) is True
    run = lms.run_sync(db)
    assert run.ok and "resume" not in lms.state(db) and lms.state(db)["cursor"] != cursor
    assert db.query(LmsCompletion).filter_by(status="applied").count() == 2


def test_an_old_completion_never_passes_a_renewal_and_old_news_says_nothing(db, hr, fake):
    connect(db, hr, fake)
    lc, c = mapped(db, hr, fake)
    c.validity_months = 1
    db.commit()
    sara = emp(db, "Sara")
    fake.completions = [done("V1", "sara@example.test", "C1", days_ago=20)]
    before = db.query(Notification).filter_by(employee_id=sara.id).count()
    lms.run_sync(db)
    first = db.query(CourseAssignment).filter_by(employee_id=sara.id, course_id=c.id).one()
    assert first.status == "passed" and first.source == "lms"
    assert db.query(Notification).filter_by(employee_id=sara.id).count() == before   # 20 days old: no "passed"
    learning.run_daily(db, first.valid_until - timedelta(days=5))
    renewal = db.query(CourseAssignment).filter_by(renewal_of_id=first.id).one()
    fake.completions.append({**fake.completions[0], "id": "V1-again"})          # the same day sent again
    lms.run_sync(db)
    assert db.query(LmsCompletion).filter_by(external_key="V1-again").one().status == "already_passed"
    assert db.get(CourseAssignment, renewal.id).status == "assigned"
    fake.completions.append(done("V2", "sara@example.test", "C1", days_ago=0))
    lms.run_sync(db)
    assert db.get(CourseAssignment, renewal.id).status == "passed"


# ─────────────────────────────────────────────── L1: the outside course

def test_an_lms_course_is_not_passed_by_opening_its_link_and_keeps_its_reminders(db, hr, fake):
    connect(db, hr, fake)
    fake.courses = [c_item("T1", "Text only")]
    lms.run_sync(db)
    plain = course(db, hr, title="Text course", items=[{"kind": "text", "body": "Read this first."}])
    lms.map_course(db, hr, db.query(LmsCourse).filter_by(external_id="T1").one(), course_id=plain.id)
    assert [it.kind for it in db.get(learning.Course, plain.id).items] == ["text", "link"]   # the link added
    e = emp(db, "Opener")
    learning.assign(db, hr, plain, [e.id], TODAY)
    a = db.query(CourseAssignment).filter_by(employee_id=e.id).one()
    for it in db.get(learning.Course, plain.id).items:
        out = learning.mark_seen(db, e, a, it.id)
    assert out["passed"] is False and db.get(CourseAssignment, a.id).status == "in_progress"
    assert nudges.run(db, TODAY)["reminders"] == 1                                # not waiting for HR: reminded
    row = learning.player(db, e, db.get(CourseAssignment, a.id))
    assert row["lms"]["name"] == "SV University" and row["hr_marks"] is True


def test_pick_a_person_needs_a_note(db, hr, fake):
    connect(db, hr, fake)
    lc, c = mapped(db, hr, fake)
    worker = emp(db, "Worker")
    fake.completions = [done("P1", "old.address@example.test", "C1")]
    lms.run_sync(db)
    row = db.query(LmsCompletion).filter_by(external_key="P1").one()
    with pytest.raises(AppError) as err:
        lms.apply_one(db, hr, row, worker.id, "")
    assert err.value.status_code == 422
    out = lms.apply_one(db, hr, row, worker.id, "Their old e-mail in the LMS")
    assert out["status"] == "applied" and out["employee_id"] == worker.id
    audit = db.query(AuditLog).filter_by(action="lms_completion_applied").one()
    assert audit.details["note"] == "Their old e-mail in the LMS"
    with pytest.raises(AppError):
        lms.apply_one(db, hr, row, None, None)                                    # applied already


# ─────────────────────────────────────────────── file import

def _sheet(rows, kind="completions"):
    cols = lms_files.COLUMNS[kind]
    lines = [",".join(c["label"] for c in cols)] + [",".join(str(r.get(c["key"], "")) for c in cols) for r in rows]
    return ("\n".join(lines) + "\n").encode()


def test_file_import_checks_first_then_imports_with_a_note(db, hr, fake):
    connect(db, hr, fake, mode="file")
    fake.courses = [c_item("F1", "Forklift")]
    data = _sheet([{"course_id": "F1", "title": "Forklift", "link": f"{BASE}/course/F1", "minutes": 45}], "catalogue")
    assert lms_files.check(db, "catalogue", "cat.csv", data)["counts"] == {"new": 1}
    lms_files.import_file(db, hr, "catalogue", "cat.csv", data, "LMS catalogue export")
    lc = db.query(LmsCourse).filter_by(external_id="F1").one()
    lms.map_course(db, hr, lc, create={"category": "skill"})
    emp(db, "Fileguy")
    rows = [{"user": "fileguy@example.test", "course_id": "F1", "completed_on": (TODAY - timedelta(days=2)).isoformat(),
             "score": 80}, {"user": "ghost@example.test", "course_title": "Forklift", "completed_on": TODAY.isoformat()},
            {"user": "fileguy@example.test", "course_id": "F1", "completed_on": "someday"}]
    chk = lms_files.check(db, "completions", "done.csv", _sheet(rows))
    assert chk["counts"] == {"applied": 1, "no_person": 1, "error": 1}
    assert db.query(LmsCompletion).count() == 0                                   # a dry run
    with pytest.raises(AppError) as err:
        lms_files.import_file(db, hr, "completions", "done.csv", _sheet(rows), "")
    assert err.value.status_code == 422
    out = lms_files.import_file(db, hr, "completions", "done.csv", _sheet(rows), "LMS export of 20 December")
    assert out["counts"]["applied"] == 1 and out["counts"]["errors"] == 1 and len(out["sha256"]) == 64
    row = db.query(LmsCompletion).filter_by(status="applied").one()
    assert row.source == "file"
    run = db.get(LmsSyncRun, out["run_id"])
    assert run.trigger == "file" and run.note == "LMS export of 20 December" and run.file_sha256 == out["sha256"]
    last = db.query(AuditLog).filter_by(action="lms_file_imported").order_by(AuditLog.id.desc()).first()
    assert last.details["sha256"] == out["sha256"] and last.details["note"] == "LMS export of 20 December"
    assert lms_files.template("completions")[:2] == b"PK"


def test_since_uses_an_overlap_and_a_daily_reread():
    now = datetime(2026, 12, 25, 10)
    base = {"first_sync_from": "2026-10-01", "completions": {**lms.DEFAULTS["completions"]}}
    assert lms._since(base, {}, now) == (datetime(2026, 10, 1), False)
    st = {"cursor": "2026-12-25T06:00:00Z"}
    assert lms._since(base, st, now) == (datetime(2026, 12, 25, 5), False)
    plain = {**base, "completions": {**base["completions"], "since_is_updated": False}}
    since, reread = lms._since(plain, st, now)
    assert reread and since == now - timedelta(days=30)
    assert lms._since(plain, {**st, "last_reread_on": "2026-12-25"}, now) == (datetime(2026, 12, 23, 6), False)


# ─────────────────────────────────────────────── routes

def test_scoped_hr_cannot_sync_map_or_import_and_the_root_routes(org, monkeypatch):  # noqa: F811
    from app.core.dependencies import get_current_user
    from app.models.system_user import SystemUser
    from app.routers import learning_nudges as routes
    from app.routers import system_lms
    from app.services import system_root
    from test_file_links_48 import _api
    db = org.db
    api = _api(db, routes.router, system_lms.router)
    api.dependency_overrides[get_current_user] = lambda: org.uae_hr
    assert TestClient(api).post("/api/learning/admin/lms/sync").status_code == 403
    r = TestClient(api).post("/api/learning/admin/lms/import?kind=completions",
                             files={"file": ("a.csv", b"Person\n", "text/csv")}, data={"note": "x x x"})
    assert r.status_code == 403
    assert TestClient(api).get("/api/learning/admin/lms").json()["group_hr"] is False
    assert TestClient(api).get("/api/system/settings/lms").status_code in (401, 403)
    root = SystemUser(name="Root", email="root@x.test", hashed_password="x")
    db.add(root)
    db.commit()
    api.dependency_overrides[system_root.current] = lambda: root
    got = TestClient(api).get("/api/system/settings/lms").json()
    assert got["mode"] == "off" and "secret_enc" not in got
    api.dependency_overrides[get_current_user] = lambda: org.group
    r = TestClient(api).post("/api/learning/admin/lms/sync")
    assert r.status_code == 409 and r.json()["code"] == "lms_not_set_up"
