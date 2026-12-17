import json
from itco_api import admin, S
hr = admin(); nik = S("nikhil@nimbuslabs.example")
s, a = hr.get("/api/assets"); free = [x for x in a if x["status"] in ("in_stock", "available")]; print("free", [(x["id"], x["tag"], x["name"], x["status"]) for x in a])
aid = free[0]["id"] if free else None
s, r = nik.post("/api/journeys/tasks/11/done", {"note": "MacBook ready", "values": {"asset_id": aid}}); print("nikhil issue asset (pre-join)", s, json.dumps(r)[:400])
