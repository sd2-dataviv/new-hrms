"""
Stage 1 data: the fictional Shreeji Auto Components group (India + UAE). Every name, number and account is made up;
identity numbers only follow the real formats (PAN, UAN, ESIC IP, IFSC, IBAN, MOHRE ids). Deterministic (seed 2026).
"""
import random
from datetime import date

R = random.Random(2026)
DOMAIN = "shreeji-auto.example"

INDIA = {"name": "Shreeji India", "legal_name": "Shreeji Auto Components Pvt. Ltd.",
         "address": "Plot No. B-14, MIDC Chakan Industrial Area Phase II, Khed, Pune, Maharashtra 410501",
         "registration": {"CIN": "U34300PN2009PTC912345", "PAN": "AAKCS4321Q", "TAN": "PNES12345F",
                          "GSTIN": "27AAKCS4321Q1Z8", "PF establishment code": "PUPUN0987654000",
                          "ESI employer code": "33000123450001099", "Factory licence": "PUN/CHK/2019/04567"},
         "rules": {"factory": True}}
UAE = {"name": "Shreeji UAE", "legal_name": "Shreeji Auto Components FZE", "country": "AE", "currency": "AED",
       "timezone": "Asia/Dubai",
       "address": "Warehouse LB-07, Jebel Ali Free Zone (JAFZA) South, PO Box 261234, Dubai, UAE",
       "registration": {"Trade licence": "JAFZA-178203", "MOHRE establishment ID": "1000456789012",
                        "Establishment card": "2/5/123456", "TRN (VAT)": "100398765400003"},
       "rules": {"wps_employer_id": "1000456789012", "wps_bank_routing_code": "302620122"}}
DIVISIONS = {"india": [("Plant Operations", "PLANT"), ("Corporate", "CORP")], "uae": [("Gulf Operations", "GULF")]}

SITES = [  # key, name, entity, timezone, state, lat, lng, radius, geofence mode
    ("pune", "Pune Plant", "india", "Asia/Kolkata", "Maharashtra", 18.7536, 73.8312, 400, "lenient"),
    ("hyd", "Hyderabad Office", "india", "Asia/Kolkata", "Telangana", 17.4486, 78.3811, 200, "lenient"),
    ("dubai", "Dubai Branch", "uae", "Asia/Dubai", None, 24.9857, 55.0905, 250, "lenient"),
]

DEPARTMENTS = [("Production", "PROD"), ("Quality", "QA"), ("Maintenance", "MNT"), ("Stores & Logistics", "SCM"),
               ("Engineering", "ENG"), ("HR & Admin", "HRA"), ("Finance & Accounts", "FIN"),
               ("Sales & Marketing", "SALES"), ("IT", "IT"), ("Gulf Sales", "GSALES")]

# General is the existing default shift (updated); A/B/C are the India shop-floor shifts
GENERAL = {"start_time": "09:00", "end_time": "18:00", "grace_minutes": 15, "lunch_start": "13:00",
           "lunch_end": "14:00", "checkout_from": "17:00", "half_day_minutes": 240, "overtime_after_minutes": 540,
           "overtime_multiplier": 2.0, "holiday_ot_multiplier": 2.0, "weekly_offs": [6]}
GENERAL_INDIA = "General (Shreeji India)"
SHIFTS = [
    {"name": "A shift", "start_time": "06:00", "end_time": "14:00", "lunch_start": "10:00", "lunch_end": "10:30",
     "checkout_from": "13:30"},
    {"name": "B shift", "start_time": "14:00", "end_time": "22:00", "lunch_start": "18:00", "lunch_end": "18:30",
     "checkout_from": "21:30"},
    {"name": "C shift (night)", "start_time": "22:00", "end_time": "06:00", "lunch_start": "02:00",
     "lunch_end": "02:30", "checkout_from": "05:30"},
]
SHIFT_COMMON = {"grace_minutes": 10, "half_day_minutes": 240, "overtime_after_minutes": 480,
                "overtime_multiplier": 2.0, "holiday_ot_multiplier": 2.0, "weekly_offs": [6]}

