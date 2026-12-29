"""
Stage 3: employee-side requests, documents and vendor invoices for Shreeji Auto Components (a test stack, API only).

  .venv/Scripts/python -m scripts.demo_company.stage3_requests            all features (done ones are skipped)
  .venv/Scripts/python -m scripts.demo_company.stage3_requests expenses tax    only these
  ... --redo                                                                 run them again even if done

Features: expenses, advances, tax, vault, benefits, helpdesk, payees, assets, people (OKRs, feedback, 1:1s,
awards, survey, feed). Files go to FILES_DIR/uploads/<category>; downloads to FILES_DIR/<category>.
State: state.json "stage3" (ids per feature), "pending" (what waits for the browser walkthrough, merged), "logins".
Nothing touches attendance, leave, overtime, corrections or timesheets. No real money: payout provider stays "none".
"""
from __future__ import annotations

import io
import json
import sys
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
from pypdf import PdfReader

from scripts.demo_company import stage1_data as D
from scripts.demo_company import stage3_docs as X
from scripts.demo_company.common import (ADMIN, PASSWORD, ApiError, bug, folder, forget, items, load_state, login,
                                         record, req, save_state, try_req, update_state)

STAGE = "stage3"
TODAY = date(2026, 11, 30)
REDO = "--redo" in sys.argv
UP = folder("uploads")
DEMO = {"H2001": ADMIN, "P1002": ("carol@company.com", "employee123"), "P1010": ("alice@company.com", "employee123"),
        "P1011": ("bob@company.com", "employee123")}
COMPANY = {"name": "Shreeji Auto Components Pvt. Ltd.", "gstin": D.INDIA["registration"]["GSTIN"],
           "address": "Plot No. B-14, MIDC Chakan Industrial Area Phase II\nKhed, Pune, Maharashtra 410501",
           "state": "Maharashtra (27)"}
state = load_state()
EMP: dict[str, int] = state.get("employees", {})


# ─────────────────────────────────────────────────────────────── people and sign-in

def _sheet() -> dict:
    p = folder("accounts") / "login_sheet_employees.xlsx"
    out = {}
    try:
        for r in openpyxl.load_workbook(p, read_only=True).active.iter_rows(min_row=4, values_only=True):
            if r and r[0]:
                out[str(r[0])] = (str(r[2]), str(r[3]))
    except FileNotFoundError:
        pass
    return out


SHEET = _sheet()
_ready: dict[str, tuple] = {}


def _remember(code: str, login_id: str) -> None:
    mine = _mine()
    if code not in mine["logins"]:
        mine["logins"][code] = {"login": login_id, "name": D.BY_CODE[code]["name"],
                                "role": D.BY_CODE[code]["designation"], "set_by": "stage3"}
        _keep(mine)


def who(code: str) -> tuple:
    """(login, password) that works for this person; a first sign-in with the sheet's temporary password sets
    the common one."""
    if code in DEMO:
        return DEMO[code]
    if code in _ready:
        return _ready[code]
    p = D.BY_CODE[code]
    login_id = (SHEET.get(code) or (p["email"] or code,))[0] or p["email"] or code
    try:
        login(login_id, PASSWORD, fresh=True)
        _ready[code] = (login_id, PASSWORD)
        _remember(code, login_id)
        return _ready[code]
    except ApiError:
        pass
    temp = SHEET.get(code, (None, None))[1]
    try:
        if not temp:
            raise ApiError("POST", "/auth/login", 401, "no temporary password")
        tok = login(login_id, temp, fresh=True)
    except ApiError:
        import secrets
        temp = "Tmp-" + secrets.token_urlsafe(9)                   # HR resets it, the person sets their own
        req("PUT", f"/employees/{EMP[code]}/password", json={"new_password": temp})
        tok = login(login_id, temp, fresh=True)
    req("POST", "/auth/change-password", token=tok, json={"current_password": temp, "new_password": PASSWORD})
    forget(login_id)
    login(login_id, PASSWORD, fresh=True)
    _ready[code] = (login_id, PASSWORD)
    _remember(code, login_id)
    return _ready[code]


def call(code: str, method: str, path: str, **kw):
    return req(method, path, as_=who(code), **kw)


def tcall(code: str, method: str, path: str, **kw):
    try:
        return True, call(code, method, path, **kw)
    except ApiError as e:
        return False, e


_people: dict[str, dict] = {}


def person(code: str) -> dict:
    """stage1_data's row, or the demo login's own record (Admin, Carol, Alice, Bob are not in stage1_data.P)."""
    if code in D.BY_CODE:
        return D.BY_CODE[code]
    if code not in _people:
        e = req("GET", f"/employees/{EMP[code]}")
        _people[code] = {"name": e["name"], "email": e.get("email"), "designation": e.get("designation"),
                         "dob": str(e.get("date_of_birth") or "1992-01-01")[:10], "gender": e.get("gender") or ""}
    return _people[code]


def name(code):
    return person(code)["name"]


def mime(p: Path) -> str:
    return {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}.get(
        p.suffix.lower(), "application/octet-stream")


def fileparam(p: Path, field="file"):
    return {field: (p.name, p.read_bytes(), mime(p))}


MINE = folder("results") / "stage3_state.json"


