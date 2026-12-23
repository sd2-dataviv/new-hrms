"""
Roadmap 57: what the system admin (root) sets once for the whole install (System Console -> Settings).

  Actor                       who changes a setting (an HR user or the root): the audit row and the own-password check
  root_only(changed)          HR sent a server part (an address, a key, a provider): 403, nothing saved
  smtp() / email_ready()      the e-mail server: saved here first, then SMTP_* in .env
  check_smtp() / send_test()  sign in to a mail server (before it is saved) / one test e-mail to a typed address
  it_alert_email()            where IT alerts go: saved here first, then IT_ALERT_EMAIL
  scanner()                   the virus scanner (clamd): saved here first, then CLAMAV_HOST / CLAMAV_PORT
The AI server, the face models and WhatsApp / SMS keep their own stores; only the root changes their
servers. Passwords are sealed (secretbox) and never returned. Read without a session: cached a few seconds.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re
import smtplib
import threading
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.models.app_setting import AppSetting
from app.services import secretbox

log = logging.getLogger(__name__)

ROOT_ONLY = "Only the system admin changes this (System Console → Settings)"
KEYS = {"smtp": "central.smtp", "alerts": "central.alerts", "scanner": "central.scanner"}
SECURITY = ("starttls", "ssl")
CACHE_SECONDS = 10
SMTP_TIMEOUT = 20
_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
_lock = threading.Lock()
_cache: dict = {"at": -1e9, "val": {}}


@dataclass
class Actor:
    user: Any                         # an Employee (HR) or a SystemUser (root)
    root: bool = False

    def audit(self, db: Session, action: str, details: dict, request=None, resource_type: str = "settings",
              resource_id=None) -> None:
        from app.services.audit_service import log_action
        log_action(db, action, None if self.root else self.user.id, details, request=request,
                   resource_type=resource_type, resource_id=resource_id,
                   system_user_id=self.user.id if self.root else None)

    def not_own(self, fields: dict) -> None:
        from app.services.login_security import not_own_password
        not_own_password(self.user, fields)


def root_only(changed) -> None:
    if changed:
        raise AppError(403, ROOT_ONLY, "root_only")


def hint(secret: str | None) -> str:
    secret = secret or ""
    return f"…{secret[-4:]}" if len(secret) >= 8 else ("set" if secret else "")


def scrub(text: str | None, address: str | None) -> str | None:
    """A saved error for HR without the server's address (older errors carried it)."""
    return text.replace(address, "its address") if text and address else text


# ─────────────────────────────────────────────────────────────── the stored sections

def _rows(db: Session) -> dict:
    out = {}
    for row in db.query(AppSetting).filter(AppSetting.key.in_(list(KEYS.values()))).all():
        try:
            value = json.loads(row.value) if row.value else None
        except ValueError:
            value = None
        name = next(n for n, k in KEYS.items() if k == row.key)
        if isinstance(value, dict):
            out[name] = value
    return out


def _open_session():
    from app.core import database
    return database.SessionLocal()


def saved(db: Session | None = None) -> dict:
    """{section: its saved values}; a section never saved here is missing (its .env values apply)."""
    if db is not None:
        return _rows(db)
    now = time.monotonic()
    with _lock:
        if now - _cache["at"] < CACHE_SECONDS:
            return _cache["val"]
    value, s = {}, None
    try:
        s = _open_session()
        if s is not None:
            value = _rows(s)
    except Exception as e:  # noqa: BLE001  (no table yet, database down): the .env values apply
        log.warning("Central settings not read (%s): .env values used", type(e).__name__)
    finally:
        if s is not None:
            s.close()
    with _lock:
        _cache.update(at=now, val=value)
    return value


def forget() -> None:
    with _lock:
        _cache.update(at=-1e9, val={})


def _store(db: Session, name: str, value: dict | None) -> None:
    key = KEYS[name]
    row = db.get(AppSetting, key)
    if value is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(AppSetting(key=key, value=json.dumps(value)))
    else:
        row.value = json.dumps(value)
    db.commit()
    forget()


def check_host(host: str, field: str) -> str:
    """A server name or IP the app may reach (private ones too: plants run servers on their LAN)."""
    host = (host or "").strip().lower()
    if not host:
        return ""
    if not _HOST.match(host) and ":" not in host:
        raise _bad(field, "Type a server name or IP address, like mail.company.com or 192.168.1.20")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise _bad(field, "That address is not allowed (a link-local or cloud metadata address)")
    except ValueError:
        if host in ("metadata.google.internal", "metadata"):
            raise _bad(field, "That address is not allowed (a link-local or cloud metadata address)")
    return host


