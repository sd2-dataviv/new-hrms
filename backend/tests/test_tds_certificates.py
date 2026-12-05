"""Roadmap 26 C: salary TDS certificates from TRACES: the zip opened safely, matched by the PAN in the file name
(or by hand; a PAN mismatch refused), the signature detected, the form by year (130 / 16), versions, publish and
unpublish, who may open it (the person when published, pay HR; not others), our figures and the missing list,
the reminders.

    pytest tests/test_tds_certificates.py -v
"""
import io
import zipfile
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.dues  # noqa: F401
import app.models.pay_inputs  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeStatutory
from app.models.dues import TdsCertificate
from app.models.notification import Notification
from app.services import location_service, payroll_service
from app.services import tds_certificates as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
UNSIGNED = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << >>\n%%EOF\n"
SIGNED = b"%PDF-1.7\n1 0 obj << /Type /Sig /Filter /Adobe.PPKLite /ByteRange [0 10 20 30] >> endobj\n%%EOF\n"


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(svc, "store_dir", lambda: str(tmp_path))
    now = datetime(2027, 5, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def zipped(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def people(db):
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hr2", role="admin")
    ravi, asha = make_employee(db, "Ravi"), make_employee(db, "Asha")
    db.add(EmployeeStatutory(employee_id=ravi.id, pan="ABCPR1234K", payment_mode="bank"))
    db.add(EmployeeStatutory(employee_id=asha.id, pan="BCDPA2345L", payment_mode="bank"))
    db.commit()
    return hr, hr2, ravi, asha


def test_zip_opened_safely(db):
    hr, *_ = people(db)
    files = svc.pdfs_in("traces.zip", zipped({"../../evil/ABCPR1234K_2026-27.pdf": UNSIGNED, "readme.txt": b"x",
                                               "fake.pdf": b"not a pdf"}))
    assert [n for n, _ in files] == ["ABCPR1234K_2026-27.pdf"]           # no folders kept; non-PDFs skipped
    with pytest.raises(HTTPException) as e:
        svc.pdfs_in("big.zip", zipped({"x.pdf": b"%PDF" + b"0" * (5 * 1024 * 1024)}))
    assert e.value.status_code == 413
    with pytest.raises(HTTPException):
        svc.pdfs_in("x.docx", b"hello")


def test_upload_match_versions_and_signature(db):
    hr, hr2, ravi, asha = people(db)
    out = svc.upload(db, hr, 2026, "traces.zip", zipped({"ABCPR1234K_Q4_2026-27.pdf": SIGNED,
                                                          "QQQQQ9999Q_2026-27.pdf": UNSIGNED}))
    assert out == {"matched": 1, "unmatched": 1, "skipped_same_file": [], "unsigned": 1, "form": "130"}
    c = db.query(TdsCertificate).filter_by(employee_id=ravi.id).one()
    assert c.form == "130" and c.signed and c.pan_in_name == "ABCPR1234K"
    lost = db.query(TdsCertificate).filter_by(employee_id=None).one()
    with pytest.raises(HTTPException) as e:
        svc.match(db, hr, lost, asha.id)                                 # the file says another PAN
    assert e.value.detail[0]["loc"][-1] == "employee_id"
    lost.pan_in_name = None
    db.commit()
    svc.match(db, hr, lost, asha.id)
    again = svc.upload(db, hr, 2026, "ABCPR1234K.pdf", SIGNED + b"%v2\n")      # a new file for Ravi
    assert again["matched"] == 1
    rows = db.query(TdsCertificate).filter_by(employee_id=ravi.id).order_by(TdsCertificate.version).all()
    assert [(r.version, r.status) for r in rows] == [(1, "replaced"), (2, "uploaded")]
    assert svc.upload(db, hr, 2026, "ABCPR1234K.pdf", SIGNED + b"%v2\n")["skipped_same_file"] == ["ABCPR1234K.pdf"]
    assert svc.upload(db, hr, 2025, "ABCPR1234K.pdf", SIGNED)["form"] == "16"       # before 2026-27: Form 16


def test_publish_unpublish_and_who_may_open(db):
    hr, hr2, ravi, asha = people(db)
    svc.upload(db, hr, 2026, "traces.zip", zipped({"ABCPR1234K.pdf": SIGNED, "BCDPA2345L.pdf": UNSIGNED}))
    c = db.query(TdsCertificate).filter_by(employee_id=ravi.id).one()
    with pytest.raises(HTTPException):
        svc.open_file(db, ravi, c)                                      # not published yet
    assert svc.publish(db, hr, 2026, [c.id])["published"] == 1
    assert db.query(Notification).filter_by(employee_id=ravi.id).count() == 1
    assert svc.mine(db, ravi)[0]["form"] == "130" and svc.mine(db, asha) == []
    assert svc.open_file(db, ravi, c).endswith(".pdf") and c.downloads == 1
    with pytest.raises(HTTPException):
        svc.open_file(db, asha, c)                                      # someone else's
    svc.unpublish(db, hr, c, "Wrong year")
    assert svc.mine(db, ravi) == [] and c.unpublish_reason == "Wrong year"


def test_figures_missing_list_and_reminders(db, monkeypatch):
    hr, hr2, ravi, asha = people(db)
    for e in (ravi, asha):
        e.monthly_salary = 300_000.0
        db.commit()
        for d in [date(2026, 10, x) for x in range(1, 32)]:
            db.add(AttendanceLog(employee_id=e.id, date=d, login_time=datetime.combine(d, time(10)),
                                 logout_time=datetime.combine(d, time(19))))
        db.commit()
        payroll_service.compute_payroll(db, e.id, 10, 2026).status = "final"
        db.commit()
    svc.upload(db, hr, 2026, "ABCPR1234K.pdf", SIGNED)
    out = svc.listing(db, 2026)
    assert [m["name"] for m in out["missing"]] == ["Asha"]
    ours = next(r for r in out["certificates"] if r["employee_id"] == ravi.id)["ours"]
    assert ours["tds"] > 0 and ours["quarters"][3] == ours["tds"] and ours["quarters_differ"] == [3]
    assert svc.remind(db, date(2027, 5, 10)) is True and svc.remind(db, date(2027, 5, 11)) is False
    assert svc.remind(db, date(2027, 6, 20)) is True                     # Asha is still missing
    assert svc.remind(db, date(2027, 9, 1)) is False


def test_statement_says_it_is_not_the_certificate(db):
    from app.services import tax_statement_pdf
    import inspect
    src = inspect.getsource(tax_statement_pdf)
    assert "Not the TDS certificate" in src and "Form 130" in src