GRADES = [  # name, entity, currency, min, mid, max (monthly)
    ("W1 Worker (unskilled)", "india", "INR", 14000, 16500, 19000),
    ("W2 Worker (semi-skilled)", "india", "INR", 17000, 20500, 24000),
    ("W3 Worker (skilled)", "india", "INR", 21000, 26000, 31000),
    ("S1 Staff", "india", "INR", 30000, 42000, 54000),
    ("S2 Senior staff", "india", "INR", 50000, 65000, 80000),
    ("S3 Lead", "india", "INR", 75000, 95000, 115000),
    ("M1 Manager", "india", "INR", 100000, 130000, 160000),
    ("M2 Senior manager", "india", "INR", 150000, 190000, 230000),
    ("G1 Gulf technician", "uae", "AED", 3000, 4000, 5000),
    ("G2 Gulf staff", "uae", "AED", 6000, 8500, 11000),
    ("G3 Gulf manager", "uae", "AED", 12000, 15000, 18000),
]

AGENCY = {"name": "Sai Manpower Services", "contact_person": "Dilip Bhor", "email": f"ops@saimanpower.example",
          "phone": "+919822001144", "gstin": "27ABCFS1234K1Z5", "licence_no": "CLRA/PUN/2024/1187",
          "licence_expiry": "2027-03-31", "notes": "Contract labour for loading, housekeeping and helpers"}

FACTORY = "Factory worker (Basic + DA)"
STAFF = "Staff (Basic 50 %, HRA, Special)"

# code, name, gender, designation, department, site, manager, shift, role, type, basis, amount, structure, joined,
# skill, language, nationality, extra
P = []


def _p(code, name, g, desig, dept, site, mgr, shift, role="employee", etype="full_time", basis="monthly", amount=0,
       structure=None, joined="2022-01-01", skill=None, lang="en", nat="IN", **extra):
    P.append(dict(code=code, name=name, gender=g, designation=desig, department=dept, site=site, manager=mgr,
                  shift=shift, role=role, employment_type=etype, pay_basis=basis, amount=amount, structure=structure,
                  join=joined, skill=skill, language=lang, nationality=nat, **extra))


