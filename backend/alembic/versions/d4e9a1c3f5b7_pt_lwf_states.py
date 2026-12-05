"""Roadmap 28 J: PT and LWF in every state: rate confirmation and source links, PT exemptions, gender,
and each state's PT / LWF rows (2026-11-27)

The seeded rows (RATES below) each carry their source. Rows found only on secondary sites
are marked so in their notes; none is "confirmed" until your advisor marks it. Downgrade removes only the
rows this migration added (their notes start with TAG).

Revision ID: d4e9a1c3f5b7
Revises: c7f385762d1a
"""
import json
from datetime import date, datetime

import sqlalchemy as sa
from alembic import op

revision = "d4e9a1c3f5b7"
down_revision = "c7f385762d1a"
branch_labels = None
depends_on = None

TAG = "28 J"


# (kind, state, effective_from, data, note, source_url); researched 2026-11-27
D = date
_EX = ["senior_citizen:65", "disability", "armed_forces", "parent_of_disabled"]
_NONE_SRC = "https://www.greythr.com/wiki/acts/professional-tax-india/"


def _none(state, start=D(2024, 4, 1), note="no professional tax on salaries (secondary lists: greytHR, Razorpay)",
          url=_NONE_SRC):
    return ("pt", state, start, {"none": True}, note, url)


