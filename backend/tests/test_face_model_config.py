"""Where the HRMS finds the face model: one list (System Console → Settings), one row is the default."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base
from app.models.app_setting import AppSetting
from app.models.device import Camera, FaceServer
from app.services import face_model, model_link, secretbox

pytestmark = pytest.mark.unit


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "")
    monkeypatch.setattr(settings, "FACE_MODEL_API_KEY", "")
    monkeypatch.setattr(settings, "AIE_PROJECT_ID", "")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def _row(db, name, url, key=None, default=False, active=True):
    s = FaceServer(name=name, url=url, location_ids=[], secret_enc=secretbox.seal("s" * 32),
                   api_key_enc=secretbox.seal(key) if key else None, is_default=default, is_active=active)
    db.add(s)
    db.commit()
    return s


def _old(db, **values):
    keys = {"url": face_model.OLD_URL_KEY, "key": face_model.OLD_API_KEY_KEY, "camera": face_model.OLD_CAMERA_KEY}
    for k, v in values.items():
        db.add(AppSetting(key=keys[k], value=v))
    db.commit()


def test_no_model_until_one_is_the_default(db):
    assert face_model.default_server(db) is None
    assert face_model.get_config(db) == {"url": "", "api_key": "", "camera_url": ""}
    with pytest.raises(face_model.FaceModelError) as err:
        face_model.health(db)
    assert err.value.status_code == 400 and "System Console" in err.value.detail
    with pytest.raises(face_model.FaceModelError):
        face_model.stream_url(db)
    _row(db, "Plant 2", "https://b.example/", key="key-b")
    assert face_model.default_server(db) is None              # a model, but not the default
    _row(db, "Off", "https://c.example", default=True, active=False)
    assert face_model.default_server(db) is None              # a switched-off default is no default
    a = _row(db, "Central", "https://a.example/", key="key-a", default=True)
    assert face_model.default_server(db).id == a.id
    assert face_model.get_config(db) == {"url": "https://a.example", "api_key": "key-a", "camera_url": ""}
    assert face_model.stream_url(db).startswith("wss://a.example/ws/cv/1/camera/stream")


def test_the_page_address_becomes_the_default_row_once(db, monkeypatch):
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "https://project-212.instaviv.in")
    monkeypatch.setattr(settings, "FACE_MODEL_API_KEY", "env-key")
    monkeypatch.setattr(settings, "AIE_PROJECT_ID", "212")
    _old(db, url="http://192.168.0.84:9600/", key="saved-key", camera="rtsp://10.0.0.9/ch1")
    db.add(Camera(name="Gate", location_id=1, url_enc=secretbox.seal("rtsp://10.0.0.9/ch1"), model_camera_id="m1"))
    db.add(AppSetting(key=model_link.CURSOR_KEY.format("default"), value="2026-12-18T10:00:00"))
    db.commit()
    assert face_model.adopt_settings(db) is True
    s = face_model.default_server(db)
    assert (s.name, s.url, s.aie_project_id) == ("Face Model", "http://192.168.0.84:9600", "212")
    assert face_model.get_config(db) == {"url": "http://192.168.0.84:9600", "api_key": "saved-key",
                                         "camera_url": "rtsp://10.0.0.9/ch1"}
    assert db.query(Camera).one().server_id == s.id                       # its cameras move with it
    assert db.get(AppSetting, model_link.CURSOR_KEY.format(f"server:{s.id}")).value == "2026-12-18T10:00:00"
    assert db.get(AppSetting, face_model.OLD_URL_KEY) is None and db.get(AppSetting, face_model.OLD_API_KEY_KEY) is None
    assert face_model.adopt_settings(db) is False and db.query(FaceServer).count() == 1   # only once


def test_env_is_adopted_with_its_key_when_nothing_is_saved(db, monkeypatch):
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "https://project-212.instaviv.in/")
    monkeypatch.setattr(settings, "FACE_MODEL_API_KEY", "env-key")
    face_model.adopt_settings(db)
    assert face_model.get_config(db)["url"] == "https://project-212.instaviv.in"
    assert face_model.get_config(db)["api_key"] == "env-key"


def test_the_env_key_never_goes_to_an_address_typed_on_the_page(db, monkeypatch):
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "https://project-212.instaviv.in")
    monkeypatch.setattr(settings, "FACE_MODEL_API_KEY", "env-key")
    _old(db, url="https://other.example")
    face_model.adopt_settings(db)
    assert face_model.get_config(db) == {"url": "https://other.example", "api_key": "", "camera_url": ""}


def test_a_model_already_in_the_list_is_marked_not_copied(db, monkeypatch):
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "https://A.example/")
    monkeypatch.setattr(settings, "FACE_MODEL_API_KEY", "env-key")
    a = _row(db, "Gurugram", "https://a.example", key="its-own-key")
    face_model.adopt_settings(db)
    assert db.query(FaceServer).count() == 1 and face_model.default_server(db).id == a.id
    assert face_model.get_config(db)["api_key"] == "its-own-key"            # its own key is kept


def test_nothing_set_means_no_default_and_an_existing_default_stays(db, monkeypatch):
    assert face_model.adopt_settings(db) is False and face_model.default_server(db) is None
    db.query(AppSetting).delete()
    db.commit()
    monkeypatch.setattr(settings, "FACE_MODEL_URL", "https://project-212.instaviv.in")
    b = _row(db, "Central", "https://b.example", default=True)
    face_model.adopt_settings(db)
    assert face_model.default_server(db).id == b.id and db.query(FaceServer).count() == 1


def test_with_nothing_set_the_first_model_in_the_list_becomes_the_default(db):
    _row(db, "Off", "https://off.example", active=False)
    g = _row(db, "Gurugram", "https://g.example")
    _row(db, "Plant 2", "https://p.example")
    db.add(Camera(name="Gate", location_id=1, url_enc=secretbox.seal("rtsp://10.0.0.9/ch1"), model_camera_id="m1"))
    db.commit()
    assert face_model.adopt_settings(db) is True
    assert face_model.default_server(db).id == g.id and db.query(Camera).one().server_id == g.id
