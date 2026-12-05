"""Roadmap 34 I1: field staff. Consent, on duty only, accuracy / speed filters, km, visits, who sees whom,
the audit log on trail views, retention and the mileage prefill.

    pytest tests/test_field.py -v
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.expense import ExpenseClaim, ExpenseLine
from app.models.field import FieldPlace, FieldVisit, LocationPoint
from app.models.privacy import LegalHold
from app.services import field
from test_punches import KOLKATA, SITE, WEDNESDAY, at, clock, db, make_employee, punch  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
JPG = b"\xff\xd8\xff\xe0" + b"0" * 200
NORTH_1KM = 0.009         # degrees of latitude, about 1 km


def utc(hh, mm=0, day=WEDNESDAY):
    return at(hh, mm, day).replace(tzinfo=ZoneInfo(KOLKATA)).astimezone(timezone.utc).replace(tzinfo=None)


def pt(hh, mm=0, north=0.0, acc=20, uid=None):
    return {"lat": SITE[0] + north, "lng": SITE[1], "accuracy": acc, "captured_at": utc(hh, mm).isoformat() + "Z",
            "client_uuid": uid}


def err(fn, *a, **kw):
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


@pytest.fixture
def team(db, clock, tmp_path, monkeypatch):
    monkeypatch.setattr(field, "FILES_DIR", str(tmp_path / "field"))
    clock(at(8))
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    other = make_employee(db, "Other")
    hr = make_employee(db, "Hr", role="admin")
    field.set_staff(db, hr, ravi, True, "two_wheeler")
    field.set_staff(db, hr, other, True)
    return {"boss": boss, "ravi": ravi, "other": other, "hr": hr}


def agree(db, emp):
    return field.give_consent(db, emp, field.CONSENT_VERSION, "hi", "10.0.0.1")


def on_duty_day(db, clock, emp):
    """Ravi agrees at 08:00, punches in at 09:00; the clock ends at 10:00."""
    clock(at(8))
    agree(db, emp)
    punch(db, clock, emp, "in", 9)
    clock(at(10))


def test_consent_is_required(db, clock, team):
    ravi, boss = team["ravi"], team["boss"]
    assert err(field.add_points, db, boss, [pt(9)]).status_code == 403              # not field staff
    assert err(field.add_points, db, ravi, [pt(9)]).status_code == 403              # not agreed yet
    assert err(field.give_consent, db, boss, 1, "en", None).status_code == 403
    assert err(field.give_consent, db, ravi, 99, "en", None).status_code == 422     # an old / unknown notice
    on_duty_day(db, clock, ravi)
    assert field.add_points(db, ravi, [pt(9, 30)])["kept"] == 1
    field.withdraw(db, ravi)
    assert err(field.add_points, db, ravi, [pt(9, 45)]).status_code == 403
    assert db.query(LocationPoint).count() == 1
    assert err(field.withdraw, db, ravi).status_code == 409
    agree(db, ravi)                                                                  # agrees again
    assert field.consent_ok(field.staff_row(db, ravi))
    field.set_staff(db, team["hr"], ravi, False)                                     # HR turns it off
    assert err(field.add_points, db, ravi, [pt(9, 50)]).status_code == 403


def test_no_points_before_consent_or_off_duty(db, clock, team):
    ravi = team["ravi"]
    clock(at(8, 30))
    agree(db, ravi)
    punch(db, clock, ravi, "in", 9)
    punch(db, clock, ravi, "break_start", 12)
    punch(db, clock, ravi, "break_end", 13)
    punch(db, clock, ravi, "out", 18)
    clock(at(19))
    r = field.add_points(db, ravi, [pt(8, 0), pt(8, 45), pt(9, 30), pt(12, 30), pt(13, 30, 0.001), pt(18, 30)])
    assert r["kept"] == 3                                                       # a break counts as on duty
    assert r["dropped"] == {"no_consent": 1, "off_duty": 2}
    kept = sorted(p.captured_at for p in db.query(LocationPoint))
    assert kept == [utc(9, 30), utc(12, 30), utc(13, 30)]
    assert field.on_duty(db, ravi, utc(10)) and field.on_duty(db, ravi, utc(12, 15))
    assert not field.on_duty(db, ravi, utc(18, 1))


def test_a_camera_day_counts_as_on_duty(db, clock, team):
    other = team["other"]
    db.add(AttendanceLog(employee_id=other.id, date=WEDNESDAY, login_time=at(9)))
    db.commit()
    assert not field.on_duty(db, other, utc(8, 59)) and field.on_duty(db, other, utc(11))
    log = db.query(AttendanceLog).filter_by(employee_id=other.id).one()
    log.logout_time = at(17, 30)
    db.commit()
    assert not field.on_duty(db, other, utc(17, 45))
    assert not field.on_duty(db, other, utc(9, 0, WEDNESDAY + timedelta(days=1)))   # 24 h later: not still on


def test_accuracy_speed_and_other_filters(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    r = field.add_points(db, ravi, [
        pt(9, 10, uid="a"),
        pt(9, 15, acc=150),                     # poorer than 100 m
        pt(9, 20, north=0.45),                  # 50 km in 10 minutes
        pt(9, 25, north=NORTH_1KM),             # 1 km in 15 minutes: fine
        pt(9, 10, uid="a"),                     # sent twice
        {"lat": 200, "lng": 0, "accuracy": 5},  # not a place on earth
        {**pt(9, 30), "captured_at": utc(11).isoformat() + "Z"},       # an hour ahead of the clock
        {**pt(9, 30), "captured_at": (utc(9) - timedelta(days=3)).isoformat() + "Z"},
        {"lat": SITE[0], "lng": SITE[1]},       # no accuracy
    ])
    assert r["kept"] == 2
    assert r["dropped"] == {"accuracy": 2, "speed": 1, "duplicate": 1, "invalid": 1, "future": 1, "too_old": 1}
    assert field.add_points(db, ravi, [pt(9, 10, uid="a")])["dropped"] == {"duplicate": 1}
    field.save_settings(db, {"max_accuracy_m": 200, "max_speed_kmh": 300})
    assert field.add_points(db, ravi, [pt(9, 40, north=NORTH_1KM + 0.001, acc=150)])["kept"] == 1


def test_km_skips_jitter(db):
    def p(mins, north, acc=15):
        return SimpleNamespace(captured_at=datetime(2026, 10, 14, 4) + timedelta(minutes=mins),
                               lat=SITE[0] + north, lng=SITE[1], accuracy_m=acc)
    route = [p(0, 0), p(5, NORTH_1KM), p(10, 2 * NORTH_1KM)]
    assert field.km_of(route) == pytest.approx(2.0, abs=0.01)
    still = [p(i, (i % 2) * 0.0001) for i in range(20)]                 # ~11 m back and forth
    assert field.km_of(still) == 0
    assert field.km_of(list(reversed(route))) == field.km_of(route)       # time order, not list order
    assert field.km_of([]) == 0 and field.km_of(route[:1]) == 0


def test_visits(db, clock, team):
    ravi, hr, other = team["ravi"], team["hr"], team["other"]
    shop = field.save_place(db, hr, {"name": "Sharma Traders", "address": "MG Road", "latitude": SITE[0] + 0.0005,
                                     "longitude": SITE[1], "radius_m": 100})
    assert shop.source == "hr" and shop.entity_id is None
    clock(at(8))
    agree(db, ravi)
    here = {"lat": SITE[0], "lng": SITE[1], "accuracy": 15}
    assert err(field.start_visit, db, ravi, {**here, "place_id": shop.id}).status_code == 409   # not punched in
    punch(db, clock, ravi, "in", 9)
    clock(at(10))
    assert err(field.start_visit, db, ravi, {"place_id": shop.id}).status_code == 422           # no location
    assert err(field.start_visit, db, ravi, here).status_code == 422                            # no place
    v = field.start_visit(db, ravi, {**here, "place_id": shop.id, "note": "Order follow-up", "client_uuid": "v1"},
                          ("shop.jpg", JPG))
    assert v.status == "open" and v.place_name == "Sharma Traders" and 50 < v.distance_m < 60 and v.photo_stored
    assert field.start_visit(db, ravi, {**here, "place_id": shop.id, "client_uuid": "v1"}).id == v.id   # a retry
    assert err(field.start_visit, db, ravi, {**here, "place_name": "Elsewhere"}).status_code == 409   # one at a time
    view = field.visit_view(db, v)
    assert view["at_place"] is True and view["start"] == "10:00" and view["photo"].endswith(f"/{v.id}/photo")
    assert err(field.end_visit, db, other, v, here).status_code == 403
    clock(at(10, 40))
    field.end_visit(db, ravi, v, {**here, "note": "Got the order"})
    assert v.status == "done" and v.note == "Order follow-up · Got the order"
    assert field.visit_view(db, v)["minutes"] == 40
    assert err(field.end_visit, db, ravi, v, here).status_code == 409
    assert sorted(p.source for p in db.query(LocationPoint)) == ["visit_end", "visit_start"]
    clock(at(11))
    w = field.start_visit(db, ravi, {"lat": SITE[0] + 0.02, "lng": SITE[1], "accuracy": 10, "new_place": True,
                                     "place_name": "New Customer", "address": "Ring Road"})
    spot = db.get(FieldPlace, w.place_id)
    assert spot.source == "spot" and spot.name == "New Customer" and w.distance_m == 0
    assert {p["name"] for p in field.places(db, ravi, lat=SITE[0], lng=SITE[1])} == {"Sharma Traders", "New Customer"}
    assert field.places(db, ravi, lat=SITE[0], lng=SITE[1])[0]["name"] == "Sharma Traders"      # nearest first
    assert err(field.save_place, db, hr, {"name": "X", "latitude": 1, "longitude": 1}).status_code == 422
    assert err(field.save_place, db, hr, {"name": "Shop", "latitude": 1, "longitude": 1, "radius_m": 5}).status_code == 422


def test_a_manager_sees_only_the_team(db, clock, team):
    ravi, other, boss, hr = team["ravi"], team["other"], team["boss"], team["hr"]
    for e in (ravi, other):
        on_duty_day(db, clock, e)
        field.add_points(db, e, [pt(9, 30)])
        field.start_visit(db, e, {"lat": SITE[0], "lng": SITE[1], "accuracy": 10, "place_name": f"{e.name} shop"})
    assert field.can_view(db, boss, ravi) and not field.can_view(db, boss, other)
    assert field.can_view(db, ravi, ravi) and not field.can_view(db, ravi, other)
    assert field.can_view(db, hr, other)
    seen = field.last_seen(db, boss)
    assert [r["employee"]["name"] for r in seen] == ["Ravi"]
    assert seen[0]["on_duty"] and seen[0]["last"]["time"] == "10:00" and seen[0]["open_visit"]["place"] == "Ravi shop"
    assert {r["employee"]["name"] for r in field.last_seen(db, hr)} == {"Ravi", "Other"}
    assert err(field.last_seen, db, other).status_code == 403
    start = end = WEDNESDAY
    assert [r["employee"]["name"] for r in field.visits_report(db, boss, start, end)] == ["Ravi"]
    assert len(field.visits_report(db, hr, start, end)) == 2
    assert err(field.visits_report, db, other, start, end).status_code == 403
    xlsx = field.visits_xlsx(field.visits_report(db, hr, start, end), start, end)
    assert xlsx[:2] == b"PK"


def _client(db, who):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import field as router_mod
    api = FastAPI()
    api.include_router(router_mod.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def test_each_view_of_a_trail_is_audit_logged(db, clock, team):
    ravi, other, boss = team["ravi"], team["other"], team["boss"]
    on_duty_day(db, clock, ravi)
    field.add_points(db, ravi, [pt(9, 15), pt(9, 45, NORTH_1KM)])
    who = {"u": boss}
    c = _client(db, who)
    r = c.get("/api/field/day", params={"employee_id": ravi.id, "day": WEDNESDAY.isoformat()})
    assert r.status_code == 200 and r.json()["km"] == pytest.approx(1.0, abs=0.01) and len(r.json()["points"]) == 2
    logs = db.query(AuditLog).filter_by(action="field_trail_viewed").all()
    assert len(logs) == 1 and logs[0].performed_by == boss.id and logs[0].resource_id == str(ravi.id)
    assert logs[0].details["day"] == WEDNESDAY.isoformat()
    assert c.get("/api/field/day", params={"employee_id": other.id}).status_code == 403
    c.get("/api/field/team")
    assert db.query(AuditLog).filter_by(action="field_last_seen_viewed", performed_by=boss.id).count() == 1
    who["u"] = ravi
    assert c.get("/api/field/day").status_code == 200                                  # their own day: not logged
    assert db.query(AuditLog).filter_by(action="field_trail_viewed").count() == 1


def test_retention_deletes_old_points(db, clock, team):
    ravi, other = team["ravi"], team["other"]
    now = utc(8)
    for e in (ravi, other):
        db.add(LocationPoint(employee_id=e.id, captured_at=now - timedelta(days=91), lat=SITE[0], lng=SITE[1],
                             accuracy_m=10))
        db.add(LocationPoint(employee_id=e.id, captured_at=now - timedelta(days=30), lat=SITE[0], lng=SITE[1],
                             accuracy_m=10))
    db.add(LegalHold(employee_id=other.id, reason="Dispute", active=True))
    db.add(FieldVisit(employee_id=ravi.id, place_name="Left open", day=WEDNESDAY - timedelta(days=2), status="open",
                      started_at=now - timedelta(days=2)))
    db.commit()
    assert field.purge(db) == {"points_deleted": 1, "visits_not_ended": 1}               # Other is on a legal hold
    assert db.query(LocationPoint).filter_by(employee_id=ravi.id).count() == 1
    assert db.query(LocationPoint).filter_by(employee_id=other.id).count() == 2
    field.save_settings(db, {"keep_days": 7})
    assert field.purge(db)["points_deleted"] == 1
    assert db.query(FieldVisit).one().status == "not_ended"


def test_the_days_km_prefill_a_mileage_line(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    field.add_points(db, ravi, [pt(9, 10), pt(9, 25, NORTH_1KM), pt(9, 40, 2 * NORTH_1KM)])
    field.start_visit(db, ravi, {"lat": SITE[0] + 2 * NORTH_1KM, "lng": SITE[1], "accuracy": 10,
                                 "place_name": "Kumar Motors"})
    m = field.mileage(db, ravi, WEDNESDAY)
    assert m["km"] == pytest.approx(2.0, abs=0.05) and m["claimed_km"] == 0 and m["suggest_km"] == m["km"]
    assert m["vehicle"] == "two_wheeler" and m["places"] == ["Kumar Motors"] and m["rates"]["two_wheeler"] > 0
    claim, line = field.claim_mileage(db, ravi, WEDNESDAY, 2.5, "car")                  # the person may change it
    assert claim.status == "draft" and claim.title == "Field travel, October 2026"
    assert line.category == "mileage" and line.km == 2.5 and line.vehicle == "car"
    assert "Kumar Motors" in line.description and f"GPS trail {m['km']} km" in line.description
    after = field.mileage(db, ravi, WEDNESDAY)
    assert after["claimed_km"] == 2.5 and after["suggest_km"] == 0 and after["vehicle"] == "car"
    claim2, _ = field.claim_mileage(db, ravi, WEDNESDAY, 1, None)                       # same draft claim
    assert claim2.id == claim.id and db.query(ExpenseLine).count() == 2
    assert err(field.claim_mileage, db, team["boss"], WEDNESDAY, 1, None).status_code == 403
    assert db.query(ExpenseClaim).count() == 1


def test_settings_are_checked(db, team):
    for bad in ({"interval_min": 1}, {"interval_min": 6}, {"keep_days": 3}, {"tile_url": "http://x/{z}/{x}/{y}"},
                {"tile_url": "https://tiles.example.com/map.png"}, {"max_speed_kmh": "fast"}):
        assert err(field.save_settings, db, bad).status_code == 422
    s = field.save_settings(db, {"interval_min": 5, "keep_days": 30,
                                 "tile_url": "https://tiles.example.com/{z}/{x}/{y}.png"})
    assert field.settings(db)["interval_min"] == 5 and s["keep_days"] == 30
    assert field.save_settings(db, {"tile_url": ""})["tile_url"] == field.OSM_TILES


def test_routes(db, clock, team):
    ravi, hr = team["ravi"], team["hr"]
    who = {"u": ravi}
    c = _client(db, who)
    me = c.get("/api/field/me").json()
    assert me["enabled"] and not me["consent"] and me["settings"]["interval_min"] == 3
    assert c.post("/api/field/points", json={"points": [pt(9)]}).status_code == 403
    assert c.post("/api/field/consent", json={"version": field.CONSENT_VERSION, "lang": "ta"}).status_code == 200
    assert db.query(AuditLog).filter_by(action="field_consent_given", performed_by=ravi.id).count() == 1
    punch(db, clock, ravi, "in", 9)
    clock(at(10))
    r = c.post("/api/field/points", json={"points": [pt(9, 30), pt(9, 40, acc=500)]}).json()
    assert r == {"kept": 1, "dropped": {"accuracy": 1}}
    r = c.post("/api/field/visits/start", data={"lat": str(SITE[0]), "lng": str(SITE[1]), "accuracy": "12",
                                                "place_name": "Depot", "note": "Stock check"},
               files={"photo": ("p.jpg", JPG, "image/jpeg")})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    assert c.get(f"/api/field/visits/{vid}/photo").content == JPG
    assert c.get("/api/field/me").json()["open_visit"]["place"] == "Depot"
    assert c.post(f"/api/field/visits/{vid}/end", data={"note": "Done"}).json()["status"] == "done"
    assert c.get("/api/field/mileage", params={"day": WEDNESDAY.isoformat()}).json()["day"] == WEDNESDAY.isoformat()
    assert c.get("/api/field/staff").status_code == 403 and c.put("/api/field/settings", json={}).status_code == 403
    assert c.post("/api/field/places", json={"name": "Hub", "latitude": 17.5, "longitude": 78.4}).status_code == 403
    who["u"] = hr
    assert c.post("/api/field/places", json={"name": "Hub", "latitude": 17.5, "longitude": 78.4}).status_code == 201
    assert {s["employee"]["name"] for s in c.get("/api/field/staff").json()} == {"Ravi", "Other"}
    assert c.put(f"/api/field/staff/{team['boss'].id}", json={"enabled": True}).json()["enabled"] is True
    assert c.put("/api/field/settings", json={"interval_min": 2}).json()["interval_min"] == 2
    x = c.get("/api/field/visits.xlsx", params={"start": WEDNESDAY.isoformat(), "end": WEDNESDAY.isoformat()})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert c.get(f"/api/field/visits/{vid}/photo").status_code == 200
    assert db.query(AuditLog).filter_by(action="field_visit_photo_viewed", performed_by=hr.id).count() == 1
    who["u"] = ravi
    assert c.post("/api/field/consent/withdraw").json() == {"consent": False}
    assert c.post("/api/field/points", json={"points": [pt(9, 50)]}).status_code == 403