PT_ROWS = [
    ("pt", "Andhra Pradesh", D(2024, 4, 1),
     {"slabs": [{"upto": 15000, "amount": 0}, {"upto": 20000, "amount": 150}, {"upto": None, "amount": 200}],
      "exemptions": _EX, "due_day": 10},
     "unconfirmed (secondary); AP Act 1987 schedule; the date in force not found",
     "https://www.greythr.com/wiki/acts/professional-tax-andhra-pradesh"),
    ("pt", "Assam", D(2025, 4, 1),
     {"slabs": [{"upto": 15000, "amount": 0}, {"upto": 24999, "amount": 180}, {"upto": None, "amount": 208}],
      "exemptions": ["senior_citizen:60", "disability", "armed_forces", "parent_of_disabled"], "due_day": 28},
     "unconfirmed; notification eCF No. 169350/124 (1 Apr 2025), Assam Act 1947",
     "https://tax.assam.gov.in/AssamTimsInfo/content/assam_professional_tax.html"),
    ("pt", "Bihar", D(2024, 4, 1),
     {"period": "yearly", "months": [9],
      "slabs": [{"upto": 300000, "amount": 0}, {"upto": 500000, "amount": 1000}, {"upto": 1000000, "amount": 2000},
                {"upto": None, "amount": 2500}], "due_day": 15},
     "unconfirmed; Bihar Act and Rules 2011: on the year's income, from the September salary, paid by 15 November",
     "https://www.legitquest.com/act/bihar-professional-tax-rules-2011/7687"),
    ("pt", "Gujarat", D(2022, 4, 1),
     {"slabs": [{"upto": 11999, "amount": 0}, {"upto": None, "amount": 200}], "exemptions": _EX, "due_day": 15},
     "unconfirmed; notification GHN-35-PFT-2022 (8 Apr 2022, from 1 Apr 2022): Rs 200 from Rs 12,000 a month",
     "https://www.simpliance.in/India/LEI/govt_notification/gujarat/introduction-of-new-slab-rates-under-professional-tax-in-gujarat-1429"),
    ("pt", "Jharkhand", D(2024, 4, 1),
     {"period": "yearly", "each_month": True,
      "slabs": [{"upto": 300000, "amount": 0}, {"upto": 500000, "amount": 1200}, {"upto": 800000, "amount": 1800},
                {"upto": 1000000, "amount": 2100}, {"upto": None, "amount": 2500}], "exemptions": _EX},
     "unconfirmed; Jharkhand Act 2011 schedule (yearly); a twelfth each month, as payrolls deduct it",
     "https://www.zoho.com/in/payroll/academy/payroll-laws/jharkhand/professional-tax.html"),
    ("pt", "Karnataka", D(2025, 4, 1),
     {"slabs": [{"upto": 24999, "amount": 0}, {"upto": None, "amount": 200, "february": 300}],
      "exemptions": _EX, "due_day": 20},
     "Karnataka Act 33 of 2025 (Gazette 15 Apr 2025, from 1 Apr 2025); the Rs 25,000 threshold from 2023",
     "https://taxguru.in/wp-content/uploads/2025/04/Karnataka-PT-Amendment-Act-2025_compressed-1-4.pdf"),
    ("pt", "Kerala", D(2024, 10, 1),
     {"period": "half_yearly", "months": [2, 8],
      "slabs": [{"upto": 11999, "amount": 0}, {"upto": 17999, "amount": 120}, {"upto": 29999, "amount": 180},
                {"upto": 44999, "amount": 300}, {"upto": 59999, "amount": 450}, {"upto": 74999, "amount": 600},
                {"upto": 99999, "amount": 750}, {"upto": 124999, "amount": 1000}, {"upto": None, "amount": 1250}]},
     "set by each local body: the corporation / municipality schedule (AG Kerala circular 40, Feb 2026); "
     "panchayats revised from 1 Oct 2024 (G.O. 1149/2024/LSGD) - check your site's local body",
     "https://cag.gov.in/uploads/ae_circulars_office_orders/CircularsOfficeOrders-069a92c74815f99-21250707.pdf"),
    ("pt", "Madhya Pradesh", D(2024, 4, 1),
     {"slabs": [{"upto": 18750, "amount": 0}, {"upto": 25000, "amount": 125},
                {"upto": 33333, "amount": 166, "march": 174}, {"upto": None, "amount": 208, "march": 212}],
      "exemptions": _EX, "due_day": 10},
     "unconfirmed; MP Vritti Kar Adhiniyam 1995 schedule as amended; the date in force not found",
     "https://www.zoho.com/in/payroll/academy/payroll-laws/madhya-pradesh/professional-tax.html"),
    ("pt", "Maharashtra", D(2023, 4, 1),
     {"slabs": [{"upto": 7500, "amount": 0}, {"upto": 10000, "amount": 175}, {"upto": None, "amount": 200, "february": 300}],
      "women_slabs": [{"upto": 25000, "amount": 0}, {"upto": None, "amount": 200, "february": 300}],
      "exemptions": _EX, "due_day": 15},
     "unconfirmed; Act 1975 Schedule I entry 1 as amended 2023 (women up to Rs 25,000 exempt); due the 15th "
     "(notification 28 Feb 2026)", "https://www.mahagst.gov.in/en/profession-tax-and-allied-acts-notifications"),
    ("pt", "Manipur", D(2024, 4, 1),
     {"period": "yearly", "each_month": True,
      "slabs": [{"upto": 50000, "amount": 0}, {"upto": 75000, "amount": 1200}, {"upto": 100000, "amount": 2000},
                {"upto": 125000, "amount": 2400}, {"upto": None, "amount": 2500}], "exemptions": _EX},
     "unconfirmed; Manipur Act 1981 as amended 2012 (yearly); a twelfth each month",
     "https://www.zoho.com/in/payroll/academy/payroll-laws/manipur/professional-tax.html"),
    ("pt", "Meghalaya", D(2024, 4, 1),
     {"period": "yearly", "each_month": True,
      "slabs": [{"upto": 50000, "amount": 0}, {"upto": 75000, "amount": 200}, {"upto": 100000, "amount": 300},
                {"upto": 150000, "amount": 500}, {"upto": 200000, "amount": 750}, {"upto": 250000, "amount": 1000},
                {"upto": 300000, "amount": 1250}, {"upto": 350000, "amount": 1500}, {"upto": 400000, "amount": 1800},
                {"upto": 450000, "amount": 2100}, {"upto": 500000, "amount": 2400}, {"upto": None, "amount": 2500}],
      "exemptions": _EX},
     "UNCONFIRMED, LIKELY OUTDATED: the old schedule; Act 15 of 2022 moved the rates to a notification not found",
     "https://www.meghalaya.gov.in/sites/default/files/rules/Notification_ERTS_T_122_2021_Pt_I_33.pdf"),
    ("pt", "Mizoram", D(2024, 4, 1),
     {"slabs": [{"upto": 5000, "amount": 0}, {"upto": 8000, "amount": 75}, {"upto": 10000, "amount": 120},
                {"upto": 12000, "amount": 150}, {"upto": 15000, "amount": 180}, {"upto": None, "amount": 208}],
      "exemptions": ["armed_forces"]},
     "unconfirmed (secondary slabs); Mizoram Act 7 of 1995; paid within 30 days of deduction",
     "https://www.zoho.com/in/payroll/academy/payroll-laws/mizoram/professional-tax.html"),
    ("pt", "Nagaland", D(2024, 4, 1),
     {"slabs": [{"upto": 3999, "amount": 0}, {"upto": 4999, "amount": 35}, {"upto": 6999, "amount": 75},
                {"upto": 8999, "amount": 110}, {"upto": 11999, "amount": 180}, {"upto": None, "amount": 208}],
      "exemptions": ["armed_forces"]},
     "unconfirmed (secondary; public notice 6 Feb 2022 not read); paid within 30 days of deduction",
     "https://www.greythr.com/wiki/acts/nagaland-state-tax-on-professions-trades-callings-employment-rules"),
    _none("Odisha", D(2026, 4, 1), "abolished from 1 Apr 2026 (Repeal Ordinance, 21 Apr 2026); earlier arrears only",
          "https://www.scconline.com/blog/post/2026/04/23/odisha-repeals-levy-of-professional-tax-effective-from-1-april-2026/"),
    ("pt", "Puducherry", D(2017, 5, 17),
     {"period": "half_yearly", "months": [3, 9],
      "slabs": [{"upto": 99999, "amount": 0}, {"upto": 200000, "amount": 250}, {"upto": 300000, "amount": 500},
                {"upto": 400000, "amount": 750}, {"upto": 500000, "amount": 1000}, {"upto": None, "amount": 1250}]},
     "Puducherry Municipalities / Panchayats (Amendment) Acts 2017 (minimum rates; G.O.Ms.24/F3/2017); "
     "the months for private employers not confirmed", "https://finance.py.gov.in/sites/default/files/proftaxgo04jul17.pdf"),
    ("pt", "Punjab", D(2018, 4, 19),
     {"period": "yearly", "each_month": True,
      "slabs": [{"upto": 250000, "amount": 0}, {"upto": None, "amount": 2400}], "exemptions": ["senior_citizen:60"],
      "due_day": 28},
     "unconfirmed; Punjab State Development Tax Act 2018 (as amended 2025): Rs 200 a month for income-tax payers "
     "(or Rs 2,200 a year by 30 April); the threshold under the new regime is unclear",
     "https://www.zoho.com/in/payroll/academy/payroll-laws/punjab/professional-tax.html"),
    ("pt", "Sikkim", D(2024, 4, 1),
     {"slabs": [{"upto": 20000, "amount": 0}, {"upto": 30000, "amount": 125}, {"upto": 40000, "amount": 150},
                {"upto": None, "amount": 200}], "exemptions": ["armed_forces"]},
     "Sikkim Act 5 of 2006 schedule entry 1; paid quarterly with the return", "https://prsindia.org/files/bills_acts/acts_states/sikkim/2006/2006SK5.pdf"),
    ("pt", "Tamil Nadu", D(2024, 10, 1),
     {"period": "half_yearly", "months": [1, 8],
      "slabs": [{"upto": 21000, "amount": 0}, {"upto": 30000, "amount": 180}, {"upto": 45000, "amount": 425},
                {"upto": 60000, "amount": 930}, {"upto": 75000, "amount": 1025}, {"upto": None, "amount": 1250}]},
     "unconfirmed; set by each local body: Greater Chennai Corporation's schedule (circular PT/SPL/2024, 20 Jan "
     "2025) - check your site's local body",
     "https://akriviahcm.com/resources/wp-content/uploads/2025/02/Revision-of-Chennai-Corporation-Professional-Tax-1.pdf"),
    ("pt", "Telangana", D(2024, 4, 1),
     {"slabs": [{"upto": 15000, "amount": 0}, {"upto": 20000, "amount": 150}, {"upto": None, "amount": 200}],
      "exemptions": _EX, "due_day": 10},
     "unconfirmed (secondary); Telangana Act 1987 schedule as revised 2013",
     "https://www.zoho.com/in/payroll/academy/payroll-laws/telangana/professional-tax.html"),
    ("pt", "Tripura", D(2021, 1, 11),
     {"slabs": [{"upto": 7500, "amount": 0}, {"upto": 15000, "amount": 150}, {"upto": None, "amount": 208}]},
     "Tripura Amendment Rules 2021, Form VII (Gazette 11 Jan 2021)", "https://taxes.tripura.gov.in/sites/default/files/2024-04/2_1.pdf"),
    ("pt", "West Bengal", D(2026, 10, 1),
     {"slabs": [{"upto": 20000, "amount": 0}, {"upto": 30000, "amount": 100}, {"upto": 50000, "amount": 140},
                {"upto": 100000, "amount": 170}, {"upto": None, "amount": 208}], "due_day": 21},
     "unconfirmed (copies read); notification 1607-F.T. (16 Sep 2026) under the WB Finance Act 2026, from 1 Oct 2026",
     "https://wbxpress.com/schedule-rates-tax-professions-trades-callings-employments-2026/"),
    _none("Chhattisgarh", D(2011, 4, 1), "everyone exempt from 1 Apr 2011 (notification F-10/22/2011/CT/V(22)); the "
          "Act remains", "https://taxgarden.in/blog/professional-tax-chhattisgarh-exempted-slab-rates-employer-guide-2026"),
    *[_none(s) for s in ("Delhi", "Haryana", "Uttar Pradesh", "Rajasthan", "Uttarakhand", "Himachal Pradesh", "Goa",
                         "Ladakh", "Chandigarh", "Arunachal Pradesh", "Andaman and Nicobar Islands",
                         "Dadra and Nagar Haveli and Daman and Diu", "Lakshadweep")],
]