PU, HY, DX = "Pune Plant", "Hyderabad Office", "Dubai Branch"
GI = "General (Shreeji India)"
# Pune Plant (Carol P1002, Alice P1010 and Bob P1011 are the demo logins)
_p("P1001", "Rajesh Kulkarni", "male", "Plant Head", "Production", PU, None, GI, "manager", amount=2400000, structure=STAFF, joined="2019-04-01")
_p("P1003", "Sunil Patil", "male", "Maintenance Manager", "Maintenance", PU, "P1001", GI, "manager", amount=1400000, structure=STAFF, joined="2019-08-12")
_p("P1004", "Meenal Deshpande", "female", "Quality Manager", "Quality", PU, "P1001", GI, "manager", amount=1300000, structure=STAFF, joined="2020-01-06")
_p("P1005", "Ganesh Jadhav", "male", "Stores & Logistics In-charge", "Stores & Logistics", PU, "P1001", GI, "manager", amount=780000, structure=STAFF, joined="2020-07-01", lang="hi")
_p("P1006", "Vijay Shinde", "male", "Production Supervisor (A shift)", "Production", PU, "P1002", "A shift", "manager", amount=540000, structure=STAFF, joined="2019-11-04", lang="hi")
_p("P1007", "Anil Pawar", "male", "Production Supervisor (B shift)", "Production", PU, "P1002", "B shift", "manager", amount=520000, structure=STAFF, joined="2021-02-15", lang="hi")
_p("P1008", "Santosh More", "male", "Production Supervisor (C shift)", "Production", PU, "P1002", "C shift (night)", "manager", amount=500000, structure=STAFF, joined="2022-03-01", lang="hi")
_p("P1009", "Prakash Gaikwad", "male", "Maintenance Supervisor", "Maintenance", PU, "P1003", "A shift", "manager", amount=480000, structure=STAFF, joined="2020-10-05", lang="hi")
_p("P1012", "Ramesh Bhosale", "male", "CNC Operator", "Production", PU, "P1006", "A shift", basis="daily", amount=780, joined="2019-09-16", skill="skilled", lang="hi")
_p("P1013", "Sachin Kale", "male", "CNC Operator", "Production", PU, "P1006", "A shift", amount=300000, structure=FACTORY, joined="2020-02-10", skill="skilled", lang="hi")
_p("P1014", "Mahesh Waghmare", "male", "VMC Operator", "Production", PU, "P1007", "B shift", basis="daily", amount=760, joined="2021-06-21", skill="skilled", lang="hi")
_p("P1015", "Dattatray Salunkhe", "male", "Fitter", "Production", PU, "P1006", "A shift", amount=276000, structure=FACTORY, joined="2019-12-02", skill="skilled", lang="hi")
_p("P1016", "Kiran Chavan", "male", "Welder (MIG)", "Production", PU, "P1007", "B shift", basis="daily", amount=820, joined="2022-01-10", skill="skilled", lang="hi")
_p("P1017", "Sandeep Thorat", "male", "Welder (TIG)", "Production", PU, "P1008", "C shift (night)", basis="daily", amount=840, joined="2023-04-03", skill="highly_skilled", lang="hi")
_p("P1018", "Nitin Mane", "male", "Press Operator", "Production", PU, "P1008", "C shift (night)", basis="daily", amount=690, joined="2023-07-17", skill="semi_skilled", lang="hi")
_p("P1019", "Amol Jagtap", "male", "CNC Setter", "Production", PU, "P1006", "A shift", amount=330000, structure=FACTORY, joined="2021-09-01", skill="highly_skilled", lang="hi")
_p("P1020", "Rahul Sawant", "male", "Lathe Operator", "Production", PU, "P1007", "B shift", basis="daily", amount=720, joined="2024-02-05", skill="semi_skilled", lang="hi")
_p("P1021", "Yogesh Kadam", "male", "Grinding Operator", "Production", PU, "P1008", "C shift (night)", basis="daily", amount=700, joined="2024-08-19", skill="semi_skilled", lang="hi")
_p("P1022", "Sunita Gholap", "female", "Assembly Operator", "Production", PU, "P1006", "A shift", basis="daily", amount=650, joined="2025-01-06", skill="semi_skilled", lang="hi")
_p("P1023", "Pooja Nikam", "female", "Assembly Operator", "Production", PU, "P1007", "B shift", basis="daily", amount=650, joined="2025-06-02", skill="semi_skilled", lang="hi")
_p("P1024", "Swati Khandagale", "female", "Quality Inspector", "Quality", PU, "P1004", "A shift", amount=288000, structure=FACTORY, joined="2021-03-15", skill="skilled", lang="hi")
_p("P1025", "Vaishali Raut", "female", "Quality Inspector", "Quality", PU, "P1004", "B shift", amount=270000, structure=FACTORY, joined="2023-10-09", skill="skilled", lang="hi")
_p("P1026", "Akash Lokhande", "male", "CMM Operator", "Quality", PU, "P1004", GI, amount=312000, structure=FACTORY, joined="2022-08-01", skill="highly_skilled")
_p("P1027", "Balaji Gore", "male", "Maintenance Technician (Electrical)", "Maintenance", PU, "P1009", "A shift", amount=324000, structure=FACTORY, joined="2020-05-04", skill="highly_skilled", lang="hi")
_p("P1028", "Tukaram Shelke", "male", "Maintenance Technician (Mechanical)", "Maintenance", PU, "P1009", "B shift", basis="daily", amount=800, joined="2022-11-14", skill="skilled", lang="hi")
_p("P1029", "Shankar Londhe", "male", "Store Keeper", "Stores & Logistics", PU, "P1005", GI, amount=264000, structure=FACTORY, joined="2019-07-08", skill="semi_skilled", lang="hi")
_p("P1030", "Deepak Mhaske", "male", "Forklift Operator", "Stores & Logistics", PU, "P1005", "A shift", basis="daily", amount=700, joined="2023-01-23", skill="semi_skilled", lang="hi")
_p("P1031", "Vikas Dhumal", "male", "Dispatch Assistant", "Stores & Logistics", PU, "P1005", GI, basis="daily", amount=640, joined="2026-10-05", skill="unskilled", lang="hi")
_p("P1032", "Ajay Bhalerao", "male", "Production Helper", "Production", PU, "P1008", "C shift (night)", basis="daily", amount=580, joined="2026-11-03", skill="unskilled", lang="hi")
_p("P1033", "Snehal Kulkarni", "female", "Production Planning Engineer", "Production", PU, "P1002", GI, amount=600000, structure=STAFF, joined="2022-06-13")
_p("P1034", "Omkar Joshi", "male", "Graduate Engineer Trainee", "Engineering", PU, "P1002", GI, etype="intern", basis="stipend", amount=15000, joined="2026-07-01")
_p("P1035", "Priya Wagh", "female", "Diploma Apprentice (Quality)", "Quality", PU, "P1004", GI, etype="intern", basis="stipend", amount=12000, joined="2026-08-03")
_p("P1036", "Raju Yadav", "male", "Contract Helper", "Production", PU, "P1006", "A shift", etype="contract", basis="daily", amount=600, joined="2025-09-01", skill="unskilled", lang="hi", agency=True, no_email=True)
_p("P1037", "Manoj Paswan", "male", "Contract Loader", "Stores & Logistics", PU, "P1005", "B shift", etype="contract", basis="daily", amount=600, joined="2025-11-10", skill="unskilled", lang="hi", agency=True, no_email=True)
_p("P1038", "Suresh Nishad", "male", "Contract Housekeeping", "HR & Admin", PU, "P1008", "C shift (night)", etype="contract", basis="daily", amount=580, joined="2026-02-02", skill="unskilled", lang="hi", agency=True, no_email=True)
# Hyderabad Office (Admin User is H2001)
_p("H2002", "Venkatesh Reddy", "male", "Finance Manager", "Finance & Accounts", HY, None, GI, "manager", amount=1800000, structure=STAFF, joined="2019-05-02")
_p("H2003", "Kavitha Rao", "female", "Senior Accountant", "Finance & Accounts", HY, "H2002", GI, amount=720000, structure=STAFF, joined="2020-09-14")
_p("H2004", "Srinivas Goud", "male", "Accounts Executive", "Finance & Accounts", HY, "H2002", GI, amount=420000, structure=STAFF, joined="2023-05-08")
_p("H2005", "Anusha Varma", "female", "Payroll Officer", "Finance & Accounts", HY, "H2002", GI, amount=660000, structure=STAFF, joined="2021-01-18")
_p("H2006", "Divya Menon", "female", "HR Executive", "HR & Admin", HY, "H2001", GI, amount=480000, structure=STAFF, joined="2022-04-11")
_p("H2007", "Arjun Krishnan", "male", "IT Manager", "IT", HY, None, GI, "manager", amount=1500000, structure=STAFF, joined="2019-10-01")
_p("H2008", "Mohammed Faizan", "male", "IT Support Engineer", "IT", HY, "H2007", GI, amount=450000, structure=STAFF, joined="2023-08-21", lang="hi")
_p("H2009", "Harsha Vardhan", "male", "Sales Manager (India)", "Sales & Marketing", HY, None, GI, "manager", amount=1650000, structure=STAFF, joined="2020-03-02")
_p("H2010", "Sneha Iyer", "female", "Sales Executive", "Sales & Marketing", HY, "H2009", GI, amount=540000, structure=STAFF, joined="2022-10-17")
_p("H2011", "Ravi Teja", "male", "Key Account Executive", "Sales & Marketing", HY, "H2009", GI, amount=600000, structure=STAFF, joined="2024-01-15")
_p("H2012", "Pradeep Chowdary", "male", "Engineering Manager", "Engineering", HY, None, GI, "manager", amount=2000000, structure=STAFF, joined="2019-06-17")
_p("H2013", "Naveen Kumar", "male", "CAD Design Engineer", "Engineering", HY, "H2012", GI, amount=780000, structure=STAFF, joined="2026-10-12")
_p("H2014", "Meghana Reddy", "female", "HR Intern", "HR & Admin", HY, "H2006", GI, etype="intern", basis="stipend", amount=10000, joined="2026-11-17")
# Dubai Branch (monthly basic in AED; allowances in 05_allowances)
_p("D3001", "Mohammed Irfan Shaikh", "male", "Gulf Sales Manager", "Gulf Sales", DX, None, "", "manager", amount=14000, joined="2020-02-01", nat="IN", allow={"housing": 5000, "transport": 1000, "air_ticket": 2500})
_p("D3002", "Maria Santos", "female", "Sales Executive", "Gulf Sales", DX, "D3001", "", amount=6500, joined="2022-05-15", nat="PH", allow={"housing": 2500, "transport": 600})
_p("D3003", "Ahmed Hassan", "male", "Sales Engineer", "Gulf Sales", DX, "D3001", "", amount=8000, joined="2021-09-05", nat="EG", lang="ar", allow={"housing": 3000, "transport": 800, "air_ticket": 1800})
_p("D3004", "Khalid Al Mansoori", "male", "Business Development Executive", "Gulf Sales", DX, "D3001", "", amount=12000, joined="2023-03-12", nat="AE", lang="ar", allow={"housing": 4000, "transport": 1000})
_p("D3005", "Rania Khalil", "female", "HR & Admin Officer (UAE)", "HR & Admin", DX, "H2001", "", amount=9000, joined="2021-04-04", nat="JO", lang="ar", allow={"housing": 3000, "transport": 700, "air_ticket": 1600})
_p("D3006", "Ramesh Nair", "male", "Service Technician", "Gulf Sales", DX, "D3001", "", amount=3500, joined="2022-08-01", nat="IN", lang="hi", outdoor=True, allow={"housing": 1200, "transport": 300, "air_ticket": 1500})
_p("D3007", "Jose Reyes", "male", "Service Technician", "Gulf Sales", DX, "D3001", "", amount=3200, joined="2024-01-08", nat="PH", outdoor=True, allow={"housing": 1200, "transport": 300})
_p("D3008", "Mahmoud Fathy", "male", "Senior Service Technician", "Gulf Sales", DX, "D3001", "", amount=4500, joined="2019-12-15", nat="EG", lang="ar", outdoor=True, allow={"housing": 1500, "transport": 400, "air_ticket": 1700})

