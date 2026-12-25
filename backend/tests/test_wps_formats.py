"""Phase 9: the salary files checked field by field against the published layouts.

  UAE SIF   CBUAE / MOHRE layout (DIB "WPS file format reference guide" v1.1; Emirates Islamic WPS guide):
            EDR rows, an EVP row after an EDR with variable pay, the SCR row LAST; YYYY-MM-DD dates;
            file name = 13-digit employer id + YYMMDDHHMMSS + .SIF
  Qatar SIF QCB layout (CBQ "WPS File Format Specifications"): RFC 4180 CSV, header labels / values,
            record labels, records; file name SIF_<EID>_<bank>_<YYYYMMDD>_<HHMM>.csv
  Oman      MoL FAQ file name SIF_<CR>_<bank>_<YYYYMMDD>_<001-999>.csv; OMR to 3 decimals

The layouts were read from the banks' published guides (Nov 2026); the client's bank
must still confirm theirs before the first real upload.

    pytest tests/test_wps_formats.py -v
"""
import csv
import io
import re
from datetime import date, datetime

import pytest

from app.models.compliance import EmployeeStatutory
from app.services.gulf_bank_files import QATAR_HEADER, QATAR_RECORD, oman_sif_text, qatar_sif_text, sif_text
from app.services import statutory_files
from test_gulf_four import entity as gulf_entity
from test_gulf_payroll import allow, entity as uae_entity, month, pay, person, work
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
NOW = datetime(2026, 11, 2, 9, 30, 15)
AMOUNT = re.compile(r"^\d{1,15}(\.\d{1,2})?$")
AMOUNT3 = re.compile(r"^\d{1,9}(\.\d{1,3})?$")


def _final(db, ent, *emps):
    for e in emps:
        pay(db, e).status = "final"
    db.commit()
    return statutory_files.month_rows(db, 2026, 10, india_only=False, entity_id=ent.id)


def test_uae_sif_matches_the_cbuae_layout(db):
    ent = uae_entity(db, wps_employer_id="965625", wps_bank_routing_code="302620122")
    a = person(db, name="Rashid")
    allow(db, a, "housing", 3000)
    month(db, a)
    work(db, a, date(2026, 10, 5), end=(21, 0))                  # overtime: variable pay -> an EVP row
    db.add(EmployeeStatutory(employee_id=a.id, wps_person_id="10020030040", iban="AE070331234567890123456",
                             bank_routing_code="703420114"))
    db.commit()
    name, text, missing = sif_text(ent, _final(db, ent, a), 2026, 10, NOW)
    assert re.fullmatch(r"\d{13}\d{12}\.SIF", name) and name == "0000000965625261102093015.SIF"
    lines = text.strip().split("\n")
    assert [l.split(",")[0] for l in lines] == ["EDR", "EVP", "SCR"]          # the SCR row is last
    edr, evp, scr = (l.split(",") for l in lines)
    assert len(edr) == 10 and len(evp) == 10 and len(scr) == 10
    assert re.fullmatch(r"\d{14}", edr[1]) and re.fullmatch(r"\d{9}", edr[2]) and re.fullmatch(r"AE\d{21}", edr[3])
    assert edr[4] == "2026-10-01" and edr[5] == "2026-10-31" and edr[6] == "31"
    assert all(AMOUNT.match(x) for x in edr[7:9]) and edr[9].isdigit()
    assert evp[1] == edr[1] and evp[2] == edr[2] and all(AMOUNT.match(x) for x in evp[3:])
    assert round(sum(float(x) for x in evp[3:]), 2) == float(edr[8])          # the breakdown adds up to variable
    assert float(evp[7]) > 0                                                   # the overtime part
    assert re.fullmatch(r"\d{13}", scr[1]) and re.fullmatch(r"\d{9}", scr[2])
    assert scr[3] == "2026-11-02" and scr[4] == "0930" and scr[5] == "102026"  # MMYYYY: the salary month
    assert scr[6] == "1" and scr[8] == "AED"                                   # EDRs counted, not EVPs
    assert float(scr[7]) == round(float(edr[7]) + float(edr[8]), 2)


