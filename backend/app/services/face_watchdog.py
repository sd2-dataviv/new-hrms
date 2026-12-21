"""
Keeps the face-attendance model running while the HRMS runs.

The model runs on the AI Ecosystem, which starts it but does not restart it
when it stops. Every FACE_WATCHDOG_INTERVAL_SECONDS the scheduler calls
check(), which asks the default face model's /api/v1/health or /health (Devices -> Face
Models). After FACE_WATCHDOG_FAILURES failed checks in a row it signs in to the AI
Ecosystem API as AIE_EMAIL and restarts that model's own project there (set with the
model; AIE_PROJECT_ID in .env only seeds the first model):

    POST {AIE_API_URL}/projects/controll-models/<project>
    X-Auth-Token: <token from POST /users/login>
    {"status": "stop"}, then {"status": "start"}

which is what the platform's own Stop / Start buttons do. The model then needs
time to load, so the next restart waits FACE_WATCHDOG_RESTART_WAIT_SECONDS.

Off until AIE_EMAIL and AIE_PASSWORD are set and the default model has a project. state() is what
GET /face/watchdog shows.
"""
import threading
import time

import httpx

from app.core.config import settings
from app.services import location_service

TIMEOUT = httpx.Timeout(20.0, connect=5.0)
HEALTH_TIMEOUT = 10.0
STOP_START_GAP_SECONDS = 3

_lock = threading.Lock()
_state = {
    "model_up": None, "failures": 0, "last_check": None, "last_ok": None,
    "restarts": 0, "last_restart": None, "last_error": None,
}
_token = None                 # AI Ecosystem session, reused until it is refused
_last_restart_at = None       # time.monotonic() of the last restart


def signed_in() -> bool:
    return bool(settings.AIE_EMAIL and settings.AIE_PASSWORD)


def enabled(project: str | None = None) -> bool:
    if project is None:
        project = _target()["project"]
    return bool(signed_in() and project)


def state() -> dict:
    project = _target()["project"] or None
    with _lock:
        return {"enabled": enabled(project or ""), "project_id": project, **_state}


def _now() -> str:
    return location_service.utc_now().isoformat(timespec="seconds")


def _set(**values):
    with _lock:
        _state.update(values)


def _target() -> dict:
    """The default model's address and its AI Ecosystem project."""
    from app.core.database import SessionLocal
    from app.services import face_model

    db = SessionLocal()
    try:
        s = face_model.default_server(db)
        return {"url": face_model.clean_url(s.url) if s else "",
                "project": (s.aie_project_id or "").strip() if s else ""}
    finally:
        db.close()


def _healthy(url: str) -> bool:
    for path in ("/api/v1/health", "/health"):          # the API's health, then the legacy one
        try:
            resp = httpx.get(f"{url.rstrip('/')}{path}", timeout=HEALTH_TIMEOUT)
            if resp.status_code == 200 and resp.json().get("status") == "ok":
                return True
        except (httpx.HTTPError, ValueError):
            pass
    return False


def _find_token(body):
    """The session token in the login answer, wherever the platform puts it."""
    if isinstance(body, dict):
        for key in ("access_token", "accessToken", "token", "auth_token", "x_auth_token"):
            if isinstance(body.get(key), str) and body[key]:
                return body[key]
        for value in body.values():
            found = _find_token(value)
            if found:
                return found
    return None


def _base() -> str:
    return settings.AIE_API_URL.rstrip("/")


def _login() -> str:
    resp = httpx.post(f"{_base()}/users/login", timeout=TIMEOUT,
                      json={"email": settings.AIE_EMAIL, "password": settings.AIE_PASSWORD})
    try:
        body = resp.json()
    except ValueError:
        body = {}
    token = _find_token(body) if resp.status_code < 400 else None
    if not token:
        detail = body.get("detail") if isinstance(body, dict) else None
        raise RuntimeError(f"AI Ecosystem sign-in as {settings.AIE_EMAIL} failed "
                           f"(HTTP {resp.status_code}{': ' + str(detail) if detail else ''})")
    return token


def _control(status: str, project: str):
    """Send stop / start for the project; signs in again once if the session expired."""
    global _token
    for attempt in (1, 2):
        if _token is None:
            _token = _login()
        resp = httpx.post(f"{_base()}/projects/controll-models/{project}",
                          json={"status": status}, headers={"X-Auth-Token": _token}, timeout=TIMEOUT)
        if resp.status_code in (401, 403) and attempt == 1:
            _token = None
            continue
        if resp.status_code >= 400:
            raise RuntimeError(f"AI Ecosystem refused '{status}' for project {project} "
                               f"(HTTP {resp.status_code}): {resp.text[:200]}")
        return


def restart_model(project: str):
    """Stop (it may be half up) and start the model's project on the AI Ecosystem."""
    try:
        _control("stop", project)
    except RuntimeError as err:
        print(f"[WATCHDOG] Stop before restart failed, starting anyway: {err}")
    time.sleep(STOP_START_GAP_SECONDS)
    _control("start", project)


def check():
    """One round: look at the model's health, restart the model when it has been down long enough."""
    global _last_restart_at
    target = _target()
    url, project = target["url"], target["project"]
    if not url or not enabled(project):
        return
    now = _now()
    if _healthy(url):
        if _state["model_up"] is False:
            print(f"[WATCHDOG] Face model at {url} is answering again")
        _set(model_up=True, failures=0, last_check=now, last_ok=now)
        return

    with _lock:
        _state.update(model_up=False, last_check=now)
        _state["failures"] += 1
        failures = _state["failures"]
    if failures < settings.FACE_WATCHDOG_FAILURES:
        return
    if _last_restart_at is not None and \
            time.monotonic() - _last_restart_at < settings.FACE_WATCHDOG_RESTART_WAIT_SECONDS:
        return                                  # still loading after the last restart

    _last_restart_at = time.monotonic()
    print(f"[WATCHDOG] Face model at {url} down for {failures} checks; "
          f"restarting AI Ecosystem project {project}")
    try:
        restart_model(project)
    except Exception as err:
        print(f"[WATCHDOG] Restart failed: {err}")
        _set(last_error=f"{now}: {err}")
        return
    with _lock:
        _state["restarts"] += 1
        _state.update(last_restart=now, last_error=None)