# The 4 demo logins (kept emails / passwords); updated through PUT /employees/{id}
DEMO = {
    "admin@company.com": dict(code="H2001", designation="HR Head", department="HR & Admin", site="hyd", division="Corporate", gender="male", join="2019-04-15", dob="1978-03-22", phone="+919849012301", device="2001", ctc=2200000),
    "carol@company.com": dict(code="P1002", designation="Production Manager", department="Production", site="pune", division="Plant Operations", gender="female", join="2019-09-02", dob="1982-11-05", phone="+919850334402", device="1002", ctc=1600000),
    "alice@company.com": dict(code="P1010", designation="Quality Engineer", department="Quality", site="pune", division="Plant Operations", gender="female", join="2021-07-05", dob="1994-06-18", phone="+919850334410", device="1010", ctc=720000, mgr="carol@company.com"),
    "bob@company.com": dict(code="P1011", designation="Design Engineer", department="Engineering", site="pune", division="Plant Operations", gender="male", join="2022-02-14", dob="1992-01-27", phone="+919850334411", device="1011", ctc=750000, mgr="carol@company.com"),
}

# People given the common password after the import (worker, supervisor, finance, payroll, Dubai)
REPRESENTATIVES = ["P1001", "P1006", "P1012", "P1036", "H2003", "H2005", "D3001", "D3005", "D3006"]
PAYROLL_OFFICER, UAE_HR = "H2005", "D3005"