_HY = [6, 12]
_ALL = list(range(1, 13))
_SIMP = "https://www.simpliance.in/labour-welfare-fund"


def _no_lwf(state):
    return ("lwf", state, D(2024, 4, 1), {"none": True}, "no labour welfare fund deduction (secondary lists)", _SIMP)


LWF_ROWS = [
    ("lwf", "Andhra Pradesh", D(2015, 4, 23), {"employee": 30, "employer": 70, "months": [12], "due_day": 28},
     "unconfirmed (secondary); yearly in December, paid by 31 January", _SIMP),
    ("lwf", "Chandigarh", D(2014, 4, 1), {"employee": 5, "employer": 20, "months": _ALL},
     "unconfirmed (secondary); monthly, paid to the board half-yearly (15 Oct / 15 Apr)", _SIMP),
    ("lwf", "Chhattisgarh", D(2012, 4, 1), {"employee": 15, "employer": 45, "months": _HY, "due_day": 15},
     "unconfirmed (secondary); employer at least Rs 1,500 an establishment (not worked out here)", _SIMP),
    ("lwf", "Delhi", D(1986, 4, 1), {"employee": 0.75, "employer": 2.25, "months": _HY, "due_day": 15},
     "unconfirmed (secondary); Delhi LWF Act 1997 rates; supervisors above the Act's wage limit not covered", _SIMP),
    ("lwf", "Goa", D(2015, 4, 1), {"employee": 60, "employer": 180, "months": _HY},
     "unconfirmed: the 2015 amendment bill (Rs 120 / 360 a year); the board's site still shows 10 / 30; paid "
     "31 Jul / 31 Jan", _SIMP),
    ("lwf", "Gujarat", D(2016, 12, 1), {"employee": 6, "employer": 12, "months": _HY, "due_day": 15},
     "unconfirmed (secondary); paid 15 Jul / 15 Jan", _SIMP),
    ("lwf", "Haryana", D(2026, 1, 1), {"months": _ALL, "percent": 0.2, "employee_max": 35, "employer_multiple": 2},
     "unconfirmed (secondary); notification HLWB/REV/2026/3436 (8 May 2026, from 1 Jan 2026): 0.2 % of wages up "
     "to Rs 35, employer twice; the cap rises each January; paid by the month's end", _SIMP),
    ("lwf", "Karnataka", D(2025, 1, 10), {"employee": 50, "employer": 100, "months": [12], "due_day": 15},
     "unconfirmed (secondary); Act of 10 Jan 2025; paid by 15 January", _SIMP),
    ("lwf", "Kerala", D(2020, 1, 16), {"employee": 45, "employer": 45, "months": _HY, "due_day": 15},
     "unconfirmed (secondary); factories (Kerala LWF Act 1975); shops under the 2006 Act pay Rs 50 / 50 a month "
     "instead - change the row for a shop", _SIMP),
    ("lwf", "Madhya Pradesh", D(2026, 1, 30), {"employee": 10, "employer": 50, "months": _HY, "due_day": 15},
     "unconfirmed (secondary); employer share Rs 50 from 30 Jan 2026; employer at least Rs 2,500 an "
     "establishment (not worked out here)", _SIMP),
    ("lwf", "Maharashtra", D(2024, 3, 18), {"employee": 25, "employer": 75, "months": _HY, "due_day": 15},
     "unconfirmed (secondary); 2024 Amendment Act (18 Mar 2024), the same at any wage", _SIMP),
    ("lwf", "Odisha", D(2016, 1, 28), {"employee": 10, "employer": 20, "months": _HY, "due_day": 15},
     "unconfirmed: the rule says Rs 20 / 40 a year; half each half-year as payrolls split it", _SIMP),
    ("lwf", "Punjab", D(2014, 12, 15), {"employee": 5, "employer": 20, "months": _ALL},
     "unconfirmed; a July 2025 amendment to Rs 10 / 40 passed the assembly, assent not confirmed "
     "(check pblabour.gov.in); paid to the board half-yearly", _SIMP),
    ("lwf", "Tamil Nadu", D(2022, 12, 2), {"employee": 20, "employer": 40, "months": [12], "due_day": 28},
     "G.O.Ms 161 (2 Dec 2022); paid by 31 January", _SIMP),
    ("lwf", "Telangana", D(2014, 6, 2), {"employee": 2, "employer": 5, "months": [12], "due_day": 28},
     "Telangana LWF Act s.10(1); paid by 31 January", _SIMP),
    ("lwf", "West Bengal", D(2024, 12, 1), {"employee": 3, "employer": 30, "months": _HY, "due_day": 15},
     "notification Labr/576641/2024 (19 Nov 2024; applies from 1 Jan 2024)", _SIMP),
    *[_no_lwf(s) for s in ("Uttar Pradesh", "Uttarakhand", "Rajasthan", "Bihar", "Jharkhand", "Assam",
                           "Himachal Pradesh", "Arunachal Pradesh", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
                           "Sikkim", "Tripura", "Puducherry")],
]