def _bad(field: str, msg: str) -> AppError:
    return AppError(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}], "invalid")


# ─────────────────────────────────────────────────────────────── e-mail (SMTP)

def _env_smtp() -> dict:
    return {"host": (settings.SMTP_HOST or "").strip(), "port": int(settings.SMTP_PORT or 587),
            "user": (settings.SMTP_USER or "").strip(), "from_name": settings.SMTP_FROM_NAME or "",
            "security": "ssl" if int(settings.SMTP_PORT or 587) == 465 else "starttls"}


def smtp(db: Session | None = None) -> dict:
    """The mail server in use: {host, port, user, password, from_name, security, source: app | env}.
    The .env password goes only to the .env server and user."""
    s, env = saved(db).get("smtp"), _env_smtp()
    if not s:
        return {**env, "password": settings.SMTP_PASSWORD or "", "source": "env"}
    out = {"host": s.get("host") or "", "port": int(s.get("port") or 587), "user": s.get("user") or "",
           "from_name": s.get("from_name") or "", "security": s.get("security") or "starttls", "source": "app"}
    password = secretbox.open_(s.get("password_enc")) or ""
    if not s.get("password_enc") and (out["host"], out["user"]) == (env["host"], env["user"]):
        password = settings.SMTP_PASSWORD or ""
    return {**out, "password": password}


def email_ready(db: Session | None = None) -> bool:
    c = smtp(db)
    return bool(c["host"] and c["user"] and c["password"])


def connect(c: dict):
    """A signed-in SMTP connection (close it with quit)."""
    server: smtplib.SMTP
    if c["security"] == "ssl":
        server = smtplib.SMTP_SSL(c["host"], c["port"], timeout=SMTP_TIMEOUT)
    else:
        server = smtplib.SMTP(c["host"], c["port"], timeout=SMTP_TIMEOUT)
    try:
        if c["security"] != "ssl":
            server.starttls()
        server.login(c["user"], c["password"])
    except BaseException:
        server.close()
        raise
    return server


def smtp_error(err: Exception) -> str:
    """The reason in words, never the password."""
    if isinstance(err, smtplib.SMTPAuthenticationError):
        return "The mail server refused the user name or password"
    if isinstance(err, smtplib.SMTPNotSupportedError):
        return "The mail server does not offer STARTTLS on this port: try SSL (port 465)"
    if isinstance(err, (TimeoutError, OSError)) and not isinstance(err, smtplib.SMTPException):
        return f"The mail server did not answer ({type(err).__name__})"
    return f"The mail server said no ({type(err).__name__})"


def smtp_view(db: Session) -> dict:
    c, env = smtp(db), _env_smtp()
    return {"source": c["source"], "host": c["host"], "port": c["port"], "user": c["user"],
            "from_name": c["from_name"], "security": c["security"], "password_set": bool(c["password"]),
            "ready": email_ready(db),
            "env": {"host": env["host"], "port": env["port"], "user": env["user"], "from_name": env["from_name"],
                    "password_set": bool(settings.SMTP_PASSWORD)}}


def save_smtp(db: Session, actor: Actor, data: dict, password: str | None, request=None) -> dict:
    """data: host, port, user, from_name, security. password: None keeps the saved one (only for the same
    server and user), "" clears it. Saved only after the server accepts the sign-in: the root's own sign-in
    codes come by this e-mail."""
    cur = smtp(db)
    host = check_host(data.get("host", cur["host"]), "host")
    user = (data.get("user", cur["user"]) or "").strip()
    new = {"host": host, "port": int(data.get("port") or cur["port"] or 587), "user": user,
           "from_name": (data.get("from_name", cur["from_name"]) or "").strip()[:80] or "HR Manager",
           "security": data.get("security") or cur["security"]}
    if not host or not user:
        raise _bad("host" if not host else "user", "The server and the user name are needed")
    same = (host, user) == (cur["host"], cur["user"])
    if password is None:
        if not same and cur["password"]:
            raise _bad("password", "Type the password for this server (a saved one is never sent to another)")
        enc = (saved(db).get("smtp") or {}).get("password_enc") if same else None   # none: .env's, for its own server
        password = cur["password"] if same else ""
    else:
        actor.not_own({"mail server's password": password})
        enc = secretbox.seal(password) if password else None
    try:
        connect({**new, "password": password}).quit()
    except Exception as err:  # noqa: BLE001  (refused, unreachable, no TLS): nothing saved
        raise AppError(400, smtp_error(err) + ". Nothing was saved.", "smtp_check_failed")
    _store(db, "smtp", {**new, "password_enc": enc})
    actor.audit(db, "central_settings_changed", {"section": "email", "host": host, "port": new["port"],
                                                 "user": user, "security": new["security"],
                                                 "password_changed": password != cur["password"]},
                request=request, resource_id="email")
    return smtp_view(db)


