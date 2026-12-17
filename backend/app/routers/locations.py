"""
Office locations: name + IANA timezone. HR Head only.

  GET    /locations              all locations (+ active headcount)
  GET    /locations/timezones    valid IANA timezone names, for the picker
  POST   /locations              add one
  PUT    /locations/{id}         rename / change timezone / make default / (de)activate,
                                 and the geofence (centre, radius or polygon, mode)

Exactly one active location is the default; employees without a location use
it. Changing a location's timezone does not rewrite punches already stored:
they were recorded as that office's local time when they happened.

The geofence (services/geofence.py) starts "off" everywhere; turning it on
(lenient or strict) needs the site's centre first.
"""
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.versioning import check_version, version_of
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import LegalEntity
from app.services import geofence, location_service
from app.services import org_scope
from app.services.audit_service import log_action

router = APIRouter(prefix="/locations", tags=["Locations"])


def _check_tz(v: str | None) -> str | None:
    if v is not None and not location_service.is_valid_timezone(v):
        raise ValueError(f"Unknown timezone '{v}' — use an IANA name such as Asia/Kolkata")
    return v


def _check_polygon(v):
    if v is None or len(v) == 0:
        return None
    if not 3 <= len(v) <= 100:
        raise ValueError("A site area needs 3 to 100 corner points")
    out = []
    for pt in v:
        if len(pt) != 2 or not (-90 <= pt[0] <= 90 and -180 <= pt[1] <= 180):
            raise ValueError("Each corner is [latitude, longitude]")
        out.append([round(float(pt[0]), 7), round(float(pt[1]), 7)])
    return out


class GeofenceFields(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    radius_m: int | None = Field(default=None, ge=geofence.MIN_RADIUS_M, le=geofence.MAX_RADIUS_M)
    polygon: list[list[float]] | None = None
    geofence_mode: Literal["off", "lenient", "strict"] | None = None
    geofence_applies_to: Literal["in", "out", "both"] | None = None

    @field_validator("polygon")
    @classmethod
    def validate_polygon(cls, v):
        return _check_polygon(v)


def _check_ips(v):
    """45 C: office addresses, each an IP or a CIDR range; blank lines dropped."""
    import ipaddress
    if v is None:
        return None
    out = []
    for item in v:
        s = str(item or "").strip()
        if not s:
            continue
        try:
            ipaddress.ip_network(s, strict=False)
        except ValueError:
            raise ValueError(f"'{s[:40]}' is not an IP address or range (e.g. 49.207.1.10 or 10.0.0.0/24)") from None
        out.append(s)
    if len(out) > 20:
        raise ValueError("At most 20 office addresses")
    return out or None


class PunchFields(BaseModel):
    """45 C: how staff at the site punch, and the office network a button punch is expected from."""
    punch_method: Literal["face", "button", "both"] | None = None
    office_ips: list[str] | None = None

    @field_validator("office_ips")
    @classmethod
    def validate_ips(cls, v):
        return _check_ips(v)


def apply_punch_fields(loc: Location, data: dict) -> None:
    if data.get("punch_method"):
        loc.punch_method = data["punch_method"]
    if "office_ips" in data:
        loc.office_ips = data["office_ips"]


GEO_KEYS = ("latitude", "longitude", "radius_m", "polygon", "geofence_mode", "geofence_applies_to")


def _apply_geofence(loc: Location, data: dict) -> None:
    """Set the geofence fields given, then check the result is usable."""
    for key in GEO_KEYS:
        if key in data and (data[key] is not None or key in ("latitude", "longitude", "polygon")):
            setattr(loc, key, data[key])
    if (loc.latitude is None) != (loc.longitude is None):
        raise HTTPException(status_code=400, detail="Set both latitude and longitude, or neither")
    if (loc.geofence_mode or "off") != "off" and not geofence.has_fence(loc):
        raise HTTPException(status_code=400,
                            detail="Set the site's position on the map before turning the geofence on")


def _site_name(v):
    """Trimmed, single spaces, not blank, not a spreadsheet formula."""
    import re

    from app.schemas.employee import check_plain
    if v is None:
        return v
    v = re.sub(r"\s+", " ", str(v)).strip()
    if not v:
        raise ValueError("A name")
    return check_plain(v)


class LocationIn(GeofenceFields, PunchFields):
    name: str = Field(min_length=1, max_length=100)
    timezone: str
    is_default: bool = False
    entity_id: int | None = None       # the legal entity (company per country); null = the default one
    state: str | None = Field(default=None, max_length=40)   # India: minimum wage, PT and LWF follow it
    is_factory: bool = False           # factory premises: the Factories Act rules apply here

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v):
        return _check_tz(v)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v):
        return _site_name(v)


class LocationUpdate(GeofenceFields, PunchFields):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    timezone: str | None = None
    is_default: bool | None = None
    is_active: bool | None = None
    entity_id: int | None = None
    state: str | None = Field(default=None, max_length=40)
    is_factory: bool | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v):
        return _check_tz(v)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v):
        return _site_name(v)


def _entity_for(db: Session, entity_id: int | None) -> int | None:
    """The entity a site joins: the one asked for, else the HR Head's only one, else the default."""
    if entity_id is not None:
        if db.get(LegalEntity, entity_id) is None:
            raise HTTPException(status_code=400, detail="Entity not found")
        return entity_id
    scope = org_scope.current(db)
    if scope is not None and len(scope.entity_ids) == 1:
        return next(iter(scope.entity_ids))
    ent = org_scope.default_entity(db)
    return ent.id if ent else None


def _headcount(db: Session, location: Location) -> int:
    q = db.query(func.count(Employee.id)).filter(Employee.is_active == True)  # noqa: E712
    if location.is_default:
        # Unassigned employees belong to the default location too.
        q = q.filter((Employee.location_id == location.id) | (Employee.location_id.is_(None)))
    else:
        q = q.filter(Employee.location_id == location.id)
    return q.scalar() or 0


