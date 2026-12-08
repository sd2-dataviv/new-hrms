"""Forms round: the server refuses a phone / e-mail in the wrong format too."""
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models.agency import Agency
from app.routers.agencies import AgencyIn, AgencyUpdate
from app.routers.interviews import TokenIn
from app.routers.recruit import ApplicantIn, ApplicantNew
from app.schemas.employee import _validate_email, _validate_phone
from app.services import esign, referrals
from app.services import payee_tds
from app.services import recruit_core as rc
from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_recruit_fg import _client, _vacancy

pytestmark = pytest.mark.unit


def _field(e) -> str:
    return e.value.detail[0]["loc"][-1]


def test_the_shared_checks():
    assert _validate_phone("+91 98765-43210") == "+919876543210"
    assert _validate_email(" ravi@example.test ") == "ravi@example.test"
    assert _validate_email("") is None and _validate_phone("  ") is None
    for bad in ("98765abc", "12345", "+91 98765 43210 1234"):
        with pytest.raises(ValueError):
            _validate_phone(bad)
    for bad in ("ravi", "ravi@", "ravi@example", "ra vi@example.com"):
        with pytest.raises(ValueError):
            _validate_email(bad)


def test_payee_email_and_phone(db):
    hr = make_employee(db, "Hr", role="admin")
    for k, bad in (("email", "ravi@nowhere"), ("phone", "98-abc-123")):
        with pytest.raises(HTTPException) as e:
            payee_tds.save_payee(db, hr, {"name": "Ravi Sharma", k: bad})
        assert e.value.status_code == 422 and _field(e) == k
    p = payee_tds.save_payee(db, hr, {"name": "Ravi Sharma", "email": "ravi@example.test", "phone": "+91 98765 43210"})
    assert p.email == "ravi@example.test" and p.phone == "+919876543210"


def test_agency_applicant_and_token_phone():
    for model in (AgencyIn, AgencyUpdate):
        with pytest.raises(ValidationError):
            model(name="Alpha Staffing", phone="call me")
    assert AgencyIn(name="Alpha Staffing", phone="+91 98765 43210").phone == "+919876543210"
    with pytest.raises(ValidationError):
        ApplicantNew(name="Mohan Lal", phone="98765 abcde")
    assert ApplicantIn(phone="98765 43210").phone == "9876543210"
    with pytest.raises(ValidationError):
        TokenIn(name="Mohan Lal", phone="phone 123")
    assert TokenIn(name="Mohan Lal", phone="9833000003").phone == "9833000003"


def test_agency_link_and_referral_refuse_a_bad_format(db):
    hr = make_employee(db, "Hr", role="admin")
    v = _vacancy(db)
    ag = Agency(name="Alpha Staffing")
    db.add(ag)
    db.commit()
    c = _client(db, {"user": hr})
    token = c.post(f"/api/recruit/channels/vacancies/{v.id}/agency-link", json={"agency_id": ag.id}).json()["token"]
    form = {"name": "Mohan Lal", "phone": "9833000003", "email": "mohan@example.com", "consent": "true"}
    for k, bad in (("phone", "98330-abc-03"), ("email", "mohan@example")):
        r = c.post(f"/api/public/hiring/agency/{token}", data={**form, k: bad})
        assert r.status_code == 422 and k in r.text, r.text
    assert c.post(f"/api/public/hiring/agency/{token}", data=form).status_code == 200

    ravi = make_employee(db, "Ravi")
    for k, bad in (("phone", "98110 0000x"), ("email", "kiran@")):
        with pytest.raises(HTTPException) as e:
            referrals.refer(db, ravi, vacancy_id=v.id, name="Kiran Rao", **{"phone": None, "email": None, k: bad})
        assert e.value.status_code == 422 and _field(e) == k
    assert rc.check_contact("+91 98110-00001", "kiran@example.com") == ("+919811000001", "kiran@example.com")


def test_outside_signer_phone(db):
    with pytest.raises(HTTPException) as e:
        esign.party_of(db, {"party": "outside", "name": "Anita Desai", "phone": "not a phone"})
    assert "phone" in str(e.value.detail)
    assert esign.party_of(db, {"party": "outside", "name": "Anita Desai", "phone": "+91 98765 43210"})["phone"] == "+919876543210"
