"""Roadmap 34 E2: the phone app's first screen (company name, logo, oldest app version) and the address QR.

    pytest tests/test_app_info.py -v
"""
import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.models.org import LegalEntity
from app.routers.app_info import app_info, check_origin, qr_png
from test_punches import db  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def test_info_names_the_default_company(db):
    db.add_all([LegalEntity(name="Second Co", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india", is_active=True),
                LegalEntity(name="Main Co", legal_name="Main Company Pvt Ltd", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india", is_active=True, is_default=True)])
    db.commit()
    body = app_info(db)
    assert body["app"] == "hrms" and body["name"] == "Main Company Pvt Ltd"
    assert body["logo_url"] is None and body["min_app_version"] == settings.MIN_APP_VERSION


def test_info_without_a_company_uses_the_setting(db):
    for e in db.query(LegalEntity).all():
        e.is_active = False
    db.commit()
    assert app_info(db)["name"] == settings.COMPANY_NAME


@pytest.mark.parametrize("ok", ["https://hrms.example.com", "http://192.168.1.20:5185", "https://hr.example.in/",
                                "http://localhost:5195"])
def test_origin_accepted(ok):
    assert check_origin(ok) == ok.rstrip("/")


@pytest.mark.parametrize("bad", ["", "hrms.example.com", "ftp://x.com", "https://x.com/path", "https://x.com?q=1",
                                 "https://user:pw@x.com", "javascript:alert(1)", "https://" + "a" * 250 + ".com",
                                 "https://x.com:99999", "https://bad host.com"])
def test_origin_refused(bad):
    with pytest.raises(HTTPException) as e:
        check_origin(bad)
    assert e.value.status_code == 422


def test_qr_is_a_png():
    assert qr_png("https://hrms.example.com").startswith(b"\x89PNG")
