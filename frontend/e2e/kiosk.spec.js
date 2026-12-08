// Phase 4 B + C: the shared tablet kiosk, and liveness. HR adds a kiosk on
// Attendance → Kiosks and gets a code; the tablet (/kiosk) pairs with it; the
// stub face model "sees" whoever setFace() names. Own site, staff and kiosk.
import { test, expect, apiAs, setFace } from './fixtures.js'

const SITE = { latitude: 17.4474, longitude: 78.3762 }
const tag = Math.random().toString(36).slice(2, 7)

let admin, site, staff, staff2, staff3, kioskToken

/** Open /kiosk on a tablet already paired (each test has a fresh browser). */
async function openKiosk(page) {
  await page.addInitScript((t) => localStorage.setItem('kiosk_token', t), kioskToken)
  await page.goto('/kiosk')
  await expect(page.getByTestId('kiosk-screen')).toBeVisible()
}

test.describe.configure({ mode: 'serial' })

async function newStaff(name) {
  const r = await admin.post('/api/employees', { data: {
    name, email: `${name.toLowerCase().replace(/\W+/g, '.')}@company.com`, password: 'Welcome@123',
    role: 'employee', designation: 'Floor staff', location_id: site.id } })
  expect(r.status(), await r.text()).toBe(201)
  return r.json()
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const s = await admin.post('/api/locations', { data: {
    name: `QA Kiosk ${tag}`, timezone: 'Asia/Kolkata', ...SITE, radius_m: 200,
    geofence_mode: 'strict', geofence_applies_to: 'both' } })
  expect(s.status(), await s.text()).toBe(201)
  site = await s.json()
  staff = await newStaff(`Kiosk Ann ${tag}`)
  staff2 = await newStaff(`Kiosk Ben ${tag}`)
  staff3 = await newStaff(`Kiosk Cy ${tag}`)
})

test.afterAll(async () => {
  await admin.put('/api/face/settings', { data: { liveness_mode: 'flag' } })
  for (const k of await (await admin.get('/api/kiosks')).json()) {
    if (k.name.endsWith(tag)) await admin.delete(`/api/kiosks/${k.id}`)
  }
  for (const s of [staff, staff2, staff3]) {
    if (s && (await admin.delete(`/api/employees/${s.id}`)).status() !== 204) {
      await admin.put(`/api/employees/${s.id}`, { data: { is_active: false } })
    }
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await setFace(null)
  await admin.dispose()
})

const serverPunches = async (who) => {
  const day = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })
  const rows = (await (await admin.get(`/api/attendance/daily-punches?date=${day}`)).json()).punches
  return rows.find((r) => r.employee_id === who.id)?.punches || []
}

test('HR pairs a tablet; staff look at it and tap Punch in', async ({ page, loginAs }) => {
  await setFace(null)
  await loginAs('admin', '/attendance')
  await page.getByRole('button', { name: 'Kiosks' }).click()
  const box = page.getByTestId('kiosks-modal')
  await box.locator('#kiosk-name').fill(`Gate ${tag}`)
  await box.locator('#kiosk-site').selectOption({ label: `QA Kiosk ${tag}` })
  await box.getByRole('button', { name: 'Add and get a code' }).click()
  const code = (await box.getByTestId('pair-code').textContent()).trim()
  expect(code).toMatch(/^\d{6}$/)
  await expect(box).toContainText('Waiting for tablet')

  // The tablet
  await page.goto('/kiosk')
  await page.getByLabel('Pairing code').fill(code)
  await page.getByRole('button', { name: 'Pair' }).click()
  await expect(page.getByTestId('kiosk-screen')).toContainText(`QA Kiosk ${tag}`)
  await expect(page.getByText('Look at the camera')).toBeVisible()
  kioskToken = await page.evaluate(() => localStorage.getItem('kiosk_token'))
  expect(kioskToken).toBeTruthy()

  await setFace(staff.email)
  const person = page.getByTestId('kiosk-person')
  await expect(person).toContainText(`Hello, ${staff.name}`, { timeout: 15_000 })
  await person.getByRole('button', { name: 'Punch In' }).click()
  await expect(page.getByTestId('kiosk-result')).toContainText(`${staff.name}: Punch In at`)
  await setFace(null)

  const [p] = await serverPunches(staff)
  expect(p.source).toBe('kiosk')
  expect(p.inside_geofence).toBe(true)

  // HR sees it paired
  await page.goto('/attendance')
  await page.getByRole('button', { name: 'Kiosks' }).click()
  await expect(page.getByTestId('kiosks-modal')).toContainText('Paired')
})

test('liveness: in Block mode a photo held up to the kiosk is refused', async ({ page }) => {
  await admin.put('/api/face/settings', { data: { liveness_mode: 'block' } })
  await openKiosk(page)
  await setFace(staff2.email, 0.9, 0.15)
  await expect(page.getByTestId('kiosk-result')).toContainText('looks like a photo or a screen', { timeout: 15_000 })
  await setFace(null)
  expect(await serverPunches(staff2)).toHaveLength(0)
  await admin.put('/api/face/settings', { data: { liveness_mode: 'flag' } })
})

test('offline, a tap saves the photo; it is recognised when back online', async ({ page, context }) => {
  await openKiosk(page)
  await context.setOffline(true)
  await page.getByRole('button', { name: 'Tap to record your attendance' }).click()
  await expect(page.getByTestId('kiosk-result')).toContainText('Saved')
  await expect(page.getByTestId('kiosk-waiting')).toContainText('1 waiting to send')

  await setFace(staff3.email)              // who the stub will see in the saved photo
  await context.setOffline(false)
  await expect(page.getByTestId('kiosk-waiting')).toHaveCount(0, { timeout: 20_000 })
  await setFace(null)
  const [p] = await serverPunches(staff3)
  expect(p.kind).toBe('sighting')
  expect(p.offline).toBe(true)
  expect(p.source).toBe('kiosk')
})

test('HR unpairs the tablet: it goes back to the pairing screen', async ({ page }) => {
  const k = (await (await admin.get('/api/kiosks')).json()).find((x) => x.name === `Gate ${tag}`)
  expect((await admin.post(`/api/kiosks/${k.id}/revoke`)).ok()).toBeTruthy()
  await page.addInitScript((t) => localStorage.setItem('kiosk_token', t), kioskToken)
  await page.goto('/kiosk')
  await expect(page.getByTestId('kiosk-pairing')).toContainText('unpaired')
})
