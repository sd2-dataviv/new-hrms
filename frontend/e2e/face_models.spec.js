// One list of face models (Devices → Face Models), one of them the default; Face Attendance shows the default.
import { test, expect, apiAs } from './fixtures.js'

const SPARE = { name: 'Spec Spare Model', url: 'http://127.0.0.1:9' }
let admin, before, settings

const servers = async () => (await admin.get('/api/devices/servers')).json()
const spare = async () => (await servers()).find((s) => s.name === SPARE.name)

test.beforeAll(async () => {
  admin = await apiAs('admin')
  // a run that was stopped half way leaves its model behind
  const left = await spare()
  if (left) {
    const other = (await servers()).find((s) => s.id !== left.id)
    if (left.is_default && other) await admin.put(`/api/devices/servers/${other.id}`, { data: { is_default: true } })
    await admin.delete(`/api/devices/servers/${left.id}`)
  }
  before = (await servers()).find((s) => s.is_default)
  settings = await (await admin.get('/api/face/settings')).json()
})
test.afterAll(async () => {
  if (before) await admin.put(`/api/devices/servers/${before.id}`, { data: { is_default: true } })
  const s = await spare()
  if (s) await admin.delete(`/api/devices/servers/${s.id}`)
  await admin.put('/api/face/settings', { data: { unknown_faces: settings.unknown_faces, photo_days: settings.photo_days } })
})

test('a second model is added, made the default and shown on Face Attendance', async ({ page, loginAs }) => {
  test.skip(!before, 'this server has no default face model')
  await loginAs('admin', '/devices?tab=servers')
  const row = page.getByTestId(`server-${before.id}`)
  await expect(row.getByTestId('model-default')).toBeVisible()

  // the same address twice is refused on the field
  await page.getByRole('button', { name: 'Add Face Model' }).click()
  await page.locator('#srv-name').fill('Spec Same Address')
  await page.locator('#srv-url').fill(before.url + '/')
  await page.getByRole('button', { name: 'Save & Test' }).click()
  await expect(page.locator('#srv-url-error')).toContainText(`already added as ${before.name}`)

  await page.locator('#srv-name').fill(SPARE.name)
  await page.locator('#srv-url').fill(SPARE.url)
  await page.getByRole('button', { name: 'Save & Test' }).click()
  await expect(page.getByTestId('model-form')).toBeHidden({ timeout: 15000 })
  const added = await spare()
  expect(added.is_default).toBe(false)

  const mine = page.getByTestId(`server-${added.id}`)
  await mine.getByRole('button', { name: 'Make Default' }).click()
  await expect(mine.getByTestId('model-default')).toBeVisible()
  await expect(row.getByTestId('model-default')).toBeHidden()

  await page.goto('/face-attendance')
  await expect(page.getByTestId('face-model')).toContainText(SPARE.name)
  await expect(page.getByTestId('face-model')).toContainText(SPARE.url)
})

test('the default model cannot be removed while another one is there', async () => {
  test.skip(!before, 'this server has no default face model')
  let s = await spare()
  if (!s) s = await (await admin.post('/api/devices/servers', { data: SPARE })).json()
  expect((await admin.put(`/api/devices/servers/${before.id}`, { data: { is_default: true } })).status()).toBe(200)
  const r = await admin.delete(`/api/devices/servers/${before.id}`)
  expect(r.status()).toBe(409)
  expect((await admin.put(`/api/devices/servers/${before.id}`, { data: { is_active: false } })).status()).toBe(422)
})

test('unknown faces and photo days are set on Face Attendance', async ({ page, loginAs }) => {
  await loginAs('admin', '/face-attendance')
  const skip = page.getByRole('radio', { name: /Skip All/ })
  await skip.click()                                                    // the radio turns once the server saved it
  await expect.poll(async () => (await (await admin.get('/api/face/settings')).json()).unknown_faces, { timeout: 30_000 }).toBe('off')
  await expect(skip).toBeChecked()
  await page.locator('#photo-days').fill('-3')
  await page.getByRole('button', { name: 'Save Days' }).click()
  await expect(page.locator('#photo-days')).toHaveAttribute('aria-invalid', 'true')
  await page.locator('#photo-days').fill('45')
  await page.getByRole('button', { name: 'Save Days' }).click()
  await expect.poll(async () => (await (await admin.get('/api/face/settings')).json()).photo_days).toBe(45)
})

test('the live view camera is picked from the model\'s cameras, not typed again', async ({ page, loginAs }) => {
  test.skip(!before, 'this server has no default face model')
  const tag = Math.random().toString(36).slice(2, 7)
  expect((await admin.put(`/api/devices/servers/${before.id}`, { data: { is_default: true } })).status()).toBe(200)
  const site = await (await admin.post('/api/locations', { data: { name: `Live Plant ${tag}`, timezone: 'Asia/Kolkata' } })).json()
  const made = await admin.post('/api/devices/cameras', { data: { name: `Live Gate ${tag}`, location_id: site.id, server_id: before.id,
    direction: 'both', url: `rtsp://admin:pass123@192.168.7.${10 + Math.floor(Math.random() * 200)}:554/Streaming/Channels/101` } })
  expect(made.status()).toBe(201)
  const cam = await made.json()
  try {
    await loginAs('admin', '/devices?tab=servers')
    await page.getByRole('button', { name: `Edit ${before.name}` }).click()
    const pick = page.locator('#srv-cam')
    await expect(pick.locator('option', { hasText: `Live Gate ${tag}` })).toHaveCount(1)
    await expect(pick).not.toHaveAttribute('placeholder')
    await pick.selectOption(String(cam.id))
    await page.getByRole('button', { name: 'Save & Test' }).click()
    await expect(page.getByTestId('model-form')).toBeHidden({ timeout: 15000 })
    await expect.poll(async () => (await servers()).find((s) => s.id === before.id).live_camera_id).toBe(cam.id)

    await page.getByRole('button', { name: `Edit ${before.name}` }).click()
    await expect(pick).toHaveValue(String(cam.id))
    await pick.selectOption('')
    await page.getByRole('button', { name: 'Save & Test' }).click()
    await expect(page.getByTestId('model-form')).toBeHidden({ timeout: 15000 })
    await expect.poll(async () => (await servers()).find((s) => s.id === before.id).live_camera_id).toBe(null)
  } finally {
    await admin.delete(`/api/devices/cameras/${cam.id}`)
    await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  }
})
