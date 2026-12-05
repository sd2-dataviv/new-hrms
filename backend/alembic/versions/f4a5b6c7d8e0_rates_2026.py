"""Phase 9: statutory figures checked against public sources (Nov 2026)

Adds new rows (old ones are kept as history; each applies from its date):
- LWF: West Bengal employer share Rs 30 (notice Labr-576641, 19 Nov 2024); Tamil Nadu Rs 20 / 40
  a year (G.O.Ms 161, Dec 2022); Telangana Rs 2 / 5 a year (unconfirmed).
- Professional tax: Telangana.
- Minimum wages 2026: Maharashtra (shops, Zone I), Karnataka (shops, Zone I), West Bengal
  (general, Zone A), Gujarat (shops, Zone I, a day).
Every row says where it came from; all of it is to be confirmed with the client's advisor.

Revision ID: f4a5b6c7d8e0
Revises: e3f4a5b6c7d9
"""
import json
from datetime import date

import sqlalchemy as sa
from alembic import op

revision = "f4a5b6c7d8e0"
down_revision = "e3f4a5b6c7d9"
branch_labels = None
depends_on = None

TAG = "Phase 9 public source"
RATES = [
    ("lwf", "West Bengal", date(2024, 12, 1), {"employee": 3, "employer": 30, "months": [6, 12]},
     "labour.wb.gov.in notice Labr-576641 (19 Nov 2024)"),
    ("lwf", "Tamil Nadu", date(2022, 12, 2), {"employee": 20, "employer": 40, "months": [12]}, "G.O.Ms 161 (2 Dec 2022)"),
    ("lwf", "Telangana", date(2024, 4, 1), {"employee": 2, "employer": 5, "months": [12]}, "secondary source; unconfirmed"),
    ("pt", "Telangana", date(2024, 4, 1), {"slabs": [{"upto": 15000, "amount": 0}, {"upto": 20000, "amount": 150},
                                                    {"upto": None, "amount": 200}]}, "secondary source"),
]
WAGES = [  # state, from, basis, unskilled, semi-skilled, skilled, highly skilled, source
    ("Maharashtra", date(2026, 7, 1), "monthly", 14155, 14990, 15766, None, "shops & establishments Zone I, Jul-Dec 2026"),
    ("Karnataka", date(2026, 4, 1), "monthly", 16137.03, 17295.81, 18570.47, 19972.59,
     "shops & establishments Zone I, KAE 47 LMW 2017 (27 Mar 2026)"),
    ("West Bengal", date(2026, 7, 1), "monthly", 10558, 11615, 12777, 14054, "general Zone A, 30/Stat/14/RW/24/2023/LCS/JLC"),
    ("Gujarat", date(2026, 4, 1), "daily", 501.50, 512.50, 522.50, None, "shops / municipality Zone I"),
]
GRADES = ("unskilled", "semi_skilled", "skilled", "highly_skilled")


def upgrade() -> None:
    conn = op.get_bind()
    for kind, state, start, data, src in RATES:
        exists = conn.execute(sa.text("SELECT 1 FROM statutory_rates WHERE kind=:k AND state=:s AND effective_from=:d"),
                              {"k": kind, "s": state, "d": start}).first()
        if not exists:
            conn.execute(sa.text("INSERT INTO statutory_rates (kind, state, effective_from, data, notes, created_at) "
                                 "VALUES (:k, :s, :d, CAST(:data AS JSON), :n, now())"),
                         {"k": kind, "s": state, "d": start, "data": json.dumps(data),
                          "n": f"{TAG}: {src}. Confirm with your compliance advisor"})
    for state, start, basis, *amounts, src in WAGES:
        for grade, amount in zip(GRADES, amounts):
            if amount is None:
                continue
            exists = conn.execute(sa.text("SELECT 1 FROM minimum_wages WHERE state=:s AND skill_grade=:g "
                                          "AND effective_from=:d"), {"s": state, "g": grade, "d": start}).first()
            if not exists:
                conn.execute(sa.text(f"INSERT INTO minimum_wages (state, skill_grade, {basis}, effective_from, notes, "
                                     "created_at) VALUES (:s, :g, :a, :d, :n, now())"),
                             {"s": state, "g": grade, "a": amount, "d": start,
                              "n": f"{TAG}: {src}. Confirm with your advisor"[:200]})


def downgrade() -> None:
    op.execute(f"DELETE FROM minimum_wages WHERE notes LIKE '{TAG}%'")
    op.execute(f"DELETE FROM statutory_rates WHERE notes LIKE '{TAG}%'")
