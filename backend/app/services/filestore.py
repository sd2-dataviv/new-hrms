"""
Roadmap 28 O: every stored file encrypted at rest (AES-256-GCM).

  write(path, data)          encrypt and write (the folders are made)
  read(path)                 the plain bytes: an encrypted file is decrypted (a changed byte is refused),
                             an older plain file is read as it is
  send(path, media_type, filename=None, headers=None, inline=False)   a Response with the plain bytes
  sha256_of(path)            the plain file's hash (documents' integrity checks)
  encrypt_existing(roots)    the one-off pass: plain files under the stored folders encrypted in place
                             (safe to run again)

File format: MAGIC (8 bytes) + key id (4 bytes) + nonce (12 bytes) + ciphertext with its 16-byte tag.
The key: FILES_KEY (32 bytes, base64) in .env; FILES_KEY_OLD (comma separated) still read for rotation.
Without FILES_KEY the key is derived from SECRET_KEY (a warning at start): set FILES_KEY and keep a copy
apart from the server, since without it the files can't be read.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
import tempfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from fastapi.responses import Response

from app.core.config import settings

MAGIC = b"HRMSENC1"
HEAD = len(MAGIC) + 4 + 12
log = logging.getLogger(__name__)
_warned = False


def _decode(k: str) -> bytes:
    raw = base64.urlsafe_b64decode(k.strip() + "=" * (-len(k.strip()) % 4))
    if len(raw) != 32:
        raise ValueError("FILES_KEY must be 32 bytes, base64")
    return raw


def _keys() -> list[bytes]:
    """The current key first, then the old ones."""
    global _warned
    out = []
    derived = hashlib.sha256(b"hrms-files-v1:" + settings.SECRET_KEY.encode()).digest()
    cur = (getattr(settings, "FILES_KEY", None) or os.environ.get("FILES_KEY") or "").strip()
    if cur:
        out.append(_decode(cur))
    elif not _warned:
        log.warning("FILES_KEY is not set: the file key is derived from SECRET_KEY. Set FILES_KEY.")
        _warned = True
    out.append(derived)                                      # what was sealed before FILES_KEY was set
    for k in (getattr(settings, "FILES_KEY_OLD", None) or os.environ.get("FILES_KEY_OLD") or "").split(","):
        if k.strip():
            out.append(_decode(k))
    return out


def _kid(key: bytes) -> bytes:
    return hashlib.sha256(b"kid:" + key).digest()[:4]


def new_key() -> str:
    """A fresh FILES_KEY value (for .env)."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()


def is_encrypted(data: bytes) -> bool:
    return data[:len(MAGIC)] == MAGIC


def seal(data: bytes) -> bytes:
    from app.core.fieldcrypt import ensure_can_seal
    ensure_can_seal()
    key = _keys()[0]
    nonce = secrets.token_bytes(12)
    return MAGIC + _kid(key) + nonce + AESGCM(key).encrypt(nonce, data, MAGIC)


def unseal(blob: bytes) -> bytes:
    if not is_encrypted(blob):
        return blob                                          # an older plain file
    kid, nonce, body = blob[len(MAGIC):len(MAGIC) + 4], blob[len(MAGIC) + 4:HEAD], blob[HEAD:]
    for key in _keys():
        if _kid(key) == kid:
            try:
                return AESGCM(key).decrypt(nonce, body, MAGIC)
            except Exception:  # noqa: BLE001  (InvalidTag)
                raise HTTPException(409, "This file was changed after it was stored: it can't be opened") from None
    from app.core.fieldcrypt import SealedKeyError
    raise SealedKeyError()


HELD = ".held"                                  # beside a file waiting for its virus check


def is_held(path: str) -> bool:
    return bool(path) and os.path.exists(path + HELD)


def write(path: str, data: bytes, scan: bool = True) -> str:
    """Encrypt and write. scan=False only for files the app made itself (a PDF it just built).
    A6: an infected upload is refused (422); with the scanner down the file is kept but held until it is checked."""
    from app.services import malware_scan
    verdict = ""
    if scan and malware_scan.enabled():
        verdict, why = malware_scan.scan(data)
        if verdict == malware_scan.INFECTED:
            log.warning("File refused, virus found: %s", why)
            raise HTTPException(422, f"This file has a virus ({why}) and was not saved")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    blob = seal(data)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=".tmp-")
    with os.fdopen(fd, "wb") as fh:
        fh.write(blob)
    os.replace(tmp, path)
    if verdict == malware_scan.DOWN:
        with open(path + HELD, "w") as fh:
            fh.write("waiting for a virus check")
    elif os.path.exists(path + HELD):                 # a clean copy written over a held one
        os.remove(path + HELD)
    return path


