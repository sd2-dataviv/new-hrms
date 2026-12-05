"""
Load test 34 L: where a slow call spends its time (SQL count, top SQL, cProfile), inside the backend container.

    docker cp backend/scripts/loadtest hrms-load-backend-1:/app/scripts/
    MSYS_NO_PATHCONV=1 docker exec -w /app hrms-load-backend-1 python scripts/loadtest/profiler.py payroll --n 40
    MSYS_NO_PATHCONV=1 docker exec -w /app hrms-load-backend-1 python scripts/loadtest/profiler.py get /api/timesheets?year=2026&month=11

payroll: compute_payroll for --n people (rolled back, nothing kept). get: one GET through the app as admin.
"""
import argparse
import collections
import cProfile
import io
import os
import pstats
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from sqlalchemy import event  # noqa: E402

from app.core.database import SessionLocal, engine  # noqa: E402

SQL = collections.Counter()
SQL_T = collections.Counter()


def _norm(s):
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"IN \([^)]*\)", "IN (...)", s)
    return s[:160]


@event.listens_for(engine, "before_cursor_execute")
def _before(conn, cursor, statement, params, context, executemany):
    context._t0 = time.perf_counter()


@event.listens_for(engine, "after_cursor_execute")
def _after(conn, cursor, statement, params, context, executemany):
    k = _norm(statement)
    SQL[k] += 1
    SQL_T[k] += time.perf_counter() - context._t0


def report(wall, prof, label, n=1):
    print(f"{label}: {wall:.2f}s, {sum(SQL.values())} SQL ({sum(SQL.values()) / n:.1f} each), "
          f"SQL time {sum(SQL_T.values()):.2f}s")
    print("Top SQL by time:")
    for k, t in SQL_T.most_common(int(os.environ.get("TOPSQL", "12"))):
        print(f"  {t:7.3f}s x{SQL[k]:6d}  {k}")
    s = io.StringIO()
    pstats.Stats(prof, stream=s).sort_stats("cumulative").print_stats(int(os.environ.get("TOP", "35")))
    print("\n".join(s.getvalue().splitlines()[:70]))


def payroll(n, year, month):
    from app.models.employee import Employee
    from app.services import payroll_service
    db = SessionLocal()
    ids = [i for (i,) in db.query(Employee.id).filter(Employee.is_active == True).order_by(Employee.id).limit(n * 5)]  # noqa: E712
    ids = ids[::5][:n]
    prof = cProfile.Profile()
    SQL.clear()
    SQL_T.clear()
    t = time.perf_counter()
    prof.enable()
    for i in ids:
        try:
            payroll_service.compute_payroll(db, i, month, year)
        except Exception as x:  # noqa: BLE001
            db.rollback()
            print("  fail", i, type(x).__name__, str(x)[:100])
    prof.disable()
    wall = time.perf_counter() - t
    db.rollback()
    db.close()
    report(wall, prof, f"compute_payroll x{len(ids)}", len(ids))


def webhook(n):
    """n camera webhook calls for different people (today's check-ins)."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.models.device import Camera
    from app.models.employee import Employee
    db = SessionLocal()
    cam = {c.location_id: c.model_camera_id for c in db.query(Camera).filter(Camera.name.like("% in"))}
    people = [(e, l) for e, l in db.query(Employee.email, Employee.location_id)
              .filter(Employee.is_active == True, Employee.role == "employee").order_by(Employee.id.desc()).limit(n + 1)]  # noqa: E712
    db.close()
    c = TestClient(app)
    h = {"X-Webhook-Secret": os.environ.get("ATTENDANCE_WEBHOOK_SECRET", "e2e-webhook-secret")}
    c.post("/api/attendance/detected", headers=h, json={"email": people[0][0], "camera_id": cam.get(people[0][1])})
    SQL.clear()
    SQL_T.clear()
    prof = cProfile.Profile()
    t = time.perf_counter()
    prof.enable()
    for e, loc in people[1:]:
        r = c.post("/api/attendance/detected", headers=h, json={"email": e, "camera_id": cam.get(loc), "confidence": 0.9})
    prof.disable()
    report(time.perf_counter() - t, prof, f"webhook x{n} (last {r.status_code})", n)


def link(n, cam_kind):
    """n link events straight through model_link.handle (as the link thread does), no HTTP."""
    from app.models.device import Camera
    from app.models.employee import Employee
    from app.services import model_link
    db = SessionLocal()
    cam = {c.location_id: c.model_camera_id for c in db.query(Camera).filter(Camera.name.like(f"% {cam_kind}"))}
    people = [(e, l) for e, l in db.query(Employee.email, Employee.location_id)
              .filter(Employee.is_active == True, Employee.role == "employee").order_by(Employee.id.desc()).limit(n + 1)]  # noqa: E712
    db.close()
    t_ = {"key": "default", "name": "Face model", "server_id": None}
    cache = {}
    model_link.handle(SessionLocal, t_, {"email": people[0][0], "camera_id": cam.get(people[0][1])}, cache)
    SQL.clear()
    SQL_T.clear()
    prof = cProfile.Profile()
    t = time.perf_counter()
    prof.enable()
    for e, loc in people[1:]:
        r = model_link.handle(SessionLocal, t_, {"email": e, "camera_id": cam.get(loc), "score": 0.9}, cache)
    prof.disable()
    report(time.perf_counter() - t, prof, f"link handle x{n} (last {r.get('punch') or r.get('reason')})", n)


def call(target, kwargs_json):
    """An endpoint function called straight (module:function), as admin, then rendered to JSON."""
    import importlib
    import json
    from app.core.fast_json import fast_json
    from app.models.employee import Employee
    mod, fn = target.split(":")
    f = getattr(importlib.import_module(mod), fn)
    kw = json.loads(kwargs_json or "{}")
    db = SessionLocal()
    admin = db.query(Employee).filter(Employee.email == "admin@company.com").one()

    def once():
        out = f(db=db, current_user=admin, **kw)
        body = out.body if hasattr(out, "body") else fast_json(out).body
        return len(body)
    once()
    SQL.clear()
    SQL_T.clear()
    prof = cProfile.Profile()
    t = time.perf_counter()
    prof.enable()
    n = once()
    prof.disable()
    db.close()
    report(time.perf_counter() - t, prof, f"{target} -> {n // 1024} KB")


def get(path):
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    tok = c.post("/api/auth/login", json={"email": "admin@company.com", "password": "admin123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    c.get(path, headers=h)
    SQL.clear()
    SQL_T.clear()
    prof = cProfile.Profile()
    t = time.perf_counter()
    prof.enable()
    r = c.get(path, headers=h)
    prof.disable()
    report(time.perf_counter() - t, prof, f"GET {path} -> {r.status_code} {len(r.content) // 1024} KB")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["payroll", "get", "webhook", "link", "call"])
    ap.add_argument("path", nargs="?")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--kw", default="{}", help="call: the function's keyword arguments as JSON")
    ap.add_argument("--year", type=int, default=2026)
    ap.add_argument("--month", type=int, default=11)
    a = ap.parse_args()
    if a.what == "payroll":
        payroll(a.n, a.year, a.month)
    elif a.what == "call":
        call(a.path, a.kw)
    elif a.what == "link":
        link(a.n, a.path or "out")
    elif a.what == "webhook":
        webhook(a.n)
    else:
        get(a.path)
