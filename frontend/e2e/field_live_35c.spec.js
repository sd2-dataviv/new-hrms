// 35 C smoke: a worker with a work area punches in and agrees; points come in (one outside the area, one fake)
// and the phone's background key sends a batch and stops; the manager sees the live map, the alerts (marks one
// seen) and replays the day; HR sees the work area and the alert settings; /field offers the wake-lock switch.
import { test, expect, apiAs, apiLogin, setFace } from './fixtures.js'

const TAG = `E2E35C ${Math.random().toString(36).slice(2, 7)}`
const SITE = { latitude: 17.4474, longitude: 78.3762 }
const FAR = { lat: 17.4609, lng: 78.3762 }                              // ~1.5 km north
let admin, site, boss, bossCreds, worker, creds, zone

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const s = await admin.post('/api/locations', { data: { name: `${TAG} Site`, timezone: 'Asia/Kolkata', ...SITE, radius_m: 300 } })
  expect(s.status(), await s.text()).toBe(201)
  site = await s.json()
  bossCreds = { email: `e2e35c.boss.${Date.now() % 1e8}@company.com`, password: 'Welcome@123' }
  const b = await admin.post('/api/employees', { data: { name: `${TAG} Boss`, ...bossCreds, role: 'manager', designation: 'Sales manager', location_id: site.id } })
  expect(b.status(), await b.text()).toBe(201)
  boss = await b.json()
  creds = { email: `e2e35c.rider.${Date.now() % 1e8}@company.com`, password: 'Welcome@123' }
  const w = await admin.post('/api/employees', { data: { name: `${TAG} Rider`, ...creds, role: 'employee', designation: 'Sales executive',
    location_id: site.id, reporting_manager_id: boss.id, monthly_salary: 30000 } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
  expect((await admin.put(`/api/field/staff/${worker.id}`, { data: { enabled: true } })).ok()).toBeTruthy()
  const z = await admin.post('/api/field/zones', { data: { name: `${TAG} Area`, latitude: SITE.latitude, longitude: SITE.longitude, radius_m: 1000 } })
  expect(z.status(), await z.text()).toBe(201)
  zone = await z.json()
  expect((await admin.put('/api/field/staff-zone', { data: { employee_ids: [worker.id], zone_id: zone.id } })).ok()).toBeTruthy()
})

test.afterAll(async () => {
  if (zone) await admin.put(`/api/field/zones/${zone.id}`, { data: { is_active: false } })
  for (const p of [worker, boss].filter(Boolean)) {
    if (p === worker) await admin.put(`/api/field/staff/${p.id}`, { data: { enabled: false } })
    await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

const at = (s) => new Date(Date.now() + s * 1000).toISOString()

test('the worker punches in and agrees; points, a fake one and a background batch come in', async ({ browser }) => {
  const errors = []
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    permissions: ['geolocation', 'camera'], geolocation: { ...SITE, accuracy: 10 } })
  const page = await ctx.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await setFace(creds.email)
  await page.goto('/punch')
  await page.getByRole('button', { name: 'Punch in', exact: true }).click()
  await expect(page.getByTestId('punch-state')).toHaveText(/You are punched in/)

  await page.goto('/field')
  await expect(page.getByTestId('field-consent')).toContainText('If your location is off for long or looks fake')
  await page.getByTestId('field-agree').click()
  await expect(page.getByTestId('field-status')).toBeVisible()
  await expect(page.getByTestId('field-wake')).toBeVisible()             // a browser: keep the screen on

  const me = await apiAs(creds)
  const sent = await (await me.post('/api/field/points', { data: { points: [
    { client_uuid: `${TAG}-1`, lat: SITE.latitude, lng: SITE.longitude, accuracy: 10, captured_at: at(30) },
    { client_uuid: `${TAG}-2`, lat: FAR.lat, lng: FAR.lng, accuracy: 10, captured_at: at(150) },
    { client_uuid: `${TAG}-3`, lat: FAR.lat + 0.0005, lng: FAR.lng, accuracy: 10, captured_at: at(180), mock: true, provider: 'gps' },
  ] } })).json()
  expect(sent.kept, JSON.stringify(sent)).toBe(3)

  // the phone's service: a key for points only, a batch, then the person stops it
  const start = await me.post('/api/field/tracking/start')
  expect(start.ok(), await start.text()).toBeTruthy()
  const { key } = await start.json()
  const bg = await me.post('/api/field/points/bg', { headers: { 'X-Track-Key': key, Authorization: '' }, data: {
    points: [{ client_uuid: `${TAG}-4`, lat: FAR.lat + 0.001, lng: FAR.lng, accuracy: 12, captured_at: at(240), provider: 'gps' }], stopped: true } })
  expect(bg.ok(), await bg.text()).toBeTruthy()
  expect(await bg.json()).toMatchObject({ kept: 1, on_duty: false })
  const again = await me.post('/api/field/points/bg', { headers: { 'X-Track-Key': key, Authorization: '' }, data: { points: [] } })
  expect(again.status()).toBe(401)                                        // the key is gone
  await me.dispose()
  expect(errors).toEqual([])
  await ctx.close()
})

test('the manager sees the live map, the alerts and replays the day', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(bossCreds, '/field/team')
  await expect(page.getByTestId('field-live')).toBeVisible()
  await expect(page.getByTestId('field-live-list')).toContainText(`${TAG} Rider`)
  await expect(page.getByTestId('field-live-count-now')).toContainText('1')
  await expect(page.locator('[data-testid="field-live-map"] .leaflet-interactive').first()).toBeAttached()

  await page.getByTestId('field-tab-alerts').click()
  const alerts = page.getByTestId('field-alerts')
  await expect(alerts).toContainText('Out of the work area')
  await expect(alerts).toContainText('Fake location')
  await expect(alerts).toContainText('Tracking stopped on the phone')
  const row = alerts.locator('tr', { hasText: 'Fake location' })
  await row.getByRole('button', { name: 'OK, seen' }).click()
  await expect(row).toContainText('Seen')

  await page.getByTestId('field-tab-live').click()
  await page.getByTestId('field-live-list').getByRole('button', { name: 'Day' }).first().click()
  await expect(page.getByTestId('field-replay')).toBeVisible()
  const slider = page.getByTestId('field-replay-slider')
  const min = await slider.getAttribute('min')
  await slider.fill(min)
  await expect(page.getByTestId('field-replay-km')).toHaveText('0.0 km so far')
  await page.getByTestId('field-replay-play').click()
  await expect(page.getByTestId('field-replay-km')).not.toHaveText('0.0 km so far', { timeout: 10_000 })
  expect(errors).toEqual([])
})

test('HR sees the work area and the alert settings', async ({ page, loginAs }) => {
  await loginAs('admin', '/field/team?tab=zones')
  await expect(page.getByTestId('field-zones').locator('tr', { hasText: `${TAG} Area` })).toContainText('1.0 km')
  await page.getByTestId('field-tab-staff').click()
  await expect(page.getByTestId(`field-staff-zone-${worker.id}`)).toHaveValue(String(zone.id))
  await page.getByTestId('field-tab-settings').click()
  await expect(page.locator('#fset-noloc')).toHaveValue(/\d+/)
  await expect(page.locator('#fset-stop')).toHaveValue(/\d+/)
})
