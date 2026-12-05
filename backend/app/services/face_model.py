"""
Client for the face-attendance model (the separate Attendence project, its /api/v1 API).

The model is reached at its stable address, FACE_MODEL_URL in .env (on the AI
Ecosystem its project sub-domain, https://project-<id>.instaviv.in: ports change,
that doesn't), with FACE_MODEL_API_KEY. Set in .env, these win over anything
saved on the Face Attendance page, so a stale saved address can't hide them; the
page's values (app_settings) apply when .env leaves them empty. The default
camera is always the page's. The API key never leaves the backend.
"""
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.app_setting import AppSetting

URL_KEY, API_KEY_KEY, CAMERA_KEY = "face_model_url", "face_model_api_key", "face_camera_url"
TIMEOUT = httpx.Timeout(30.0, connect=5.0)


class FaceModelError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _get(db: Session, key: str) -> str | None:
    row = db.get(AppSetting, key)
    return row.value if row else None


def get_config(db: Session) -> dict:
    return {
        "url": (settings.FACE_MODEL_URL or _get(db, URL_KEY) or "").rstrip("/"),
        "api_key": settings.FACE_MODEL_API_KEY or _get(db, API_KEY_KEY) or "",
        "camera_url": _get(db, CAMERA_KEY) or "",
    }


def save_config(db: Session, url: str | None = None, api_key: str | None = None,
                camera_url: str | None = None) -> None:
    """Store the given values (None = leave unchanged, "" = clear)."""
    for key, value in ((URL_KEY, url), (API_KEY_KEY, api_key), (CAMERA_KEY, camera_url)):
        if value is None:
            continue
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value.strip()))
        else:
            row.value = value.strip()
    db.commit()


def server_config(server) -> dict:
    """A FaceServer's address and key (Phase 7 A: one face-model server per plant)."""
    from app.services import secretbox
    return {"url": (server.url or "").rstrip("/"), "api_key": secretbox.open_(server.api_key_enc) or "", "camera_url": ""}


def _send(db: Session, method: str, path: str, server=None, **kwargs) -> httpx.Response:
    """One call to the model (the default one, or `server`); raises FaceModelError for an
    unset address, no answer or an error."""
    cfg = server_config(server) if server is not None else get_config(db)
    if not cfg["url"]:
        raise FaceModelError(400, "The face model's address is not set. Set it on the Face Attendance page.")
    headers = {"X-API-Key": cfg["api_key"]} if cfg["api_key"] else {}
    try:
        resp = httpx.request(method, f"{cfg['url']}{path}", headers=headers, timeout=TIMEOUT, **kwargs)
    except httpx.HTTPError as err:
        raise FaceModelError(502, f"Can't reach the face model at {cfg['url']} ({type(err).__name__}).")
    if resp.status_code >= 400:
        try:
            body = resp.json()
        except ValueError:
            body = {}
        detail = body.get("detail") if isinstance(body, dict) else None
        if not isinstance(detail, str):
            detail = f"The face model answered HTTP {resp.status_code}."
        if resp.status_code in (401, 503):
            detail += " Check the model's API key on the Face Attendance page."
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


def register_from_camera(db: Session, camera_id: str, email: str, name: str, replace: bool) -> dict:
    """The model watches its CCTV camera for a few seconds and registers the one person in front of it."""
    return _request(db, "POST", f"/api/v1/cameras/{quote(camera_id, safe='')}/register",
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
        raise FaceModelError(400, "The face model's address is not set. Set it on the Face Attendance page.")
    base = cfg["url"].replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    camera = camera_url if camera_url is not None else cfg["camera_url"]
    query = f"?camera_id={quote(camera, safe='')}" if camera else ""
    return f"{base}/ws/cv/1/camera/stream{query}"