LOANS = [("P1015", "loan", 60000, 5000, "2026-12", "Housing repair loan"),
         ("P1022", "advance", 8000, 2000, "2026-12", "Festival advance (Diwali)"),
         ("H2004", "loan", 100000, 5000, "2026-12", "Two-wheeler loan"),
         ("D3006", "advance", 3000, 1000, "2026-12", "Family emergency advance (AED)")]

ASSETS = [  # tag, category, name, serial, site, bought, cost, supplier, warranty end, condition, holder
    ("LAP-0101", "Laptop", "Dell Latitude 5440", "5CG4101AA1", HY, "2024-04-10", 78500, "Redington India", "2027-04-09", "good", "H2001"),
    ("LAP-0102", "Laptop", "Dell Latitude 5440", "5CG4101AA2", HY, "2024-04-10", 78500, "Redington India", "2027-04-09", "good", "H2002"),
    ("LAP-0103", "Laptop", "Lenovo ThinkPad E14 Gen 5", "PF4XK0R1", HY, "2025-01-20", 64200, "Lenovo Partner Hyd", "2028-01-19", "good", "H2005"),
    ("LAP-0104", "Laptop", "Lenovo ThinkPad E14 Gen 5", "PF4XK0R2", HY, "2025-01-20", 64200, "Lenovo Partner Hyd", "2028-01-19", "good", "H2007"),
    ("LAP-0105", "Laptop", "HP ProBook 440 G10", "5CD3209XQ1", HY, "2023-06-05", 58900, "HP World Hyderabad", "2026-06-04", "fair", "H2012"),
    ("LAP-0106", "Laptop", "HP ZBook Power G10 (CAD)", "5CD3311ZB7", PU, "2024-09-02", 142000, "HP World Pune", "2027-09-01", "good", "P1011"),
    ("LAP-0107", "Laptop", "Dell Latitude 3540", "7JK2D44", PU, "2023-11-15", 52000, "Redington India", "2026-11-14", "good", "P1002"),
    ("LAP-0108", "Laptop", "Dell Latitude 3540", "7JK2D45", PU, "2023-11-15", 52000, "Redington India", "2026-11-14", "good", None),
    ("DSK-0101", "Desktop", "HP Z2 Tower G9 (CMM workstation)", "CZC2391MN4", PU, "2022-08-20", 96000, "HP World Pune", "2025-08-19", "good", "P1026"),
    ("PHN-0101", "Phone", "Samsung Galaxy A35 5G", "R58X10AB12C", PU, "2025-03-01", 30999, "Croma Business", "2026-02-28", "good", "P1001"),
    ("PHN-0102", "Phone", "Samsung Galaxy A35 5G", "R58X10AB13D", PU, "2025-03-01", 30999, "Croma Business", "2026-02-28", "good", "P1006"),
    ("PHN-0103", "Phone", "Apple iPhone 15", "F4KXQ2LMN1", DX, "2024-10-12", 3399, "Sharaf DG Business", "2025-10-11", "good", "D3001"),
    ("PHN-0104", "Phone", "Samsung Galaxy A25", "R58Y22CD45E", DX, "2025-02-01", 999, "Sharaf DG Business", "2026-01-31", "good", "D3006"),
    ("TOL-0101", "Tool / equipment", "Mitutoyo Digital Vernier Caliper 0-150 mm", "MIT-500-196-7781", PU, "2023-02-14", 9800, "Mitutoyo South Asia", "2025-02-13", "good", "P1024"),
    ("TOL-0102", "Tool / equipment", "Mitutoyo Outside Micrometer 0-25 mm", "MIT-293-240-4412", PU, "2023-02-14", 12400, "Mitutoyo South Asia", "2025-02-13", "good", "P1025"),
    ("TOL-0103", "Tool / equipment", "Norbar Torque Wrench 20-100 Nm", "NB-13023-2219", PU, "2024-05-06", 21500, "Norbar India", "2026-05-05", "good", "P1015"),
    ("TOL-0104", "Tool / equipment", "Fluke 117 True-RMS Multimeter", "FL117-39847211", PU, "2022-12-01", 18900, "Fluke Distributor Pune", "2025-11-30", "good", "P1027"),
    ("TOL-0105", "Tool / equipment", "Bosch GSB 13 RE Impact Drill", "BSH-GSB13-77120", PU, "2024-01-09", 4300, "Bosch Tools Pune", "2025-01-08", "fair", "P1028"),
    ("TOL-0106", "Tool / equipment", "Fluke Ti300 Thermal Camera", "FLTI300-22918", DX, "2024-06-15", 21000, "Fluke Middle East", "2026-06-14", "good", "D3008"),
    ("VEH-0101", "Vehicle", "Godrej GX 300 Diesel Forklift (3 t)", "GDJ-GX300-2023-0815", PU, "2023-01-10", 1450000, "Godrej Material Handling", "2026-01-09", "good", "P1030"),
    ("VEH-0102", "Vehicle", "Tata Ace Gold delivery van (MH14 KX 4521)", "MAT448123P5K22011", PU, "2022-09-28", 585000, "Tata Motors Chakan", "2025-09-27", "fair", None),
    ("VEH-0103", "Vehicle", "Toyota Hiace service van (Dubai O 48213)", "JTFSX23P2N6012345", DX, "2023-05-20", 118000, "Al-Futtaim Toyota", "2026-05-19", "good", "D3008"),
    ("UNI-0101", "Uniform set", "Coverall + safety shoes + helmet kit (L)", None, PU, "2026-04-01", 2850, "Karam Safety", None, "new", "P1012"),
    ("UNI-0102", "Uniform set", "Coverall + safety shoes + helmet kit (M)", None, PU, "2026-04-01", 2850, "Karam Safety", None, "new", "P1022"),
    ("ACC-0101", "Access card", "HID iClass access card", "HID-0045121", HY, "2024-04-10", 450, "HID Partner", None, "good", "H2003"),
    ("ACC-0102", "Access card", "HID iClass access card", "HID-0045122", HY, "2024-04-10", 450, "HID Partner", None, "good", "H2004"),
    ("TAB-0101", "Tablet", "Samsung Galaxy Tab A9+ (attendance kiosk)", "R9TX40KIO01", DX, "2025-11-01", 1099, "Sharaf DG Business", "2026-10-31", "new", None),
]

