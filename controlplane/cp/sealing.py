"""Client keys: made with a CSPRNG, kept sealed (AES-256-GCM under CP_MASTER_KEY), never printed."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from cp import config

PREFIX = "v1:"
# what each client stack gets; the value makers
KEYS = {
    "SECRET_KEY": lambda: secrets.token_urlsafe(48),
    "FILES_KEY": lambda: base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    "POSTGRES_PASSWORD": lambda: secrets.token_hex(24),
    "APP_DB_PASSWORD": lambda: secrets.token_hex(24),
    "BACKUP_KEY": lambda: secrets.token_urlsafe(33),
    "CLOUD_SECRET": lambda: secrets.token_urlsafe(32),
}


class SealError(Exception):
    pass


def new_master_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


def _key() -> bytes:
    raw = config.settings.master_key
    if not raw:
        raise SealError("CP_MASTER_KEY is not set")
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except ValueError:
        raise SealError("CP_MASTER_KEY is not base64")
    if len(key) != 32:
        raise SealError("CP_MASTER_KEY must be 32 bytes, base64")
    return key


def seal(plain: str, aad: str = "") -> str:
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, plain.encode(), aad.encode() or None)
    return PREFIX + base64.urlsafe_b64encode(nonce + ct).decode()


def open_(sealed: str, aad: str = "") -> str:
    if not sealed.startswith(PREFIX):
        raise SealError("not a sealed value")
    blob = base64.urlsafe_b64decode(sealed[len(PREFIX):])
    try:
        return AESGCM(_key()).decrypt(blob[:12], blob[12:], aad.encode() or None).decode()
    except Exception:  # noqa: BLE001
        raise SealError("the value can't be opened with this CP_MASTER_KEY")


def new_keys() -> dict[str, str]:
    return {name: make() for name, make in KEYS.items()}


def derived(purpose: str) -> bytes:
    """A key for one purpose (operator sessions, signup tokens), from the master key."""
    return hmac.new(_key(), f"cp:{purpose}".encode(), hashlib.sha256).digest()


def redact(text: str, values) -> str:
    for v in values:
        if v:
            text = text.replace(v, "***")
    return text
