"""
Roadmap 28 O: sensitive columns encrypted in the database, transparently (the code sees plain values).

  SealedString   AES-SIV (deterministic: the same value gives the same text, so "is this account used twice?"
                 still works with ==); for bank account numbers, IBANs, ID numbers
  SealedJSON     AES-GCM (random), a JSON document wrapped as {"_enc": "..."}; for pre-boarding's answers

  lookup_hash    HMAC-SHA256 of a value ("is this the same bank account?") without keeping it; a plain hash of an
                 account number can be reversed by trying every number of a bank (§66 phase 6)

The key comes from the file key (services/filestore: FILES_KEY, else derived from SECRET_KEY), with its own
derivation per use. A value written before (plain) is read as it is until the migration seals it.
48 A2: a value from a key the server doesn't have is a 503 (SealedKeyError), and with the wrong key nothing new
is sealed (services/key_check decides at the start).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM, AESSIV
from fastapi import HTTPException
from sqlalchemy.exc import DontWrapMixin
from sqlalchemy.types import JSON, String, TypeDecorator

PREFIX = "enc1:"
_blocked = False                                  # this process has the wrong key: nothing new is sealed


class SealedKeyError(HTTPException, DontWrapMixin):
    """The key the server has can't open (or must not seal) protected details. Never names the key."""

    def __init__(self):
        super().__init__(503, "Protected details can't be opened right now because of a server setting. "
                              "Nothing was lost or changed. Your HR team has been told.")
        self.code = "encryption_key_mismatch"


def block_writes(on: bool) -> None:
    global _blocked
    _blocked = on


def ensure_can_seal() -> None:
    if _blocked:
        raise SealedKeyError()


def base_keys() -> list[bytes]:
    from app.services import filestore
    return filestore._keys()


def kid(key: bytes) -> str:
    return hashlib.sha256(b"field-kid:" + key).hexdigest()[:6]


def _siv(key: bytes) -> AESSIV:
    return AESSIV(hashlib.sha512(b"field-siv:" + key).digest())          # 64 bytes: AES-256-SIV


def _gcm(key: bytes) -> AESGCM:
    return AESGCM(hashlib.sha256(b"field-gcm:" + key).digest())


def seal_str(value: str | None) -> str | None:
    if value is None or value == "" or str(value).startswith(PREFIX):
        return value
    ensure_can_seal()
    key = base_keys()[0]
    ct = _siv(key).encrypt(str(value).encode("utf-8"), [b"hrms-field"])
    return f"{PREFIX}{kid(key)}:{base64.urlsafe_b64encode(ct).decode()}"


def open_str(value: str | None) -> str | None:
    if not value or not str(value).startswith(PREFIX):
        return value
    _, key_id, body = str(value).split(":", 2)
    for key in base_keys():
        if kid(key) == key_id:
            return _siv(key).decrypt(base64.urlsafe_b64decode(body), [b"hrms-field"]).decode("utf-8")
    raise SealedKeyError()


def lookup_hash(value: str | None, key: bytes | None = None) -> str | None:
    if value is None or value == "":
        return None
    k = hashlib.sha256(b"field-lookup:" + (key or base_keys()[0])).digest()
    return hmac.new(k, str(value).encode("utf-8"), hashlib.sha256).hexdigest()


def seal_json(value):
    if value is None or (isinstance(value, dict) and "_enc" in value):
        return value
    ensure_can_seal()
    key = base_keys()[0]
    nonce = secrets.token_bytes(12)
    ct = _gcm(key).encrypt(nonce, json.dumps(value, default=str).encode("utf-8"), b"hrms-json")
    return {"_enc": f"{kid(key)}:{base64.urlsafe_b64encode(nonce + ct).decode()}"}


def open_json(value):
    if not (isinstance(value, dict) and "_enc" in value):
        return value
    key_id, body = value["_enc"].split(":", 1)
    raw = base64.urlsafe_b64decode(body)
    for key in base_keys():
        if kid(key) == key_id:
            return json.loads(_gcm(key).decrypt(raw[:12], raw[12:], b"hrms-json"))
    raise SealedKeyError()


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
