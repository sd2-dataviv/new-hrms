"""Roadmap 35 C: alerts, the phone's tracking key, the live map, km per day, work areas, replay stops."""
import pytest
from fastapi import HTTPException

from app.models.field import FieldAlert, FieldDay, FieldPlace, FieldStaff
from app.models.notification import Notification
from app.services import field, field_live as fl

from test_field import NORTH_1KM, agree, on_duty_day, pt, team  # noqa: F401
from test_punches import SITE, at, clock, db, make_employee, punch  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def kinds(db, emp):
    return [a.kind for a in db.query(FieldAlert).filter_by(employee_id=emp.id).order_by(FieldAlert.at, FieldAlert.id)]


def send(db, clock, emp, *points, now=None):
    clock(at(*now)) if now else None
    return field.add_points(db, emp, list(points))


def test_consent_v2_is_asked_again(db, clock, team):
    ravi = team["ravi"]
    row = field.staff_row(db, ravi)
    row.consent_version, row.consent_at = 1, field._now()
    db.commit()
    assert not field.consent_ok(row)                              # agreed to v1 only: asked again
    with pytest.raises(HTTPException):
        field.add_points(db, ravi, [pt(8, 30)])
    agree(db, ravi)
    assert field.consent_ok(field.staff_row(db, ravi))


