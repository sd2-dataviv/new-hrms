"""
HR Desktop Agent
Automatically tracks keyboard/mouse activity, active apps, and syncs attendance to backend.

Run: python agent.py
Stop: Ctrl+C  (sends final attendance log before exit)

Settings: environment variables, or a .env file next to this script (agent.py's folder,
whatever folder it is started from), see .env.example:
  API_URL            the HRMS web address + /api, e.g. https://hrms.client-company.com/api
                     (the same address people open in the browser; nginx forwards /api).
                     The backend's own port 8020 is not reachable in production.
                     An old-style value without /api (http://host:8020) still works: /api is added.
  API_CA_BUNDLE      optional: a .pem file with the company's own CA, if the HRMS certificate
                     is issued by an internal CA (default: the public CAs)
  EMPLOYEE_EMAIL / EMPLOYEE_PASSWORD, IDLE_THRESHOLD_SECONDS, SYNC_INTERVAL_SECONDS
"""

import os
import sys
import time
import ctypes
import signal
import threading
from datetime import datetime, date
from collections import defaultdict

import psutil
import requests
from pynput import keyboard, mouse
from dotenv import load_dotenv

# The .env next to this script first (an autostart shortcut runs it from another folder),
# then one in the current folder; real environment variables win over both.
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
load_dotenv()

# Default: this office's HRMS web app through nginx. Set API_URL for every other install.
DEFAULT_API_URL = "http://192.168.0.84:5175/api"


def _api_base(url: str) -> str:
    """The API base ending in /api: 'https://hrms.example.com' and '.../api/' both give '.../api'."""
    url = (url or DEFAULT_API_URL).strip().rstrip("/")
    return url if url.endswith("/api") else url + "/api"


API_URL               = _api_base(os.getenv("API_URL", DEFAULT_API_URL))
API_VERIFY            = os.getenv("API_CA_BUNDLE", "").strip() or True   # requests' verify=
EMPLOYEE_EMAIL        = os.getenv("EMPLOYEE_EMAIL", "")
EMPLOYEE_PASSWORD     = os.getenv("EMPLOYEE_PASSWORD", "")
IDLE_THRESHOLD        = int(os.getenv("IDLE_THRESHOLD_SECONDS", "300"))   # 5 min
SYNC_INTERVAL         = int(os.getenv("SYNC_INTERVAL_SECONDS", "1800"))   # 30 min

# ── shared state ──────────────────────────────────────────────────────────────
last_activity_time = time.time()
active_seconds     = 0
idle_seconds       = 0
apps_used          = defaultdict(int)   # app_name → seconds in foreground
token              = None
employee_id        = None
login_time         = datetime.now()
running            = True
state_lock         = threading.Lock()
# ──────────────────────────────────────────────────────────────────────────────


# ── Windows helper: get foreground process name ───────────────────────────────
def _get_foreground_app() -> str:
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        pid  = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return psutil.Process(pid.value).name().replace(".exe", "")
    except Exception:
        return "Unknown"
# ──────────────────────────────────────────────────────────────────────────────


# ── input listeners ───────────────────────────────────────────────────────────
def _on_activity(*_):
    global last_activity_time
    last_activity_time = time.time()

kb_listener = keyboard.Listener(on_press=_on_activity)
ms_listener = mouse.Listener(
    on_move=_on_activity, on_click=_on_activity, on_scroll=_on_activity
)
# ──────────────────────────────────────────────────────────────────────────────


# ── auth ──────────────────────────────────────────────────────────────────────
def login() -> bool:
    global token, employee_id
    try:
        res  = requests.post(
            f"{API_URL}/auth/login",
            json={"email": EMPLOYEE_EMAIL, "password": EMPLOYEE_PASSWORD},
            # Identifies the agent: in the backend's HR-only mode employees
            # can't open the portal, but the agent may still upload their
            # attendance (its token reaches nothing else).
            headers={"X-Client": "desktop-agent"},
            timeout=10,
            verify=API_VERIFY,
        )
        data = res.json()
        token       = data["access_token"]
        employee_id = data["employee_id"]
        print(f"[Agent] Logged in as {data['name']} (ID: {employee_id})")
        return True
    except Exception as exc:
        print(f"[Agent] Login failed: {exc}")
        return False
