// Geofence maths for the browser, matching backend/app/services/geofence.py,
// so the punch page can say "inside / outside" before anything is sent. The
// server judges again on every punch; this is only the live hint.

const EARTH_RADIUS_M = 6371008.8
const rad = (d) => (d * Math.PI) / 180

export function haversineM(lat1, lng1, lat2, lng2) {
  const dp = rad(lat2 - lat1)
  const dl = rad(lng2 - lng1)
  const a = Math.sin(dp / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dl / 2) ** 2
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(a))
}

export function inPolygon(lat, lng, polygon) {
  let inside = false
  for (let i = 0, n = polygon.length; i < n; i++) {
    const [y1, x1] = polygon[i]
    const [y2, x2] = polygon[(i + 1) % n]
    if ((y1 > lat) !== (y2 > lat) && lng < x1 + ((lat - y1) * (x2 - x1)) / (y2 - y1)) inside = !inside
  }
  return inside
}

export const fmtDistance = (m) => (m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m)} m`)

/* Where a GPS fix is relative to a site (the /api/attendance/punch-state `site`). */
export function relativeToSite(site, fix) {
  if (!site?.has_fence || !fix) return null
  const distance = haversineM(fix.lat, fix.lng, site.latitude, site.longitude)
  const area = site.polygon?.length >= 3
  const inside = area ? inPolygon(fix.lat, fix.lng, site.polygon) : distance <= site.radius_m
  return { distance, inside, area }
}

export const osmLink = (lat, lng) => `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=18/${lat}/${lng}`
