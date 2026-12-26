"""34 G: Gulf bank salary files: IBAN checks (length, mod-97, country), the Saudi WPS presets (Al Rajhi, SNB, SAB,
Riyad Bank), Emirates NBD's SIF (EDR / EVP / SCR, file name), Gulf layout rules, the per-company settings, who is
left out, and the India account refusing a Gulf layout.

    pytest tests/test_gulf_bank_files.py -v
"""
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.models.payout  # noqa: F401
from app.models.compliance import EmployeeStatutory
from app.models.payout import BankFileLayout
from app.services import bank_files, gulf_bank_files, payouts
from test_gulf_payroll import entity, month, november, pay, person  # noqa: F401  (helpers, fixture)
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
SA_RAJHI = "SA0380000000608010167519"          # bank 80 = Al Rajhi
AE_IBAN = "AE070331234567890123456"


def sa_iban(bank: str, account: str) -> str:
    """A valid Saudi IBAN for a 2-digit bank code and an 18-character account."""
    body = bank + account
    n = int("".join(str(int(ch, 36)) for ch in body + "SA00"))
    return f"SA{98 - n % 97:02d}{body}"


def layout(db, preset):
    bank_files.ensure_presets(db)
    return db.query(BankFileLayout).filter_by(preset=preset).one()


def row(**kw):
    r = {"name": "Omar Ali", "iban": SA_RAJHI, "account": SA_RAJHI, "ifsc": "", "amount": 9500.0, "basic": 6000.0,
         "housing": 2500.0, "other_allowances": 1500.0, "deductions": 500.0, "national_id": "2123456789",
         "bank_code": "RJHI", "narration": "Salary Oct 2026", "fixed_pay": 9500.0, "variable_pay": 0.0,
         "overtime": 0.0, "other_variable": 0.0, "period_start": date(2026, 10, 1), "period_end": date(2026, 10, 31),
         "days": "31", "leave_days": "0"}
    r.update(kw)
    return r


def test_iban_checks():
    assert bank_files.iban_problem(SA_RAJHI, "SA") is None
    assert bank_files.iban_problem(AE_IBAN, "AE") is None
    assert bank_files.iban_problem("sa03 8000 0000 6080 1016 7519", "SA") is None       # spaces, lower case
    assert "check digits" in bank_files.iban_problem(SA_RAJHI[:-1] + "8", "SA")
    assert "24 characters" in bank_files.iban_problem(SA_RAJHI[:-1], "SA")
    assert "23 characters" in bank_files.iban_problem(AE_IBAN[:-1], "AE")
    assert "for a SA payroll" in bank_files.iban_problem(AE_IBAN, "SA")
    assert "for a AE payroll" in bank_files.iban_problem("GB82WEST12345698765432", "AE")  # WPS: local accounts
    assert bank_files.iban_problem("12345", "SA").startswith("Not an IBAN")
    assert bank_files.iban_problem("", "SA") == "No IBAN"
    assert bank_files.iban_bank(SA_RAJHI) == "80" and bank_files.iban_bank(AE_IBAN) == "033"
    snb = sa_iban("10", "000000000000000001")
    assert bank_files.iban_problem(snb, "SA") is None and bank_files.SA_IBAN_BANKS["10"] == "NCBK"


@pytest.mark.parametrize("preset,dest", [("alrajhi", "RJHI"), ("snb", "NCBK"), ("sab", "SABB"), ("riyad", "RIBL")])
def test_saudi_wps_presets(db, preset, dest):
    l = layout(db, preset)
    assert bank_files.region(l) == "gulf" and l.codes["country"] == "SA" and "check with your bank" in l.note
    other = sa_iban("10", "000000000000000002")
    data, ext = bank_files.render(l, [row(), row(name="Sara", iban=other, account=other, amount=4000.0, basic=4000.0,
                                              housing=0.0, other_allowances=0.0, deductions=0.0, bank_code="NCBK",
                                              national_id="1012345678")],
                                  SA_RAJHI, None, date(2026, 10, 28),
                                  {"dp": 2, "now": datetime(2026, 10, 28, 9, 0), "employer_id": "7001234567",
                                   "bank_customer_id": "C12345", "currency": "SAR", "file_ref": "41261028090000"})
    assert ext == "txt"
    lines = data.decode().rstrip("\r\n").split("\r\n")
    assert len(lines) == 3                                                    # the file header, then one per person
    head = lines[0].split("\t")
    assert head == [dest, "C12345", SA_RAJHI, "SAR", "20261028", "13500.00", "", "41261028090000", "", "7001234567"]
    first = lines[1].split("\t")
    assert first[:5] == ["9500.00", SA_RAJHI, "Omar Ali", "RJHI", "Salary Oct 2026"]
    assert first[6:11] == ["6000.00", "2500.00", "1500.00", "500.00", "2123456789"] and len(first) == 14
    assert lines[2].split("\t")[3] == "NCBK"