def read(path: str) -> bytes:
    if not path or not os.path.exists(path):
        raise HTTPException(404, "The file is missing")
    if is_held(path):
        raise HTTPException(409, "This file is waiting for its virus check: try again in a few minutes")
    with open(path, "rb") as fh:
        return unseal(fh.read())


def check_held(roots: list[str] | None = None) -> dict:
    """The scheduler's job: files held while the scanner was down are checked; clean ones are released, infected
    ones deleted. Stops at the first 'down' (the rest would fail the same way)."""
    from app.services import malware_scan
    released = removed = waiting = 0
    if not malware_scan.enabled():
        return {"released": 0, "removed": 0, "waiting": 0}
    for root in roots or stored_roots():
        for dirpath, _dirs, names in os.walk(root):
            for n in names:
                if not n.endswith(HELD):
                    continue
                marker = os.path.join(dirpath, n)
                p = marker[:-len(HELD)]
                try:
                    data = unseal(open(p, "rb").read()) if os.path.exists(p) else b""
                except (OSError, HTTPException):
                    waiting += 1
                    continue
                verdict, why = malware_scan.scan(data)
                if verdict == malware_scan.DOWN:
                    return {"released": released, "removed": removed, "waiting": waiting + 1, "down": True}
                if verdict == malware_scan.INFECTED:
                    log.warning("Held file deleted, virus found (%s): %s", why, os.path.basename(p))
                    for x in (p, marker):
                        if os.path.exists(x):
                            os.remove(x)
                    removed += 1
                else:
                    os.remove(marker)
                    released += 1
    return {"released": released, "removed": removed, "waiting": waiting}


def sha256_of(path: str) -> str | None:
    if not path or not os.path.exists(path):
        return None
    return hashlib.sha256(read(path)).hexdigest()


def send(path: str, media_type: str | None = None, filename: str | None = None, headers: dict | None = None,
         inline: bool = False) -> Response:
    from urllib.parse import quote
    data = read(path)
    h = {"Cache-Control": "private, no-store", **(headers or {})}
    if filename:
        safe = filename.replace('"', "").replace("\r", "").replace("\n", "")
        h.setdefault("Content-Disposition", f"{'inline' if inline else 'attachment'}; "
                                            f"filename=\"{safe.encode('ascii', 'ignore').decode() or 'file'}\"; "
                                            f"filename*=UTF-8''{quote(safe)}")
    return Response(data, media_type=media_type or "application/octet-stream", headers=h)


def stored_roots() -> list[str]:
    """The folders the app stores files in."""
    base = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    roots = [os.path.join(base, "stored_documents")]
    try:
        from app.routers.employees import EMPLOYEE_DOCS_DIR
        roots.append(EMPLOYEE_DOCS_DIR)
    except Exception:  # noqa: BLE001
        pass
    try:
        from app.routers.documents import DOCS_DIR
        roots.append(DOCS_DIR)
    except Exception:  # noqa: BLE001
        pass
    for extra in (getattr(settings, "EXTRA_FILE_ROOTS", "") or "").split(","):
        if extra.strip():
            roots.append(extra.strip())
    seen, out = set(), []
    for r in roots:
        r = os.path.abspath(r)
        if r not in seen and os.path.isdir(r):
            seen.add(r)
            out.append(r)
    return out


def encrypt_existing(roots: list[str] | None = None, rotate: bool = False) -> dict:
    """Every plain file under the roots encrypted in place; already encrypted ones left (safe to repeat).
    rotate: files sealed with an older key are sealed again with the current one."""
    done = already = failed = 0
    current = _kid(_keys()[0])
    for root in roots or stored_roots():
        for dirpath, _dirs, names in os.walk(root):
            for n in names:
                if n.startswith(".tmp-") or n.endswith(HELD):
                    continue
                p = os.path.join(dirpath, n)
                try:
                    with open(p, "rb") as fh:
                        data = fh.read()
                    if is_encrypted(data):
                        if rotate and data[len(MAGIC):len(MAGIC) + 4] != current:
                            write(p, unseal(data), scan=False)
                            done += 1
                        else:
                            already += 1
                        continue
                    write(p, data, scan=False)
                    done += 1
                except (OSError, HTTPException):                # unreadable, or sealed with a key we lack
                    failed += 1
    return {"encrypted": done, "already": already, "failed": failed}


if __name__ == "__main__":                                  # python -m app.services.filestore [new-key]
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "new-key":
        print(new_key())
    else:
        print(encrypt_existing(rotate="rotate" in sys.argv[1:]))
