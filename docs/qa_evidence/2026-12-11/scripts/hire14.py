import json
from itco_api import admin, S
hr = admin()
s, out = hr.post("/api/candidates/2/hire"); print("hire", s, json.dumps(out)[:900])
st = json.load(open("hire_state.json")); st["emp_id"] = out.get("employee_id"); st["batch_id"] = out.get("batch_id"); json.dump(st, open("hire_state.json","w"))
eid = out.get("employee_id")
s, e = hr.get(f"/api/employees/{eid}"); print("employee", json.dumps({k: e.get(k) for k in ("employee_code","name","email","designation","department","reporting_manager_id","location_id","monthly_salary","join_date","employment_status","must_change_password","pay_basis")}))
s, a = hr.get("/api/assets/2"); print("LAP-0002", a.get("status"), (a.get("holder") or {}).get("name"), a.get("acknowledged_at"))
s, j = hr.get("/api/journeys/2"); print("journey", j.get("employee"), [(t["title"][:28], t["status"], (t.get("assignee") or {}).get("name") if isinstance(t.get("assignee"), dict) else t.get("assignee_name")) for t in j["tasks"]])
r = hr.c.get(f"/api/imports/batches/{out.get('batch_id')}/credentials.xlsx"); print("login sheet", r.status_code, len(r.content)); open("ishaan_login.xlsx","wb").write(r.content)