HOLIDAYS = {
    "pune": [("2026-01-26", "Republic Day"), ("2026-02-19", "Chhatrapati Shivaji Maharaj Jayanti"), ("2026-03-04", "Holi"),
             ("2026-03-19", "Gudi Padwa"), ("2026-05-01", "Maharashtra Day"), ("2026-08-15", "Independence Day"),
             ("2026-09-14", "Ganesh Chaturthi"), ("2026-10-02", "Gandhi Jayanti"), ("2026-10-20", "Dussehra"),
             ("2026-11-09", "Diwali (Lakshmi Puja)"), ("2026-11-10", "Diwali (Balipratipada)"), ("2026-12-25", "Christmas")],
    "hyd": [("2026-01-14", "Sankranti"), ("2026-01-26", "Republic Day"), ("2026-03-04", "Holi"), ("2026-03-19", "Ugadi"),
            ("2026-06-02", "Telangana Formation Day"), ("2026-08-15", "Independence Day"), ("2026-09-14", "Vinayaka Chavithi"),
            ("2026-10-02", "Gandhi Jayanti"), ("2026-10-20", "Vijaya Dashami"), ("2026-11-09", "Diwali"),
            ("2026-12-25", "Christmas")],
    "dubai": [("2026-01-01", "New Year's Day"), ("2026-03-20", "Eid al-Fitr"), ("2026-03-21", "Eid al-Fitr holiday"),
              ("2026-03-22", "Eid al-Fitr holiday"), ("2026-05-26", "Arafat Day"), ("2026-05-27", "Eid al-Adha"),
              ("2026-05-28", "Eid al-Adha holiday"), ("2026-06-16", "Islamic New Year"), ("2026-08-25", "Prophet's Birthday"),
              ("2026-12-01", "Commemoration Day"), ("2026-12-02", "UAE National Day"), ("2026-12-03", "UAE National Day holiday")],
}

