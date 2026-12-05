// Phase 7 A: Devices. HR adds an entry camera; a detection punches in with the
// camera's name and the face picture; the camera goes offline (alert, banner);
// an unknown face is linked; a biometric machine waits, then is turned on.
// Own site and people, retired afterwards.
import { test, expect, apiAs, API_URL, FACE_STUB_URL } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const SECRET = process.env.E2E_WEBHOOK_SECRET || 'e2e-webhook-secret'
const JPEG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(120, 48)]).toString('base64')
let admin, site, worker, cam

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  site = await (await admin.post('/api/locations', { data: { name: `QA Plant ${tag}`, timezone: 'Asia/Kolkata' } })).json()
  worker = await (await admin.post('/api/employees', { data: { name: `Imran ${tag}`, email: `imran.${tag}@company.com`,
    password: 'Welcome@123', role: 'employee', designation: 'Operator', location_id: site.id } })).json()
})

test.afterAll(async () => {
  if (cam) await admin.delete(`/api/devices/cameras/${cam.id}`)
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

const detect = (email, photo) => fetch(`${API_URL}/api/attendance/detected`, {
  method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Webhook-Secret': SECRET },
  body: JSON.stringify({ email, camera_id: cam.model_camera_id, photo }),
}).then((r) => r.json())

test('HR adds an entry camera; a detection punches in with its name and picture', async ({ page, loginAs }) => {
  await loginAs('admin', '/devices')
  await page.getByRole('button', { name: 'Add camera' }).click()
  const m = page.getByTestId('camera-modal')
  await m.locator('#cam-name').fill(`Gate ${tag}`)
  await m.locator('#cam-site').selectOption(String(site.id))
  await m.locator('#cam-dir').selectOption('entry')
  await m.locator('#cam-url').fill('rtsp://admin:pass123@192.168.1.20:554/Streaming/Channels/101')
  await m.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`Gate ${tag} saved`)).toBeVisible()
  cam = (await (await admin.get('/api/devices/cameras')).json()).find((c) => c.name === `Gate ${tag}`)
  const card = page.getByTestId(`camera-${cam.id}`)
  await expect(card).toContainText('Entry (check-in)')
  await expect(card).toContainText('Connected')            // roadmap 25: a running camera's badge

  const r = await detect(worker.email, JPEG)
  expect(r.punch).toBe('check_in')
  await page.goto(`/attendance?date=${r.date}`)
  await page.getByTestId(`punches-${worker.id}`).click()
  await expect(page.getByText(`CCTV · Gate ${tag}`).first()).toBeVisible()
  await page.getByRole('button', { name: 'Face picture' }).first().click()
  await expect(page.getByAltText('Face at the punch')).toBeVisible()
})

test('the camera goes offline: counted, and shown on Attendance', async ({ page, loginAs }) => {
  const old = new Date(Date.now() - 30 * 60000).toISOString()
  await fetch(`${FACE_STUB_URL}/stub/cameras/${cam.model_camera_id}`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ state: 'error', error: "Can't connect", last_frame_at: old }) })
  await loginAs('admin', '/devices')
  await page.getByRole('button', { name: 'Check now' }).click()
  await expect(page.getByText(/Checked \d+ camera\(s\): [1-9]\d* offline/)).toBeVisible()
  await expect(page.getByTestId(`camera-${cam.id}`)).toContainText('Offline since')
  await page.goto('/attendance')
  await expect(page.getByTestId('device-outages')).toContainText(`Gate ${tag}`)
  await fetch(`${FACE_STUB_URL}/stub/cameras/${cam.model_camera_id}`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ state: 'running', error: null, last_frame_at: 'now' }) })
  await admin.post('/api/devices/check')
})

test('an unknown face waits on Not matched and is linked', async ({ page, loginAs }) => {
  const email = `visitor.${tag}@contractor-co.com`
  const r = await detect(email, JPEG)
  expect(r.recorded).toBe(false)
  await loginAs('admin', '/devices?tab=unmatched')
  const list = page.getByTestId('unmatched-list')
  await expect(list).toContainText(email)
  await list.getByLabel(`Employee for ${email}`).selectOption(String(worker.id))
  await list.getByRole('button', { name: 'Link' }).first().click()
  await expect(page.getByText(/Linked: \d+ punch\(es\) recorded/)).toBeVisible()
})

test('a biometric machine waits, then HR turns it on', async ({ page, loginAs }) => {
  const sn = `ZK${tag}`.toUpperCase()
  await fetch(`${API_URL}/iclock/cdata?SN=${sn}&options=all`)
  await loginAs('admin', '/devices?tab=biometric')
  const row = page.getByTestId(`machine-${sn}`)
  await expect(row).toContainText('Waiting')
  await row.getByLabel(`Site of ${sn}`).selectOption(String(site.id))
  await row.getByLabel(`Direction of ${sn}`).selectOption('entry')
  await row.getByRole('button', { name: `Turn on ${sn}` }).click()
  await expect(page.getByText(`Machine ${sn} saved`)).toBeVisible()
  await expect(row).toContainText('Online')
  const m = (await (await admin.get('/api/devices/biometric')).json()).find((x) => x.serial === sn)
  await admin.put(`/api/devices/biometric/${m.id}`, { data: { is_active: false } })
})
