"""
§78 L (ADR 0020): how live camera video reaches the browser.

  relay    (the default) the face model's live view through the HRMS (/face/stream), camera pictures every second
  gateway  the browser gets the video from the site's WHEP gateway (e.g. MediaMTX on the face box); the HRMS checks
           the viewer, audits the view and passes only the connection text (SDP) both ways
  off      no live video; one picture for enrolment still works

  get_config / mode / save_mode     the setting (app_settings "face_live", JSON; changed by Group HR)
  stream_refusal(db)                why /face/stream refuses (gateway or off), or None
  clean_path(value)                 a camera's stream name on the gateway
  target(server, camera)            where its offer goes: {gateway_url}/{live_path}/whep, with the sign-in
  offer(target, sdp)                the gateway's answer and its session's address
  hang_up(server, session_url)      DELETE that session; failures are ignored
  sign / unsign                     the handle the browser keeps to hang up (HMAC with SECRET_KEY, expires)

The gateway's sign-in is sealed (secretbox), never returned, and goes only to the gateway's own address.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlsplit

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.app_setting import AppSetting
from app.services import secretbox

KEY = "face_live"
MODES = ("relay", "gateway", "off")
DEFAULT = "relay"
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
MAX_SDP = 64 * 1024
HANDLE_SECONDS = 12 * 3600
_PATH = re.compile(r"^[A-Za-z0-9_.~-]+(/[A-Za-z0-9_.~-]+)*$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
WHERE = "Devices \u2192 Face Models \u2192 Live Video"
REFUSED = {
    "gateway": "Live video now comes from the site's video gateway: open the camera on Devices \u2192 Cameras.",
    "off": f"Live video is turned off ({WHERE}).",
}
NOT_GATEWAY = f"Live video does not come from a site gateway now ({WHERE})."
PATH_TEXT = "Letters, digits and _ . ~ - / only, as the stream is named on the gateway (e.g. gate-1)"


class GatewayError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


# ─────────────────────────────────────────────────────────────── the setting

def get_config(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    value = saved.get("mode") if isinstance(saved, dict) else None
    return {"mode": value if value in MODES else DEFAULT}


def mode(db: Session) -> str:
    return get_config(db)["mode"]


def save_mode(db: Session, value: str) -> dict:
    """The new mode, kept (the caller commits)."""
    if value not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    cur = get_config(db) | {"mode": value}
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    return cur


def stream_refusal(db: Session) -> str | None:
    """Why the relayed live view (/face/stream) is closed, or None while it is the way (relay)."""
    return REFUSED.get(mode(db))


def view(db: Session) -> dict:
    """The mode, and the default model's live view camera (Face Attendance shows it from the gateway)."""
    from app.models.device import Camera
    from app.services import face_model
    out = {**get_config(db), "modes": list(MODES), "live_camera": None}
    s = face_model.default_server(db)
    if s is not None and s.live_camera_id:
        cam = db.query(Camera).filter(Camera.id == s.live_camera_id, Camera.is_active == True).first()  # noqa: E712
        if cam is not None:
            out["live_camera"] = {"id": cam.id, "name": cam.name, "live_path": cam.live_path or ""}
    return out


def server_view(s) -> dict:
    """A face model's gateway for its page: the address, and whether a sign-in is saved (never the sign-in)."""
    return {"gateway_url": s.gateway_url or "", "gateway_secret_set": bool(s.gateway_secret_enc)}


# ─────────────────────────────────────────────────────────────── names and sign-in

def clean_path(value: str | None) -> str | None:
    """A camera's stream name on the gateway (MediaMTX's path names); empty: none. ValueError when it can't be."""
    v = (value or "").strip().strip("/")
    if not v:
        return None
    if len(v) > 120 or not _PATH.match(v) or any(p in (".", "..") for p in v.split("/")):
        raise ValueError(PATH_TEXT)
    return v


def check_secret(value: str) -> str:
    """A typed sign-in: "user:password" or a token, on one line. ValueError when it can't be sent."""
    v = (value or "").strip()
    if _CONTROL.search(v):
        raise ValueError("The sign-in is one line: \"user:password\", or a token")
    if ":" not in v and not v.isascii():
        raise ValueError("A token is plain letters, digits and signs; for a user and password type \"user:password\"")
    return v


def _auth(server) -> dict:
    """The gateway's sign-in: "user:password" as Basic, anything else as a Bearer token."""
    secret = secretbox.open_(getattr(server, "gateway_secret_enc", None)) or ""
    if not secret:
        return {}
    if ":" in secret:
        return {"Authorization": "Basic " + base64.b64encode(secret.encode("utf-8")).decode()}
    return {"Authorization": f"Bearer {secret}"}


