import json
from me_lib import priya
a = priya()
r = a.get("/api/compliance/dues", params={"year": 2026, "month": 11})
d = r.json()
items = d if isinstance(d, list) else d.get("items", d.get("dues", []))
print("dues", r.status_code, len(items))
for x in items[:12]:
    print(" ", json.dumps({k: x.get(k) for k in ("id", "kind", "label", "amount", "due_date", "status", "employees", "count")}, default=str)[:250])
json.dump(items, open("me_dues.json", "w"), default=str)
