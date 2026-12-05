"""
Roadmap 32: files people send on WhatsApp (photos, PDFs, a Word resume).

  from_meta(msg) / from_twilio(form)   the media of one inbound message, or None
  fetch(db, media) -> Got(data, ext, mime, name)     downloaded with the provider's own credentials
  hold(got) -> dict / take(held) -> bytes / drop(held)   a file kept (encrypted) while the person says what it is
  clean_inbox(hours)                   held files nobody used
The type is decided by the bytes, never by the name or the sender's MIME type. Raises MediaError(key): a
wa_selfservice text key the person gets as the reply.
"""
from __future__ import annotations

import logging
import os
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024
TIMEOUT = httpx.Timeout(30.0, connect=5.0)
INBOX = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "wa_inbox")
SUPPORTED = ("image", "document")
MIMES = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png", "webp": "image/webp",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


class MediaError(Exception):
    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


@dataclass
class Got:
    data: bytes
    ext: str
    mime: str
    name: str


# ─────────────────────────────────────────────── the inbound message

def from_meta(m: dict) -> dict | None:
    t = m.get("type")
    if t in SUPPORTED:
        o = m.get(t) or {}
        return {"provider": "meta", "id": o.get("id"), "filename": o.get("filename"), "caption": o.get("caption")}
    if t in ("audio", "video", "sticker", "voice"):
        return {"unsupported": t}
    return None


def from_twilio(form: dict) -> dict | None:
    try:
        n = int(form.get("NumMedia") or 0)
    except ValueError:
        n = 0
    if n < 1:
        return None
    ctype = str(form.get("MediaContentType0") or "")
    if ctype.split("/")[0] in ("audio", "video"):
        return {"unsupported": ctype.split("/")[0]}
    return {"provider": "twilio", "url": form.get("MediaUrl0"), "filename": None, "caption": form.get("Body")}


# ─────────────────────────────────────────────── the bytes

def sniff(data: bytes) -> str | None:
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data.startswith(b"PK\x03\x04") and b"word/" in data[:4000]:
        return "docx"
    return None


def _read(resp: httpx.Response) -> bytes:
    if resp.status_code >= 400:
        raise MediaError("file_failed")
    size = int(resp.headers.get("content-length") or 0)
    if size > MAX_BYTES:
        raise MediaError("file_big")
    buf = bytearray()
    for chunk in resp.iter_bytes():
        buf += chunk
        if len(buf) > MAX_BYTES:
            raise MediaError("file_big")
    return bytes(buf)


def _http_ok(url: str | None) -> bool:
    return bool(url) and urlparse(url).scheme in ("https", "http")


def _meta(db: Session, media_id: str, client) -> bytes:
    from app.core.config import settings as app_settings
    from app.services import messaging
    cfg = messaging.settings_of(db)
    token = messaging._secret(db, messaging.META_TOKEN)
    if not token or not media_id:
        raise MediaError("file_failed")
    head = {"Authorization": f"Bearer {token}"}
    base = f"{app_settings.META_GRAPH_URL.rstrip('/')}/{cfg['meta'].get('api_version') or 'v26.0'}"
    r = client.get(f"{base}/{media_id}", headers=head, timeout=TIMEOUT)
    if r.status_code >= 400:
        raise MediaError("file_failed")
    info = r.json() if r.content else {}
    if int(info.get("file_size") or 0) > MAX_BYTES:
        raise MediaError("file_big")
    url = info.get("url")
    if not _http_ok(url):
        raise MediaError("file_failed")
    with client.stream("GET", url, headers=head, timeout=TIMEOUT) as resp:
        return _read(resp)


def _twilio(db: Session, url: str | None, client) -> bytes:
    from app.core.config import settings as app_settings
    from app.services import messaging
    allowed = (app_settings.TWILIO_API_URL or "https://api.twilio.com").rstrip("/")
    if not _http_ok(url) or not (url.startswith(allowed + "/") or url.startswith("https://api.twilio.com/")):
        raise MediaError("file_failed")
    sid = messaging.settings_of(db)["twilio"].get("account_sid")
    token = messaging._secret(db, messaging.TWILIO_TOKEN)
    if not sid or not token:
        raise MediaError("file_failed")
    with client.stream("GET", url, auth=(sid, token), timeout=TIMEOUT, follow_redirects=True) as resp:
        return _read(resp)


def fetch(db: Session, media: dict, client=None) -> Got:
    """The file of one message: downloaded (meta / twilio) or given (HR's test chat: provider "inline")."""
    if media.get("unsupported"):
        raise MediaError("file_kind")
    try:
        if media.get("provider") == "inline":
            data = media.get("data") or b""
        elif media.get("provider") == "meta":
            data = _meta(db, media.get("id"), client or httpx)
        elif media.get("provider") == "twilio":
            data = _twilio(db, media.get("url"), client or httpx)
        else:
            raise MediaError("file_failed")
    except MediaError:
        raise
    except Exception:  # noqa: BLE001  (network, provider)
        log.info("whatsapp: media download failed", exc_info=True)
        raise MediaError("file_failed") from None
    if not data:
        raise MediaError("file_failed")
    if len(data) > MAX_BYTES:
        raise MediaError("file_big")
    ext = sniff(data)
    if ext is None:
        raise MediaError("file_kind")
    raw = os.path.basename(str(media.get("filename") or "")).strip()
    stem = os.path.splitext(raw)[0][:80] if raw else ("photo" if ext in ("jpg", "png", "webp") else "document")
    return Got(data, ext, MIMES[ext], f"{stem}.{ext}")


# ─────────────────────────────────────────────── held while the person answers

def hold(got: Got) -> dict:
    from app.services import filestore
    os.makedirs(INBOX, exist_ok=True)
    name = f"{int(time.time())}-{secrets.token_hex(8)}.{got.ext}"
    filestore.write(os.path.join(INBOX, name), got.data)
    return {"held": name, "name": got.name, "mime": got.mime, "size": len(got.data)}


def _path(held: dict) -> str:
    return os.path.join(INBOX, os.path.basename(str(held.get("held") or "")))


def take(held: dict) -> bytes:
    from app.services import filestore
    return filestore.read(_path(held))


def drop(held: dict | None) -> None:
    if held and held.get("held"):
        try:
            os.remove(_path(held))
        except OSError:
            pass


def clean_inbox(hours: int = 24) -> int:
    cut, n = time.time() - hours * 3600, 0
    if not os.path.isdir(INBOX):
        return 0
    for f in os.listdir(INBOX):
        p = os.path.join(INBOX, f)
        try:
            if os.path.getmtime(p) < cut:
                os.remove(p)
                n += 1
        except OSError:
            pass
    return n
