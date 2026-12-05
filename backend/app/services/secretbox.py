"""
Encrypt small secrets at rest (Phase 7 A): face-server API keys and webhook
secrets, camera RTSP addresses with their passwords. Fernet (AES-128-CBC +
HMAC), the key derived from SECRET_KEY, so a database dump alone doesn't give
them away. Changing SECRET_KEY makes them unreadable: re-enter them then.
"""
import base64
import hashlib
import re

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _fernet() -> Fernet:
    key = hashlib.sha256(("hrms-secretbox:" + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def seal(value: str | None) -> str | None:
    if not value:
        return None
    return _fernet().encrypt(value.encode()).decode()


def open_(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None


def hide_password(url: str | None) -> str | None:
    """rtsp://user:pass@host/... -> rtsp://user:***@host/... The password may hold "@" (or "/"): the
    host starts after the LAST "@", as the cameras and the face model read it (2026-11-24)."""
    if not url:
        return url
    m = re.match(r"^([a-zA-Z][\w+.-]*://)(.*)$", url, re.S)
    if not m or "@" not in m.group(2):
        return url
    scheme, rest = m.groups()
    at = rest.rfind("@")
    user, sep, _ = rest[:at].partition(":")
    return f"{scheme}{user}:***@{rest[at + 1:]}" if sep else url