# ──────────────────────────────────────────────────────────────────────────────


# ── sync attendance to backend ────────────────────────────────────────────────
def sync_attendance(logout_dt: datetime | None = None):
    if not token or not employee_id:
        return

    with state_lock:
        active_min = int(active_seconds / 60)
        idle_min   = int(idle_seconds / 60)
        top_apps   = [app for app, _ in sorted(apps_used.items(), key=lambda x: x[1], reverse=True)[:5]]

    payload = {
        "employee_id": employee_id,
        "date":        date.today().isoformat(),
        "login_time":  login_time.isoformat(),
        "logout_time": logout_dt.isoformat() if logout_dt else None,
        "active_minutes": active_min,
        "idle_minutes":   idle_min,
        "apps_used":      top_apps,
    }

    def _post():
        return requests.post(
            f"{API_URL}/attendance/log",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
            verify=API_VERIFY,
        )

    try:
        res = _post()
        if res.status_code == 401 and login():     # the access token expired (30 min): sign in again, once
            res = _post()
        tag = datetime.now().strftime("%H:%M:%S")
        if res.status_code in (200, 201):
            print(f"[{tag}] Synced — active: {active_min}min  idle: {idle_min}min  apps: {top_apps}")
        else:
            print(f"[{tag}] Sync failed {res.status_code}: {res.text[:120]}")
    except Exception as exc:
        print(f"[Agent] Sync error: {exc}")
# ──────────────────────────────────────────────────────────────────────────────


# ── background threads ────────────────────────────────────────────────────────
def _monitor_loop():
    """1-second tick: classify each second as active or idle, track app."""
    global active_seconds, idle_seconds
    while running:
        time.sleep(1)
        idle_secs = time.time() - last_activity_time
        app = _get_foreground_app()
        with state_lock:
            if idle_secs < IDLE_THRESHOLD:
                active_seconds += 1
                if app and app != "Unknown":
                    apps_used[app] += 1
            else:
                idle_seconds += 1


def _sync_loop():
    """Periodic sync every SYNC_INTERVAL seconds."""
    next_sync = time.time() + SYNC_INTERVAL
    while running:
        time.sleep(15)
        if time.time() >= next_sync:
            sync_attendance()
            next_sync = time.time() + SYNC_INTERVAL
# ──────────────────────────────────────────────────────────────────────────────


def _shutdown(signum=None, frame=None):
    global running
    print("\n[Agent] Shutting down — sending final log...")
    running = False
    sync_attendance(logout_dt=datetime.now())
    sys.exit(0)


def main():
    if not EMPLOYEE_EMAIL or not EMPLOYEE_PASSWORD:
        print("[Agent] ERROR: Set EMPLOYEE_EMAIL and EMPLOYEE_PASSWORD in .env")
        sys.exit(1)

    print(f"[Agent] HRMS: {API_URL}")
    if ":8020" in API_URL:
        print("[Agent] Note: port 8020 is the backend's own port, closed on production servers. "
              "Use the web address + /api (API_URL=https://<hrms address>/api).")
    if not login():
        sys.exit(1)

    signal.signal(signal.SIGINT,  _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    kb_listener.start()
    ms_listener.start()

    threading.Thread(target=_monitor_loop, daemon=True).start()
    threading.Thread(target=_sync_loop,   daemon=True).start()

    print(f"[Agent] Monitoring started at {login_time.strftime('%H:%M:%S')}")
    print(f"[Agent] Idle threshold: {IDLE_THRESHOLD}s  |  Sync every: {SYNC_INTERVAL // 60}min")
    print("[Agent] Press Ctrl+C to stop\n")

    while running:
        time.sleep(60)
        with state_lock:
            a = active_seconds // 60
            i = idle_seconds   // 60
        app = _get_foreground_app()
        print(f"[{datetime.now().strftime('%H:%M')}] active={a}min  idle={i}min  app={app}")


if __name__ == "__main__":
    main()