def use_env_smtp(db: Session, actor: Actor, request=None) -> dict:
    _store(db, "smtp", None)
    actor.audit(db, "central_settings_changed", {"section": "email", "back_to_env": True}, request=request,
                resource_id="email")
    return smtp_view(db)


def send_test(db: Session, actor: Actor, to: str, request=None) -> dict:
    """One short e-mail to an address the root typed: no employee data."""
    from email.mime.text import MIMEText
    c = smtp(db)
    if not email_ready(db):
        raise AppError(400, "E-mail is not set up yet", "smtp_not_set")
    msg = MIMEText("<p>This is a test e-mail from HRMS (System Console → Settings). E-mail works.</p>", "html")
    msg["Subject"], msg["From"], msg["To"] = "HRMS test e-mail", f"{c['from_name']} <{c['user']}>", to
    try:
        server = connect(c)
        try:
            server.sendmail(c["user"], [to], msg.as_string())
        finally:
            server.quit()
        ok, error = True, None
    except Exception as err:  # noqa: BLE001
        ok, error = False, smtp_error(err)
    actor.audit(db, "central_settings_tested", {"section": "email", "ok": ok}, request=request, resource_id="email")
    return {"ok": ok, "error": error}


# ─────────────────────────────────────────────────────────────── alerts to IT

def it_alert_email(db: Session | None = None) -> str:
    s = saved(db).get("alerts")
    return ((s.get("it_email") if s else settings.IT_ALERT_EMAIL) or "").strip()


def alerts_view(db: Session) -> dict:
    s = saved(db).get("alerts")
    return {"it_email": it_alert_email(db), "source": "app" if s else "env",
            "env_it_email": (settings.IT_ALERT_EMAIL or "").strip(), "email_ready": email_ready(db)}


def save_alerts(db: Session, actor: Actor, it_email: str | None, request=None) -> dict:
    """it_email: "" = alerts in the app only; None = back to .env."""
    _store(db, "alerts", None if it_email is None else {"it_email": it_email.strip().lower()})
    actor.audit(db, "central_settings_changed", {"section": "alerts", "it_email": it_email}, request=request,
                resource_id="alerts")
    return alerts_view(db)


# ─────────────────────────────────────────────────────────────── the virus scanner

def scanner(db: Session | None = None) -> dict:
    """{host, port, timeout, source}: host "" = uploads are not scanned."""
    s = saved(db).get("scanner")
    if s:
        return {"host": s.get("host") or "", "port": int(s.get("port") or 3310),
                "timeout": settings.CLAMAV_TIMEOUT, "source": "app"}
    return {"host": (settings.CLAMAV_HOST or "").strip(), "port": int(settings.CLAMAV_PORT or 3310),
            "timeout": settings.CLAMAV_TIMEOUT, "source": "env"}


def scanner_view(db: Session) -> dict:
    from app.services import malware_scan
    c = scanner(db)
    return {"host": c["host"], "port": c["port"], "source": c["source"],
            "env": {"host": (settings.CLAMAV_HOST or "").strip(), "port": int(settings.CLAMAV_PORT or 3310)},
            "status": malware_scan.status(c)}


def save_scanner(db: Session, actor: Actor, host: str | None, port: int | None, request=None) -> dict:
    """host "" = off; None = back to .env. A new scanner is saved only if it answers."""
    from app.services import malware_scan
    if host is None:
        _store(db, "scanner", None)
    else:
        new = {"host": check_host(host, "host"), "port": int(port or 3310)}
        if new["host"]:
            state = malware_scan.status({**new, "timeout": min(settings.CLAMAV_TIMEOUT, 10)})
            if state["state"] != "up":
                raise AppError(400, f"The virus scanner at {new['host']}:{new['port']} did not answer. Nothing was "
                                    "saved.", "scanner_check_failed")
        _store(db, "scanner", new)
    actor.audit(db, "central_settings_changed", {"section": "scanner", "host": host, "port": port},
                request=request, resource_id="scanner")
    return scanner_view(db)
