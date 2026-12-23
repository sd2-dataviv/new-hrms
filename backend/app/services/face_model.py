"""
Client for the face-attendance model (the separate Attendence project, its /api/v1 API).

Every model is a row of face_servers (System Console -> Settings), set in the app in every environment.
One is the default: the Face Attendance page, and cameras and sites without a model of their own.
FACE_MODEL_URL / FACE_MODEL_API_KEY in .env (and the address the Face Attendance page used to keep)
only seed the first row, once (adopt_settings). A model's key goes only to its own address.
The API key never leaves the backend.
"""
from urllib.parse import quote

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.app_setting import AppSetting

TIMEOUT = httpx.Timeout(30.0, connect=5.0)
NO_MODEL = "No face model is set. The system admin adds one under System Console \u2192 Settings."
ADOPTED_KEY = "face_models.adopted"
# where the Face Attendance page kept the default model before the one list
OLD_URL_KEY, OLD_API_KEY_KEY, OLD_CAMERA_KEY = "face_model_url", "face_model_api_key", "face_camera_url"


class FaceModelError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def clean_url(url: str | None) -> str:
    return (url or "").strip().rstrip("/")


def same_url(a: str | None, b: str | None) -> bool:
    return clean_url(a).lower() == clean_url(b).lower()


def default_server(db: Session):
    from app.models.device import FaceServer
    return (db.query(FaceServer).execution_options(skip_scope=True)
            .filter(FaceServer.is_default == True, FaceServer.is_active == True)  # noqa: E712
            .order_by(FaceServer.id).first())


def _live_camera_url(server) -> str:
    """The picked camera's address (Devices -> Cameras), else a typed one, else "" (the model's CAMERA_URL)."""
    from sqlalchemy.orm import object_session
    from app.models.device import Camera
    from app.services import secretbox
    db = object_session(server) if getattr(server, "live_camera_id", None) else None
    if db is not None:
        cam = (db.query(Camera).execution_options(skip_scope=True)
               .filter(Camera.id == server.live_camera_id, Camera.is_active == True).first())  # noqa: E712
        if cam is not None and cam.url_enc:
            return secretbox.open_(cam.url_enc) or ""
    return secretbox.open_(server.camera_url_enc) or ""


def server_config(server) -> dict:
    """A model's address, key and live-view camera ({} values when there is no model)."""
    from app.services import secretbox
    if server is None:
        return {"url": "", "api_key": "", "camera_url": ""}
    return {"url": clean_url(server.url), "api_key": secretbox.open_(server.api_key_enc) or "",
            "camera_url": _live_camera_url(server)}


def get_config(db: Session) -> dict:
    """The default model's address, key and camera."""
    return server_config(default_server(db))


def adopt_settings(db: Session) -> bool:
    """Once per database: the address the Face Attendance page kept (or else .env's) becomes the default
    row, its cameras (no model of their own) move to it, and the live link keeps its place.
    The first process to write the marker does it; the others skip."""
    from app.models.device import Camera, FaceServer
    from app.services import device_service, secretbox
    if db.get(AppSetting, ADOPTED_KEY) is not None:
        return False
    db.add(AppSetting(key=ADOPTED_KEY, value="1"))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return False

    def old(key):
        row = db.get(AppSetting, key)
        return (row.value or "").strip() if row else ""

    saved_url, env_url = clean_url(old(OLD_URL_KEY)), clean_url(settings.FACE_MODEL_URL)
    url = saved_url or env_url
    key = old(OLD_API_KEY_KEY) or (settings.FACE_MODEL_API_KEY if url and same_url(url, env_url) else "")
    camera = old(OLD_CAMERA_KEY)
    default = None
    if url and default_server(db) is None:
        default = next((s for s in db.query(FaceServer).execution_options(skip_scope=True)
                        if same_url(s.url, url)), None)
        if default is None:
            name = "Face Model"
            while db.query(FaceServer.id).filter(FaceServer.name == name).first():
                name += " (default)"
            default = FaceServer(name=name, url=url, location_ids=[],
                                 secret_enc=secretbox.seal(settings.ATTENDANCE_WEBHOOK_SECRET or device_service.new_secret()))
            db.add(default)
        default.is_default, default.is_active = True, True
        if key and not default.api_key_enc:
            default.api_key_enc = secretbox.seal(key)
    elif default_server(db) is None:
        # nothing set before: the first model already in the list becomes the default
        default = (db.query(FaceServer).execution_options(skip_scope=True)
                   .filter(FaceServer.is_active == True).order_by(FaceServer.id).first())  # noqa: E712
        if default is not None:
            default.is_default = True
    if default is not None:
        if camera and not default.camera_url_enc:
            default.camera_url_enc = secretbox.seal(camera)
        if settings.AIE_PROJECT_ID and not default.aie_project_id:
            default.aie_project_id = settings.AIE_PROJECT_ID
        db.flush()
        db.query(Camera).filter(Camera.server_id.is_(None)).update({Camera.server_id: default.id},
                                                                   synchronize_session=False)
        from app.services import model_link
        cursor = db.get(AppSetting, model_link.CURSOR_KEY.format("default"))
        new_key = model_link.CURSOR_KEY.format(f"server:{default.id}")
        if cursor is not None and db.get(AppSetting, new_key) is None:
            db.add(AppSetting(key=new_key, value=cursor.value))
    for k in (OLD_URL_KEY, OLD_API_KEY_KEY, OLD_CAMERA_KEY):
        row = db.get(AppSetting, k)
        if row is not None:
            db.delete(row)
    db.commit()
    return default is not None