def test_enbd_sif_edr_evp_scr(db):
    l = layout(db, "enbd_sif")
    assert l.codes["country"] == "AE" and l.codes["sif_name"] is True
    rows = [row(iban=AE_IBAN, national_id="12345678901234", bank_code="302620122", amount=12500.0, fixed_pay=12000.0,
                variable_pay=500.0, overtime=300.0, other_variable=200.0),
            row(name="B", iban=AE_IBAN, national_id="123", bank_code="303710101", amount=5000.0, fixed_pay=5000.0,
                leave_days="2")]
    data, _ = bank_files.render(l, rows, None, None, date(2026, 11, 2),
                                {"dp": 2, "now": datetime(2026, 11, 2, 9, 30), "employer_id": "1234567890123",
                                 "currency": "AED", "file_ref": "9", "salary_month": "102026"})
    lines = data.decode().rstrip("\r\n").split("\r\n")
    assert lines[0] == f"EDR,12345678901234,302620122,{AE_IBAN},2026-10-01,2026-10-31,31,12000.00,500.00,0"
    assert lines[1] == "EVP,12345678901234,302620122,0.00,0.00,0.00,0.00,300.00,200.00,0.00"
    assert lines[2].startswith("EDR,00000000000123,303710101,") and lines[2].endswith(",5000.00,0.00,2")
    assert lines[3] == "SCR,1234567890123,302620122,2026-11-02,0930,102026,2,17500.00,AED,9"


def test_gulf_layout_rules():
    base = {"name": "Our Al Rajhi", "codes": {"region": "gulf", "country": "SA"}, "separator": "\t", "file_type": "txt"}
    with pytest.raises(HTTPException) as e:
        bank_files.clean_layout({**base, "columns": [{"field": "amount"}, {"field": "name"}]})
    assert "IBAN" in str(e.value.detail)
    out = bank_files.clean_layout({**base, "columns": [{"field": "amount"}, {"field": "iban"},
                                                      {"field": "national_id", "pad": 14}],
                                   "codes": {**base["codes"], "file_record": {"position": "last", "columns": [
                                       {"field": "record_count"}, {"field": "total_amount"}]}}})
    assert out["codes"]["region"] == "gulf" and out["codes"]["file_record"]["position"] == "last"
    assert out["columns"][2]["pad"] == 14 and "neft" not in out["codes"]
    with pytest.raises(HTTPException):
        bank_files.clean_layout({**base, "columns": [{"field": "amount"}, {"field": "iban"}],
                                 "codes": {**base["codes"], "file_record": {"position": "middle", "columns": []}}})
    with pytest.raises(HTTPException):
        bank_files.clean_layout({**base, "columns": [{"field": "iban"}, {"field": "amount", "pad": 99}]})
    with pytest.raises(HTTPException) as e:                                  # India still needs the IFSC
        bank_files.clean_layout({"name": "Ours", "columns": [{"field": "amount"}, {"field": "account"}]})
    assert "ifsc" in str(e.value.detail).lower()
    assert bank_files.region(SimpleNamespace(codes={"region": "gulf"})) == "gulf"
    assert bank_files.region({"codes": {}}) == "india"


def _ksa_month(db):
    ent = entity(db, "ksa", wps_payer_id="7001234567")
    good, no_iban, foreign = person(db, name="Omar"), person(db, name="Nobody"), person(db, name="Abroad")
    for e in (good, no_iban, foreign):
        month(db, e)
    db.add(EmployeeStatutory(employee_id=good.id, wps_person_id="2123456789", iban=SA_RAJHI, payment_mode="bank"))
    db.add(EmployeeStatutory(employee_id=no_iban.id, wps_person_id="2000000001", payment_mode="bank"))
    db.add(EmployeeStatutory(employee_id=foreign.id, wps_person_id="2000000002", iban=AE_IBAN, payment_mode="bank"))
    db.commit()
    for e in (good, no_iban, foreign):
        pay(db, e).status = "final"
    db.commit()
    return ent, good


def pay_hr(db):
    from app.services import mfa
    from test_payouts import with_2step
    maker, checker = make_employee(db, "Maker", role="admin"), make_employee(db, "Checker", role="admin")
    secret = with_2step(db, checker)
    return maker, checker, lambda b: payouts.approve(db, checker, b, mfa.totp(secret), "app")


