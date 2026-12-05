"""
Roadmap 28 O: sensitive columns encrypted in the database, transparently (the code sees plain values).

  SealedString   AES-SIV (deterministic: the same value gives the same text, so "is this account used twice?"
                 still works with ==); for bank account numbers, IBANs, ID numbers
  SealedJSON     AES-GCM (random), a JSON document wrapped as {"_enc": "..."}; for pre-boarding's answers

The key comes from the file key (services/filestore: FILES_KEY, else derived from SECRET_KEY), with its own
derivation per use. A value written before (plain) is read as it is until the migration seals it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM, AESSIV
from sqlalchemy.types import JSON, String, TypeDecorator

PREFIX = "enc1:"


def _base_keys() -> list[bytes]:
    from app.services import filestore
    return filestore._keys()


def _kid(key: bytes) -> str:
    return hashlib.sha256(b"field-kid:" + key).hexdigest()[:6]


def _siv(key: bytes) -> AESSIV:
    return AESSIV(hashlib.sha512(b"field-siv:" + key).digest())          # 64 bytes: AES-256-SIV


def _gcm(key: bytes) -> AESGCM:
    return AESGCM(hashlib.sha256(b"field-gcm:" + key).digest())


def seal_str(value: str | None) -> str | None:
    if value is None or value == "" or str(value).startswith(PREFIX):
        return value
    key = _base_keys()[0]
    ct = _siv(key).encrypt(str(value).encode("utf-8"), [b"hrms-field"])
    return f"{PREFIX}{_kid(key)}:{base64.urlsafe_b64encode(ct).decode()}"


def open_str(value: str | None) -> str | None:
    if not value or not str(value).startswith(PREFIX):
        return value
    _, kid, body = str(value).split(":", 2)
    for key in _base_keys():
        if _kid(key) == kid:
            return _siv(key).decrypt(base64.urlsafe_b64decode(body), [b"hrms-field"]).decode("utf-8")
    raise ValueError("A sealed value from a key the server doesn't have (FILES_KEY)")


def seal_json(value):
    if value is None or (isinstance(value, dict) and "_enc" in value):
        return value
    key = _base_keys()[0]
    nonce = secrets.token_bytes(12)
    ct = _gcm(key).encrypt(nonce, json.dumps(value, default=str).encode("utf-8"), b"hrms-json")
    return {"_enc": f"{_kid(key)}:{base64.urlsafe_b64encode(nonce + ct).decode()}"}


def open_json(value):
    if not (isinstance(value, dict) and "_enc" in value):
        return value
    kid, body = value["_enc"].split(":", 1)
    raw = base64.urlsafe_b64decode(body)
    for key in _base_keys():
        if _kid(key) == kid:
            return json.loads(_gcm(key).decrypt(raw[:12], raw[12:], b"hrms-json"))
    raise ValueError("A sealed value from a key the server doesn't have (FILES_KEY)")


class SealedString(TypeDecorator):
    impl = String
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return seal_str(value)

    def process_result_value(self, value, dialect):
        return open_str(value)


class SealedJSON(TypeDecorator):
    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return seal_json(value)

    def process_result_value(self, value, dialect):
        return open_json(value)