def test_qatar_sif_matches_the_qcb_layout(db):
    ent = gulf_entity(db, "qatar", wps_payer_id="10007230", wps_payer_bank="CBQ",
                      wps_payer_iban="QA87CBQAQAQAXXX00000693123456")
    a = person(db, salary=6000, name="Hamad Al Thani")
    b = person(db, salary=4000, name="Ravi, Kumar")                            # a comma in the name: quoted
    allow(db, a, "housing", 1500)
    allow(db, a, "food", 300)
    for e in (a, b):
        month(db, e)
    db.add_all([EmployeeStatutory(employee_id=a.id, wps_person_id="28463400001", iban="QA30QNBA000000000123456789012",
                                  bank_routing_code="QNB"),
                EmployeeStatutory(employee_id=b.id, wps_person_id="V123456789", iban="QA30QNBA000000000123456789013",
                                  bank_routing_code="QNB")])
    db.commit()
    name, text, missing = qatar_sif_text(ent, _final(db, ent, a, b), 2026, 10, NOW)
    assert name == "SIF_10007230_CBQ_20261102_0930.csv"
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == QATAR_HEADER and rows[2] == QATAR_RECORD and len(rows) == 5
    h = dict(zip(QATAR_HEADER, rows[1]))
    assert re.fullmatch(r"\d{7,8}", h["Employer EID"]) and re.fullmatch(r"\d{8}", h["File Creation Date"])
    assert re.fullmatch(r"\d{4}", h["File Creation Time"]) and h["Salary Year and Month"] == "202610"
    assert bool(h["Payer EID"]) != bool(h["Payer QID"])                        # exactly one of the two
    assert len(h["Payer Bank Short Name"]) <= 4 and h["Total Records"] == "2" and h["SIF Version"] == "1"
    recs = [dict(zip(QATAR_RECORD, r)) for r in rows[3:]]
    assert [r["Record Sequence"] for r in recs] == ["000001", "000002"]
    assert recs[0]["Employee QID"] == "28463400001" and recs[0]["Employee Visa ID"] == ""
    assert recs[1]["Employee QID"] == "" and recs[1]["Employee Visa ID"] == "V123456789"
    assert recs[1]["Employee Name"] == "Ravi, Kumar"                            # survived the CSV quoting
    for r in recs:
        assert r["Salary Frequency"] == "M" and float(r["Basic Salary"]) > 0
        assert all(AMOUNT.match(r[k]) for k in ("Net Salary", "Basic Salary", "Extra income", "Deductions",
                                                 "Housing Allowance", "Food Allowance"))
        assert re.fullmatch(r"\d\.\d{2}", r["Extra hours"])
        assert (r["Deduction Reason Code"] == "") == (float(r["Deductions"]) == 0)
        if r["Deduction Reason Code"] == "99":
            assert r["Notes / Comments"]                                       # code 99 needs a note
    assert recs[0]["Housing Allowance"] == "1500.00" and recs[0]["Food Allowance"] == "300.00"
    assert round(sum(float(r["Net Salary"]) for r in recs), 2) == float(h["Total Salaries"])
    assert "\r\n" in text                                                      # RFC 4180 line ends


def test_oman_file_name_and_baisa(db):
    ent = gulf_entity(db, "oman", wps_payer_id="1212635", wps_payer_bank="BMCT",
                      wps_payer_iban="OM810180000001299123456")
    a = person(db, salary=455.125, name="Salim", nationality="OM")
    month(db, a)
    db.add(EmployeeStatutory(employee_id=a.id, wps_person_id="12345678", iban="OM810180000001299123457",
                             bank_routing_code="BMUSOMRX"))
    db.commit()
    name, text, _ = oman_sif_text(ent, _final(db, ent, a), 2026, 10, NOW)
    assert re.fullmatch(r"SIF_[A-Za-z0-9]{1,17}_[A-Z]{1,4}_\d{8}_\d{3}\.csv", name)
    assert name == "SIF_1212635_BMCT_20261102_001.csv"
    rec = text.strip().split("\n")[3].split(",")
    assert rec[0] == "C"                                                        # an Omani: civil id
    assert AMOUNT3.match(rec[8]) and rec[8].count(".") == 1 and len(rec[8].split(".")[1]) == 3   # baisa