def test_ksa_settings_people_and_the_batch_file(db):
    ent, good = _ksa_month(db)
    maker, checker, approve = pay_hr(db)
    month_batch = {"source": "month", "year": 2026, "month": 10, "entity_id": ent.id}
    with pytest.raises(HTTPException):                                       # no layout picked yet
        payouts.prepare(db, maker, month_batch)
    with pytest.raises(HTTPException) as e:
        gulf_bank_files.save_settings(db, ent, {"layout_id": layout(db, "hdfc").id})
    assert "Indian layout" in str(e.value.detail)
    with pytest.raises(HTTPException) as e:
        gulf_bank_files.save_settings(db, ent, {"layout_id": layout(db, "enbd_sif").id})
    assert "AE" in str(e.value.detail)
    with pytest.raises(HTTPException):
        gulf_bank_files.save_settings(db, ent, {"debit_iban": SA_RAJHI[:-1] + "8"})
    with pytest.raises(HTTPException):
        gulf_bank_files.save_settings(db, ent, {"bank_customer_id": "bad;id"})
    s = gulf_bank_files.save_settings(db, ent, {"layout_id": layout(db, "alrajhi").id, "debit_iban": SA_RAJHI.lower(),
                                                "bank_customer_id": "C12345"}, maker)
    assert s["debit_iban"] == "••••7519" and s["country"] == "SA" and s["mol_id_used"] == "7001234567"
    assert payouts.account_for(db, ent.id).account_number == SA_RAJHI and s["can_reveal"] is True
    assert s["file_format"] == "layout" and (s["per_person_limit"], s["per_batch_limit"]) == (50_000.0, 2_000_000.0)
    assert gulf_bank_files.settings_of(db, ent)["debit_iban"] == "••••7519"            # masked for no one in particular
    rows, left = gulf_bank_files.people(db, ent, 2026, 10)
    assert [r["name"] for r in rows] == ["Omar"]
    r = rows[0]
    assert r["bank_code"] == "RJHI" and r["national_id"] == "2123456789"            # the bank from the IBAN
    assert round(r["basic"] + r["housing"] + r["other_allowances"] - r["deductions"], 2) == r["amount"]
    assert {x["name"]: x["why"] for x in left} == {"Nobody": "No IBAN", "Abroad": "A AE IBAN for a SA payroll"}
    b = payouts.prepare(db, maker, {**month_batch, "pay_date": "2026-11-12"})
    assert b.currency == "SAR" and [ln.name for ln in b.lines] == ["Omar"] and b.lines[0].bank_code == "RJHI"
    assert {x["name"]: x["why"] for x in b.left_out} == {"Nobody": "No IBAN", "Abroad": "A AE IBAN for a SA payroll"}
    approve(b)
    data, name, sha = payouts.bank_file(db, maker, b)
    assert name == "Salaries_alrajhi_SA_2026_10.txt" and b.file_sha256 == sha and b.file_rows == 1
    lines = data.decode().rstrip("\r\n").split("\r\n")
    assert lines[0].split("\t")[:5] == ["RJHI", "C12345", SA_RAJHI, "SAR", "20261112"]      # the pay date
    assert lines[0].split("\t")[9] == "7001234567" and lines[1].split("\t")[1] == SA_RAJHI
    s = gulf_bank_files.save_settings(db, ent, {"mol_id": "8-123456"})
    assert s["mol_id_used"] == "8-123456"


def test_gulf_iban_is_masked_for_everyone_show_is_audited_and_a_masked_save_keeps_it(db):
    """§66 phase 6 as India's account: masked even for HR with the bank switch, Show through the company account's
    reveal (audited), a masked value kept, the old plain copy in the setting never written back."""
    import json
    from app.models.app_setting import AppSetting
    from app.routers import gulf, payouts as payout_routes
    from test_platform_hardening_66_6 import audits, client, hr
    ent = entity(db, "ksa")
    db.add(AppSetting(key=gulf_bank_files.KEY, value=json.dumps({str(ent.id): {"debit_iban": SA_RAJHI, "mol_id": "7-1"}})))
    db.commit()
    full, bank_switch = hr(db), hr(db, "Cara", custom={"sens_bank": True})
    who = {"u": full}
    api = client(db, who, gulf.router, payout_routes.router)
    r = api.put("/api/gulf/bank-file-settings", json={"entity_id": ent.id, "debit_iban": SA_RAJHI})
    assert r.status_code == 200, r.text
    assert r.json()["debit_iban"] == "••••7519" and r.json()["can_reveal"] is True
    assert json.loads(db.get(AppSetting, gulf_bank_files.KEY).value)[str(ent.id)] == {"mol_id": "7-1"}
    r = api.put("/api/gulf/bank-file-settings", json={"entity_id": ent.id, "debit_iban": "••••7519",
                                                       "bank_customer_id": "C1"})
    assert r.status_code == 200, r.text
    db.expire_all()
    assert payouts.account_for(db, ent.id).account_number == SA_RAJHI                   # the masked value kept it
    who["u"] = bank_switch
    v = api.get("/api/gulf/bank-file-settings", params={"entity_id": ent.id}).json()
    assert v["debit_iban"] == "••••7519" and v["can_reveal"] is False                   # the bank switch alone
    assert api.post("/api/payouts/accounts/reveal", params={"entity_id": ent.id}).status_code == 403
    who["u"] = full
    assert api.post("/api/payouts/accounts/reveal", params={"entity_id": ent.id}).json() == {"account_number": SA_RAJHI}
    a = audits(db, "sensitive_field_viewed")
    assert [(x.performed_by, x.status, x.resource_id) for x in a] == [(bank_switch.id, "failure", str(ent.id)),
                                                                      (full.id, "success", str(ent.id))]
    assert {x.details["screen"] for x in a} == {"company_bank_account"} and SA_RAJHI not in json.dumps([x.details for x in a])


