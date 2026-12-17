"""Month-end test on hrms-runs (copy of Nimbus Labs): November 2026 as a live month."""
import json, os
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from datetime import date, timedelta
from itco_api import admin, S, CREDS
a = admin()
_, ents = a.get("/api/org/entities")
e = ents[0]
print("go-live 1 Nov:", a.put(f"/api/org/entities/{e['id']}", {"go_live": "2026-11-01", "pay_mode": "fixed"})[0])
_, hol = a.get("/api/holidays", params={"year": 2026})
hols = {h["date"] for h in (hol if isinstance(hol, list) else hol.get("items", []))}
nov = [date(2026, 11, d) for d in range(1, 31)]
work = [d for d in nov if d.weekday() < 5 and d.isoformat() not in hols]
print("holidays in Nov:", sorted(h for h in hols if h.startswith("2026-11")), "working days:", len(work))
staff = list(range(18, 38))
LATE = {29: work[2:7]}                       # Rohan late 5 days (fixed pay: no cut)
NOPUNCH = {33: [work[-6], work[-5], work[-4]]}   # Siddharth forgot 3 days
LEAVE = {34: ("casual", work[-9], work[-8]), 31: ("unpaid", work[-3], work[-2]), 27: ("wfh", work[-7], work[-7])}
skip = {}
for eid, days in NOPUNCH.items():
    skip.setdefault(eid, set()).update(days)
for eid, (_, s, t) in LEAVE.items():
    skip.setdefault(eid, set()).update(d for d in work if s <= d <= t)
n = bad = 0
for eid in staff:
    for d in work:
        if d in skip.get(eid, ()):
            continue
        login = "10:45" if d in LATE.get(eid, ()) else "09:25"
        s, r = a.put("/api/attendance/day", {"employee_id": eid, "date": d.isoformat(), "login_time": login,
                                             "lunch_time": "13:15", "logout_time": "18:40"})
        n += 1; bad += s >= 300
print("attendance days", n, "failed", bad)
ids = {}
for eid, (lt, s, t) in LEAVE.items():
    st, r = a.post("/api/leaves/request", {"employee_id": eid, "leave_type": lt, "start_date": s.isoformat(),
                                           "end_date": t.isoformat(), "reason": "Month-end test"})
    print("leave", eid, lt, st, r.get("status") if isinstance(r, dict) else r)
    if st < 300 and r.get("status") != "approved":
        st2, r2 = a.put(f"/api/leaves/{r['id']}/approve", {})
        print("  approve", st2, r2.get("status") if isinstance(r2, dict) else r2)
st, r = a.post("/api/leaves/unpaid-absence", {"employee_id": 33, "start_date": NOPUNCH[33][0].isoformat(),
                                               "end_date": NOPUNCH[33][0].isoformat(), "reason": "Not at work, no leave"})
print("unpaid absence Siddharth", st, r.get("days_requested") if isinstance(r, dict) else r)
# a joiner on 16 Nov
st, j = a.post("/api/employees", {"name": "Tara Joseph", "email": "tara@nimbuslabs.example", "password": CREDS["common"],
                                  "role": "employee", "designation": "QA Engineer", "join_date": "2026-11-16",
                                  "monthly_salary": 60000, "location_id": 1, "employee_code": "NL-0021"})
print("joiner", st, j.get("id") if isinstance(j, dict) else j)
if st < 300:
    for d in work:
        if d >= date(2026, 11, 16):
            a.put("/api/attendance/day", {"employee_id": j["id"], "date": d.isoformat(), "login_time": "09:30", "logout_time": "18:30"})
# a leaver: Ananya, last day 20 Nov
st, x = a.post("/api/exits", {"employee_id": 24, "kind": "resignation", "last_day": "2026-11-20", "reason": "Higher studies"})
print("exit", st, x if st >= 300 else x.get("id"))
if st < 300:
    print("  approve", *a.post(f"/api/exits/{x['id']}/approve", {"last_day": "2026-11-20", "shortfall": "waive"})[:1])
json.dump({"work": [d.isoformat() for d in work], "late": {k: [d.isoformat() for d in v] for k, v in LATE.items()},
           "nopunch": {k: [d.isoformat() for d in v] for k, v in NOPUNCH.items()},
           "leave": {k: [v[0], v[1].isoformat(), v[2].isoformat()] for k, v in LEAVE.items()},
           "joiner": j.get("id") if isinstance(j, dict) else None, "exit": x.get("id") if isinstance(x, dict) else None},
          open("me_plan.json", "w"), indent=1)