RATES = PT_ROWS + LWF_ROWS


def _rows():
    return RATES


def upgrade():
    with op.batch_alter_table("statutory_rates") as b:
        b.add_column(sa.Column("source_url", sa.String(400), nullable=True))
        b.add_column(sa.Column("confirmed_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL",
                                                                         name="fk_statutory_rates_confirmed_by"),
                               nullable=True))
        b.add_column(sa.Column("confirmed_at", sa.DateTime, nullable=True))
    with op.batch_alter_table("employees") as b:
        b.add_column(sa.Column("gender", sa.String(10), nullable=True))
    op.create_table(
        "pt_exemptions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("employee_id", sa.Integer, sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("valid_to", sa.Date, nullable=True),
        sa.Column("document_id", sa.Integer, sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("employees.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_pt_exemptions_employee_id", "pt_exemptions", ["employee_id"])
    conn = op.get_bind()
    t = sa.table("statutory_rates", sa.column("kind"), sa.column("state"), sa.column("effective_from", sa.Date),
                 sa.column("data", sa.JSON), sa.column("notes"), sa.column("source_url"),
                 sa.column("created_at", sa.DateTime))
    from datetime import timedelta
    for kind, state, start, data, note, url in _rows():
        last = conn.execute(sa.text("SELECT effective_from, data FROM statutory_rates WHERE kind = :k "
                                    "AND lower(state) = lower(:s) ORDER BY effective_from DESC"),
                            {"k": kind, "s": state}).first()
        if last is not None:
            last_from = last[0] if isinstance(last[0], date) else date.fromisoformat(str(last[0])[:10])
            last_data = last[1] if isinstance(last[1], dict) else json.loads(last[1] or "{}")
            if last_data == data:
                continue                                  # already right
            if start <= last_from:                        # a correction: after the row it corrects
                note = f"{note} (the law's date {start:%d %b %Y}; corrects the row from {last_from:%d %b %Y})"
                start = last_from + timedelta(days=1)
        conn.execute(t.insert().values(kind=kind, state=state, effective_from=start, data=data,
                                       notes=f"{TAG}: {note}"[:300], source_url=url, created_at=datetime.utcnow()))


def downgrade():
    op.execute(f"DELETE FROM statutory_rates WHERE notes LIKE '{TAG}:%'")
    op.drop_index("ix_pt_exemptions_employee_id", table_name="pt_exemptions")
    op.drop_table("pt_exemptions")
    with op.batch_alter_table("employees") as b:
        b.drop_column("gender")
    with op.batch_alter_table("statutory_rates") as b:
        b.drop_column("confirmed_at")
        b.drop_column("confirmed_by")
        b.drop_column("source_url")
