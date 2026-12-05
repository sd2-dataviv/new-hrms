// 2026-11-24: live check-in / check-out alerts and the daily Camera log. HR has the app open; a camera
// (the stub model's webhook) sees a worker at the entry, then at the exit: two toasts appear, and the
// Camera log shows how often each camera saw them. Own site, people and cameras, retired afterwards.
import { test, expect, apiAs, API_URL, FACE_STUB_URL } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const SECRET = process.env.E2E_WEBHOOK_SECRET || 'e2e-webhook-secret'
let admin, site, worker
const cams = {}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  site = await (await admin.post('/api/locations', { data: { name: `Live Plant ${tag}`, timezone: 'Asia/Kolkata' } })).json()
  worker = await (await admin.post('/api/employees', { data: { name: `Sahil ${tag}`, email: `sahil.${tag}@company.com`,
    password: 'Welcome@123', role: 'employee', designation: 'Operator', location_id: site.id } })).json()
  for (const [direction, name, ch] of [['entry', `In ${tag}`, 101], ['exit', `Out ${tag}`, 201]]) {
    const r = await admin.post('/api/devices/cameras', { data: { name, location_id: site.id, direction,
      url: `rtsp://admin:pass123@192.168.50.${ch % 250}:554/Streaming/Channels/${ch}` } })
    expect(r.status(), await r.text()).toBe(201)
    cams[direction] = await r.json()
  }
})

test.afterAll(async () => {
  for (const c of Object.values(cams)) await admin.delete(`/api/devices/cameras/${c.id}`)
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

const detect = (direction) => fetch(`${API_URL}/api/attendance/detected`, {
  method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Webhook-Secret': SECRET },
  body: JSON.stringify({ email: worker.email, camera_id: cams[direction].model_camera_id }),
}).then((r) => r.json())

test('HR sees "checked in" and "checked out" as the cameras see someone', async ({ page, loginAs }) => {
  await loginAs('admin', '/attendance')
  await expect(page.getByTestId('live-punch-toggle')).toHaveAttribute('aria-pressed', 'true')
  await page.waitForResponse((r) => r.url().includes('/api/attendance/live') && r.ok())   // the starting point
  expect((await detect('entry')).punch).toBe('check_in')
  const inToast = page.getByTestId('live-punch-toast').filter({ hasText: `Sahil ${tag}` })
  await expect(inToast.filter({ hasText: 'checked in' })).toBeVisible({ timeout: 25_000 })
  await expect(inToast.filter({ hasText: `In ${tag}` })).toBeVisible()
  expect((await detect('exit')).punch).toBe('check_out')
  await expect(inToast.filter({ hasText: 'checked out' })).toBeVisible({ timeout: 25_000 })
})

test('alerts can be turned off in the header', async ({ page, loginAs }) => {
  await loginAs('admin', '/attendance')
  const toggle = page.getByTestId('live-punch-toggle')
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-pressed', 'false')
  await toggle.click()                                                   // back on for the next tests
  await expect(toggle).toHaveAttribute('aria-pressed', 'true')
})

test('the Camera log shows how often each camera saw them', async ({ page, loginAs }) => {
  await loginAs('admin', '/attendance')
  await page.getByTestId('camera-log-link').click()
  await expect(page).toHaveURL(/\/camera-log$/)
  const row = page.getByTestId(`camera-log-row-${worker.id}`)
  await expect(row).toContainText(`Sahil ${tag}`)
  await expect(row).toContainText(`In ${tag} ×1`)
  await expect(row).toContainText(`Out ${tag} ×1`)
  await row.click()
  const list = page.getByTestId(`camera-log-sightings-${worker.id}`)
  await expect(list.locator('li')).toHaveCount(2)
  await expect(list).toContainText('Check-in')
  await expect(list).toContainText('Check-out')
  await page.getByLabel('Device').selectOption({ label: `Out ${tag}` })
  await expect(row).toContainText(`Out ${tag} ×1`)
  await expect(row).not.toContainText(`In ${tag} ×1`)
})

test('the live link: the model sends an identification, the HRMS punches at once', async ({ page, loginAs }) => {
  // 2026-11-24: the HRMS keeps a WebSocket open on the model's /ws/detections (the stub here)
  const ansh = await (await admin.post('/api/employees', { data: { name: `Ansh ${tag}`, email: `ansh.${tag}@company.com`,
    password: 'Welcome@123', role: 'employee', designation: 'Operator', location_id: site.id } })).json()
  try {
    await expect.poll(async () => (await (await admin.get('/api/face/link')).json()).links?.[0]?.state,
      { timeout: 60_000, intervals: [2_000] }).toBe('connected')
    await loginAs('admin', '/face-attendance')
    await expect(page.getByTestId('model-link')).toContainText('connected')
    await page.goto('/attendance')
    await page.waitForResponse((r) => r.url().includes('/api/attendance/live') && r.ok())
    const sent = await fetch(`${FACE_STUB_URL}/stub/detect`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: ansh.email, name: ansh.name, camera_id: cams.entry.model_camera_id, camera_name: 'Platform camera 3' }) })
      .then((r) => r.json())
    expect(sent.connected).toBeGreaterThan(0)
    await expect(page.getByTestId('live-punch-toast').filter({ hasText: `Ansh ${tag}` }).filter({ hasText: 'checked in' }).filter({ hasText: `In ${tag}` }))
      .toBeVisible({ timeout: 25_000 })
    const day = await (await admin.get('/api/attendance/camera-log', { params: { employee_id: ansh.id } })).json()
    expect(day.rows[0].check_in.device.name).toBe(`In ${tag}`)
  } finally {
    await admin.put(`/api/employees/${ansh.id}`, { data: { is_active: false } })
  }
})