# ─────────────────────────────────────────── generated identifiers (fake, valid formats)

BANKS_IN = [("HDFC Bank", "HDFC"), ("State Bank of India", "SBIN"), ("ICICI Bank", "ICIC"), ("Axis Bank", "UTIB"),
            ("Bank of Maharashtra", "MAHB"), ("Kotak Mahindra Bank", "KKBK")]
BANKS_AE = [("Emirates NBD", "026", "302620122"), ("Mashreq Bank", "033", "203320101"),
            ("Abu Dhabi Commercial Bank", "030", "603020101"), ("RAKBANK", "040", "704020101")]
L = "ABCDEFGHJKLMNPRSTUVWXYZ"


def digits(n: int) -> str:
    return str(R.randint(1, 9)) + "".join(str(R.randint(0, 9)) for _ in range(n - 1))


def pan(name: str) -> str:
    return "".join(R.choice(L) for _ in range(3)) + "P" + name.split()[-1][0].upper() + digits(4) + R.choice(L)


def phone_in() -> str:
    return "+91" + R.choice(["98", "97", "96", "99", "94", "88", "70", "81"]) + digits(8)


def phone_ae() -> str:
    return "+971" + R.choice(["50", "52", "55", "56"]) + digits(7)


def iban_ae(bank_code: str) -> str:
    bban = bank_code + digits(16)
    num = "".join(str(int(c, 36)) for c in bban + "AE00")
    return f"AE{98 - int(num) % 97:02d}{bban}"


