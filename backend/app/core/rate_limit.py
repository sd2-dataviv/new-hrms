"""Rate limiting.

Keyed on the client IP. Behind nginx/Docker the direct peer is a proxy, so the
key must come from X-Forwarded-For or every request in the system would share
one bucket and the first ten logins a minute would lock out everyone.

Stage 3 security: the FIRST X-Forwarded-For entry is whatever the caller wrote
(nginx's $proxy_add_x_forwarded_for appends to the header it received), so keying
on it let anyone skip every limit, login included, with a new made-up address per
request. The address used now is the one our own proxy added: the entry
TRUSTED_PROXY_HOPS from the right (1 = nginx in front; 2 = a TLS proxy before nginx).
X-Forwarded-For is believed only when the direct peer is a private / loopback address
(our proxy); a caller reaching the backend from a public address is keyed on itself.
"""
import ipaddress

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.config import settings


def _is_proxy(host: str | None) -> bool:
    try:
        a = ipaddress.ip_address((host or "").strip())
    except ValueError:
        return False
    return a.is_private or a.is_loopback


def client_ip(request: Request) -> str | None:
    """The caller's address, as our own proxy saw it (never a value the caller chose)."""
    peer = request.client.host if request.client else None
    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded or not _is_proxy(peer):
        return peer
    chain = [p.strip() for p in forwarded.split(",") if p.strip()]
    if not chain:
        return peer
    hops = max(1, int(getattr(settings, "TRUSTED_PROXY_HOPS", 1) or 1))
    return chain[-hops] if len(chain) >= hops else chain[0]


def client_key(request: Request) -> str:
    return client_ip(request) or get_remote_address(request)


def _make_limiter() -> Limiter:
    """Roadmap 22: with RATE_LIMIT_STORAGE_URI (e.g. redis://redis:6379/0) every worker shares one
    count, so "10 sign-ins a minute" is 10, not 10 per worker. If that store is down, each worker
    counts on its own again (in memory) until it is back, and the log says so. Empty: memory."""
    uri = (getattr(settings, "RATE_LIMIT_STORAGE_URI", "") or "").strip()
    if uri:
        try:
            return Limiter(key_func=client_key, enabled=settings.RATE_LIMIT_ENABLED, storage_uri=uri,
                           in_memory_fallback_enabled=True)
        except Exception as err:          # noqa: BLE001  (e.g. the redis package missing)
            print(f"[RATE LIMIT] the shared store {uri.split('@')[-1]} can't be used ({err}): "
                  "each worker counts on its own")
    return Limiter(key_func=client_key, enabled=settings.RATE_LIMIT_ENABLED)


limiter = _make_limiter()