def _base(server) -> str:
    return (getattr(server, "gateway_url", None) or "").strip().rstrip("/")


def _origin(url: str) -> tuple:
    u = urlsplit(url)
    port = u.port or {"http": 80, "https": 443}.get(u.scheme)
    return u.scheme, (u.hostname or "").lower(), port


# ─────────────────────────────────────────────────────────────── the gateway (WHEP)

@dataclass
class Target:
    url: str                                   # {gateway}/{stream}/whep
    path: str                                  # the stream name, for messages
    headers: dict = field(default_factory=dict, repr=False)   # the sign-in


def target(server, camera) -> Target:
    return Target(f"{_base(server)}/{quote(camera.live_path, safe='/')}/whep", camera.live_path, _auth(server))


def _client() -> httpx.Client:
    """One connection to a gateway (tests put a mock transport here)."""
    return httpx.Client(timeout=TIMEOUT, follow_redirects=False)


def _said(r: httpx.Response) -> str:
    """The gateway's own reason (MediaMTX: {"status": "error", "error": "..."}), short, on one line."""
    try:
        body = r.json()
    except ValueError:
        body = r.text
    if isinstance(body, dict):
        body = body.get("error") or body.get("detail") or body.get("message") or ""
    return " ".join(str(body or "").split())[:200]


def _refused(r: httpx.Response, t: Target) -> str:
    code, said = r.status_code, _said(r)
    if code in (401, 403):
        return (f"The site's video gateway refused the HRMS's sign-in (HTTP {code}): check the gateway sign-in on "
                f"Devices \u2192 Face Models, and that this user may read the stream.")
    if code == 404:
        return (f"The site's video gateway has no stream called \u201c{t.path}\u201d (HTTP 404"
                f"{': ' + said if said else ''}): check the camera's stream name (Devices \u2192 Cameras \u2192 Edit) "
                f"and the gateway's settings.")
    return f"The site's video gateway answered HTTP {code}" + (f": {said}" if said else ".")


def offer(t: Target, sdp: str) -> tuple[str, str | None]:
    """The browser's WebRTC offer to the gateway: (its SDP answer, the session's address for the hang-up)."""
    try:
        with _client() as c:
            r = c.post(t.url, content=sdp.encode("utf-8"),
                       headers={"Content-Type": "application/sdp", "Accept": "application/sdp", **t.headers})
    except httpx.TimeoutException:
        raise GatewayError(504, "The site's video gateway didn't answer in time (10 seconds). Is it running?") from None
    except httpx.HTTPError as err:
        raise GatewayError(502, f"Can't reach the site's video gateway ({type(err).__name__}). Is it running, and can "
                                f"the HRMS server reach its address?") from None
    if r.status_code >= 400:
        raise GatewayError(502, _refused(r, t))
    answer = r.text if len(r.content) <= MAX_SDP else ""
    if r.status_code not in (200, 201) or not answer.lstrip().startswith("v=0"):
        raise GatewayError(502, "The site's video gateway did not answer with a video connection (no SDP answer).")
    where = r.headers.get("location")
    session = urljoin(t.url, where) if where else None
    return answer, session if session and _origin(session) == _origin(t.url) else None


def hang_up(server, session_url: str | None) -> bool:
    """Ends the gateway's session (the player closed). Failures are ignored: the gateway also ends a session whose
    browser has gone. Only to the gateway's own address, so the sign-in never goes elsewhere."""
    base = _base(server)
    if not session_url or not base or _origin(session_url) != _origin(base):
        return False
    try:
        with _client() as c:
            c.delete(session_url, headers=_auth(server))
    except httpx.HTTPError:
        return False
    return True


# ─────────────────────────────────────────────────────────────── the session handle

def _sig(body: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"face-live:{body}".encode(), hashlib.sha256).hexdigest()


def sign(server_id: int, camera_id: int, viewer_id: int, session_url: str | None, now: float | None = None) -> str:
    """The handle the browser keeps to hang up: which gateway session, whose, until when."""
    data = {"s": server_id, "c": camera_id, "v": viewer_id, "url": session_url,
            "exp": int((now if now is not None else time.time()) + HANDLE_SECONDS)}
    body = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{body}.{_sig(body)}"


def unsign(handle: str | None, now: float | None = None) -> dict | None:
    """The handle's contents, or None when it is forged, changed or expired."""
    try:
        body, sig = (handle or "").split(".")
        if not hmac.compare_digest(sig, _sig(body)):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if int(data["exp"]) < (now if now is not None else time.time()):
            return None
    except (ValueError, TypeError, KeyError):
        return None
    return data
