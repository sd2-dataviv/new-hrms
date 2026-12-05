"""
Is a GPS fix at the site? The geofence check for punches.

A location's geofence is a circle (latitude/longitude + radius_m) or, when
`polygon` is set, that area (the centre is then only used for the distance
shown to people). How it is enforced is the location's geofence_mode:

  off      GPS is recorded when sent, never judged
  lenient  a punch from outside is recorded but flagged (and the manager told)
  strict   a punch from outside is refused

geofence_applies_to says which punches are judged: "in", "out" or "both".
Breaks and camera sightings are never judged (a break can be taken anywhere;
a CCTV camera has no GPS).

A fix less precise than MAX_ACCURACY_M can't tell inside from outside, so it
counts as "no usable location": refused in strict mode, flagged in lenient.
"""
import math
from dataclasses import dataclass

from app.models.location import Location

EARTH_RADIUS_M = 6_371_008.8
MIN_RADIUS_M = 20
MAX_RADIUS_M = 50_000
MAX_ACCURACY_M = 150
MODES = ("off", "lenient", "strict")
APPLIES_TO = ("in", "out", "both")


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def in_polygon(lat: float, lng: float, polygon: list) -> bool:
    """Ray casting on [[lat, lng], ...]. Fine for site-sized areas (no
    antimeridian or pole handling)."""
    inside = False
    n = len(polygon)
    for i in range(n):
        y1, x1 = polygon[i]
        y2, x2 = polygon[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):
            x_cross = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
            if lng < x_cross:
                inside = not inside
    return inside


def has_fence(loc: Location | None) -> bool:
    return bool(loc is not None and loc.latitude is not None and loc.longitude is not None)


def judged(loc: Location | None, kind: str) -> bool:
    """Does this location's geofence apply to a punch of this kind?"""
    if not has_fence(loc) or (loc.geofence_mode or "off") == "off":
        return False
    applies = loc.geofence_applies_to or "both"
    return kind in ("in", "out") and applies in (kind, "both")


@dataclass(frozen=True)
class GeoCheck:
    distance_m: float | None       # from the site's centre; None without GPS or geofence
    inside: bool | None            # None = not judged (no GPS, no geofence)
    enforced: bool                 # the geofence applies to this punch
    mode: str                      # off / lenient / strict
    problem: str | None            # why it fails, in words, when it does

    @property
    def refused(self) -> bool:
        return self.enforced and self.mode == "strict" and self.problem is not None

    @property
    def flagged(self) -> bool:
        return self.enforced and self.mode == "lenient" and self.problem is not None


def fmt_distance(m: float) -> str:
    return f"{m / 1000:.1f} km" if m >= 1000 else f"{round(m)} m"


def check(loc: Location | None, kind: str, lat: float | None, lng: float | None,
          accuracy_m: float | None) -> GeoCheck:
    mode = (loc.geofence_mode if loc is not None else None) or "off"
    enforced = judged(loc, kind)
    has_gps = lat is not None and lng is not None
    if not has_fence(loc) or not has_gps:
        problem = None
        if enforced:
            problem = f"Your location is needed to punch at {loc.name}. Allow location access and try again."
        return GeoCheck(None, None, enforced, mode, problem)

    distance = haversine_m(lat, lng, loc.latitude, loc.longitude)
    if loc.polygon and len(loc.polygon) >= 3:
        inside = in_polygon(lat, lng, loc.polygon)
        area = f"the {loc.name} site area"
    else:
        inside = distance <= loc.radius_m
        area = f"{fmt_distance(loc.radius_m)} of {loc.name}"

    problem = None
    if enforced:
        if accuracy_m is not None and accuracy_m > MAX_ACCURACY_M:
            problem = (f"Your location is not precise enough (±{fmt_distance(accuracy_m)}). "
                       "Turn on precise location or step outside, then try again.")
        elif not inside:
            problem = f"You are {fmt_distance(distance)} from {loc.name}; punches must be made within {area}."
    return GeoCheck(round(distance, 1), inside, enforced, mode, problem)


def fence_view(loc: Location | None) -> dict | None:
    """The geofence as the punch page and the editor need it."""
    if loc is None:
        return None
    return {
        "location_id": loc.id,
        "name": loc.name,
        "latitude": loc.latitude,
        "longitude": loc.longitude,
        "radius_m": loc.radius_m,
        "polygon": loc.polygon,
        "geofence_mode": loc.geofence_mode or "off",
        "geofence_applies_to": loc.geofence_applies_to or "both",
        "has_fence": has_fence(loc),
    }
