"""48 A2: the right key, a wrong key, a rotation with and without the old key, a changed SECRET_KEY."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core import errors, fieldcrypt
from app.core.config import settings
from app.core.fieldcrypt import SealedKeyError
from app.models.app_setting import AppSetting
from app.models.compliance import EmployeeStatutory
from app.models.notification import Notification
from app.services import filestore, key_check, monitoring
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
A, B = filestore.new_key(), filestore.new_key()
ACCOUNT = "50100012345678"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    keys(monkeypatch, A)
    yield
    fieldcrypt.block_writes(False)
    key_check._state.update(status="unknown", unreadable=0, tables=[])


def keys(monkeypatch, current, old=""):
    monkeypatch.setattr(settings, "FILES_KEY", current, raising=False)
    monkeypatch.setattr(settings, "FILES_KEY_OLD", old, raising=False)


@pytest.fixture
def ravi(db):
    e = make_employee(db, "Ravi")
    db.add(EmployeeStatutory(employee_id=e.id, bank_account=ACCOUNT))
    db.commit()
    return e


def account(db, e):
    db.expire_all()
    return db.query(EmployeeStatutory).filter_by(employee_id=e.id).one().bank_account


def test_the_right_key(db, ravi):
    assert key_check.check(db)["status"] == "ok"
    kept = json.loads(db.get(AppSetting, key_check.KEY).value)
    assert kept["field"].startswith("enc1:") and key_check.CHECK not in kept["field"]
    assert key_check.check(db)["status"] == "ok" and account(db, ravi) == ACCOUNT


def test_a_wrong_key_is_refused_and_nothing_new_is_sealed(db, ravi, monkeypatch, tmp_path):
    key_check.check(db)
    keys(monkeypatch, B)
    out = key_check.check(db)
    assert (out["status"], out["unreadable"], out["tables"]) == ("wrong_key", 1, ["employee_statutory"])
    with pytest.raises(SealedKeyError) as e:
        account(db, ravi)
    assert e.value.status_code == 503
    db.rollback()
    other = make_employee(db, "Asha")
    db.add(EmployeeStatutory(employee_id=other.id, bank_account="777"))
    with pytest.raises(SealedKeyError):                       # not wrapped in a database error
        db.commit()
    db.rollback()
    with pytest.raises(SealedKeyError):
        filestore.write(str(tmp_path / "x.pdf"), b"x")
    assert db.execute(text("SELECT count(*) FROM employee_statutory")).scalar() == 1
    keys(monkeypatch, A)                                       # the right key back: all is well again
    assert key_check.check(db)["status"] == "ok" and account(db, ravi) == ACCOUNT


def test_a_wrong_key_is_found_without_a_check_value(db, ravi, monkeypatch):
    keys(monkeypatch, B)
    assert key_check.check(db)["status"] == "wrong_key"
    assert db.get(AppSetting, key_check.KEY) is None            # never kept with a wrong key


def test_the_check_value_alone_is_enough(db, monkeypatch):
    assert key_check.check(db)["status"] == "ok"
    keys(monkeypatch, B)
    assert key_check.check(db)["status"] == "wrong_key"


def test_rotation(db, ravi, monkeypatch):
    key_check.check(db)
    monkeypatch.setattr(filestore, "stored_roots", lambda: [])
    keys(monkeypatch, B, old=A)
    assert key_check.check(db)["status"] == "ok" and account(db, ravi) == ACCOUNT
    late = make_employee(db, "Late")
    db.add(EmployeeStatutory(employee_id=late.id, bank_account="888"))
    db.commit()
    keys(monkeypatch, B)                                       # the old key taken away too early
    out = key_check.check(db)
    assert out["status"] == "old_key_missing" and "FILES_KEY_OLD" in out["message"]
    fieldcrypt.ensure_can_seal()                               # new values are fine
    with pytest.raises(RuntimeError):
        key_check.rotate(db)
    keys(monkeypatch, B, old=A)
    assert key_check.rotate(db)["left_on_an_old_key"] == {}
    keys(monkeypatch, B)                                       # now it can go
    assert key_check.check(db)["status"] == "ok"
    assert account(db, ravi) == ACCOUNT and account(db, late) == "888"


def test_a_changed_secret_key(db, monkeypatch):
    key_check.check(db)
    monkeypatch.setattr(settings, "SECRET_KEY", "another-secret-key-of-enough-length-123456")
    out = key_check.check(db)
    assert out["status"] == "secret_key" and "SECRET_KEY" in out["message"]
    fieldcrypt.ensure_can_seal()
    assert key_check.accept(db)["status"] == "ok"


def test_hr_is_told_once_a_day(db, ravi, monkeypatch):
    hr = make_employee(db, "Hr", role="admin")
    key_check.check(db)
    monkeypatch.setattr(monitoring, "_open", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    monkeypatch.setattr(monitoring, "_email", lambda *a: False)
    keys(monkeypatch, B)
    key_check.run()
    key_check.run()
    told = db.query(Notification).filter(Notification.employee_id == hr.id).all()
    assert len(told) == 1 and "FILES_KEY" in told[0].message
    assert A not in told[0].message and B not in told[0].message


def test_the_answer_names_nothing_internal():
    app = FastAPI()
    errors.install(app)

    @app.get("/x")
    def x():
        raise SealedKeyError()
    r = TestClient(app, raise_server_exceptions=False).get("/x")
    assert r.status_code == 503 and r.json()["code"] == "encryption_key_mismatch"
    assert "FILES_KEY" not in r.text and "enc1" not in r.text
