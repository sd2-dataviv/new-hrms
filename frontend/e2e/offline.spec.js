// Phase 4 A: punching without a connection. The punch waits on the phone and
// is sent when the connection is back; one the server refuses is kept with its
// reason. Its own site and employee, retired afterwards.
import { test, expect, apiAs, setFace } from './fixtures.js'

const SITE = { latitude: 17.4474, longitude: 78.3762 }
const FAR = { latitude: 17.46, longitude: 78.3762, accuracy: 15 }
const tag = Math.random().toString(36).slice(2, 7)

let admin, site, worker, creds, me

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const s = await admin.post('/api/locations', { data: {
    name: `QA Offline ${tag}`, timezone: 'Asia/Kolkata', ...SITE, radius_m: 200,
    geofence_mode: 'strict', geofence_applies_to: 'in' } })
  expect(s.status(), await s.text()).toBe(201)
  site = await s.json()
  creds = { email: `offline.${tag}@company.com`, password: 'Welcome@123' }
  const w = await admin.post('/api/employees', { data: {
    name: `Offline Worker ${tag}`, ...creds, role: 'employee', designation: 'Field staff', location_id: site.id } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
  me = await apiAs(creds)
})

test.afterAll(async () => {
  await me?.dispose()
  if (worker && (await admin.delete(`/api/employees/${worker.id}`)).status() !== 204) {
    await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

async function openPunch(page, loginAs, where = { ...SITE, accuracy: 10 }) {
  await page.context().setGeolocation(where)
  await setFace(creds.email)
  await loginAs(creds, '/punch')
  await expect(page.getByTestId('punch-state')).toBeVisible()
}

const button = (page, name) => page.getByRole('button', { name, exact: true })
const serverPunches = async () => (await (await me.get('/api/attendance/punch-state')).json()).punches

test('a punch taken offline waits on the phone and is sent when back online', async ({ page, context, loginAs }) => {
  await openPunch(page, loginAs)
  await expect(page.getByTestId('punch-state')).toHaveText('You are punched out')

  await context.setOffline(true)
  await expect(page.getByTestId('offline-banner')).toBeVisible()
  await button(page, 'Punch in').click()
  await expect(page.getByText(/Punch in at \d\d:\d\d saved on this phone/)).toBeVisible()
  await expect(page.getByTestId('punch-state')).toContainText('You are punched in since')
  await expect(page.getByTestId('punch-waiting')).toContainText('Waiting to send')
  await expect(button(page, 'Start break')).toBeVisible()           // the next punch can be taken offline too
  expect(await serverPunches()).toHaveLength(0)

  await context.setOffline(false)
  await expect(page.getByText('Your offline punch was sent')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('punch-waiting')).toHaveCount(0)
  await expect(page.getByTestId('punch-timeline')).toContainText('sent later')
  const [p] = await serverPunches()
  expect(p.kind).toBe('in')
  expect(p.offline).toBe(true)
})

test('one the server refuses is kept with the reason, and can be discarded', async ({ page, context, loginAs }) => {
  await openPunch(page, loginAs, FAR)
  await context.setOffline(true)
  await button(page, 'Punch out').click()                          // punch out isn't fenced here: it fits and is sent
  await expect(page.getByText(/Punch out at \d\d:\d\d saved on this phone/)).toBeVisible()
  await button(page, 'Punch in').click()                           // punch in is: refused from 1.4 km away
  await expect(page.getByTestId('punch-waiting')).toHaveCount(2)

  await context.setOffline(false)
  const failed = page.getByTestId('punch-failed')
  await expect(failed).toContainText("Couldn't send", { timeout: 20_000 })
  await expect(failed).toContainText(`from QA Offline ${tag}`)
  await expect(failed.getByRole('link', { name: 'Request a correction' })).toHaveAttribute('href', /\/attendance\?date=\d{4}-\d\d-\d\d&correct=1/)
  expect((await serverPunches()).map((p) => p.kind)).toEqual(['in', 'out'])

  await failed.getByRole('button', { name: 'Discard' }).click()
  await expect(page.getByTestId('punch-failed')).toHaveCount(0)
})

test('the correction link opens the request for that day', async ({ page, loginAs }) => {
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })
  await loginAs(creds, `/attendance?date=${today}&correct=1`)
  await expect(page.locator('#corr-reason')).toBeVisible()
})
