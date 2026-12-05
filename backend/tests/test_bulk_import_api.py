"""Phase 8 A over HTTP: bulk registration, the one-time login sheet, signing in
with an employee code and a temporary password, opening balances, face photos.

    HR_API_URL=http://localhost:8031 pytest tests/test_bulk_import_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_bulk_import_api.py
"""
import csv
import io
import os
import time
import uuid
import zipfile

import httpx
import pytest
from openpyxl import load_workbook

from conftest import auth

TAG = uuid.uuid4().hex[:5].upper()
FACE_STUB = os.environ.get("FACE_STUB_URL", "http://localhost:9031")


def _csv(keys, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(keys)
    w.writerows(rows)
    return buf.getvalue().encode()


def _upload(client, h, path, data, name="people.csv", **form):
    return client.post(path, headers=h, files={"file": (name, data, "text/csv")}, data=form)


EMP_KEYS = ["employee_code", "name", "email", "designation", "department", "manager_code", "monthly_salary", "pan"]


@pytest.fixture(scope="module")
def imported(client, admin_token):
    h = auth(admin_token)
    rows = [[f"Q{TAG}1", f"Ravi {TAG}", "", "Operator", "Production", "", "18000", "ABCDE1234F"],
            [f"Q{TAG}2", f"Sita {TAG}", f"sita.{TAG.lower()}@factory.com", "Supervisor", "Production", "", "30000", ""],
            [f"Q{TAG}3", f"Bad {TAG}", "", "", "", f"Q{TAG}404", "x", ""]]          # an unknown manager, a bad salary
    data = _csv(EMP_KEYS, rows)
    chk = _upload(client, h, "/api/imports/employees/check", data)
    assert chk.status_code == 200, chk.text
    r = _upload(client, h, "/api/imports/employees", data, mode="valid_only")
    assert r.status_code == 200, r.text
    yield {"h": h, "check": chk.json(), "result": r.json()}
    for code in (f"Q{TAG}1", f"Q{TAG}2"):
        for e in _find(client, h, code):
            client.put(f"/api/employees/{e['id']}", headers=h, json={"is_active": False})


def _find(client, h, code):
    r = client.get("/api/employees", headers=h, params={"search": code})
    data = r.json()
    items = data["items"] if isinstance(data, dict) and "items" in data else data
    return [e for e in items if e.get("employee_code") == code]


def test_check_then_import_the_good_rows(client, imported):
    c, r = imported["check"], imported["result"]
    assert (c["rows"], c["ok_rows"], c["error_rows"], c["creates"]) == (3, 2, 1, 2)
    cols = {e["column"] for e in c["errors"] if e["row"] == 4}
    assert {"Manager's employee code", "Monthly salary"} <= cols
    assert (r["created"], r["updated"], r["skipped"], r["credentials"]) == (2, 0, 1, True)
    h = imported["h"]
    ravi = _find(client, h, f"Q{TAG}1")[0]
    assert ravi["has_email"] is False and ravi["must_change_password"] is True
    batch = next(b for b in client.get("/api/imports/batches", headers=h).json() if b["id"] == r["batch_id"])
    assert batch["credentials_available"] and batch["skipped"] == 1 and batch["kind"] == "employees"


def test_the_login_sheet_once_then_sign_in_with_the_code(client, imported):
    h, bid = imported["h"], imported["result"]["batch_id"]
    sheet = client.get(f"/api/imports/batches/{bid}/credentials.xlsx", headers=h)
    assert sheet.status_code == 200 and sheet.headers["cache-control"] == "no-store"
    rows = list(load_workbook(io.BytesIO(sheet.content)).active.iter_rows(min_row=4, values_only=True))
    logins = {r[0]: (r[2], r[3]) for r in rows}
    assert logins[f"Q{TAG}1"][0] == f"Q{TAG}1" and logins[f"Q{TAG}2"][0] == f"sita.{TAG.lower()}@factory.com"
    again = client.get(f"/api/imports/batches/{bid}/credentials.xlsx", headers=h)
    assert again.status_code == 410 and "already downloaded" in again.json()["detail"]
    # Ravi signs in with his code (any case) and the temporary password
    code, pw = logins[f"Q{TAG}1"]
    r = client.post("/api/auth/login", json={"email": code.lower(), "password": pw})
    assert r.status_code == 200, r.text
    assert r.json()["must_change_password"] is True
    t = auth(r.json()["access_token"])
    me = client.get("/api/auth/me", headers=t).json()
    assert me["must_change_password"] is True and me["employee_code"] == code and me["has_email"] is False
    blocked = client.get("/api/attendance/punch-state", headers=t)
    assert blocked.status_code == 403 and blocked.json()["detail"] == "Change your password first"
    ch = client.post("/api/auth/change-password", headers=t, json={"current_password": pw,
                                                                   "new_password": f"MyOwn!{TAG}pass"})
    assert ch.status_code == 200, ch.text
    t2 = auth(ch.json()["access_token"])
    assert client.get("/api/auth/me", headers=t2).json()["must_change_password"] is False
    assert client.get("/api/attendance/punch-state", headers=t2).status_code == 200
    assert client.post("/api/auth/login", json={"email": code, "password": pw}).status_code == 401
    assert client.post("/api/auth/login", json={"email": f"NOPE{TAG}", "password": "x" * 8}).status_code == 401


def test_all_or_nothing_saves_nothing(client, imported):
    h = imported["h"]
    data = _csv(EMP_KEYS, [[f"Q{TAG}7", f"Seven {TAG}", "", "", "", "", "100", ""],
                           [f"Q{TAG}8", "", "", "", "", "", "", ""]])          # no name
    r = _upload(client, h, "/api/imports/employees", data, mode="all_or_nothing")
    assert r.status_code == 400 and r.json()["detail"]["error_rows"] == 1
    assert not _find(client, h, f"Q{TAG}7")


def test_opening_balances_and_updates(client, imported):
    h = imported["h"]
    lb = _csv(["employee_code", "leave_type", "year", "total_days", "used_days"],
              [[f"Q{TAG}1", "earned", "2026", "15", "2"], [f"Q{TAG}404", "sick", "2026", "6", ""]])
    r = _upload(client, h, "/api/imports/leave_balances", lb)
    assert r.status_code == 200 and (r.json()["created"], r.json()["skipped"]) == (1, 1), r.text
    loans = _csv(["employee_code", "kind", "balance", "instalment", "start"], [[f"Q{TAG}1", "advance", "5000", "1000", "2026-12"]])
    assert _upload(client, h, "/api/imports/loans", loans).json()["created"] == 1
    upd = _csv(["employee_code", "designation"], [[f"Q{TAG}1", "Senior operator"]])
    r = _upload(client, h, "/api/imports/employees", upd)
    assert (r.json()["created"], r.json()["updated"], r.json()["credentials"]) == (0, 1, False)
    assert _find(client, h, f"Q{TAG}1")[0]["designation"] == "Senior operator"


def test_face_photos_from_a_zip(client, imported):
    h = imported["h"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"Q{TAG}1.jpg", b"\xff\xd8\xff\xe0fake-jpeg")
        z.writestr(f"Q{TAG}1_2.jpg", b"\xff\xd8\xff\xe0fake-jpeg")
        z.writestr(f"NOBODY{TAG}.jpg", b"\xff\xd8\xff\xe0fake-jpeg")
    r = client.post("/api/imports/faces", headers=h, files={"file": ("faces.zip", buf.getvalue(), "application/zip")},
                    data={"replace": "false"})
    assert r.status_code == 202, r.text
    bid = r.json()["batch_id"]
    for _ in range(30):
        b = client.get(f"/api/imports/batches/{bid}", headers=h).json()
        if b["status"] != "running":
            break
        time.sleep(0.5)
    assert b["status"] == "done" and b["progress"] == {"done": 2, "total": 2}
    res = {x["code"]: x for x in b["results"]}
    assert res[f"Q{TAG}1"]["status"] == "enrolled" and "2 photo(s)" in res[f"Q{TAG}1"]["message"]
    assert res[f"NOBODY{TAG}"]["status"] == "failed"
    stub = httpx.get(f"{FACE_STUB}/api/v1/people").json()["people"]
    assert any(p["label"].startswith(f"q{TAG.lower()}1@") for p in stub)


def test_only_hr_imports(client, alice_token):
    a = auth(alice_token)
    assert client.get("/api/imports/kinds", headers=a).status_code == 403
    assert client.get("/api/imports/employees/template.xlsx", headers=a).status_code == 403
    assert _upload(client, a, "/api/imports/employees", _csv(EMP_KEYS, [["X1", "X"]])).status_code == 403


@pytest.mark.hr_only
def test_bulk_import_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    kinds = {k["kind"] for k in client.get("/api/imports/kinds", headers=h).json()}
    assert kinds == {"employees", "leave_balances", "loans", "allowances", "assets"}     # assets: Phase 14 C
    t = client.get("/api/imports/employees/template.xlsx", headers=h)
    assert t.status_code == 200 and t.content[:2] == b"PK"
    chk = _upload(client, h, "/api/imports/employees/check", _csv(EMP_KEYS, [[f"H{TAG}1", "Check only"]]))
    assert chk.status_code == 200 and chk.json()["creates"] == 1               # checked, nothing saved