def _send(db: Session, method: str, path: str, server=None, **kwargs) -> httpx.Response:
    """One call to the model (the default one, or `server`); raises FaceModelError for an
    unset address, no answer or an error."""
    cfg = server_config(server if server is not None else default_server(db))
    if not cfg["url"]:
        raise FaceModelError(400, NO_MODEL)
    headers = {"X-API-Key": cfg["api_key"]} if cfg["api_key"] else {}
    try:
        resp = httpx.request(method, f"{cfg['url']}{path}", headers=headers, timeout=TIMEOUT, **kwargs)
    except httpx.HTTPError as err:
        raise FaceModelError(502, f"Can't reach the face model ({type(err).__name__}).")
    if resp.status_code >= 400:
        try:
            body = resp.json()
        except ValueError:
            body = {}
        detail = body.get("detail") if isinstance(body, dict) else None
        if not isinstance(detail, str):
            detail = f"The face model answered HTTP {resp.status_code}."
            if resp.status_code in (502, 503, 504):
                detail += " Is its server running? The system admin checks it under System Console \u2192 Settings."
        if resp.status_code in (401, 503):
            detail += " The system admin checks its API key under System Console \u2192 Settings."
        # The model's own 4xx (bad photo, duplicate face, ...) pass through as-is;
        # anything else is the model failing, which is a 502 from our side.
        raise FaceModelError(resp.status_code if 400 <= resp.status_code < 500 and resp.status_code != 401 else 502, detail)
    return resp


def _request(db: Session, method: str, path: str, server=None, **kwargs) -> dict:
    try:
        return _send(db, method, path, server=server, **kwargs).json()
    except ValueError:
        return {}


def health(db: Session, server=None) -> dict:
    return _request(db, "GET", "/api/v1/health", server=server)


def people(db: Session) -> dict:
    return _request(db, "GET", "/api/v1/people")


def register(db: Session, email: str, name: str, images: list[tuple[str, bytes, str]], replace: bool) -> dict:
    files = [("images", img) for img in images]
    return _request(db, "POST", "/api/v1/people",
                    data={"email": email, "name": name, "replace": str(replace).lower()}, files=files)


def register_from_camera(db: Session, camera_id: str, email: str, name: str, replace: bool, server=None) -> dict:
    """The model watches its CCTV camera for a few seconds and registers the one person in front of it."""
    return _request(db, "POST", f"/api/v1/cameras/{quote(camera_id, safe='')}/register", server=server,
                    json={"email": email, "name": name, "replace": replace})


def delete(db: Session, label: str) -> dict:
    return _request(db, "DELETE", f"/api/v1/people/{quote(label, safe='')}")


def recognize(db: Session, image: tuple[str, bytes, str]) -> dict:
    # mark_attendance stays off: the HRMS decides who gets marked (see /face/checkin)
    return _request(db, "POST", "/api/v1/recognize", files={"image": image})


def cameras(db: Session, server=None) -> dict:
    return _request(db, "GET", "/api/v1/cameras", server=server)


def add_camera(db: Session, name: str, url: str, server=None) -> dict:
    return _request(db, "POST", "/api/v1/cameras", server=server, json={"name": name, "url": url})


def remove_camera(db: Session, camera_id: str, server=None) -> dict:
    return _request(db, "DELETE", f"/api/v1/cameras/{quote(camera_id, safe='')}", server=server)


OLD_MODEL_RETRY = ("This face model is an older version without \"Retry now\"; it tries the camera again by itself. "
                   "Update the face model to get Retry now and the exact reason.")


def retry_camera(db: Session, camera_id: str, server=None) -> dict:
    """Roadmap 25: the model tries a camera that won't open again, now. An older model has no such
    route: FastAPI's own 404 "Not Found" (not the model's "No camera ...") becomes a clear 409."""
    try:
        return _request(db, "POST", f"/api/v1/cameras/{quote(camera_id, safe='')}/retry", server=server)
    except FaceModelError as err:
        if err.status_code in (404, 405) and err.detail in ("Not Found", "Method Not Allowed"):
            raise FaceModelError(409, OLD_MODEL_RETRY)
        raise


def camera_snapshot(db: Session, camera_id: str, server=None) -> bytes:
    return _send(db, "GET", f"/api/v1/cameras/{quote(camera_id, safe='')}/snapshot", server=server).content


def stream_url(db: Session, camera_url: str | None = None) -> str:
    """The model's live-camera WebSocket. With no camera, the model uses its CAMERA_URL."""
    cfg = get_config(db)
    if not cfg["url"]:
        raise FaceModelError(400, NO_MODEL)
    base = cfg["url"].replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    camera = camera_url if camera_url is not None else cfg["camera_url"]
    query = f"?camera_id={quote(camera, safe='')}" if camera else ""
    return f"{base}/ws/cv/1/camera/stream{query}"