def test_arrived_and_left_a_place(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    shop = FieldPlace(name="Shop", latitude=SITE[0] + NORTH_1KM, longitude=SITE[1], radius_m=150)
    db.add(shop)
    db.commit()
    send(db, clock, ravi, pt(9, 10), pt(9, 15, NORTH_1KM), now=(9, 16))
    assert "arrived" not in kinds(db, ravi)                         # one point inside is not enough
    send(db, clock, ravi, pt(9, 20, NORTH_1KM + 0.0002), now=(9, 21))
    assert kinds(db, ravi) == ["arrived"]
    a = db.query(FieldAlert).filter_by(kind="arrived").one()
    assert a.place_name == "Shop" and a.ended_at is None
    send(db, clock, ravi, pt(9, 25, NORTH_1KM + 0.0001), now=(9, 26))
    assert kinds(db, ravi) == ["arrived"]                           # still there: nothing new
    send(db, clock, ravi, pt(9, 40), pt(9, 45, 0.0003), now=(9, 46))
    assert kinds(db, ravi) == ["arrived", "left"]
    assert db.query(Notification).filter_by(employee_id=team["boss"].id).count() == 0   # not sent to the manager


def test_out_of_the_work_area_once_per_stretch(db, clock, team):
    ravi, hr = team["ravi"], team["hr"]
    on_duty_day(db, clock, ravi)
    z = fl.save_zone(db, hr, {"name": "Hyderabad west", "latitude": SITE[0], "longitude": SITE[1], "radius_m": 2000})
    assert fl.set_zone(db, [ravi.id], z.id) == 1
    send(db, clock, ravi, pt(9, 10), now=(9, 11))
    assert kinds(db, ravi) == []
    send(db, clock, ravi, pt(9, 20, 5 * NORTH_1KM), pt(9, 25, 5.2 * NORTH_1KM), now=(9, 26))
    assert kinds(db, ravi) == ["out_of_area"]                       # once, not each point
    note = db.query(Notification).filter_by(employee_id=team["boss"].id).one()
    assert "out of the work area" in note.title and note.link == "/field/team?tab=alerts"
    send(db, clock, ravi, pt(9, 35, 0.001), now=(9, 36))
    a = db.query(FieldAlert).filter_by(kind="out_of_area").one()
    assert a.ended_at is not None and a.minutes == 15
    with pytest.raises(HTTPException):
        fl.save_zone(db, hr, {"name": "", "latitude": 0, "longitude": 0, "radius_m": 5})


def test_stopped_long_not_at_a_place(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    s = field.save_settings(db, {"long_stop_min": 30})
    assert s["long_stop_min"] == 30
    send(db, clock, ravi, *[pt(9, m, 0.0002 * (m % 2)) for m in range(5, 35, 5)], now=(9, 36))
    assert kinds(db, ravi) == []                                     # 25 minutes
    send(db, clock, ravi, pt(9, 40, 0.0001), now=(9, 41))
    assert kinds(db, ravi) == ["long_stop"]
    send(db, clock, ravi, pt(9, 50, 0.0001), now=(9, 51))
    assert kinds(db, ravi) == ["long_stop"]
    send(db, clock, ravi, pt(10, 0, NORTH_1KM), now=(10, 1))
    assert db.query(FieldAlert).filter_by(kind="long_stop").one().ended_at is not None


def test_no_location_on_duty_and_ended_by_a_point(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    send(db, clock, ravi, pt(9, 5), now=(9, 6))
    clock(at(9, 20))
    assert fl.check_no_location(db)["no_location"] == 0
    clock(at(9, 30))
    assert fl.check_no_location(db)["no_location"] == 1
    assert fl.check_no_location(db)["no_location"] == 0              # once
    send(db, clock, ravi, pt(9, 40, 0.0001), now=(9, 41))
    a = db.query(FieldAlert).filter_by(kind="no_location").one()
    assert a.ended_at is not None and a.minutes == 35
    day = db.query(FieldDay).filter_by(employee_id=ravi.id).one()
    assert day.points == 2 and day.no_location_min == 35


def test_no_location_from_the_punch_in_and_off_duty_ends_it(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)                                     # in at 09:00, no point at all
    clock(at(9, 25))
    assert fl.check_no_location(db)["no_location"] == 1
    from test_field import utc
    assert db.query(FieldAlert).filter_by(kind="no_location").one().at == utc(9)    # since the punch-in
    punch(db, clock, ravi, "out", 11)
    assert fl.check_no_location(db)["ended"] == 1


def test_a_fake_location_is_kept_and_raised(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    out = send(db, clock, ravi, {**pt(9, 10), "mock": True, "provider": "gps"},
               {**pt(9, 15), "mock": True}, now=(9, 16))
    assert out["kept"] == 2 and kinds(db, ravi) == ["mock"]
    assert db.query(FieldDay).filter_by(employee_id=ravi.id).one().mock_points == 2


def test_the_tracking_key(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    k = fl.start_tracking(db, ravi)
    row = field.staff_row(db, ravi)
    assert row.track_key_hash != k["key"] and len(row.track_key_hash) == 64   # only the hash is kept
    out = fl.background_points(db, k["key"], [pt(9, 50)])
    assert out["kept"] == 1 and out["on_duty"] is True
    from app.models.field import LocationPoint
    assert db.query(LocationPoint).one().source == "background"
    with pytest.raises(HTTPException) as e:
        fl.background_points(db, "wrong", [pt(9, 55)])
    assert e.value.status_code == 401
    out = fl.background_points(db, k["key"], [], stopped=True)       # Stop on the phone, on duty
    assert out["on_duty"] is False and "stopped" in kinds(db, ravi)
    with pytest.raises(HTTPException):
        fl.background_points(db, k["key"], [pt(9, 58)])               # the key is gone
    k2 = fl.start_tracking(db, ravi)
    punch(db, clock, ravi, "out", 10, 30)
    out = fl.background_points(db, k2["key"], [])
    assert out["on_duty"] is False and field.staff_row(db, ravi).track_key_hash is None   # punch-out ends it
    clock(at(10, 40))
    with pytest.raises(HTTPException) as e:
        fl.start_tracking(db, ravi)
    assert e.value.status_code == 409                                  # off duty


def test_the_key_expires_and_withdrawing_clears_it(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    k = fl.start_tracking(db, ravi)
    field.withdraw(db, ravi)
    with pytest.raises(HTTPException):
        fl.background_points(db, k["key"], [])
    agree(db, ravi)
    k = fl.start_tracking(db, ravi)
    row = db.query(FieldStaff).filter_by(employee_id=ravi.id).one()
    row.track_key_until = field._now().replace(year=2020)
    db.commit()
    with pytest.raises(HTTPException):
        fl.background_points(db, k["key"], [])


def test_live_map_states(db, clock, team):
    ravi, other, boss, hr = team["ravi"], team["other"], team["boss"], team["hr"]
    on_duty_day(db, clock, ravi)
    agree(db, other)
    send(db, clock, ravi, pt(9, 50), now=(9, 51))
    clock(at(9, 55))
    m = fl.live(db, hr)
    by = {p["name"]: p for p in m["people"]}
    assert by["Ravi"]["state"] == "now" and by["Ravi"]["last"]["time"] == "09:50"
    assert by["Other"]["state"] == "off" and m["counts"]["off"] == 1
    clock(at(10, 15))
    assert {p["name"]: p["state"] for p in fl.live(db, hr)["people"]}["Ravi"] == "recent"
    clock(at(10, 30))
    assert {p["name"]: p["state"] for p in fl.live(db, hr)["people"]}["Ravi"] == "stale"
    assert [p["name"] for p in fl.live(db, boss)["people"]] == ["Ravi"]      # a manager: the team only
    with pytest.raises(HTTPException):
        fl.live(db, ravi)


def test_alerts_list_and_seen(db, clock, team):
    ravi, boss, other = team["ravi"], team["boss"], team["other"]
    on_duty_day(db, clock, ravi)
    send(db, clock, ravi, {**pt(9, 10), "mock": True}, now=(9, 11))
    rows = fl.alerts(db, boss, unseen=True)
    assert [r["kind"] for r in rows] == ["mock"] and rows[0]["employee"]["name"] == "Ravi"
    fl.mark_seen(db, boss, rows[0]["id"])
    assert fl.alerts(db, boss, unseen=True) == []
    with pytest.raises(HTTPException):
        fl.mark_seen(db, ravi, rows[0]["id"])                        # not their own
    with pytest.raises(HTTPException):
        fl.alerts(db, other)


def test_replay_stops_and_day_view(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    send(db, clock, ravi, pt(9, 5), pt(9, 10, 0.0001), pt(9, 20, 0.0002), pt(9, 30, NORTH_1KM), now=(9, 31))
    v = field.day_view(db, ravi, at(9).date())
    assert v["stops"][0]["start"] == "09:05" and v["stops"][0]["minutes"] == 15
    assert v["points"][0]["at"].endswith("Z") and v["points"][0]["mock"] is False
    assert isinstance(v["alerts"], list)


def test_nightly_days(db, clock, team):
    ravi = team["ravi"]
    on_duty_day(db, clock, ravi)
    send(db, clock, ravi, pt(9, 5), pt(9, 30, NORTH_1KM), now=(9, 31))
    db.query(FieldDay).delete()
    db.commit()
    clock(at(1).replace(day=at(1).day + 1))
    assert fl.nightly_days(db) >= 1
    assert db.query(FieldDay).filter_by(employee_id=ravi.id, day=at(9).date()).one().km == pytest.approx(1.0, abs=0.05)


def test_routes(db, clock, team):
    from test_field import _client
    ravi, hr = team["ravi"], team["hr"]
    on_duty_day(db, clock, ravi)
    who = {"u": ravi}
    c = _client(db, who)
    k = c.post("/api/field/tracking/start").json()
    assert k["key"] and k["interval_min"] == 3
    r = c.post("/api/field/points/bg", json={"points": [pt(9, 55)]}, headers={"X-Track-Key": k["key"]})
    assert r.status_code == 200 and r.json()["kept"] == 1
    assert c.post("/api/field/points/bg", json={"points": []}).status_code == 401
    assert c.get("/api/field/me").json()["background"] is True
    who["u"] = hr
    from app.models.audit_log import AuditLog
    assert c.get("/api/field/live").status_code == 200
    assert c.get("/api/field/live", params={"refresh": 1}).status_code == 200
    assert db.query(AuditLog).filter_by(action="field_live_viewed").count() == 1
    assert c.get("/api/field/alerts").status_code == 200
    z = c.post("/api/field/zones", json={"name": "West", "latitude": SITE[0], "longitude": SITE[1], "radius_m": 3000})
    assert z.status_code == 201
    assert c.put("/api/field/staff-zone", json={"employee_ids": [ravi.id], "zone_id": z.json()["id"]}).json() == {"changed": 1}
    assert c.get("/api/field/zones").json()[0]["people"] == 1