def _serialise(db: Session, loc: Location) -> dict:
    return {
        "id": loc.id,
        "name": loc.name,
        "timezone": loc.timezone,
        "is_default": loc.is_default,
        "is_active": loc.is_active,
        "employee_count": _headcount(db, loc),
        "latitude": loc.latitude,
        "longitude": loc.longitude,
        "radius_m": loc.radius_m,
        "polygon": loc.polygon,
        "geofence_mode": loc.geofence_mode or "off",
        "geofence_applies_to": loc.geofence_applies_to or "both",
        "entity_id": loc.entity_id,
        "entity": _entity_name(db, loc.entity_id),
        "state": loc.state,
        "is_factory": bool(loc.is_factory),
        "punch_method": loc.punch_method or "face",
        "office_ips": loc.office_ips or [],
        "version": version_of(loc),
    }


def _entity_name(db: Session, entity_id: int | None) -> str | None:
    e = db.get(LegalEntity, entity_id) if entity_id else None
    return e.name if e else None


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    q = db.query(Location).execution_options(skip_scope=True).filter(func.lower(Location.name) == name.strip().lower())
    if exclude_id is not None:
        q = q.filter(Location.id != exclude_id)
    return db.query(q.exists()).scalar()


def _make_default(db: Session, loc: Location) -> None:
    db.query(Location).filter(Location.id != loc.id, Location.is_default == True).update(  # noqa: E712
        {Location.is_default: False}, synchronize_session=False
    )
    loc.is_default = True


@router.get("")
def list_locations(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    rows = db.query(Location).order_by(Location.is_default.desc(), Location.name).all()
    return [_serialise(db, loc) for loc in rows]


@router.get("/timezones")
def list_timezones(_: Employee = Depends(require_admin)):
    return location_service.timezone_names()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_location(payload: LocationIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    if _name_taken(db, payload.name):
        raise HTTPException(status_code=400, detail="A location with this name already exists")
    loc = Location(name=payload.name.strip(), timezone=payload.timezone, is_active=True, is_default=False,
                   radius_m=200, geofence_mode="off", geofence_applies_to="both",
                   entity_id=_entity_for(db, payload.entity_id), state=(payload.state or "").strip() or None,
                   is_factory=payload.is_factory, punch_method=payload.punch_method or "face")
    _apply_geofence(loc, payload.model_dump(exclude_unset=True))
    apply_punch_fields(loc, payload.model_dump(exclude_unset=True))
    db.add(loc)
    db.flush()
    if payload.is_default and org_scope.current(db) is not None:
        raise HTTPException(status_code=403, detail="Only Group HR can change the default site")
    if payload.is_default or location_service.default_location(db) is None:
        _make_default(db, loc)
    db.commit()
    db.refresh(loc)
    log_action(db, "location_created", current_user.id,
               {"name": loc.name, "timezone": loc.timezone, "is_default": loc.is_default},
               request=request, resource_type="location", resource_id=loc.id)
    return _serialise(db, loc)


@router.put("/{location_id}")
def update_location(location_id: int, payload: LocationUpdate, request: Request,
                    db: Session = Depends(get_db), current_user: Employee = Depends(require_admin),
                    if_match: Optional[str] = Header(None, alias="If-Match")):
    loc = db.query(Location).filter(Location.id == location_id).first()
    if not loc:
        raise HTTPException(status_code=404, detail="Location not found")
    check_version(loc, if_match, f"The site {loc.name}")
    data = payload.model_dump(exclude_unset=True)
    before = {"name": loc.name, "timezone": loc.timezone, "is_default": loc.is_default, "is_active": loc.is_active,
              **{k: getattr(loc, k) for k in GEO_KEYS}, "punch_method": loc.punch_method, "office_ips": loc.office_ips}

    if data.get("name") is not None:
        if _name_taken(db, data["name"], exclude_id=loc.id):
            raise HTTPException(status_code=400, detail="A location with this name already exists")
        loc.name = data["name"].strip()
    if data.get("timezone") is not None:
        loc.timezone = data["timezone"]
    if data.get("entity_id") is not None and data["entity_id"] != loc.entity_id:
        loc.entity_id = _entity_for(db, data["entity_id"])
    if "state" in data:
        loc.state = (data["state"] or "").strip() or None
    if data.get("is_factory") is not None:
        loc.is_factory = data["is_factory"]
    _apply_geofence(loc, data)
    apply_punch_fields(loc, data)

    if data.get("is_active") is False and loc.is_active:
        if loc.is_default:
            raise HTTPException(status_code=400, detail="Make another location the default before deactivating this one")
        assigned = db.query(func.count(Employee.id)).filter(
            Employee.location_id == loc.id, Employee.is_active == True  # noqa: E712
        ).scalar()
        if assigned:
            raise HTTPException(status_code=400,
                                detail=f"{assigned} active employee(s) are at this location — move them first")
        loc.is_active = False
    elif data.get("is_active") is True:
        loc.is_active = True

    if data.get("is_default") is True:
        if org_scope.current(db) is not None:
            raise HTTPException(status_code=403, detail="Only Group HR can change the default site")
        if not loc.is_active:
            raise HTTPException(status_code=400, detail="An inactive location cannot be the default")
        _make_default(db, loc)
    elif data.get("is_default") is False and loc.is_default:
        raise HTTPException(status_code=400, detail="Make another location the default instead")

    db.commit()
    db.refresh(loc)
    log_action(db, "location_updated", current_user.id,
               {"before": before, "changes": data},
               request=request, resource_type="location", resource_id=loc.id)
    return _serialise(db, loc)
