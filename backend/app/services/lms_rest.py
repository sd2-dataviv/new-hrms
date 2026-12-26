"""
§75 (§66 phase 9): the outside LMS's REST API, read page by page with the root's field mapping (ADR 0010).

  check_address(url)          http(s) with a host the app may reach: the host checked like Central Settings servers,
                              then every address it resolves to (no loopback, link-local, multicast or unspecified)
  fetch_page(cfg, kind, pos)  one page of "courses" or "completions": (items, next position or None)
  course_item / completion_item   one raw item -> our fields (None: not usable)

Safety: no redirects, a time limit, at most MAX_BYTES read per page, JSON only, next-page links only on the base
address's host (the key never goes to another server), the address checked before every request.
"""
from __future__ import annotations

import ipaddress
import json
import socket
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx

TIMEOUT = httpx.Timeout(20.0, connect=8.0)
MAX_BYTES = 10 * 1024 * 1024
client_factory = lambda: httpx.Client(timeout=TIMEOUT, follow_redirects=False)  # noqa: E731  (tests: MockTransport)
resolve = socket.getaddrinfo                                                    # tests: a fixed answer


class LmsError(Exception):
    """A problem with the LMS or its answer, in words for the root and HR (never the key)."""


def check_address(url: str) -> str:
    from app.core.errors import AppError
    from app.services import central_settings
    u = urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise LmsError("Give the LMS's full address, starting with https://")
    if u.username or u.password:
        raise LmsError("Don't put a user name or password in the address")
    try:
        central_settings.check_host(u.hostname, "base_url")
    except AppError as e:
        raise LmsError(e.detail[0]["msg"] if isinstance(e.detail, list) else str(e.detail)) from None
    try:
        infos = resolve(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except (socket.gaierror, UnicodeError):
        raise LmsError(f"Can't find the server {u.hostname}") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise LmsError("That address is not allowed (this machine, a link-local or cloud metadata address)")
    return url.strip()


def _auth(cfg: dict, secret: str) -> tuple[dict, tuple | None]:
    headers = {"Accept": "application/json", "User-Agent": "HRMS-LMS/1"}
    if cfg["auth"] == "basic":
        return headers, (cfg.get("username") or "", secret)
    if cfg["auth"] == "header":
        return {**headers, (cfg.get("header_name") or "X-API-Key"): secret}, None
    return {**headers, "Authorization": f"Bearer {secret}"}, None


def get_json(cfg: dict, secret: str, url: str, params: dict | None = None):
    """One GET, checked and capped; the parsed JSON."""
    check_address(url)
    headers, auth = _auth(cfg, secret)
    try:
        with client_factory() as client:
            with client.stream("GET", url, params=params or None, headers=headers, auth=auth) as r:
                if 300 <= r.status_code < 400:
                    raise LmsError(f"The LMS answered with a redirect (HTTP {r.status_code}): give its final address")
                if r.status_code in (401, 403):
                    raise LmsError(f"The LMS refused the key (HTTP {r.status_code})")
                if r.status_code >= 400:
                    raise LmsError(f"The LMS answered HTTP {r.status_code}")
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > MAX_BYTES:
                        raise LmsError("The LMS's answer is larger than 10 MB a page: ask for smaller pages")
    except httpx.TimeoutException:
        raise LmsError("The LMS did not answer in time") from None
    except httpx.HTTPError as e:
        raise LmsError(f"The LMS could not be reached ({type(e).__name__})") from None
    try:
        return json.loads(bytes(buf).decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise LmsError("The LMS's answer is not JSON") from None


def pick(obj, path: str | None):
    """A value by a dotted path ("user.email"); None when missing."""
    if not path:
        return obj
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def when(v) -> datetime | None:
    """An ISO date / time (any offset), a date, or epoch seconds -> naive UTC."""
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        try:
            return datetime.fromtimestamp(float(v) / (1000 if v > 1e11 else 1), timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None
    s = str(v).strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        try:
            d = datetime.strptime(s[:10], "%Y-%m-%d")
        except ValueError:
            return None
    return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d


def fetch_page(cfg: dict, secret: str, kind: str, pos: dict | None, since: datetime | None = None):
    """(raw items, the next position or None). pos: {"url"} from a next-page link, or {"page": n}."""
    part = cfg[kind]
    base = cfg["base_url"].rstrip("/")
    pos = pos or {}
    params = None
    if pos.get("url"):
        url = pos["url"]
    else:
        url = base + "/" + (part.get("path") or "").lstrip("/")
        params = {}
        if since is not None and part.get("since_param"):
            params[part["since_param"]] = since.replace(microsecond=0).isoformat() + "Z"
        if part.get("page_param"):
            params[part["page_param"]] = int(pos.get("page") or 1)
    data = get_json(cfg, secret, url, params)
    items = pick(data, part.get("list_field")) if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise LmsError(f"The LMS's answer has no list at '{part.get('list_field') or '(top)'}'")
    nxt = pick(data, part.get("next_field")) if isinstance(data, dict) and part.get("next_field") else None
    if isinstance(nxt, str) and nxt.strip():
        full = urljoin(url, nxt.strip())
        a, b = urlparse(full), urlparse(base)
        if (a.scheme, a.hostname, a.port) != (b.scheme, b.hostname, b.port):
            raise LmsError("The LMS's next-page link points to another server: nothing more was read")
        return items, {"url": full}
    if part.get("page_param") and items:
        return items, {"page": int(pos.get("page") or 1) + 1}
    return items, None


def _text(v, n: int) -> str | None:
    if v is None or isinstance(v, (dict, list)):
        return None
    s = str(v).strip()
    return s[:n] or None


def course_item(cfg: dict, raw) -> dict | None:
    f = cfg["courses"]["fields"]
    if not isinstance(raw, dict):
        return None
    ext, title = _text(pick(raw, f.get("id")), 120), _text(pick(raw, f.get("title")), 300)
    if not ext or not title:
        return None
    url = _text(pick(raw, f.get("url")), 500)
    if url and not url.lower().startswith(("https://", "http://")):
        url = None
    mins = pick(raw, f.get("minutes"))
    try:
        mins = int(float(mins)) if mins not in (None, "") else None
    except (TypeError, ValueError):
        mins = None
    active = pick(raw, f.get("active")) if f.get("active") else True
    active = active if isinstance(active, bool) else str(active).strip().lower() not in ("0", "false", "no", "inactive",
                                                                                         "archived", "retired")
    return {"external_id": ext, "title": title, "description": _text(pick(raw, f.get("description")), 5000),
            "url": url, "category": _text(pick(raw, f.get("category")), 100),
            "minutes": mins if mins is None or 0 < mins <= 100000 else None, "active": active,
            "remote_updated_at": when(pick(raw, f.get("updated_at")))}


def completion_item(cfg: dict, raw) -> dict | None:
    part = cfg["completions"]
    f = part["fields"]
    if not isinstance(raw, dict):
        return None
    done = [str(x).strip().lower() for x in part.get("done_values") or [] if str(x).strip()]
    if f.get("status") and done:
        st = pick(raw, f["status"])
        if str(st).strip().lower() not in done:
            return None
    user, course = _text(pick(raw, f.get("user")), 254), _text(pick(raw, f.get("course_id")), 120)
    at = when(pick(raw, f.get("completed_at")))
    if not user or not course or at is None:
        return None
    score = pick(raw, f.get("score"))
    try:
        score = float(score) if score not in (None, "") else None
    except (TypeError, ValueError):
        score = None
    return {"id": _text(pick(raw, f.get("id")), 120), "user": user, "course_id": course, "completed_at": at,
            "score": score}
