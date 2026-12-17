import os, json
os.environ["ITCO_API"] = "http://127.0.0.1:8051"
from itco_api import admin
a = admin()
_, b = a.get("/api/payouts/batches/1")
print(json.dumps({k: v for k, v in b.items() if k != "lines"}, default=str)[:1500])
