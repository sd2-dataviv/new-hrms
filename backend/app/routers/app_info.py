"""Roadmap 34 E2: what the phone app needs before sign-in.

  GET /api/public/app/info            the company's name and logo, the oldest app version this server accepts
  GET /api/public/app/qr.png?origin=  a QR code of this site's address, for the app's "Scan the company's code"
"""
import io
import re
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.services import careers

public = APIRouter(prefix="/public/app", tags=["Phone app (public)"])

SERVER_VERSION = "1.0.0"
_HOST = re.compile(r"^[A-Za-z0-9.-]{1,253}$|^\[[0-9A-Fa-f:.]{2,45}\]$")


def check_origin(origin: str) -> str:
    """Only a bare http(s) origin (no path, query or user part): the QR is never a general generator."""
    origin = (origin or "").strip().rstrip("/")
    if len(origin) > 200:
        raise HTTPException(422, "The address is too long")
    try:
        u = urlsplit(origin)
        port = u.port
    except ValueError:
        raise HTTPException(422, "Not a web address") from None
    if (u.scheme not in ("http", "https") or not u.hostname or u.path or u.query or u.fragment or u.username
            or u.password or not _HOST.match(u.netloc.rsplit(":", 1)[0] if port else u.netloc)):
        raise HTTPException(422, "Not a web address")
    return origin


def app_info(db: Session) -> dict:
    ent = careers.default_entity(db)
    has_logo = bool(ent and careers.logo_file(ent))
    return {
        "app": "hrms",
        "name": ((ent.legal_name or ent.name) if ent else None) or settings.COMPANY_NAME,
        "logo_url": f"/api/public/careers/{ent.id}/logo" if has_logo else None,
        "min_app_version": getattr(settings, "MIN_APP_VERSION", "") or "1.0.0",
        "server_version": SERVER_VERSION,
    }


def qr_png(origin: str) -> bytes:
    import segno
    buf = io.BytesIO()
    segno.make(check_origin(origin), error="m").save(buf, kind="png", scale=8, border=2)
    return buf.getvalue()


@public.get("/info")
@limiter.limit("60/minute")
def info(request: Request, db: Session = Depends(get_db)):
    return app_info(db)


@public.get("/qr.png")
@limiter.limit("30/minute")
def qr(origin: str, request: Request):
    return Response(qr_png(origin), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})