def _mine() -> dict:
    """This stage's own copy (only this script writes it); merged into state.json at every change."""
    try:
        m = json.loads(MINE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        m = {}
    for k in ("stage3", "stage3_progress", "pending", "logins"):
        m.setdefault(k, {})
    return m


def _keep(m: dict) -> None:
    MINE.write_text(json.dumps(m, indent=1, default=str), encoding="utf-8")
    sync(m)


def sync(m: dict | None = None) -> None:
    m = m or _mine()
    disk = load_state()
    disk["stage3"], disk["stage3_progress"] = m["stage3"], m["stage3_progress"]
    disk["pending"] = {**disk.get("pending", {}), **m["pending"]}
    if m["logins"]:
        disk["logins"] = {**disk.get("logins", {}), **m["logins"], "password": PASSWORD}
    save_state(disk)


def done(feature: str):
    return _mine()["stage3"].get(feature) if not REDO else None


def mark(feature: str, data) -> None:
    m = _mine()
    m["stage3"][feature] = data
    _keep(m)


def step(feature: str, key: str, fn):
    """Runs fn once: its result is kept (stage3_progress), so a re-run after a failure goes on from here."""
    prog = _mine()["stage3_progress"].get(feature) or {}
    if key in prog and not REDO:
        return prog[key]
    v = fn()
    m = _mine()
    m["stage3_progress"].setdefault(feature, {})[key] = v
    _keep(m)
    return v


def progress(feature: str) -> dict:
    return _mine()["stage3_progress"].get(feature) or {}


def pending(**kv) -> None:
    m = _mine()
    m["pending"].update(kv)
    _keep(m)


def check_pdf(p: Path, *needles) -> tuple[bool, str]:
    try:
        text = " ".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
    except Exception as e:  # noqa: BLE001
        return False, f"{p.name}: not a readable PDF ({e})"
    miss = [n for n in needles if n.lower() not in text.lower()]
    return not miss, f"{p.name}: {len(text)} chars" + (f", missing {miss}" if miss else "")


def check_xlsx(p: Path, *needles) -> tuple[bool, str]:
    try:
        wb = openpyxl.load_workbook(p, read_only=True)
        cells = " ".join(str(c) for ws in wb for row in ws.iter_rows(values_only=True) for c in row if c is not None)
    except Exception as e:  # noqa: BLE001
        return False, f"{p.name}: not a readable workbook ({e})"
    miss = [n for n in needles if n.lower() not in cells.lower()]
    return not miss, f"{p.name}: {len(cells)} chars" + (f", missing {miss}" if miss else "")


def save_download(r, category: str, fname: str) -> Path:
    p = folder(category) / fname
    p.write_bytes(r.content)
    return p


def safe(feature):
    def wrap(fn):
        def run(*a, **kw):
            try:
                return fn(*a, **kw)
            except ApiError as e:
                traceback.print_exc()
                record(STAGE, feature, False, f"API error: {e}")
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                record(STAGE, feature, False, f"{type(e).__name__}: {e}")
        run.__name__ = fn.__name__
        return run
    return wrap


# ─────────────────────────────────────────────────────────────── 2. expense claims

HOTEL_HYD = {"name": "Hotel Charminar Residency (demo)", "address": "Road No. 2, Hitech City, Hyderabad 500081",
             "gstin": "36AAGFC5521M1Z3", "phone": "+91 40 0000 1111"}
HOTEL_PUNE = {"name": "Hotel Sahyadri Executive (demo)", "address": "Nashik Phata, Kasarwadi, Pune 411034",
              "gstin": "27AAHFS7781L1Z9", "phone": "+91 20 0000 2222"}


def _receipts() -> dict:
    """Builds every receipt file once; returns {key: (path, amount)}."""
    d = UP / "expenses"
    r = {}
    # Snehal (P1033): Pune -> Hyderabad engineering review, 17-19 Nov (trip with an advance)
    p = d / "P1033_train_pune_hyd_17nov.pdf"
    X.e_ticket(p, "train", "Snehal Kulkarni", "PUNE JN (PUNE)", "SECUNDERABAD (SC)", date(2026, 11, 16), "21:35", "17 Nov 10:20",
               "4512367890", 1385.0, "Deccan Rail e-Booking (demo)", "17031", "AC 3 Tier (3A)")
    r["snehal_train_out"] = (p, 1385.0)
    p = d / "P1033_train_hyd_pune_19nov.pdf"
    X.e_ticket(p, "train", "Snehal Kulkarni", "SECUNDERABAD (SC)", "PUNE JN (PUNE)", date(2026, 11, 19), "19:05", "20 Nov 06:50",
               "4512367955", 1405.0, "Deccan Rail e-Booking (demo)", "17032", "AC 3 Tier (3A)")
    r["snehal_train_back"] = (p, 1405.0)
    p = d / "P1033_hotel_hyderabad_17-19nov.pdf"
    amt = X.hotel_bill(p, HOTEL_HYD, "Ms Snehal Kulkarni", COMPANY["name"], date(2026, 11, 17), 2, 2650.0,
                       [(date(2026, 11, 18), "Laundry", 180.0)], "CRH/F/26-11/0871")
    r["snehal_hotel"] = (p, amt)
    p = d / "P1033_cab_receipts_hyd.jpg"
    amt = X.receipt_photo(p, "Metro Ride Cabs (demo)", ["Trip receipts - Hyderabad", "www.example.com"],
                          [("17 Nov SC stn -> Hitech City", 1, 312), ("19 Nov Hitech City -> SC stn", 1, 298)],
                          "Rs", date(2026, 11, 19), "18:12", "MRC-88412", ["Have a safe journey"], paid_by="UPI")
    r["snehal_cab"] = (p, amt)
    # Sneha (H2010): Hyderabad -> Pune customer visit, 4-6 Nov (flights)
    p = d / "H2010_flight_hyd_pnq_04nov.pdf"
    X.e_ticket(p, "air", "Ms Sneha Iyer", "HYDERABAD (HYD)", "PUNE (PNQ)", date(2026, 11, 4), "07:15", "08:35",
               "QX7K2P", 5840.0, "SkyBridge Airways (demo)", "SB 512", "Economy (Saver)", ["Baggage 15 kg check-in"])
    r["sneha_flight_out"] = (p, 5840.0)
    p = d / "H2010_flight_pnq_hyd_06nov.pdf"
    X.e_ticket(p, "air", "Ms Sneha Iyer", "PUNE (PNQ)", "HYDERABAD (HYD)", date(2026, 11, 6), "20:40", "22:00",
               "QX7K9T", 6120.0, "SkyBridge Airways (demo)", "SB 517", "Economy (Saver)")
    r["sneha_flight_back"] = (p, 6120.0)
    p = d / "H2010_hotel_pune_04-06nov.pdf"
    amt = X.hotel_bill(p, HOTEL_PUNE, "Ms Sneha Iyer", COMPANY["name"], date(2026, 11, 4), 2, 3400.0, [], "HSE/26/11/2210")
    r["sneha_hotel"] = (p, amt)
    p = d / "H2010_client_dinner_05nov.jpg"
    amt = X.receipt_photo(p, "Malhar Family Restaurant (demo)", ["Pimpri, Pune 411018", "GSTIN 27AAKFM1201B1Z4"],
                          [("Veg thali", 3, 340), ("Paneer tikka", 2, 360), ("Dal khichdi", 1, 260),
                           ("Gulab jamun", 3, 120), ("Mineral water 1L", 4, 40)],
                          "Rs", date(2026, 11, 5), "21:14", "K-4471", ["Thank you, visit again"], "GST", 5)
    r["sneha_dinner"] = (p, amt)
    p = d / "H2010_cabs_pune.jpg"
    amt = X.receipt_photo(p, "Swift Taxi Services (demo)", ["Pune airport counter"],
                          [("4 Nov Airport -> Chakan MIDC", 1, 980), ("6 Nov Chakan -> Airport", 1, 1020)],
                          "Rs", date(2026, 11, 6), "18:55", "STS-20931", paid_by="CASH")
    r["sneha_cab"] = (p, amt)
    # Ravi Teja (H2011): customer audit at Pune plant, 21-22 Oct (train)
    p = d / "H2011_train_hyd_pune_20oct.pdf"
    X.e_ticket(p, "train", "Ravi Teja", "SECUNDERABAD (SC)", "PUNE JN (PUNE)", date(2026, 10, 20), "19:05", "21 Oct 06:50",
               "4318820017", 1405.0, "Deccan Rail e-Booking (demo)", "17032", "AC 3 Tier (3A)")
    r["ravi_train_out"] = (p, 1405.0)
    p = d / "H2011_train_pune_hyd_22oct.pdf"
    X.e_ticket(p, "train", "Ravi Teja", "PUNE JN (PUNE)", "SECUNDERABAD (SC)", date(2026, 10, 22), "21:35", "23 Oct 10:20",
               "4318820102", 1385.0, "Deccan Rail e-Booking (demo)", "17031", "AC 3 Tier (3A)")
    r["ravi_train_back"] = (p, 1385.0)
    p = d / "H2011_hotel_pune_21oct.pdf"
    amt = X.hotel_bill(p, HOTEL_PUNE, "Mr Ravi Teja", COMPANY["name"], date(2026, 10, 21), 1, 3400.0,
                       [(date(2026, 10, 21), "Dinner (room service)", 420.0)], "HSE/26/10/1984")
    r["ravi_hotel"] = (p, amt)
    p = d / "H2011_auto_rickshaw.jpg"
    amt = X.receipt_photo(p, "Pune Auto Prepaid Booth (demo)", ["Pune station"],
                          [("Station -> Kasarwadi", 1, 260), ("Hotel -> Chakan plant (2 days)", 2, 340)],
                          "Rs", date(2026, 10, 22), "08:05", "PAB-1182", paid_by="CASH")
    r["ravi_auto"] = (p, amt)
    # Kavitha (H2003): working lunches with the statutory auditors, October
    p = d / "H2003_lunch_auditors_14oct.jpg"
    amt = X.receipt_photo(p, "Paradise Food Court (demo)", ["Madhapur, Hyderabad", "GSTIN 36AABFP3344C1Z2"],
                          [("Veg biryani", 3, 290), ("Chicken biryani", 2, 340), ("Raita", 5, 40), ("Soft drinks", 5, 50)],
                          "Rs", date(2026, 10, 14), "13:48", "PF-30771", ["Thank you"], "GST", 5)
    r["kavitha_lunch1"] = (p, amt)
    p = d / "H2003_lunch_auditors_16oct.jpg"
    amt = X.receipt_photo(p, "Kritunga Meals (demo)", ["Kondapur, Hyderabad"],
                          [("South Indian meals", 4, 260), ("Butter milk", 4, 40)],
                          "Rs", date(2026, 10, 16), "14:02", "KM-11820", [], "GST", 5)
    r["kavitha_lunch2"] = (p, amt)
    # Prakash (P1009): tools for spindle maintenance
    p = d / "P1009_tools_chakan_hardware.pdf"
    t = X.tax_invoice(p, {"name": "Chakan Tools & Hardware (demo)", "address": "Talegaon Chowk, Chakan, Pune 410501",
                          "gstin": "27AAPFC8810R1Z1", "pan": "AAPFC8810R", "phone": "+91 2135 000 333",
                          "bank_name": "Demo Bank", "bank_account": "001122334455", "bank_ifsc": "MAHB0000123"},
                      COMPANY, "CTH/2611/0457", date(2026, 11, 12),
                      [("Allen key set 1.5-10 mm (Taparia-type)", "8204", 1, 685.0),
                       ("Dial indicator 0-10 mm with magnetic stand", "9031", 1, 2350.0),
                       ("Spindle grease cartridge 400 g", "3403", 2, 410.0)], 18,
                      note="Paid in cash at the counter (urgent breakdown on CNC-04).")
    r["prakash_tools"] = (p, t["total"])
    # Bob (P1011): Hyderabad design review, 26-27 Nov
    p = d / "P1011_flight_pnq_hyd_26nov.pdf"
    X.e_ticket(p, "air", "Mr Bob Martinez", "PUNE (PNQ)", "HYDERABAD (HYD)", date(2026, 11, 26), "06:20", "07:40",
               "RT4M8Z", 4980.0, "SkyBridge Airways (demo)", "SB 511", "Economy (Saver)")
    r["bob_flight_out"] = (p, 4980.0)
    p = d / "P1011_flight_hyd_pnq_27nov.pdf"
    X.e_ticket(p, "air", "Mr Bob Martinez", "HYDERABAD (HYD)", "PUNE (PNQ)", date(2026, 11, 27), "19:50", "21:10",
               "RT4M9C", 5260.0, "SkyBridge Airways (demo)", "SB 518", "Economy (Saver)")
    r["bob_flight_back"] = (p, 5260.0)
    p = d / "P1011_hotel_hyd_26nov.pdf"
    amt = X.hotel_bill(p, HOTEL_HYD, "Mr Bob Martinez", COMPANY["name"], date(2026, 11, 26), 1, 2650.0, [], "CRH/F/26-11/0944")
    r["bob_hotel"] = (p, amt)
    # Alice (P1010): supplier audit at Satara, own car
    p = d / "P1010_toll_and_lunch_satara.jpg"
    amt = X.receipt_photo(p, "Hotel Krishna Dhaba (demo)", ["NH-48, Satara"], [("Lunch (2 persons)", 1, 540)],
                          "Rs", date(2026, 11, 12), "13:30", "HKD-0921", ["Toll paid by FASTag: Rs 255 x 2"], paid_by="UPI")
    r["alice_lunch"] = (p, amt)
    # Dubai: fuel, parking, tolls (AED)
    p = d / "D3006_fuel_17nov.jpg"
    amt = X.receipt_photo(p, "Al Noor Fuel Station (demo)", ["Sheikh Zayed Rd, Dubai", "TRN 100000000000003"],
                          [("Special 95  41.20 L", 1, 109.18)], "AED", date(2026, 11, 17), "07:42", "ANF-55120",
                          ["Thank you for fuelling with us"], "VAT", 5, "CARD")
    r["ramesh_fuel1"] = (p, amt)
    p = d / "D3006_fuel_24nov.jpg"
    amt = X.receipt_photo(p, "Al Noor Fuel Station (demo)", ["Jebel Ali, Dubai", "TRN 100000000000003"],
                          [("Special 95  36.80 L", 1, 97.52)], "AED", date(2026, 11, 24), "08:10", "ANF-56004",
                          [], "VAT", 5, "CARD")
    r["ramesh_fuel2"] = (p, amt)
    p = d / "D3006_parking_and_tolls.jpg"
    amt = X.receipt_photo(p, "Dubai Parking & Tolls statement (demo)", ["Nov 2026 - vehicle O 48213"],
                          [("Parking Al Quoz (3 h)", 1, 12), ("Parking DIP zone (2 h)", 1, 8), ("Toll gate crossings", 6, 4)],
                          "AED", date(2026, 11, 25), "23:59", "PT-4821", paid_by="ACCOUNT")
    r["ramesh_parking"] = (p, amt)
    p = d / "D3003_fuel_oct.jpg"
    amt = X.receipt_photo(p, "Gulf Star Petroleum (demo)", ["Al Barsha, Dubai", "TRN 100000000000011"],
                          [("Super 98  44.10 L", 1, 124.36)], "AED", date(2026, 10, 19), "17:26", "GSP-12007",
                          [], "VAT", 5, "CARD")
    r["ahmed_fuel"] = (p, amt)
    p = d / "D3003_parking_oct.jpg"
    amt = X.receipt_photo(p, "Dubai Parking & Tolls statement (demo)", ["Oct 2026 - Ahmed Hassan"],
                          [("Parking Deira (4 h)", 1, 16), ("Parking JAFZA visitor", 1, 10), ("Toll gate crossings", 8, 4)],
                          "AED", date(2026, 10, 31), "23:59", "PT-4410", paid_by="ACCOUNT")
    r["ahmed_parking"] = (p, amt)
    p = d / "D3002_client_lunch.jpg"
    amt = X.receipt_photo(p, "Al Fanar Kitchen (demo)", ["Al Quoz, Dubai", "TRN 100000000000020"],
                          [("Mixed grill platter", 2, 62), ("Hummus & bread", 1, 24), ("Fresh juice", 3, 16)],
                          "AED", date(2026, 11, 23), "13:55", "AFK-9921", ["Shukran!"], "VAT", 5, "CARD")
    r["maria_lunch"] = (p, amt)
    p = d / "D3008_fuel_abudhabi_run.jpg"
    amt = X.receipt_photo(p, "Al Noor Fuel Station (demo)", ["Ghantoot, Abu Dhabi road"],
                          [("Diesel  62.50 L", 1, 181.88)], "AED", date(2026, 11, 26), "06:55", "ANF-56390",
                          [], "VAT", 5, "CARD")
    r["mahmoud_fuel"] = (p, amt)
    # Faizan (H2008): dock and data pack
    p = d / "H2008_usb_dock_invoice.pdf"
    t = X.tax_invoice(p, {"name": "Hitech IT Mart (demo)", "address": "CTC Complex, Secunderabad 500003",
                          "gstin": "36AAQFH2290K1Z6", "pan": "AAQFH2290K", "phone": "+91 40 0000 4455",
                          "bank_name": "Demo Bank", "bank_account": "009988776655", "bank_ifsc": "HDFC0000456"},
                      {**COMPANY, "state": "Telangana (36)"}, "HIM/26-27/3381", date(2026, 11, 21),
                      [("USB-C docking station 8-in-1", "8471", 1, 2075.0)], 18, inter_state=True)
    r["faizan_dock"] = (p, t["total"])
    p = d / "H2008_data_recharge.png"
    X.screenshot(p, "Recharge successful", [("Plan", "4G data pack 84 days"), ("Mobile", "+91 98xxxx1204"),
                                            ("Amount", "Rs 799.00"), ("Date", "18 Nov 2026"), ("Ref", "RCH8812031")],
                 note="Demo screenshot - test data")
    r["faizan_data"] = (p, 799.0)
    # Akash (P1026): courier (sent back by the manager)
    p = d / "P1026_courier_probe.jpg"
    amt = X.receipt_photo(p, "Express Parcel Point (demo)", ["Chakan, Pune"], [("Courier to Bengaluru (2.4 kg)", 1, 1000)],
                          "Rs", date(2026, 11, 9), "16:20", "EPP-77104", [], "GST", 18, "UPI")
    r["akash_courier"] = (p, amt)
    # Rajesh (P1001): customer lunch, no manager -> HR
    p = d / "P1001_customer_lunch_25nov.jpg"
    amt = X.receipt_photo(p, "The Corinthians Club Cafe (demo)", ["Kharadi, Pune", "GSTIN 27AACCT4412F1Z0"],
                          [("Working lunch buffet", 4, 650), ("Coffee", 4, 120)],
                          "Rs", date(2026, 11, 25), "14:30", "TCC-6620", [], "GST", 5, "CARD")
    r["rajesh_lunch"] = (p, amt)
    # Naveen (H2013): induction travel draft
    p = d / "H2013_train_hyd_pune_draft.pdf"
    X.e_ticket(p, "train", "Naveen Kumar", "SECUNDERABAD (SC)", "PUNE JN (PUNE)", date(2026, 11, 22), "19:05", "23 Nov 06:50",
               "4519900311", 1405.0, "Deccan Rail e-Booking (demo)", "17032", "AC 3 Tier (3A)")
    r["naveen_train"] = (p, 1405.0)
    return r


def _claim(code, title, lines, files, trip_id=None) -> dict:
    """Creates the draft, the lines and their receipts as the person; returns the claim."""
    c = call(code, "POST", "/expenses/claims", json={"title": title, "trip_id": trip_id})
    for ln in lines:
        key = ln.pop("receipt", None)
        out = call(code, "POST", f"/expenses/claims/{c['id']}/lines", json=ln)
        if key:
            p = files[key][0]
            call(code, "POST", f"/expenses/claims/{c['id']}/lines/{out['line']['id']}/receipt", files=fileparam(p))
    return call(code, "GET", f"/expenses/claims/{c['id']}")




@safe("expense claims")
def expenses():
    if done("expenses"):
        return verify_expenses()
    f = _receipts()
    L = lambda d, cat, desc, merch, amt, rec=None, **k: {"date": d, "category": cat, "description": desc,  # noqa: E731
                                                          "merchant": merch, "amount": amt, "receipt": rec, **k}

    def snehal():
        t = call("P1033", "POST", "/expenses/travel", json={
            "from_place": "Pune Plant", "to_place": "Hyderabad Office", "start_date": "2026-11-17", "end_date": "2026-11-19",
            "purpose": "Engineering review of the new brake-caliper bracket line with the Hyderabad design team",
            "mode": "train", "estimated_cost": 10500, "advance_amount": 10000})
        call("P1002", "POST", f"/expenses/travel/{t['id']}/manager/approve", json={"note": "Approved - carry the PPAP file"})
        req("POST", f"/expenses/travel/{t['id']}/hr/approve", json={"note": "Advance approved", "advance": 10000})
        req("POST", f"/expenses/travel/{t['id']}/advance-paid", json={"amount": 10000})
        c = _claim("P1033", "Hyderabad engineering review, 17-19 Nov", [
            L("2026-11-16", "travel", "Train Pune -> Secunderabad (3A)", "Deccan Rail", f["snehal_train_out"][1], "snehal_train_out"),
            L("2026-11-19", "travel", "Train Secunderabad -> Pune (3A)", "Deccan Rail", f["snehal_train_back"][1], "snehal_train_back"),
            L("2026-11-19", "lodging", "Hotel, 2 nights (17-19 Nov)", HOTEL_HYD["name"], f["snehal_hotel"][1], "snehal_hotel"),
            L("2026-11-19", "local_conveyance", "Cabs station <-> Hitech City", "Metro Ride Cabs", f["snehal_cab"][1], "snehal_cab"),
        ], f, trip_id=t["id"])
        call("P1033", "POST", f"/expenses/claims/{c['id']}/submit", json={})
        call("P1002", "POST", f"/expenses/claims/{c['id']}/manager/approve", json={"note": "OK"})
        c = req("POST", f"/expenses/claims/{c['id']}/hr/approve", json={"note": "Set against the travel advance"})
        trip = req("GET", f"/expenses/travel/{t['id']}")
        left = round(float(trip.get("advance_open") or 0), 2)
        if left > 0:
            trip = req("POST", f"/expenses/travel/{t['id']}/advance-returned", json={"amount": left})
        return {"claim": c["id"], "status": c["status"], "trip": t["id"], "trip_status": trip.get("status"), "returned": left}

    def sneha():
        c = _claim("H2010", "Pune customer visit - Deccan Motors, 4-6 Nov", [
            L("2026-11-04", "travel", "Flight HYD -> PNQ", "SkyBridge Airways", f["sneha_flight_out"][1], "sneha_flight_out"),
            L("2026-11-06", "travel", "Flight PNQ -> HYD", "SkyBridge Airways", f["sneha_flight_back"][1], "sneha_flight_back"),
            L("2026-11-06", "lodging", "Hotel, 2 nights", HOTEL_PUNE["name"], f["sneha_hotel"][1], "sneha_hotel"),
            L("2026-11-05", "food", "Dinner with Deccan Motors purchase team (3 guests)", "Malhar Family Restaurant",
              f["sneha_dinner"][1], "sneha_dinner"),
            L("2026-11-06", "local_conveyance", "Taxi airport <-> Chakan (2 trips)", "Swift Taxi Services", f["sneha_cab"][1], "sneha_cab"),
        ], f)
        call("H2010", "POST", f"/expenses/claims/{c['id']}/submit", json={})
        call("H2009", "POST", f"/expenses/claims/{c['id']}/manager/approve", json={"note": "Good visit - order expected in Dec"})
        dinner = next(x for x in c["lines"] if x["category"] == "food")
        c = req("POST", f"/expenses/claims/{c['id']}/hr/approve", json={
            "note": "Approved", "lines": [{"line_id": dinner["id"], "approved_amount": 2000,
                                           "note": "Client meals are capped at Rs 2,000 a visit (policy 4.2)"}]})
        return {"claim": c["id"], "status": c["status"], "total": c.get("total"), "approved": c.get("approved_total")}

    def flow(code, title, lines, mgr=None, mgr_note="OK", hr=None, hr_note="Approved", reject=None):
        def run():
            c = _claim(code, title, [dict(x) for x in lines], f)
            c = call(code, "POST", f"/expenses/claims/{c['id']}/submit", json={})
            if reject:
                c = call(mgr, "POST", f"/expenses/claims/{c['id']}/manager/reject", json={"note": reject})
            elif mgr:
                c = call(mgr, "POST", f"/expenses/claims/{c['id']}/manager/approve", json={"note": mgr_note})
            if hr and not reject:
                c = req("POST", f"/expenses/claims/{c['id']}/hr/approve", as_=who(hr) if hr != "admin" else ADMIN,
                        json={"note": hr_note})
            return {"claim": c["id"], "status": c["status"], "who": f"{code} {name(code)}", "currency": c.get("currency")}
        return run

    out = {"paid_via_advance": step("expenses", "snehal", snehal), "approved_cut": step("expenses", "sneha", sneha)}
    out["approved_ravi"] = step("expenses", "ravi", flow("H2011", "Customer audit at Pune plant, 21-22 Oct", [
        L("2026-10-20", "travel", "Train Secunderabad -> Pune (3A)", "Deccan Rail", f["ravi_train_out"][1], "ravi_train_out"),
        L("2026-10-22", "travel", "Train Pune -> Secunderabad (3A)", "Deccan Rail", f["ravi_train_back"][1], "ravi_train_back"),
        L("2026-10-21", "lodging", "Hotel, 1 night + dinner", HOTEL_PUNE["name"], f["ravi_hotel"][1], "ravi_hotel"),
        L("2026-10-22", "local_conveyance", "Auto rickshaw station / hotel / plant", "Prepaid auto", f["ravi_auto"][1], "ravi_auto"),
    ], "H2009", "OK", "admin", "Comes with the November salary"))
    out["approved_prakash"] = step("expenses", "prakash", flow("P1009", "Urgent tools - CNC-04 spindle breakdown", [
        L("2026-11-12", "other", "Allen key set, dial indicator, spindle grease (bought at the counter)",
          "Chakan Tools & Hardware", f["prakash_tools"][1], "prakash_tools"),
    ], "P1003", "Breakdown purchase, OK", "admin"))
    out["approved_ahmed"] = step("expenses", "ahmed", flow("D3003", "Customer site visits - October (fuel, parking, tolls)", [
        L("2026-10-19", "local_conveyance", "Fuel, own car on customer visits", "Gulf Star Petroleum", f["ahmed_fuel"][1], "ahmed_fuel"),
        L("2026-10-31", "local_conveyance", "Parking and toll gates, October", "Dubai Parking & Tolls", f["ahmed_parking"][1], "ahmed_parking"),
    ], "D3001", "OK", "D3005", "Approved, with the November salary (WPS)"))
    pend_hr = [
        step("expenses", "kavitha", flow("H2003", "Statutory audit - working lunches, October", [
            L("2026-10-14", "food", "Working lunch with the statutory audit team (5)", "Paradise Food Court", f["kavitha_lunch1"][1], "kavitha_lunch1"),
            L("2026-10-16", "food", "Working lunch with the statutory audit team (4)", "Kritunga Meals", f["kavitha_lunch2"][1], "kavitha_lunch2"),
        ], "H2002", "Audit lunches, OK")) | {"act": "HR (admin@company.com) approves"},
        step("expenses", "ramesh_nair", flow("D3006", "Service visits - fuel, parking and tolls, November", [
            L("2026-11-17", "local_conveyance", "Fuel for service van", "Al Noor Fuel Station", f["ramesh_fuel1"][1], "ramesh_fuel1"),
            L("2026-11-24", "local_conveyance", "Fuel for service van", "Al Noor Fuel Station", f["ramesh_fuel2"][1], "ramesh_fuel2"),
            L("2026-11-25", "local_conveyance", "Parking and toll gates", "Dubai Parking & Tolls", f["ramesh_parking"][1], "ramesh_parking"),
        ], "D3001", "Customer AMC visits, OK")) | {"act": "HR: Rania Khalil (UAE HR) or admin approves"},
        step("expenses", "rajesh", flow("P1001", "Customer review lunch - Deccan Motors at Kharadi", [
            L("2026-11-25", "food", "Working lunch with Deccan Motors (4 persons)", "The Corinthians Club Cafe",
              f["rajesh_lunch"][1], "rajesh_lunch"),
        ])) | {"act": "HR (admin@company.com) approves; no manager, so it went straight to HR; food over the daily limit (flag)"},
    ]
    sub = [
        step("expenses", "bob", flow("P1011", "Hyderabad design review, 26-27 Nov", [
            L("2026-11-26", "travel", "Flight PNQ -> HYD", "SkyBridge Airways", f["bob_flight_out"][1], "bob_flight_out"),
            L("2026-11-27", "travel", "Flight HYD -> PNQ", "SkyBridge Airways", f["bob_flight_back"][1], "bob_flight_back"),
            L("2026-11-27", "lodging", "Hotel, 1 night", HOTEL_HYD["name"], f["bob_hotel"][1], "bob_hotel"),
        ])) | {"act": "Carol (carol@company.com) approves"},
        step("expenses", "alice", flow("P1010", "Supplier quality audit - Satara, 12 Nov", [
            {"date": "2026-11-12", "category": "mileage", "description": "Own car Chakan -> Satara -> Chakan", "km": 236,
             "vehicle": "car"},
            L("2026-11-12", "local_conveyance", "Toll (FASTag) both ways", "Toll plaza", 510.0),
            L("2026-11-12", "food", "Lunch with the supplier's QA engineer", "Hotel Krishna Dhaba", f["alice_lunch"][1], "alice_lunch"),
        ])) | {"act": "Carol (carol@company.com) approves"},
        step("expenses", "maria", flow("D3002", "Client lunch - Al Quoz distributor", [
            L("2026-11-23", "food", "Lunch with Al Quoz Auto Parts buyer", "Al Fanar Kitchen", f["maria_lunch"][1], "maria_lunch"),
        ])) | {"act": "Mohammed Irfan Shaikh (manager) approves"},
        step("expenses", "mahmoud", flow("D3008", "Van fuel - Abu Dhabi service run", [
            L("2026-11-26", "local_conveyance", "Diesel for service van (Abu Dhabi customer)", "Al Noor Fuel Station",
              f["mahmoud_fuel"][1], "mahmoud_fuel"),
        ])) | {"act": "Mohammed Irfan Shaikh (manager) approves"},
        step("expenses", "faizan", flow("H2008", "USB-C dock and data pack for site support", [
            L("2026-11-21", "other", "USB-C docking station for plant visits", "Hitech IT Mart", f["faizan_dock"][1], "faizan_dock"),
            L("2026-11-18", "mobile_internet", "4G data pack (hotspot at Pune plant)", "Mobile operator", f["faizan_data"][1], "faizan_data"),
        ])) | {"act": "Arjun Krishnan (IT Manager) approves"},
    ]
    out["rejected"] = step("expenses", "akash", flow("P1026", "Courier - CMM probe to calibration lab", [
        L("2026-11-09", "other", "Courier of the CMM probe to Bengaluru lab", "Express Parcel Point", f["akash_courier"][1], "akash_courier"),
    ], "P1004", reject="Raise this through stores on the calibration PO, not as a personal claim"))

    def naveen():
        c = _claim("H2013", "Pune plant induction travel (to finish)", [
            L("2026-11-22", "travel", "Train Secunderabad -> Pune (3A)", "Deccan Rail", f["naveen_train"][1], "naveen_train"),
        ], f)
        return {"claim": c["id"], "status": c["status"]}
    out["draft"] = step("expenses", "naveen", naveen)
    out["pending_hr"], out["submitted"] = pend_hr, sub
    mark("expenses", out)
    pending(expense_claims_submitted=sub, expense_claims_pending_hr=pend_hr)
    return verify_expenses()


def verify_expenses():
    out = _mine()["stage3"].get("expenses") or {}
    rows = req("GET", "/expenses/claims", params={"scope": "all"})
    by = {}
    for r in rows:
        by[r["status"]] = by.get(r["status"], 0) + 1
    files = []
    c = req("GET", f"/expenses/claims/{out['approved_cut']['claim']}")
    for ln in c["lines"][:5]:
        if ln.get("receipt"):
            r = req("GET", ln["receipt"]["url"], raw=True)
            files.append(save_download(r, "expenses", f"claim{c['id']}_line{ln['id']}_{ln['receipt'].get('name') or 'receipt'}"))
    pdfs = [check_pdf(p) for p in files if p.suffix == ".pdf"]
    rep = req("GET", "/expenses/report", params={"start": "2026-10-01", "end": "2026-11-30", "by": "category"})
    p = folder("expenses") / "expense_report_oct-nov_by_category.json"
    p.write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    files.append(p)
    paid = req("GET", f"/expenses/claims/{out['paid_via_advance']['claim']}")
    ok = by.get("submitted", 0) >= 4 and by.get("pending_hr", 0) >= 2 and paid["status"] == "paid" and all(x[0] for x in pdfs)
    record(STAGE, "expense claims", ok,
           f"{len(rows)} claims by status {by}; Snehal's claim {paid['id']} is {paid['status']} via the travel advance "
           f"(trip {out['paid_via_advance']['trip']} {out['paid_via_advance'].get('trip_status')}); Sneha's dinner cut "
           f"({out['approved_cut']['total']} -> {out['approved_cut']['approved']}); receipts downloaded {len(files) - 1} "
           f"({[x[1] for x in pdfs]})", files)


# ─────────────────────────────────────────────────────────────── 3. salary advances

@safe("salary advances")
def advances():
    if done("advances"):
        return verify_advances()
    for ent in (1, 2):
        req("PUT", "/advances/settings", params={"entity_id": ent},
            json={"enabled": True, "open_from": 1, "open_to": 31, "per_month": 2})
    asks = [("P1013", 4000, "School fees for my son (second term)"),
            ("P1024", 3000, "Mother's eye surgery at Chakan hospital"),
            ("P1015", 2500, "Two-wheeler repair after an accident"),
            ("D3007", 600, "Sending money home for my father's medicine"),
            ("P1029", 2000, "House rent deposit"),
            ("P1019", 5000, "Wedding in the family")]
    made, notes = [], []
    for code, amt, reason in asks:
        prog = progress("advances").get(code)
        if prog:
            made.append((code, prog))
        else:
            me = call(code, "GET", "/advances/me")
            if not me.get("can_ask"):
                notes.append(f"{code}: can't ask ({me.get('why_not')})")
                continue
            ok, a = tcall(code, "POST", "/advances/me", json={"amount": min(amt, float(me.get("available") or amt)),
                                                             "reason": reason})
            if ok:
                step("advances", code, lambda: a)
                made.append((code, a))
            else:
                notes.append(f"{code}: {a.status} {a.detail}")
        if len(made) >= 4:
            break
    pay_hr = who("H2005")                                     # Anusha: pay HR; approves (the admin did not ask)
    res = {"made": [{"code": c, "id": a["id"], "amount": a.get("amount")} for c, a in made], "notes": notes}
    if made:
        c, a = made[0]

        def pay():
            req("POST", f"/advances/{a['id']}/approve", as_=pay_hr, json={})
            r = req("POST", f"/advances/{a['id']}/paid-outside", as_=pay_hr,
                    json={"note": "Paid by NEFT from the plant imprest account on 30 Nov (test, no real money)"})
            return {"code": c, "id": a["id"], "status": r["status"]}
        res["paid"] = step("advances", "paid", pay)
    if len(made) >= 4:
        c, a = made[1]
        res["rejected"] = step("advances", "rejected", lambda: {"code": c, "id": a["id"], "status": req(
            "POST", f"/advances/{a['id']}/reject", as_=pay_hr,
            json={"reason": "A loan for this is already running; please speak to HR"})["status"]})
        left = made[2:]
    else:
        left = made[1:]
    res["pending"] = [{"advance": a["id"], "who": f"{c} {name(c)}", "amount": a.get("amount"),
                       "act": "Pay HR (anusha.varma@... or admin) approves / rejects"} for c, a in left]
    mark("advances", res)
    pending(salary_advances=res["pending"])
    return verify_advances()


def verify_advances():
    res = _mine()["stage3"].get("advances") or {}
    rows = req("GET", "/advances")
    rows = items(rows)
    by = {}
    for r in rows:
        by[r["status"]] = by.get(r["status"], 0) + 1
    ok = by.get("requested", 0) >= 2 and (by.get("paid", 0) >= 1 or by.get("approved", 0) >= 1)
    record(STAGE, "salary advances", ok, f"{len(rows)} advances by status {by}; paid: {res.get('paid')}; "
                                         f"pending: {res.get('pending')}; notes: {res.get('notes')}")


# ─────────────────────────────────────────────────────────────── 4. tax declarations

TAX = [  # code, regime, items, rent, prev employer, senior parents, proofs [(item, amount, kind)]
    ("P1033", "old", {"80c_ppf": 60000, "80c_elss": 40000, "80d_self": 18500}, {"monthly": 16000, "months": 12, "metro": False,
     "landlord_name": "Shrikant Apte", "landlord_pan": "ABOPA1234K", "address": "Flat 7, Shivneri Apts, Moshi, Pune"},
     None, False, [("rent", 64000, "rent"), ("80c_ppf", 60000, "ppf"), ("80d_self", 18500, "health")]),
    ("P1010", "old", {"80c_lic": 32400, "80c_ppf": 50000}, {"monthly": 14000, "months": 12, "metro": False,
     "landlord_name": "Vasant Joshi", "landlord_pan": "AHZPJ5521L"}, None, False, [("80c_lic", 32400, "lic")]),
    ("P1011", "new", {}, None, None, False, []),
    ("P1001", "old", {"80c_lic": 85000, "80c_tuition": 65000, "80d_self": 25000, "80d_parents": 50000, "24b": 180000},
     None, None, True, [("80c_lic", 85000, "lic"), ("80d_parents", 50000, "health"), ("24b", 180000, "homeloan")]),
    ("H2003", "old", {"80c_home_principal": 110000, "80c_tuition": 40000, "24b": 165000, "80d_self": 21000},
     None, None, False, [("24b", 165000, "homeloan"), ("80c_home_principal", 110000, "homeloan"), ("80d_self", 21000, "health")]),
    ("H2004", "new", {}, {"monthly": 8000, "months": 12, "metro": False, "landlord_name": "K. Satyanarayana"}, None, False, []),
    ("H2006", "old", {"80c_elss": 50000, "80ccd1b": 50000}, {"monthly": 15000, "months": 12, "metro": False,
     "landlord_name": "Lakshmi Prasanna", "landlord_pan": "BKRPP7720M"}, None, False, [("rent", 90000, "rent"), ("80ccd1b", 50000, "nps")]),
    ("H2010", "old", {"80c_elss": 75000, "80d_self": 16000}, {"monthly": 21000, "months": 12, "metro": False,
     "landlord_name": "Ramana Murthy", "landlord_pan": "AQWPM3381D"}, None, False, [("rent", 126000, "rent"), ("80c_elss", 75000, "elss")]),
    ("H2011", "new", {}, None, None, False, []),
    ("H2013", "new", {}, None, {"name": "Vertex CAD Solutions Pvt Ltd (demo)", "tan": "HYDV01234E", "income": 395000,
                                "tds": 8200, "pf": 21600, "pt": 1200}, False, [("prev_employer", 395000, "form12b")]),
]


def _proof(code: str, item: str, amount: float, kind: str) -> Path:
    p = person(code)
    d = UP / "tax"
    if kind == "rent":
        f = d / f"{code}_rent_receipts_apr-nov.pdf"
        months = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"]
        per = round(amount / len(months), 2)
        X.simple_letter_pdf(f, "RENT RECEIPTS (Apr - Nov 2026)", {"name": "Rent receipts", "address": "For HRA exemption, FY 2026-27"},
                            [f"Received from {p['name']} the monthly rent of Rs {per:,.0f} for the residence below.",
                             "Mode: bank transfer every month by the 5th.", f"Tenant: {p['name']}, employee {code}"],
                            (["Month", "Rent (Rs)", "Paid on", "Mode"], [40 * 2.835, 40 * 2.835, 40 * 2.835, 40 * 2.835],
                             [(f"{m} 2026", f"{per:,.2f}", f"05 {m} 2026", "NEFT") for m in months] + [("Total", f"{amount:,.2f}", "", "")]),
                            sign="Landlord's signature")
    elif kind == "lic":
        f = d / f"{code}_life_insurance_premium_receipt.pdf"
        X.simple_letter_pdf(f, "PREMIUM PAID CERTIFICATE", {"name": "Bharat Jeevan Life Assurance (demo)",
                                                            "address": "Branch 912, Pune", "phone": "1800-000-0101"},
                            [f"Policy holder: {p['name']}", f"Policy no.: BJL-{EMP.get(code, 0):04d}-77120{len(code)}",
                             "Plan: Endowment 20 years", "Certified that the premium below was received for FY 2026-27."],
                            (["Due date", "Premium (Rs)", "Received", "Receipt no."], [40 * 2.835] * 4,
                             [("15 Jul 2026", f"{amount:,.2f}", "12 Jul 2026", f"BJL{EMP.get(code, 0)}0712"),
                              ("Total", f"{amount:,.2f}", "", "")]), sign="Branch manager")
    elif kind == "health":
        f = d / f"{code}_health_insurance_80D.pdf"
        X.simple_letter_pdf(f, "PREMIUM CERTIFICATE u/s 80D", {"name": "Suraksha Health Insurance (demo)", "address": "Mumbai",
                                                              "phone": "1800-000-0202"},
                            [f"Proposer: {p['name']}", "Policy: Family Health Shield (floater)" if item == "80d_self" else
                             "Policy: Senior Citizen Red Carpet (parents)", "Premium paid by net banking (non-cash)."],
                            (["Period", "Premium incl. GST (Rs)"], [80 * 2.835, 60 * 2.835],
                             [("01 Jun 2026 - 31 May 2027", f"{amount:,.2f}"), ("Total", f"{amount:,.2f}")]), sign="Authorised signatory")
    elif kind == "homeloan":
        f = d / f"{code}_home_loan_certificate.pdf"
        X.simple_letter_pdf(f, "PROVISIONAL HOME LOAN INTEREST CERTIFICATE", {"name": "Griha Housing Finance (demo)",
                                                                              "address": "Hyderabad / Pune"},
                            [f"Borrower: {p['name']}", "Loan account: GHF/HL/2019/" + str(40000 + EMP.get(code, 0)),
                             "Property: self-occupied", "FY 2026-27 (provisional)"],
                            (["Component", "Amount (Rs)"], [90 * 2.835, 50 * 2.835],
                             [("Principal (80C)", "110,000.00" if code == "H2003" else "95,000.00"),
                              ("Interest (24(b))", f"{(165000 if code == 'H2003' else 180000):,.2f}"),
                              ("Total EMI paid", f"{(275000 if code == 'H2003' else 275000):,.2f}")]), sign="Branch manager")
    elif kind == "ppf":
        f = d / f"{code}_ppf_passbook.jpg"
        X.passbook_photo(f, "PUBLIC PROVIDENT FUND - PASSBOOK (demo bank)", p["name"], "PPF-0071" + str(EMP.get(code, 0)),
                         [("05-04-2026", "By transfer", "20,000.00", "3,42,110.00"), ("05-07-2026", "By transfer", "20,000.00", "3,62,110.00"),
                          ("05-10-2026", "By transfer", "20,000.00", "3,82,110.00")])
    elif kind == "elss":
        f = d / f"{code}_elss_statement.pdf"
        X.simple_letter_pdf(f, "ELSS - ACCOUNT STATEMENT", {"name": "Navratna Mutual Fund (demo)", "address": "Mumbai"},
                            [f"Investor: {p['name']}", "Scheme: Navratna Tax Saver Fund - Direct Growth"],
                            (["Date", "Amount (Rs)", "Units"], [50 * 2.835, 50 * 2.835, 40 * 2.835],
                             [("10 Jun 2026", f"{amount / 3:,.2f}", "182.551"), ("10 Aug 2026", f"{amount / 3:,.2f}", "176.902"),
                              ("10 Oct 2026", f"{amount / 3:,.2f}", "171.330"), ("Total", f"{amount:,.2f}", "")]), sign="")
    elif kind == "nps":
        f = d / f"{code}_nps_contribution.pdf"
        X.simple_letter_pdf(f, "NPS TIER I - CONTRIBUTION STATEMENT", {"name": "NPS statement (demo)", "address": "CRA summary"},
                            [f"Subscriber: {p['name']}", "PRAN: 1100 0000 " + str(4000 + EMP.get(code, 0)),
                             "Voluntary contributions for 80CCD(1B)"],
                            (["Date", "Amount (Rs)"], [70 * 2.835, 50 * 2.835],
                             [("12 Sep 2026", "25,000.00"), ("14 Nov 2026", "25,000.00"), ("Total", f"{amount:,.2f}")]), sign="")
    else:
        f = d / f"{code}_form_12B_previous_employer.pdf"
        X.simple_letter_pdf(f, "FORM 12B - SALARY FROM THE PREVIOUS EMPLOYER", {"name": "Vertex CAD Solutions Pvt Ltd (demo)",
                                                                              "address": "Gachibowli, Hyderabad", "pan": "AACCV1234Q"},
                            [f"Employee: {p['name']}", "Period: 01 Apr 2026 - 30 Sep 2026", "TAN of the employer: HYDV01234E"],
                            (["Particulars", "Amount (Rs)"], [90 * 2.835, 50 * 2.835],
                             [("Salary paid", "395,000.00"), ("PF (employee)", "21,600.00"), ("Professional tax", "1,200.00"),
                              ("TDS deducted", "8,200.00")]), sign="For the previous employer")
    return f


@safe("tax declarations")
def tax():
    if done("tax"):
        return verify_tax()
    fy = "2026-27"
    res = {"declarations": {}, "proofs": {}}
    for code, regime, items_, rent, prev, senior_par, proofs in TAX:
        def one():
            body = {"items": items_}
            if rent:
                body["rent"] = rent
            if prev:
                body["prev_employer"] = prev
            if senior_par:
                body["senior_parents"] = True
            d = call(code, "PUT", "/tax/me", params={"fy": fy}, json=body)
            if regime != d["regime"]:
                if d.get("regime_locked"):
                    req("POST", f"/tax/declarations/{d['id']}/unlock")      # HR unlocks one change after 30 Apr
                d = call(code, "PUT", "/tax/me", params={"fy": fy}, json={"regime": regime})
            pids = []
            for item, amount, kind in proofs:
                f = _proof(code, item, amount, kind)
                r = call(code, "POST", "/tax/me/proofs", params={"fy": fy}, data={"item": item, "amount": str(amount)},
                         files=fileparam(f))
                pids.append({"id": r["proof"]["id"], "item": item, "amount": amount, "file": str(f)})
            d = call(code, "POST", "/tax/me/submit", params={"fy": fy})
            return {"decl": {"id": d["id"], "regime": d["regime"], "status": d["status"]}, "proofs": pids}
        v = step("tax", code, one)
        res["declarations"][code], res["proofs"][code] = v["decl"], v["proofs"]
    # HR checks some proofs: accepted, accepted in part, rejected; the rest wait
    reviews = {("P1001", "80c_lic"): ("accepted", None, None), ("P1001", "24b"): ("accepted", None, None),
               ("H2003", "24b"): ("accepted", None, None), ("H2003", "80c_home_principal"): ("accepted", None, None),
               ("P1033", "rent"): ("rejected", None, "Receipts for Apr-Jul are not signed by the landlord: send signed copies"),
               ("H2006", "rent"): ("accepted", 75000, "Apr receipt is for the old flat; Rs 75,000 accepted")}
    done_rev, waiting = [], []
    for code, pl in res["proofs"].items():
        for pr in pl:
            rv = reviews.get((code, pr["item"]))
            if rv:
                body = {"status": rv[0], "note": rv[2]}
                if rv[1] is not None:
                    body["accepted_amount"] = rv[1]
                step("tax", f"review{pr['id']}", lambda: bool(req("POST", f"/tax/proofs/{pr['id']}/review", json=body)))
                done_rev.append(f"{code} {pr['item']} {rv[0]}")
            else:
                waiting.append({"proof": pr["id"], "who": f"{code} {name(code)}", "item": pr["item"], "amount": pr["amount"],
                                "act": "HR / payroll checks the proof (Tax -> declarations)"})
    res["reviewed"], res["waiting"] = done_rev, waiting
    mark("tax", res)
    pending(tax_proofs=waiting)
    return verify_tax()


def verify_tax():
    res = _mine()["stage3"].get("tax") or {}
    lst = req("GET", "/tax/declarations", params={"fy": "2026-27"})
    rows = lst["rows"]
    regimes = {}
    for r in rows:
        regimes[r["regime"]] = regimes.get(r["regime"], 0) + 1
    waiting = sum(r.get("proofs_pending", 0) for r in rows)
    files, notes = [], []
    for code in ("P1001", "H2003"):
        r = call(code, "GET", "/tax/me/statement.pdf", params={"fy": "2026-27"}, raw=True)
        p = save_download(r, "tax", f"{code}_tax_statement_2026-27.pdf")
        ok_, note = check_pdf(p, D.BY_CODE[code]["name"].split()[0])
        notes.append(note)
        files.append(p)
    one = res.get("proofs", {}).get("P1033", [{}])[0]
    if one.get("id"):
        r = req("GET", f"/tax/proofs/{one['id']}/file", raw=True)
        files.append(save_download(r, "tax", f"P1033_proof_{one['id']}.pdf"))
        notes.append(check_pdf(files[-1], "rent")[1])
    d = req("GET", f"/tax/declarations/{res['declarations']['P1001']['id']}")
    comp = d.get("computation") or {}
    record(STAGE, "tax declarations", len(rows) >= 8 and waiting >= 3,
           f"{len(rows)} declarations, regimes {regimes}, proofs waiting for HR {waiting}; reviewed {res.get('reviewed')}; "
           f"Rajesh's better regime: {comp.get('better')}; downloads: {notes}", files)


# ─────────────────────────────────────────────────────────────── 5. vault

VAULT = [  # code, kind, number, country, issue, expiry, card style, extra lines, HR action
    ("P1012", "national_id", "0412 7788 9031", "IN", None, None, "aadhaar", ["Address: Chakan, Pune (demo)"], "verify"),
    ("P1013", "national_id", "ZZZPK0000Z", "IN", None, None, "pan", ["Father's name: Dnyaneshwar Kale"], None),
    ("P1030", "forklift_licence", "FL/PUN/2023/00451", "IN", "2023-07-01", "2027-06-30", "licence",
     ["Class: Forklift up to 5 t", "Issued by: Demo Training Institute"], None),
    ("P1027", "trade_certificate", "ITI/ELEC/2011/04412", "IN", "2011-07-15", None, "licence",
     ["Trade: Electrician (NCVT-style, demo)"], "verify"),
    ("H2010", "passport", "Z0000412", "IN", "2021-03-09", "2031-03-08", "passport", ["Place of issue: Hyderabad"], None),
    ("D3006", "passport", "Z0000918", "IN", "2019-05-21", "2029-05-20", "passport", ["Place of issue: Dubai (consulate)"], "verify"),
    ("D3006", "visa", "201/2024/0000771", "AE", "2024-12-23", "2026-12-22", "visa", ["Sponsor: Shreeji Auto Components FZE"], None),
    ("D3006", "residence_id", "784-0000-0000918-1", "AE", "2024-12-23", "2026-12-22", "emirates", ["Nationality: India"], "verify"),
    ("D3007", "passport", "P0000221A", "PH", "2022-01-10", "2032-01-09", "passport", ["Place of issue: DFA Manila (demo)"], "verify"),
    ("D3007", "residence_id", "784-0000-0000221-4", "AE", "2025-01-08", "2027-01-07", "emirates", ["Nationality: Philippines"], None),
    ("D3003", "passport", "A00004410", "EG", "2020-08-02", "2027-08-01", "passport", ["Place of issue: Cairo (demo)"], None),
    ("D3003", "visa", "201/2023/0004410", "AE", "2023-09-10", "2027-09-09", "visa", ["Sponsor: Shreeji Auto Components FZE"], "verify"),
    ("D3002", "passport", "P0000877B", "PH", "2018-06-11", "2028-06-10", "passport", ["Place of issue: DFA Manila (demo)"], "reject"),
]


@safe("document vault")
def vault():
    if done("vault"):
        return verify_vault()
    res = {"docs": [], "pending": []}
    for code, kind, number, country, issue, expiry, style, extra, action in VAULT:
        p = D.BY_CODE[code]
        f = UP / "vault" / f"{code}_{kind}.jpg"

        def one():
            X.id_specimen(f, style, p["name"], number, p["dob"], p["gender"].title(), extra,
                          issued=issue or "", expiry=expiry or "", country={"IN": "INDIA", "PH": "PHILIPPINES", "EG": "EGYPT",
                                                                             "AE": "UAE"}[country])
            data = {"kind": kind, "number": number, "issuing_country": country, "notes": "Uploaded from the phone app"}
            if issue:
                data["issue_date"] = issue
            if expiry:
                data["expiry_date"] = expiry
            r = call(code, "POST", "/vault/me/documents", data=data, files=fileparam(f))
            did = (r.get("document") or r)["id"]
            hr = who("D3005") if code.startswith("D") else ADMIN
            if action == "verify":
                req("POST", f"/vault/documents/{did}/verify", as_=hr)
            elif action == "reject":
                req("POST", f"/vault/documents/{did}/reject", as_=hr,
                    json={"reason": "The photo page is cut off at the bottom; please scan the full page again"})
            return did
        did = step("vault", f"{code}-{kind}", one)
        if not action:
            res["pending"].append({"document": did, "who": f"{code} {p['name']}", "kind": kind, "expiry": expiry,
                                   "act": "HR verifies or rejects (Documents -> check)" + (" - Rania (UAE HR) for Dubai" if code.startswith("D") else "")})
        res["docs"].append({"id": did, "code": code, "kind": kind, "action": action or "pending", "file": str(f)})
    mark("vault", res)
    pending(vault_documents=res["pending"])
    return verify_vault()


def verify_vault():
    res = _mine()["stage3"].get("vault") or {}
    q = items(req("GET", "/vault/queue"))
    d = req("GET", f"/vault/employees/{EMP['D3006']}")
    docs = d.get("current") or d.get("documents") or items(d)
    soon = [x for x in docs if x.get("expiry_date") and x["expiry_date"] <= "2026-12-31"]
    first = res["docs"][0]
    r = req("GET", f"/vault/documents/{first['id']}/file", raw=True)
    p = save_download(r, "vault", f"downloaded_{first['code']}_{first['kind']}.jpg")
    same = p.read_bytes() == Path(first["file"]).read_bytes()
    statuses = {}
    for x in res["docs"]:
        statuses[x["action"]] = statuses.get(x["action"], 0) + 1
    record(STAGE, "document vault", len(q) >= 3 and bool(soon) and same,
           f"{len(res['docs'])} documents uploaded ({statuses}); HR queue {len(q)}; D3006 expiring by Dec: "
           f"{[(x.get('kind'), x.get('expiry_date')) for x in soon]}; download matches upload: {same}", [p])


# ─────────────────────────────────────────────────────────────── 6. benefits

@safe("benefits and group insurance")
def benefits():
    if done("benefits"):
        return verify_benefits()
    pay_hr = who("H2005")
    plan = step("benefits", "plan", lambda: req("POST", "/benefits/plans", as_=pay_hr, json={
        "kind": "health", "name": "Group Mediclaim (GMC) 2026-27 - India", "insurer": "Suraksha General Insurance Co. (demo)",
        "policy_no": "GMC/2026/SAC/00412", "tpa_name": "CareLink TPA Services (demo)", "tpa_helpline": "1800-000-0303",
        "claim_url": "https://claims.example.com/shreeji", "valid_from": "2026-04-01", "valid_to": "2027-03-31",
        "window_from": "2026-11-16", "window_to": "2026-12-15", "cover_type": "floater", "sum_insured": 300000,
        "mandatory": False, "entity_id": 1,
        "premium": {"mode": "flat", "gst": 18, "flat": {"self": 4200, "spouse": 4200, "child": 2600, "parent": 9800},
                    "employer": {"self": 100, "spouse": 100, "child": 100, "parent": 0}},
        "dependants": {"spouse": True, "children": 2, "child_age": 25, "parents": "either"}, "recovery": "monthly"}))
    res = {"plan": plan["id"], "changes": [], "pending": []}
    fam = {"P1033": [("Amit Kulkarni", "spouse", "1990-02-14", "male"), ("Aarav Kulkarni", "child", "2019-08-03", "male")],
           "P1011": [("Emily Johnson", "spouse", "1993-05-22", "female")],
           "P1010": [("Robert Johnson", "father", "1962-10-01", "male"), ("Mary Johnson", "mother", "1965-03-17", "female")],
           "H2003": [("Suresh Rao", "spouse", "1986-12-09", "male"), ("Ananya Rao", "child", "2014-04-11", "female"),
                     ("Karthik Rao", "child", "2017-09-26", "male")],
           "H2004": [("Swapna Goud", "spouse", "1996-07-30", "female"), ("Laxmi Goud", "mother", "1968-01-05", "female")],
           "H2010": [],
           "H2009": [("Padmaja Vardhan", "spouse", "1985-11-20", "female"), ("Rishi Vardhan", "child", "2013-02-02", "male")]}
    approve_now = {"P1033", "H2003", "P1011", "H2010"}
    for code, deps in fam.items():
        def one():
            ids = []
            for nm, rel, dob, g in deps:
                d = call(code, "POST", "/benefits/me/dependants", json={"name": nm, "relation": rel, "date_of_birth": dob,
                                                                        "gender": g})
                ids.append(d["id"])
            pv = call(code, "POST", "/benefits/me/preview", json={"plan_id": plan["id"], "dependant_ids": ids})
            c = call(code, "POST", "/benefits/me/changes", json={"plan_id": plan["id"], "reason": "window",
                                                               "dependant_ids": ids, "note": "Enrolling in the yearly window"})
            row = {"change": c["id"], "code": code, "dependants": len(ids), "premium_total": pv.get("total"),
                   "employee_share": pv.get("employee"), "status": "requested"}
            if code in approve_now:
                req("POST", f"/benefits/changes/{c['id']}/approve")
                row["status"] = "approved"
            return row
        row = step("benefits", code, one)
        if row["status"] == "requested":
            res["pending"].append({"change": row["change"], "who": f"{code} {name(code)}", "dependants": row["dependants"],
                                   "act": "Pay HR approves / rejects (Payroll -> Benefits -> changes)"})
        res["changes"].append(row)
    for code in ("P1001", "H2002"):                          # HR enrols two managers directly (self only)
        r = step("benefits", f"hr-{code}", lambda: req("POST", "/benefits/enrol", as_=pay_hr, json={
            "employee_id": EMP[code], "plan_id": plan["id"], "dependant_ids": [], "reason": "hr", "note": "Self cover"}))
        res["changes"].append({"change": r.get("id"), "code": code, "status": r.get("status"), "by": "HR"})
    mark("benefits", res)
    pending(benefit_changes=res["pending"])
    return verify_benefits()


def verify_benefits():
    res = _mine()["stage3"].get("benefits") or {}
    pid = res["plan"]
    mem = items(req("GET", "/benefits/members", params={"plan_id": pid}))
    ch = items(req("GET", "/benefits/changes", params={"status": "requested"}))
    rep = req("GET", "/benefits/report", params={"plan_id": pid})
    r = req("GET", f"/benefits/plans/{pid}/members.xlsx", raw=True)
    p = save_download(r, "benefits", "GMC_2026-27_members.xlsx")
    ok_x, note = check_xlsx(p, "Kulkarni")
    me = call("P1033", "GET", "/benefits/me")
    record(STAGE, "benefits and group insurance", len(mem) >= 5 and len(ch) >= 2 and ok_x,
           f"plan {pid}; {len(mem)} members; {len(ch)} changes waiting for HR; report employer {rep.get('employer')} "
           f"employee {rep.get('employee')}; Snehal sees {len(me.get('plans', []))} plan(s), {len(me.get('dependants', []))} "
           f"dependants; {note}", [p])


# ─────────────────────────────────────────────────────────────── 7. helpdesk

@safe("helpdesk tickets")
def helpdesk():
    if done("helpdesk"):
        return verify_helpdesk()
    cats = {c["name"]: c["id"] for c in req("GET", "/help/categories")}
    cat = lambda *names: next((cats[n] for n in names if n in cats), next(iter(cats.values())))  # noqa: E731
    d = UP / "helpdesk"
    files = {
        "payslip": (X.screenshot(d / "P1013_payslip_oct_night_allowance.png", "Payslip - October 2026",
                                 [("Basic + DA", "16,420.00"), ("HRA", "0.00"), ("Night shift allowance", "0.00"),
                                  ("Overtime", "1,280.00"), ("PF", "-1,970.00"), ("Net pay", "17,190.00")],
                                 "Night shift allowance missing for 6 nights", highlight=2), d / "P1013_payslip_oct_night_allowance.png")[1],
        "pf": (X.screenshot(d / "P1015_pf_passbook.png", "PF passbook (member portal)",
                            [("Member ID", "PUPUN09876540001051"), ("Name", "DATTATRAY SALUNKHE"), ("UAN", "10xxxxxxxx42"),
                             ("Payslip shows", "PUPUN09876540000015")], "Member ID on the payslip is different", highlight=3),
               d / "P1015_pf_passbook.png")[1],
        "cheque": (X.cheque_specimen(d / "H2004_cancelled_cheque_hdfc.jpg", "Demo Bank (HDFC-style)", "HDFC0001234",
                                     "50100000123456", "SRINIVAS GOUD"), d / "H2004_cancelled_cheque_hdfc.jpg")[1],
        "laptop": (X.error_photo(d / "H2011_laptop_blue_screen.jpg", ["Your PC ran into a problem and needs to restart.",
                                                                    "Stop code: DRIVER_IRQL_NOT_LESS_OR_EQUAL (demo)",
                                                                    "What failed: netwlan.sys"]), d / "H2011_laptop_blue_screen.jpg")[1],
        "leave": (X.screenshot(d / "P1022_leave_balance.png", "My leave balance",
                               [("Casual leave", "3 of 7"), ("Sick leave", "6 of 7"), ("Earned leave", "8.5"),
                                ("CL taken this year", "4 (I took 1)")], "CL used looks wrong", highlight=0, bar=(56, 118, 29)),
                  d / "P1022_leave_balance.png")[1],
        "shoes": d / "P1029_safety_shoes.jpg",
    }
    X.receipt_photo(files["shoes"], "Stores issue slip (demo)", ["Pune Plant - PPE"], [("Safety shoes size 9 (issued Mar)", 1, 0)],
                    "Rs", date(2026, 3, 12), "10:02", "PPE-0312", ["Sole torn after 8 months"], paid_by="ISSUE")
    T = [  # code, category, subject, description, priority, file, outcome
        ("P1013", cat("Payroll"), "October payslip: night shift allowance missing",
         "I worked 6 nights in C shift in October (relieving Santosh sir's team) but the night shift allowance is 0 on my payslip.",
         "normal", "payslip", "resolved"),
        ("P1015", cat("Payroll"), "PF member ID on payslip is wrong",
         "The PF number on my payslip ends 0000015 but the PF portal shows 0001051. Please correct it before the next ECR.",
         "urgent", "pf", "in_progress"),
        ("H2004", cat("Payroll", "HR"), "Change salary account to new bank",
         "I have closed my SBI account. Please pay my salary to the new account (cancelled cheque attached) from December.",
         "normal", "cheque", "resolved"),
        ("H2011", cat("IT"), "Laptop shows a blue screen after the Windows update",
         "Since yesterday's update my laptop restarts with a blue screen every 10-15 minutes. Photo attached.",
         "urgent", "laptop", "open"),
        ("P1022", cat("HR", "Attendance"), "Leave balance wrong - CL",
         "The app shows 4 casual leaves taken this year but I took only 1 (on 14 Oct). Please check.",
         "normal", "leave", "waiting"),
        ("D3007", cat("HR"), "Salary certificate for Emirates ID renewal",
         "My Emirates ID expires in January. The typing centre needs a salary certificate in English.",
         "normal", None, "resolved"),
        ("H2010", cat("Payroll"), "Form 16 for FY 2025-26 needed for home loan",
         "The bank wants Form 16 (Part A and B) for last year. Can you share it?", "normal", None, "resolved"),
        ("P1029", cat("HR", "Facilities"), "Safety shoes torn - need a new pair",
         "The sole of my safety shoes came off. Issue slip attached. Size 9.", "normal", "shoes", "open"),
        ("P1033", cat("Payroll"), "When will my travel claim be paid?",
         "My Hyderabad trip claim was approved. Will it come with the November salary?", "normal", None, "resolved"),
        ("P1012", cat("Payroll"), "Daily wage revision not applied in October",
         "The new daily rate from 1 Oct (Rs 780) is not in my October pay. It still shows the old rate.",
         "normal", None, "open"),
        ("D3006", cat("HR"), "Visa renewal - status?",
         "My residence visa and Emirates ID expire on 22 Dec. Has the PRO started the renewal? I need to travel in January.",
         "urgent", None, "in_progress"),
        ("P1036", cat("HR"), "Need a gate pass / ID card",
         "I joined through Sai Manpower. Security asks for an ID card every day at the gate.", "normal", None, "open"),
    ]
    replies = {
        "resolved": "Checked and corrected. You will see it in the next payslip / your documents. Closing the ticket.",
        "in_progress": "Thanks, we are checking this with the team and will update you within two working days.",
        "waiting": "Can you share the dates of the leaves the app shows? A screenshot of the leave history helps.",
    }
    res = {"tickets": [], "pending": []}
    for code, cid, subj, desc, prio, fkey, outcome in T:
        fp = {"files": [("files", (files[fkey].name, files[fkey].read_bytes(), mime(files[fkey])))]} if fkey else {}
        tid = step("helpdesk", f"{code}-new", lambda: call(code, "POST", "/help/tickets", data={
            "category_id": str(cid), "subject": subj, "description": desc, "priority": prio}, **fp)["id"])
        def answer():
            if outcome not in replies:
                return True
            hr = who("D3005") if code == "D3007" else ADMIN
            req("POST", f"/help/tickets/{tid}/messages", as_=hr, data={"body": replies[outcome]})
            if outcome == "waiting":
                req("POST", f"/help/tickets/{tid}/status", as_=hr, json={"status": "waiting", "note": "Asked for dates"})
            if outcome == "resolved":
                req("POST", f"/help/tickets/{tid}/status", as_=hr, json={"status": "resolved", "note": "Done"})
                if code in ("P1013", "H2010", "D3007"):
                    call(code, "POST", f"/help/tickets/{tid}/rate", json={"rating": 5 if code != "P1013" else 4,
                                                                          "comment": "Thank you, quick help"})
            return True
        step("helpdesk", f"{code}-answered", answer)
        t = call(code, "GET", f"/help/tickets/{tid}")
        res["tickets"].append({"id": tid, "number": t.get("number"), "code": code, "status": t["status"]})
        if t["status"] not in ("resolved", "closed"):
            res["pending"].append({"ticket": tid, "number": t.get("number"), "who": f"{code} {name(code)}", "subject": subj,
                                   "status": t["status"], "act": "HR / IT replies and resolves"})
    mark("helpdesk", res)
    pending(helpdesk_tickets=res["pending"])
    return verify_helpdesk()


def verify_helpdesk():
    res = _mine()["stage3"].get("helpdesk") or {}
    q = items(req("GET", "/help/tickets", params={"scope": "queue"}))
    by = {}
    for t in q:
        by[t["status"]] = by.get(t["status"], 0) + 1
    first = next(t for t in res["tickets"] if t["code"] == "P1013")
    t = req("GET", f"/help/tickets/{first['id']}")
    f = (t["messages"][0].get("files") or [{}])[0]
    files = []
    if f.get("url"):
        r = req("GET", f["url"], raw=True)
        files.append(save_download(r, "helpdesk", f"ticket{first['id']}_{f.get('name', 'file')}"))
    rep = req("GET", "/help/report", params={"start": "2026-11-01", "end": "2026-11-30"})
    record(STAGE, "helpdesk tickets", len(res["tickets"]) >= 10 and len(res["pending"]) >= 4 and bool(files),
           f"{len(res['tickets'])} tickets; queue by status {by}; open for the browser {len(res['pending'])}; "
           f"attachment downloaded {[p.name for p in files]} ({files[0].stat().st_size if files else 0} bytes); "
           f"report rows {len(rep.get('rows', []))}", files)


# ─────────────────────────────────────────────────────────────── 8. payees and bills

PAYEES = [
    {"key": "security", "name": "Vigilant Shield Security Services", "pan": "AAHFV4127K", "payee_type": "firm",
     "category": "contractor", "email": "accounts@vigilantshield.example", "phone": "+919822300411",
     "gstin": "27AAHFV4127K1Z3", "bank_name": "Bank of Maharashtra", "bank_account": "60123456789", "bank_ifsc": "MAHB0001402",
     "address": "Sr. No. 112, Nanekarwadi, Chakan, Pune 410501", "notes": "Security guards at Pune Plant (8 guards + supervisor)"},
    {"key": "canteen", "name": "Annapurna Caterers (Sunanda Shinde)", "pan": "BXCPS6620H", "payee_type": "individual",
     "category": "contractor", "email": "annapurna.caterers@example.com", "phone": "+919890441122",
     "gstin": "27BXCPS6620H1Z7", "bank_name": "Kotak Mahindra Bank", "bank_account": "4411223344", "bank_ifsc": "KKBK0001779",
     "address": "Shop 4, Ambethan Chowk, Chakan, Pune 410501", "notes": "Plant canteen: lunch, dinner and tea for all shifts"},
    {"key": "cnc", "name": "Precision CNC Care (Mahesh Gokhale)", "pan": "AJKPG3318B", "payee_type": "individual",
     "category": "technical", "email": "service@precisioncnc.example", "phone": "+919765012345",
     "gstin": "27AJKPG3318B1ZQ", "bank_name": "HDFC Bank", "bank_account": "50100411223344", "bank_ifsc": "HDFC0001205",
     "address": "Gala 9, Bhosari MIDC, Pune 411026", "notes": "CNC / VMC preventive maintenance (AMC) and breakdown calls"},
    {"key": "designer", "name": "Ananya Desai", "pan": "CQDPD8842N", "payee_type": "individual", "category": "professional",
     "email": "ananya.designs@example.com", "phone": "+919819771200", "gstin": "",
     "bank_name": "ICICI Bank", "bank_account": "001501778899", "bank_ifsc": "ICIC0000015",
     "address": "Baner, Pune 411045", "notes": "Freelance graphic designer: brochures, catalogue, trade-fair stand"},
    {"key": "it", "name": "Kiran Rao (IT consultant)", "pan": "AFRPR2209C", "payee_type": "individual",
     "category": "professional", "email": "kiran.rao.it@example.com", "phone": "+919849090807",
     "gstin": "36AFRPR2209C1Z5", "bank_name": "Axis Bank", "bank_account": "917010055443322", "bank_ifsc": "UTIB0000553",
     "address": "Kondapur, Hyderabad 500084", "notes": "Monthly IT retainer: servers, firewall, Microsoft 365 admin"},
]

BILLS = [  # payee key, number, date, period, lines, gst %, inter-state, approve?
    ("agency", "SMS/26-27/1187-10", "2026-11-03", "01-31 Oct 2026",
     [("Contract labour - helpers (3 x 26 days)", "998519", 78, 600.0), ("Service charge 10 %", "998519", 1, 4680.0)], 18, False, True),
    ("security", "VSS/26-27/0142", "2026-11-02", "01-31 Oct 2026",
     [("Security guard 12-hour shifts", "998525", 208, 812.5), ("Security supervisor shifts", "998525", 26, 1100.0)], 18, False, True),
    ("security", "VSS/26-27/0167", "2026-11-30", "01-30 Nov 2026",
     [("Security guard 12-hour shifts", "998525", 200, 812.5), ("Security supervisor shifts", "998525", 25, 1100.0),
      ("Extra guards for Diwali holidays", "998525", 8, 812.5)], 18, False, False),
    ("canteen", "AC/1026", "2026-11-01", "01-31 Oct 2026",
     [("Lunch / dinner meals", "996331", 1560, 85.0), ("Tea and snacks", "996331", 2380, 18.0)], 5, False, True),
    ("canteen", "AC/1031", "2026-11-07", "Diwali 2026",
     [("Diwali sweet boxes (1 kg)", "996331", 70, 520.0), ("Diwali lunch special", "996331", 160, 140.0)], 5, False, False),
    ("cnc", "PCC/2026/088", "2026-10-28", "Oct 2026 AMC visit",
     [("Preventive maintenance - 6 CNC lathes", "998717", 6, 4500.0), ("Spindle alignment check VMC-2", "998717", 1, 6000.0),
      ("Way-lube pump seal kit", "8413", 1, 5000.0)], 18, False, True),
    ("cnc", "PCC/2026/097", "2026-11-21", "Breakdown 21 Nov",
     [("Breakdown call - CNC-04 spindle bearing", "998717", 1, 9500.0), ("Spindle bearing set (supplied)", "8482", 1, 13000.0)],
     18, False, False),
    ("designer", "AD-2026-014", "2026-10-15", "Oct 2026",
     [("Product brochure redesign (8 pages)", "998391", 1, 28000.0), ("Catalogue cover and icons", "998391", 1, 14000.0)],
     0, False, True),
    ("designer", "AD-2026-019", "2026-11-20", "Nov 2026",
     [("Trade-fair stand graphics (ACMA Pune)", "998391", 1, 26000.0), ("Banner and standee files", "998391", 1, 6000.0)],
     0, False, False),
    ("it", "KR/IT/2610", "2026-11-01", "Oct 2026",
     [("IT retainer - October (servers, firewall, M365)", "998313", 1, 65000.0), ("On-site visit Pune plant (2 days)", "998313", 2, 10000.0)],
     18, True, True),
    ("it", "KR/IT/2611", "2026-11-30", "Nov 2026",
     [("IT retainer - November (servers, firewall, M365)", "998313", 1, 65000.0)], 18, True, False),
]


@safe("payees and vendor bills")
def payees():
    if done("payees"):
        return verify_payees()
    entry = who("H2005")                                        # Anusha enters, the HR Head approves (maker / checker)
    ids, seller = {}, {}
    def agency():
        ag = req("POST", f"/payees/from-agency/{state['agency']['id']}", as_=entry)
        req("PUT", f"/payees/{ag['id']}", as_=entry, json={"pan": "ABCFS1234K", "bank_name": "Bank of Maharashtra",
                                                             "bank_account": "60887766554", "bank_ifsc": "MAHB0000512",
                                                             "entity_id": 1})
        return ag["id"]
    ids["agency"] = step("payees", "agency", agency)
    seller["agency"] = {"name": D.AGENCY["name"], "address": "Office 12, Kharabwadi, Chakan, Pune 410501",
                        "gstin": D.AGENCY["gstin"], "pan": "ABCFS1234K", "phone": D.AGENCY["phone"],
                        "email": D.AGENCY["email"], "bank_name": "Bank of Maharashtra", "bank_account": "60887766554",
                        "bank_ifsc": "MAHB0000512"}
    for p in PAYEES:
        body = {k: v for k, v in p.items() if k not in ("key", "address")}
        body["entity_id"] = 1
        ids[p["key"]] = step("payees", p["key"], lambda: req("POST", "/payees", as_=entry, json=body)["id"])
        seller[p["key"]] = {"name": p["name"], "address": p["address"], "gstin": p["gstin"] or None, "pan": p["pan"],
                            "phone": p["phone"], "email": p["email"], "bank_name": p["bank_name"],
                            "bank_account": p["bank_account"], "bank_ifsc": p["bank_ifsc"]}
    res = {"payees": ids, "bills": [], "pending": []}
    for key, number, day, period, lines, gst, inter, approve in BILLS:
        f = UP / "bills" / f"{key}_{number.replace('/', '-')}.pdf"
        t = X.tax_invoice(f, seller[key], {**COMPANY, "state": "Maharashtra (27)" if not inter else "Maharashtra (27) - inter-state"},
                          number, date.fromisoformat(day), lines, gst, inter_state=inter, period=period)
        cat = {"agency": "contractor", "security": "contractor", "canteen": "contractor", "cnc": "technical",
               "designer": "professional", "it": "professional"}[key]
        prev = req("GET", "/payees/tds-preview", as_=entry, params={"payee_id": ids[key], "category": cat,
                                                                    "amount": t["taxable"], "bill_date": day})
        body = {"payee_id": ids[key], "number": number, "bill_date": day, "category": cat, "amount": t["taxable"],
                "gst": t["gst"], "entity_id": 1, "location_id": state["sites"]["hyd" if key == "it" else "pune"],
                "department": {"security": "HR & Admin", "canteen": "HR & Admin", "agency": "Production", "cnc": "Maintenance",
                               "designer": "Sales & Marketing", "it": "IT"}[key], "note": f"Period: {period}"}
        if key == "agency":
            body["check_month"] = "2026-10"
        def one():
            b = req("POST", "/payees/bills", as_=entry, json=body)
            b = req("POST", f"/payees/bills/{b['id']}/file", as_=entry, files=fileparam(f))
            if approve:
                b = req("POST", f"/payees/bills/{b['id']}/approve")
            return {"id": b["id"], "payee": key, "number": number, "date": day, "amount": b["amount"], "gst": b["gst"],
                    "tds": b["tds"], "tds_rate": b["tds_rate"], "section": (b.get("tds_working") or {}).get("section_code"),
                    "net": b["net"], "status": b["status"], "preview_tds": prev.get("tds"), "file": str(f),
                    "working": (b.get("tds_working") or {}).get("text")}
        row = step("payees", number, one)
        res["bills"].append(row)
        if row["status"] == "draft":
            res["pending"].append({"bill": row["id"], "payee": seller[key]["name"], "number": number, "net": row["net"],
                                   "act": "HR Head (admin@company.com) approves (entered by Anusha), then pay HR pays "
                                          "(payment batch needs 2-step sign-in)"})
    mark("payees", res)
    pending(payee_bills_to_approve=res["pending"],
            payee_bills_approved_unpaid=[{"bill": b["id"], "number": b["number"], "net": b["net"]}
                                         for b in res["bills"] if b["status"] == "approved"])
    return verify_payees()


def verify_payees():
    res = _mine()["stage3"].get("payees") or {}
    bills = req("GET", "/payees/bills")
    by = {}
    for b in bills:
        by[b["status"]] = by.get(b["status"], 0) + 1
    notes, bad = [], []
    expect = {"contractor": {"individual": 1.0, "firm": 2.0}, "technical": {"individual": 2.0}, "professional": {"individual": 10.0}}
    types = {"agency": "firm", "security": "firm", "canteen": "individual", "cnc": "individual", "designer": "individual",
             "it": "individual"}
    for b in res["bills"]:
        cat = {"agency": "contractor", "security": "contractor", "canteen": "contractor", "cnc": "technical",
               "designer": "professional", "it": "professional"}[b["payee"]]
        want = expect[cat][types[b["payee"]]]
        live = next((x for x in bills if x["id"] == b["id"]), {})
        notes.append(f"{b['number']}: {live.get('tds_rate')} % {live.get('tds_working', {}).get('section_code')} "
                     f"TDS {live.get('tds')} net {live.get('net')} [{live.get('status')}]")
        if live.get("tds_rate") not in (want, 0.0):
            bad.append(b["number"])
    files = []
    b0 = res["bills"][1]
    r = req("GET", f"/payees/bills/{b0['id']}/file", raw=True)
    p = save_download(r, "bills", f"downloaded_bill_{b0['id']}.pdf")
    files.append(p)
    ok_pdf, pnote = check_pdf(p, b0["number"], "TAX INVOICE")
    led = req("GET", "/payees/ledger", params={"tax_year": 2026})
    lp = folder("bills") / "payee_ledger_2026-27.json"
    lp.write_text(json.dumps(led, indent=1, default=str), encoding="utf-8")
    files.append(lp)
    record(STAGE, "payees and vendor bills", by.get("draft", 0) >= 3 and by.get("approved", 0) >= 3 and not bad and ok_pdf,
           f"{len(res['payees'])} payees, {len(bills)} bills {by}; TDS: {notes}; wrong rate: {bad}; {pnote}; "
           f"ledger rows {len(led.get('rows', []))}", files)
    designer = [b for b in res["bills"] if b["payee"] == "designer"]
    if designer and designer[0]["tds"] == 0:
        record(STAGE, "TDS threshold (194J, designer)", True,
               f"first bill {designer[0]['number']} below the yearly limit: no TDS ({designer[0]['working']}); "
               f"second {designer[-1]['number']}: TDS {designer[-1]['tds']} ({designer[-1]['working']})")


# ─────────────────────────────────────────────────────────────── 9. assets

@safe("assets")
def assets():
    if done("assets"):
        return verify_assets()
    rows = {a["tag"]: a for a in items(req("GET", "/assets"))}
    res, steps = {}, []

    def a(tag):
        return rows[tag]["id"]
    # LAP-0108 (spare) to the new CAD engineer, who confirms
    if rows["LAP-0108"]["status"] == "in_stock":
        req("POST", f"/assets/{a('LAP-0108')}/assign", json={"employee_id": EMP["H2013"], "note": "New joiner: CAD laptop"})
    r = call("H2013", "POST", f"/assets/{a('LAP-0108')}/acknowledge")
    steps.append(f"LAP-0108 -> H2013 acknowledged ({r.get('status')})")
    # LAP-0105 back from the engineering manager (replaced), then to the HR intern (not yet confirmed)
    req("POST", f"/assets/{a('LAP-0105')}/return", json={"condition": "fair", "to": "stock",
                                                         "note": "Returned after the laptop refresh; battery 71 %"})
    req("POST", f"/assets/{a('LAP-0105')}/assign", json={"employee_id": EMP["H2014"], "expected_return": "2027-05-16",
                                                         "note": "Internship laptop, return at the end"})
    steps.append("LAP-0105 returned by H2012 (fair) and handed to H2014 (waiting for her confirmation)")
    # TOL-0105 drill: damaged, to repair
    req("POST", f"/assets/{a('TOL-0105')}/return", json={"condition": "damaged", "to": "stock",
                                                         "note": "Chuck slips under load"})
    req("POST", f"/assets/{a('TOL-0105')}/repair", json={"vendor": "Bosch authorised service, Bhosari (demo)",
                                                         "note": "Job card BSC-26-1187: chuck and carbon brushes"})
    steps.append("TOL-0105 returned damaged by P1028, sent to repair")
    # TOL-0102 micrometer back for calibration and repaired back
    req("POST", f"/assets/{a('TOL-0102')}/return", json={"condition": "good", "to": "stock", "note": "Due for calibration"})
    req("POST", f"/assets/{a('TOL-0102')}/repair", json={"vendor": "Mitutoyo calibration lab (demo)", "note": "Annual calibration"})
    req("POST", f"/assets/{a('TOL-0102')}/repair-back", json={"cost": 1450, "condition": "good",
                                                              "note": "Calibrated, certificate CAL-26-4471"})
    req("POST", f"/assets/{a('TOL-0102')}/assign", json={"employee_id": EMP["P1025"], "note": "Back from calibration"})
    call("P1025", "POST", f"/assets/{a('TOL-0102')}/acknowledge")
    steps.append("TOL-0102 calibrated (repair and back, Rs 1,450) and handed back to P1025, acknowledged")
    # VEH-0102 delivery van to the store keeper (waiting for confirmation)
    if rows["VEH-0102"]["status"] == "in_stock":
        req("POST", f"/assets/{a('VEH-0102')}/assign", json={"employee_id": EMP["P1029"],
                                                             "note": "Local deliveries to Chakan customers"})
    steps.append("VEH-0102 handed to P1029 (waiting for confirmation)")
    res["steps"] = steps
    res["pending"] = [{"asset": a("LAP-0105"), "tag": "LAP-0105", "who": "H2014 Meghana Reddy", "act": "she confirms receipt (My assets)"},
                      {"asset": a("VEH-0102"), "tag": "VEH-0102", "who": "P1029 Shankar Londhe", "act": "he confirms receipt"},
                      {"asset": a("TOL-0105"), "tag": "TOL-0105", "who": "HR", "act": "back from repair (repair-back)"}]
    mark("assets", res)
    pending(assets=res["pending"])
    return verify_assets()


def verify_assets():
    res = _mine()["stage3"].get("assets") or {}
    rows = {a["tag"]: a for a in items(req("GET", "/assets"))}
    st = {t: rows[t]["status"] for t in ("LAP-0108", "LAP-0105", "TOL-0105", "TOL-0102", "VEH-0102")}
    mine = call("H2013", "GET", "/assets/mine")
    alerts = req("GET", "/assets/alerts")
    ids = ",".join(str(rows[t]["id"]) for t in st)
    r = req("GET", "/assets/labels.pdf", params={"ids": ids}, raw=True)
    p = save_download(r, "assets", "asset_labels.pdf")
    ok_pdf, note = check_pdf(p, "LAP-0108")
    ok = st["TOL-0105"] == "in_repair" and st["LAP-0108"] == "assigned" and ok_pdf
    record(STAGE, "assets", ok, f"{st}; H2013 holds {[x.get('tag') for x in items(mine)]}; alerts "
                                f"{ {k: len(v) for k, v in alerts.items() if isinstance(v, list)} }; {note}; steps {res.get('steps')}", [p])


# ─────────────────────────────────────────────────────────────── 10. people side

@safe("OKRs, feedback, 1:1s")
def okrs():
    if done("okrs"):
        return verify_okrs()
    res = {}

    def objectives():
        co = req("POST", "/okrs", json={
            "title": "Become the preferred Tier-2 supplier for our top 3 customers", "level": "company", "period": "Q4 2026",
            "description": "Delivery, quality and cost - the three things our customers score us on.",
            "key_results": [{"title": "On-time delivery to customers", "target_value": 98, "current_value": 93.5, "unit": "%"},
                            {"title": "Customer PPM reduced (points below 180)", "target_value": 130, "current_value": 55, "unit": "PPM"},
                            {"title": "New part numbers won (RFQs converted)", "target_value": 6, "current_value": 2, "unit": "parts"}]})
        prod = call("P1002", "POST", "/okrs", json={
            "title": "Raise OEE of the CNC cell to 78 %", "level": "department", "department_id": state["departments"]["Production"],
            "parent_id": co["id"], "period": "Q4 2026",
            "key_results": [{"title": "CNC cell OEE", "target_value": 78, "current_value": 71.2, "unit": "%"},
                            {"title": "Average setup time cut (minutes saved)", "target_value": 25, "current_value": 9, "unit": "min"}]})
        qa = call("P1004", "POST", "/okrs", json={
            "title": "Zero customer escapes on brake brackets", "level": "department", "department_id": state["departments"]["Quality"],
            "parent_id": co["id"], "period": "Q4 2026",
            "key_results": [{"title": "Layered process audits done", "target_value": 36, "current_value": 22, "unit": "audits"},
                            {"title": "Poka-yoke fixtures installed", "target_value": 4, "current_value": 1, "unit": "fixtures"}]})
        team = call("P1006", "POST", "/okrs", json={
            "title": "A shift: 5S score 85+ and zero lost-time injuries", "level": "team", "parent_id": prod["id"], "period": "Q4 2026",
            "key_results": [{"title": "5S audit score", "target_value": 85, "current_value": 74, "unit": "points"},
                            {"title": "Near-miss reports raised", "target_value": 30, "current_value": 17, "unit": "reports"}]})
        pers = []
        for code, title, kr in (
                ("P1033", "Freeze the Q1 2027 production plan by 20 Dec", [("Customer schedules loaded", 12, 9, "customers")]),
                ("P1011", "Move the CAD library to the new PDM", [("Parts migrated", 1800, 1150, "parts")]),
                ("H2010", "Open two new customers in Telangana", [("Trial orders received", 2, 1, "customers")]),
                ("D3001", "Gulf orders of AED 2.4 M in Q4", [("Orders booked", 2.4, 1.55, "M AED")])):
            o = call(code, "POST", "/okrs", json={"title": title, "level": "personal", "period": "Q4 2026",
                                                  "key_results": [{"title": k, "target_value": t, "current_value": c, "unit": u}
                                                                  for k, t, c, u in kr]})
            pers.append(o["id"])
        one = call("P1006", "GET", f"/okrs/{team['id']}")
        krs = one.get("key_results") or []
        if krs:
            call("P1006", "POST", f"/okrs/{team['id']}/checkins", json={
                "updates": [{"goal_id": krs[0]["id"], "current_value": 79}, {"goal_id": krs[1]["id"], "current_value": 21}],
                "confidence": "on_track", "note": "Red-tag drive on line 3 done; near-miss box at the canteen is working."})
        one = call("P1002", "GET", f"/okrs/{prod['id']}")
        krs = one.get("key_results") or []
        if krs:
            call("P1002", "POST", f"/okrs/{prod['id']}/checkins", json={
                "updates": [{"goal_id": krs[0]["id"], "current_value": 72.6}], "confidence": "at_risk",
                "note": "Spindle breakdown on CNC-04 cost 2 days; SMED trial on CNC-02 next week."})
        return {"company": co["id"], "production": prod["id"], "quality": qa["id"], "team": team["id"], "personal": pers}
    res["okrs"] = step("okrs", "objectives", objectives)
    pers = res["okrs"]["personal"]
    def feedback():
        fb = []
        for frm, to, kind, text, tag, pub in (
                ("P1002", "P1033", "praise", "The Diwali-week schedule had zero missed dispatches. Great planning, Snehal!", "Teamwork", True),
                ("P1001", "P1006", "praise", "A shift ran 41 days without a lost-time injury. Thank you, Vijay.", "Safety first", True),
                ("P1004", "P1024", "suggestion", "Please log the gauge R&R results the same day; the audit trail had gaps last week.", "Quality", False),
                ("P1010", "P1011", "praise", "Thanks for the quick fixture drawing for the leak-test station.", "Ownership", True),
                ("H2009", "H2010", "praise", "Excellent follow-up with Deccan Motors - the trial order came through.", "Ownership", True)):
            r = call(frm, "POST", "/feedback", json={"to_id": EMP[to], "kind": kind, "text": text, "value_tag": tag, "is_public": pub})
            fb.append(r.get("id"))
        rq = call("P1011", "POST", "/feedback/requests", json={"asked_id": EMP["P1010"], "objective_id": pers[1],
                                                             "message": "Could you share feedback on the CAD library migration so far?"})
        return {"feedback": fb, "request": rq.get("id")}
    f = step("okrs", "feedback", feedback)
    res["feedback"], res["feedback_request"] = f["feedback"], f["request"]
    rq = {"id": f["request"]}

    def one_on_ones():
        past = call("P1002", "POST", "/one-on-ones", json={"report_id": EMP["P1033"], "scheduled_at": "2026-11-30T19:30:00+05:30",
                                                          "duration_minutes": 30, "cadence": "none",
                                                          "agenda": ["Q1 plan status", "Training on the new APS module"]})
        call("P1002", "PUT", f"/one-on-ones/{past['id']}", json={"shared_notes": "Q1 plan on track; APS training booked for 8 Dec."})
        call("P1002", "PUT", f"/one-on-ones/{past['id']}/private-notes", json={"private_notes": "Ready for a lead role in 2027."})
        call("P1002", "POST", f"/one-on-ones/{past['id']}/items", json={"kind": "action", "text": "Share the draft Q1 plan by 10 Dec",
                                                                        "owner_id": EMP["P1033"]})
        ok_c, c = tcall("P1002", "POST", f"/one-on-ones/{past['id']}/complete")
        nxt = call("P1002", "POST", "/one-on-ones", json={"report_id": EMP["P1011"], "scheduled_at": "2026-12-03T16:00:00+05:30",
                                                         "duration_minutes": 30, "cadence": "fortnightly",
                                                         "agenda": ["PDM migration blockers", "Leave plan for December"]})
        call("P1011", "POST", f"/one-on-ones/{nxt['id']}/items", json={"kind": "agenda", "text": "Need a second CAD licence"})
        return {"done": past["id"], "completed": ok_c, "upcoming": nxt["id"]}
    res["one_on_ones"] = step("okrs", "one_on_ones", one_on_ones)
    nxt = {"id": res["one_on_ones"]["upcoming"]}
    mark("okrs", res)
    pending(feedback_request={"request": rq.get("id"), "who": "P1010 Alice", "act": "Alice answers Bob's feedback request"},
            one_on_one_upcoming={"id": nxt["id"], "who": "Carol with Bob, 3 Dec 16:00"})
    return verify_okrs()


def verify_okrs():
    res = _mine()["stage3"].get("okrs") or {}
    tree = req("GET", "/okrs/tree", params={"period": "Q4 2026"})
    allx = items(req("GET", "/okrs", params={"scope": "all", "period": "Q4 2026"}))
    feed = call("P1033", "GET", "/feedback/received")
    oo = call("P1002", "GET", "/one-on-ones")
    record(STAGE, "OKRs, feedback, 1:1s", len(allx) >= 7,
           f"{len(allx)} objectives in Q4 2026 (company/department/team/personal); tree roots "
           f"{len(items(tree)) if not isinstance(tree, dict) else len(tree.get('roots', tree.get('items', [])))}; "
           f"Snehal received {len(items(feed))} feedback; Carol's 1:1s upcoming {len(oo.get('upcoming', []))} past "
           f"{len(oo.get('past', []))}; ids {res.get('okrs')}")


@safe("awards")
def awards():
    if done("awards"):
        return verify_awards()
    res = {}
    a = req("POST", "/awards", json={"name": "Safety Star", "location_id": state["sites"]["pune"], "period": "2026-11"})
    n1 = call("P1006", "POST", f"/awards/{a['id']}/nominations", json={
        "nominee_id": EMP["P1012"], "reason": "Stopped CNC-03 when he saw a loose chuck guard and reported it - a near miss "
                                              "that could have been a hand injury."})
    n2 = call("P1009", "POST", f"/awards/{a['id']}/nominations", json={
        "nominee_id": EMP["P1027"], "reason": "Re-did the lock-out tag-out boards for all 14 panels on his own time."})
    n3 = call("P1004", "POST", f"/awards/{a['id']}/nominations", json={
        "nominee_id": EMP["P1024"], "reason": "Found and fenced the oil spill near the CMM room before the B shift came in."})
    h = req("POST", "/awards", json={"name": "Star Performer", "location_id": state["sites"]["hyd"], "period": "2026-10"})
    call("H2009", "POST", f"/awards/{h['id']}/nominations", json={
        "nominee_id": EMP["H2010"], "reason": "Brought in the Deccan Motors trial order and two RFQs in October."})
    call("H2002", "POST", f"/awards/{h['id']}/nominations", json={
        "nominee_id": EMP["H2005"], "reason": "Closed the half-year payroll audit with zero findings."})
    w = req("POST", f"/awards/{h['id']}/winner", json={"nominee_id": EMP["H2010"],
                                                       "citation": "For opening a new customer account in October."})
    res = {"open": a["id"], "nominations": [n1.get("id"), n2.get("id"), n3.get("id")], "decided": h["id"],
           "winner": w.get("winner_id") or w.get("winner", {}).get("id")}
    mark("awards", res)
    pending(award_open={"award": a["id"], "name": "Safety Star - Nov 2026 (Pune Plant)", "nominees": 3,
                        "act": "HR picks the winner (Feed -> Awards)"})
    return verify_awards()


def verify_awards():
    res = _mine()["stage3"].get("awards") or {}
    lst = items(req("GET", "/awards"))
    st = {x["id"]: x.get("status") for x in lst}
    record(STAGE, "awards", st.get(res.get("open")) == "open" and st.get(res.get("decided")) == "decided",
           f"{len(lst)} awards {st}; open {res.get('open')} with {len(res.get('nominations', []))} nominations; "
           f"decided {res.get('decided')} winner {res.get('winner')}")


@safe("pulse survey")
def survey():
    if done("survey"):
        return verify_survey()
    s = req("POST", "/surveys/admin", json={"template": "pulse", "title": "Pune Plant pulse - November 2026",
                                            "location_ids": [state["sites"]["pune"]], "anonymous": True, "whatsapp": False,
                                            "repeat": "none", "opens_on": TODAY.isoformat(), "closes_on": "2026-12-10"})
    req("POST", f"/surveys/admin/{s['id']}/open")
    answers = {"P1001": [5, 4, 4, 5, "More CNC operators so we can stop the Sunday overtime."],
               "P1006": [4, 4, 3, 4, "Faster spare parts for breakdowns."],
               "P1012": [4, 5, 3, 4, "Drinking water cooler near CNC line is not working."],
               "P1036": [3, 4, 2, 3, "Contract workers also want the canteen coupons."],
               "P1002": [5, 4, 4, 5, ""], "P1010": [4, 4, 4, 4, "Gauge room needs AC."],
               "P1011": [4, 3, 3, 4, "Second CAD licence please."], "P1033": [5, 5, 4, 5, ""],
               "P1009": [4, 4, 3, 5, "Torque wrench calibration takes too long."]}
    got = []
    for code, vals in answers.items():
        ok, sv = tcall(code, "GET", f"/surveys/{s['id']}")
        if not ok:
            continue
        qs = sv.get("questions") or []
        ans = {}
        for q, v in zip(qs, vals):
            if v == "" and not q.get("required"):
                continue
            ans[str(q["id"])] = v
        ok, r = tcall(code, "POST", f"/surveys/{s['id']}/answer", json={"answers": ans})
        got.append((code, ok if ok else str(r)[:120]))
    mark("survey", {"id": s["id"], "answers": got})
    pending(survey_open={"survey": s["id"], "title": "Pune Plant pulse - November 2026", "closes": "2026-12-10",
                         "act": "Pune staff not yet answered can answer; HR reads results / closes"})
    return verify_survey()


def verify_survey():
    res = _mine()["stage3"].get("survey") or {}
    sid = res["id"]
    r = req("GET", f"/surveys/admin/{sid}/results")
    x = req("GET", f"/surveys/admin/{sid}/export", raw=True)
    p = save_download(x, "surveys", f"pune_pulse_nov2026_results.xlsx")
    ok_x, note = check_xlsx(p, "safe")
    n = r.get("responses") or r.get("answered") or (r.get("summary") or {}).get("responses")
    record(STAGE, "pulse survey", ok_x and sum(1 for _, ok in res["answers"] if ok is True) >= 5,
           f"survey {sid}: {sum(1 for _, ok in res['answers'] if ok is True)} answers ({res['answers']}); results responses "
           f"{n}; {note}", [p])


@safe("company feed")
def feed():
    if done("feed"):
        return verify_feed()
    img = UP / "feed" / "safety_week_2026_pune.png"
    X.banner(img, "SAFETY WEEK 2026", "Pune Plant  |  1 - 6 December", [
        "Wear your PPE on the shop floor - always", "Report every near miss: box at the canteen",
        "Lock out, tag out before any maintenance", "Fire drill: Thursday 3 Dec, 11:00"])
    p1 = req("POST", "/feed/announcements", data={
        "title": "Safety Week 2026 at Pune Plant", "pinned": "true", "whatsapp": "false",
        "audience": json.dumps({"location_ids": [state["sites"]["pune"]]}),
        "text": "Safety Week runs from 1 to 6 December. Toolbox talks at the start of every shift, a fire drill on Thursday "
                "at 11:00 and the Safety Star award for November. Supervisors: please share the near-miss numbers by Friday."},
        files={"image": (img.name, img.read_bytes(), "image/png")})
    p2 = req("POST", "/feed/announcements", data={
        "title": "Group Mediclaim: enrolment window open till 15 Dec", "pinned": "false", "whatsapp": "false",
        "audience": json.dumps({"entity_ids": [1]}),
        "text": "Add your spouse, children or parents to the Group Mediclaim policy (Rs 3 lakh family floater) from the "
                "Benefits page before 15 December. Parents' premium is shared - the app shows your monthly deduction."})
    reacts = [("P1006", "clap"), ("P1012", "like"), ("P1033", "heart"), ("P1010", "clap"), ("P1001", "like")]
    for code, kind in reacts:
        tcall(code, "POST", f"/feed/posts/{p1['id']}/reactions", json={"kind": kind})
    for code, text in (("P1006", "A shift will do the toolbox talk at 6:05 sharp every day this week."),
                       ("P1012", "Please also check the chuck guards on CNC-03 and 05."),
                       ("P1033", "Planning will keep Thursday 11:00 free for the drill.")):
        tcall(code, "POST", f"/feed/posts/{p1['id']}/comments", json={"text": text})
    tcall("H2003", "POST", f"/feed/posts/{p2['id']}/comments", json={"text": "Do parents-in-law count instead of parents?"})
    tcall("H2010", "POST", f"/feed/posts/{p2['id']}/reactions", json={"kind": "like"})
    mark("feed", {"posts": [p1["id"], p2["id"]], "image": str(img)})
    pending(feed_question={"post": p2["id"], "act": "HR answers Kavitha's comment on the Mediclaim post"})
    return verify_feed()


def verify_feed():
    res = _mine()["stage3"].get("feed") or {}
    p1 = call("P1012", "GET", f"/feed/posts/{res['posts'][0]}")
    r = call("P1012", "GET", f"/feed/posts/{res['posts'][0]}/image", raw=True)
    p = save_download(r, "feed", "safety_week_image_downloaded.png")
    same = p.read_bytes() == Path(res["image"]).read_bytes()
    reads = req("GET", f"/feed/posts/{res['posts'][0]}/reads")
    hidden = call("D3006", "GET", "/feed")                                  # Dubai: the Pune post is not for him
    sees = any(x.get("id") == res["posts"][0] and x.get("kind") == "announcement" for x in items(hidden))
    record(STAGE, "company feed", same and not sees,
           f"posts {res['posts']}; Safety Week post: {len(p1.get('comments', []))} comments, reactions "
           f"{p1.get('reactions')}; reads {reads.get('read')}/{reads.get('total')}; image downloaded matches: {same}; "
           f"Dubai staff see the Pune-only post: {sees}", [p])


# ─────────────────────────────────────────────────────────────── main

FEATURES = {"expenses": expenses, "advances": advances, "tax": tax, "vault": vault, "benefits": benefits,
            "helpdesk": helpdesk, "payees": payees, "assets": assets, "okrs": okrs, "awards": awards,
            "survey": survey, "feed": feed}


def main():
    wanted = [a for a in sys.argv[1:] if not a.startswith("--")] or list(FEATURES)
    msg = req("GET", "/messaging/settings")
    acct = req("GET", "/payouts/accounts", params={"entity_id": 1})
    record(STAGE, "safety: messaging test, no payout provider", msg.get("provider") == "test" and acct.get("provider") == "none",
           f"messaging provider {msg.get('provider')}; payout provider {acct.get('provider')} (RazorpayX mode {acct.get('rzp_mode')})")
    for k in wanted:
        print(f"\n=== {k}")
        FEATURES[k]()
    sync()
    s = load_state()
    print(json.dumps({"stage3": list((s.get("stage3") or {}).keys()), "pending": list((s.get("pending") or {}).keys())}, indent=1))


if __name__ == "__main__":
    main()