def email_of(name: str) -> str:
    parts = name.lower().replace("'", "").split()
    return f"{parts[0]}.{parts[-1]}@{DOMAIN}"


def dob_for(p: dict) -> str:
    if p["employment_type"] == "intern":
        y = R.randint(2002, 2005)
    elif p["role"] == "manager":
        y = R.randint(1972, 1988)
    else:
        y = R.randint(1980, 2001)
    return date(y, R.randint(1, 12), R.randint(1, 28)).isoformat()


def enrich() -> None:
    """Adds email, phone, statutory and bank details, DOB to every person (once, deterministic)."""
    for p in P:
        india = p["site"] != DX
        p["email"] = "" if p.get("no_email") else email_of(p["name"])
        p["phone"] = phone_in() if india else phone_ae()
        p["dob"] = dob_for(p)
        p["device_user_id"] = p["code"][1:]
        if india:
            bank, ifsc = R.choice(BANKS_IN)
            p["bank_name"], p["bank_ifsc"] = bank, f"{ifsc}0{digits(6)}"
            p["bank_account"] = digits(R.choice([11, 12, 14]))
            p["pan"] = pan(p["name"])
            if p["employment_type"] != "intern":
                p["uan"] = "10" + digits(10)
                p["pf_number"] = f"PUPUN0987654000{p['code'][1:]}" if p["site"] == PU else f"APHYD0456123000{p['code'][1:]}"
            low_pay = p["pay_basis"] == "daily" or p.get("structure") == FACTORY
            if low_pay:
                p["esic_ip"] = ("31" if p["site"] == PU else "52") + digits(8)
        else:
            bank, code, routing = R.choice(BANKS_AE)
            p["bank_name"], p["iban"], p["bank_routing_code"] = bank, iban_ae(code), routing
            p["wps_person_id"] = digits(14)
        p["payment_mode"] = "bank"


enrich()
BY_CODE = {p["code"]: p for p in P}