def test_uae_wps_sif_and_the_banks_layout_from_a_batch(db):
    ent = entity(db, "uae", wps_employer_id="1234567890123", wps_bank_routing_code="302620122")
    emp = person(db)
    month(db, emp)
    db.add(EmployeeStatutory(employee_id=emp.id, wps_person_id="12345678901234", iban=AE_IBAN,
                             bank_routing_code="987654321", payment_mode="bank"))
    db.commit()
    pay(db, emp).status = "final"
    db.commit()
    maker, checker, approve = pay_hr(db)
    assert gulf_bank_files.settings_of(db, ent)["file_format"] == "sif"               # UAE: the WPS SIF
    b = payouts.prepare(db, maker, {"source": "month", "year": 2026, "month": 10, "entity_id": ent.id})
    approve(b)
    data, name, _ = payouts.bank_file(db, maker, b)
    assert name == "1234567890123261110120000.SIF"                                   # made at 12:00 Dubai, 10 Nov
    lines = data.decode().strip().split("\n")
    assert lines[0].startswith(f"EDR,12345678901234,987654321,{AE_IBAN},2026-10-01,2026-10-31,")
    assert lines[-1].startswith("SCR,1234567890123,302620122,2026-11-10,1200,102026,1,") and ",AED," in lines[-1]
    gulf_bank_files.save_settings(db, ent, {"layout_id": layout(db, "enbd_sif").id, "file_format": "layout"})
    with pytest.raises(HTTPException):
        gulf_bank_files.save_settings(db, ent, {"file_format": "list"})               # not a UAE format
    payouts.cancel(db, maker, b)
    b2 = payouts.prepare(db, maker, {"source": "month", "year": 2026, "month": 10, "entity_id": ent.id})
    from app.services import mfa
    from test_payouts import with_2step
    third = make_employee(db, "Third", role="admin")                                # a 2-step code is used once
    payouts.approve(db, third, b2, mfa.totp(with_2step(db, third)), "app")
    data, name, _ = payouts.bank_file(db, maker, b2)
    assert name == "1234567890123261110120000.SIF"
    lines = data.decode().rstrip("\r\n").split("\r\n")
    assert lines[0].startswith(f"EDR,12345678901234,987654321,{AE_IBAN},2026-10-01,2026-10-31,")
    payouts.mark_sent(db, maker, b2)                                                # the bank's answer by WPS ID
    assert payouts.response_spec_of(db, b2)["match"] == "national_id"
    r = payouts.upload_response(db, maker, b2, "wps.csv",
                                b"Reference,Status,UTR\n12345678901234,Paid,WPS1\n99999999999999,Paid,X\n")
    assert (b2.lines[0].status, b2.lines[0].utr) == ("paid", "WPS1") and r.unmatched[0]["ref"] == "••••9999"
    rec = payouts.reconciliation(db, 2026, 10)
    aed = next(c for c in rec["currencies"] if c["currency"] == "AED")
    assert aed["paid"]["count"] == 1 and rec["computed"]["count"] == 0 and b2.id in {x["id"] for x in rec["batches"]}


def test_india_account_refuses_a_gulf_layout(db):
    from app.services import payouts
    hr = make_employee(db, "Hr", role="admin")
    with pytest.raises(HTTPException) as e:
        payouts.save_account(db, hr, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001",
                                            "layout_id": layout(db, "riyad").id})
    assert "Gulf" in str(e.value.detail)
    acc = payouts.save_account(db, hr, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001",
                                              "layout_id": layout(db, "hdfc").id})
    assert acc is not None
