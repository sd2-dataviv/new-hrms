"""
First-run employees (seed.py): INITIAL_EMPLOYEES plus initial_employees.json, the
face model's linked employees. In-process, on an empty SQLite database.
"""
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import seed
from app.core.config import settings
from app.core.database import Base
from app.models.employee import Employee

pytestmark = pytest.mark.unit


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def listed(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "INITIAL_EMPLOYEES", "A@x.test|Abhishek Raut|Engineering|Software Engineer")
    path = tmp_path / "initial_employees.json"
    path.write_text(json.dumps([
        {"email": "a@x.test", "name": "Abhishek (face map)", "department": None, "face_label": "Abhishek"},
        {"email": "n@x.test", "name": "Nathan Vanlalhuma", "department": None, "face_label": "Nathan"},
        {"email": "n@x.test", "name": "Nathan again", "face_label": "Nathan2"},
        {"email": "", "name": "no email"},
    ]))
    return str(path)


def test_everyone_listed_is_created_once(db, listed):
    assert seed.seed_initial_employees(db, listed) == 2
    people = {e.email: e for e in db.query(Employee).all()}
    assert set(people) == {"a@x.test", "n@x.test"}
    # INITIAL_EMPLOYEES comes first, so its department and designation win
    assert (people["a@x.test"].name, people["a@x.test"].department) == ("Abhishek Raut", "Engineering")
    assert people["n@x.test"].role == "employee" and people["n@x.test"].is_active


def test_existing_employees_are_left_alone(db, listed):
    db.add(Employee(name="Nathan V", email="n@x.test", hashed_password="x", role="manager", department="AR/VR"))
    db.commit()
    assert seed.seed_initial_employees(db, listed) == 1
    nathan = db.query(Employee).filter_by(email="n@x.test").one()
    assert (nathan.name, nathan.role, nathan.department) == ("Nathan V", "manager", "AR/VR")
    assert seed.seed_initial_employees(db, listed) == 0              # running again adds nothing


def test_start_up_fills_in_a_new_list_but_restarts_never_revive_deleted(db, listed, monkeypatch):
    monkeypatch.setattr(seed, "SessionLocal", lambda: db)
    monkeypatch.setattr(seed, "INITIAL_EMPLOYEES_FILE", listed)
    monkeypatch.setattr(seed.initial_employee_entries, "__defaults__", (listed,))
    monkeypatch.setattr(seed.seed_initial_employees, "__defaults__", (listed,))
    monkeypatch.setattr(seed.employee_list_changed, "__defaults__", (listed,))
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(db, "close", lambda: None)
    db.add(Employee(name="HR Head", email="hr@x.test", hashed_password="x", role="admin"))
    db.commit()                                                   # an existing deployment's database

    seed.main()                                                   # new upload: list not seen before
    assert {e.email for e in db.query(Employee).all()} == {"hr@x.test", "a@x.test", "n@x.test"}

    db.delete(db.query(Employee).filter_by(email="n@x.test").one())
    db.commit()                                                   # HR deletes Nathan
    seed.main()                                                   # plain restart, same list
    assert db.query(Employee).filter_by(email="n@x.test").first() is None

    with open(listed, "w") as f:                                  # next upload brings a new person
        json.dump([{"email": "v@x.test", "name": "Vikash"}], f)
    seed.main()
    assert db.query(Employee).filter_by(email="v@x.test").one().name == "Vikash"


def test_shipped_list_matches_the_face_map():
    employees = seed.initial_employee_entries()
    emails = [e["email"] for e in employees if e.get("face_label")]
    assert len(emails) == len(set(emails)) >= 16
    assert "datavivarvr@gmail.com" in emails
