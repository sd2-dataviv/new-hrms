"""Where the HRMS finds the face model: .env wins over a value saved on the page."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base
from app.services import face_model

pytestmark = pytest.mark.unit


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def test_env_address_beats_a_stale_saved_one(db, monkeypatch):
    face_model.save_config(db, url="http://192.168.0.84:9600", api_key="saved-key")
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "https://project-212.instaviv.in/")
    monkeypatch.setattr(settings, "FACE_MODEL_API_KEY", "env-key")
    cfg = face_model.get_config(db)
    assert (cfg["url"], cfg["api_key"]) == ("https://project-212.instaviv.in", "env-key")


def test_page_values_apply_when_env_is_empty(db, monkeypatch):
    face_model.save_config(db, url="http://10.0.0.5:9000", api_key="saved-key")
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "")
    monkeypatch.setattr(settings, "FACE_MODEL_API_KEY", "")
    cfg = face_model.get_config(db)
    assert (cfg["url"], cfg["api_key"]) == ("http://10.0.0.5:9000", "saved-key")


def test_live_stream_follows_the_sub_domain(db, monkeypatch):
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "https://project-212.instaviv.in")
    assert face_model.stream_url(db, "").startswith("wss://project-212.instaviv.in/ws/cv/1/camera/stream")
