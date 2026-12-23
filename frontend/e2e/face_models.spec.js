// One list of face models, one of them the default; Face Attendance shows the default. 57: the system admin sets them
// (System Console → Settings; its screen is scripted here, its API used on the stack); HR sees them read-only on
// Devices → Face Models and picks each model's live view camera.
import { test, expect, apiAs, canBeRoot, rootApi, rootOff } from './fixtures.js'
import { mockConsole, problem } from './sysConsole.js'

const SPARE = { name: 'Spec Spare Model', url: 'http://127.0.0.1:9' }
const FACE = '/api/system/settings/face-servers'
let admin, root, before, settings

const servers = async () => (await admin.get('/api/devices/servers')).json()
const spare = async () => (await servers()).find((s) => s.name === SPARE.name)

test.beforeAll(async () => {
  admin = await apiAs('admin')
  if (canBeRoot()) {
    root = await rootApi()
    // a run that was stopped half way leaves its model behind
    const left = await spare()
    if (left) {
      const other = (await servers()).find((s) => s.id !== left.id)
      if (left.is_default && other) await root.put(`${FACE}/${other.id}`, { data: { is_default: true } })
      await root.delete(`${FACE}/${left.id}`)
    }
  }
  before = (await servers()).find((s) => s.is_default)
  settings = await (await admin.get('/api/face/settings')).json()
})
test.afterAll(async () => {
  if (root) {
    if (before) await root.put(`${FACE}/${before.id}`, { data: { is_default: true } })
    const s = await spare()
    if (s) await root.delete(`${FACE}/${s.id}`)
    await root.dispose()
    rootOff()
  }
  await admin.put('/api/face/settings', { data: { unknown_faces: settings.unknown_faces, photo_days: settings.photo_days } })
  await admin.dispose()
})

test('HR sees the models read-only, and the API refuses HR any change to them', async ({ page, loginAs }) => {
  await loginAs('admin', '/devices?tab=servers')
  await expect(page.getByTestId('face-managed')).toContainText('System Console')
  await expect(page.getByRole('button', { name: 'Add Face Model' })).toHaveCount(0)
  await expect(page.locator('#srv-url, #srv-key')).toHaveCount(0)
  if (before) await expect(page.getByTestId(`server-${before.id}`).getByTestId('model-default')).toBeVisible()

  const asked = [admin.post('/api/devices/servers', { data: SPARE })]
  if (before) {
    asked.push(admin.put(`/api/devices/servers/${before.id}`, { data: { url: 'http://127.0.0.1:8' } }),
      admin.put(`/api/devices/servers/${before.id}`, { data: { is_default: true } }),
      admin.post(`/api/devices/servers/${before.id}/secret`), admin.delete(`/api/devices/servers/${before.id}`))
  }
  for (const r of await Promise.all(asked)) {
    expect(r.status(), r.url()).toBe(403)
    expect((await r.json()).code).toBe('root_only')
  }
  // HR's view has no address, key hint or secret
  for (const s of await servers()) for (const k of ['url', 'api_key_hint', 'webhook_secret']) expect(s).not.toHaveProperty(k)
})

test('the root adds a second model and makes it the default; HR and Face Attendance show it', async ({ page, loginAs }) => {
  test.skip(!before || !root, 'needs a default face model and the system root')
  const def = (await (await root.get(FACE)).json()).find((s) => s.id === before.id)
  const same = await root.post(FACE, { data: { name: 'Spec Same Address', url: `${def.url}/` } })
  expect(same.status()).toBe(422)
  expect(JSON.stringify(await same.json())).toContain(`already added as ${before.name}`)

  const r = await root.post(FACE, { data: SPARE })
  expect(r.status()).toBe(201)
  const added = await r.json()
  expect(added.is_default).toBe(false)
  expect(added.webhook_secret).toBeTruthy()                      // shown this once
  expect((await (await root.get(FACE)).json()).find((s) => s.id === added.id)).not.toHaveProperty('webhook_secret')
  expect((await root.put(`${FACE}/${added.id}`, { data: { is_default: true } })).status()).toBe(200)

  await loginAs('admin', '/devices?tab=servers')
  await expect(page.getByTestId(`server-${added.id}`).getByTestId('model-default')).toBeVisible()
  await expect(page.getByTestId(`server-${before.id}`).getByTestId('model-default')).toHaveCount(0)
  await page.goto('/face-attendance')
  await expect(page.getByTestId('face-model')).toContainText(SPARE.name)
})

test('the default model cannot be removed or turned off while another one is there', async () => {
  test.skip(!before || !root, 'needs a default face model and the system root')
  if (!(await spare())) expect((await root.post(FACE, { data: SPARE })).status()).toBe(201)
  expect((await root.put(`${FACE}/${before.id}`, { data: { is_default: true } })).status()).toBe(200)
  expect((await root.delete(`${FACE}/${before.id}`)).status()).toBe(409)
  expect((await root.put(`${FACE}/${before.id}`, { data: { is_active: false } })).status()).toBe(422)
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

test('HR picks the live view camera from the model\'s cameras, not typed again', async ({ page, loginAs }) => {
  test.skip(!before, 'this server has no default face model')
  const tag = Math.random().toString(36).slice(2, 7)
  const site = await (await admin.post('/api/locations', { data: { name: `Live Plant ${tag}`, timezone: 'Asia/Kolkata' } })).json()
  const made = await admin.post('/api/devices/cameras', { data: { name: `Live Gate ${tag}`, location_id: site.id, server_id: before.id,
    direction: 'both', url: `rtsp://admin:pass123@192.168.7.${10 + Math.floor(Math.random() * 200)}:554/Streaming/Channels/101` } })
  expect(made.status()).toBe(201)
  const cam = await made.json()
  try {
    await loginAs('admin', '/devices?tab=servers')
    const pick = page.locator(`#srv-cam-${before.id}`)
    const saveBtn = page.getByRole('button', { name: `Save the live view camera of ${before.name}` })
    await expect(pick.locator('option', { hasText: `Live Gate ${tag}` })).toHaveCount(1)
    await pick.selectOption(String(cam.id))
    const put = page.waitForResponse((r) => r.url().endsWith(`/api/devices/servers/${before.id}`) && r.request().method() === 'PUT')
    await saveBtn.click()
    expect((await put).request().postDataJSON()).toEqual({ live_camera_id: cam.id })
    await expect.poll(async () => (await servers()).find((s) => s.id === before.id).live_camera_id).toBe(cam.id)
    await expect(saveBtn).toBeDisabled()

    await pick.selectOption('')
    await saveBtn.click()
    await expect.poll(async () => (await servers()).find((s) => s.id === before.id).live_camera_id).toBe(null)
  } finally {
    await admin.delete(`/api/devices/cameras/${cam.id}`)
    await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  }
})

// ── the console's screen, scripted (e2e/sysConsole.js)

test('System Console: a model is added with its secret shown once, its key removed, made the default; a refused removal says why', async ({ page }) => {
  const s = await mockConsole(page)
  await page.goto('/system?tab=settings&card=face')
  await page.getByTestId('set-face-add').click()
  const dlg = page.getByTestId('set-face-dialog')
  await expect(dlg.getByTestId('srv-default')).not.toBeChecked()

  await dlg.locator('#srv-name').fill('Plant Model')
  await dlg.locator('#srv-url').fill('face.plant.local')
  await dlg.getByTestId('srv-save').click()
  await expect(dlg.locator('#srv-url-error')).toHaveText('The address starts with http:// or https://')
  expect(s.last('POST', '/settings/face-servers')).toBeFalsy()

  // the server's words on the field
  s.reply['POST /settings/face-servers'] = problem(422, 'validation_error', [{ loc: ['body', 'url'], msg: 'This model is already added as Central Model', type: 'value_error' }])
  await dlg.locator('#srv-url').fill('http://face-1.example.com:8000/')
  await dlg.getByTestId('srv-save').click()
  await expect(dlg.locator('#srv-url-error')).toHaveText('This model is already added as Central Model')
  await expect(dlg.locator('#srv-url')).toBeFocused()
  delete s.reply['POST /settings/face-servers']

  await dlg.locator('#srv-url').fill('http://face-plant.example.com:8000')
  await dlg.getByTestId('srv-key').fill('plant-key-7777')
  await dlg.getByTestId('srv-site-21').check()
  await dlg.getByTestId('srv-save').click()
  const shown = page.getByTestId('set-face-secret')
  await expect(shown.getByTestId('set-face-secret-value')).toHaveText('whsec-added-once-5f3a9c')
  expect(s.last('POST', '/settings/face-servers').body).toEqual({ name: 'Plant Model', url: 'http://face-plant.example.com:8000', location_ids: [21],
    aie_project_id: '', api_key: 'plant-key-7777', is_default: false })
  await shown.getByRole('button', { name: 'Done' }).click()
  await expect(shown).toHaveCount(0)
  const row = page.getByTestId('set-face-3')
  await expect(row).toContainText('Dubai Yard (Shreeji UAE)')
  await expect(row.getByTestId('set-face-3-key')).toHaveText('Saved (…7777)')

  // edit: the saved key is removed, nothing else sent changed
  await row.getByRole('button', { name: 'Edit Plant Model' }).click()
  await expect(dlg.getByTestId('srv-key-state')).toHaveText('Saved (…7777)')
  await expect(dlg.getByTestId('srv-key')).toHaveValue('')
  await dlg.getByTestId('srv-key-clear').click()
  await expect(dlg.getByTestId('srv-key-state')).toHaveText('Removed when you save')
  await dlg.getByTestId('srv-save').click()
  await expect(dlg).toHaveCount(0)
  expect(s.last('PUT', '/settings/face-servers/3').body).toEqual({ name: 'Plant Model', url: 'http://face-plant.example.com:8000', location_ids: [21],
    aie_project_id: '', api_key: '' })
  await expect(row.getByTestId('set-face-3-key')).toHaveText('Not set')

  await row.getByRole('button', { name: 'Make Plant Model the default' }).click()
  await expect(row.getByTestId('model-default')).toBeVisible()
  await expect(page.getByTestId('set-face-1').getByTestId('model-default')).toHaveCount(0)
  expect(s.last('PUT', '/settings/face-servers/3').body).toEqual({ is_default: true })

  // a refused removal: the server's words stay in the dialog
  s.reply['DELETE /settings/face-servers/1'] = problem(409, 'conflict', "Move or remove this model's cameras first")
  await page.getByTestId('set-face-remove-1').click()
  const ask = page.getByTestId('set-face-confirm')
  await expect(ask).toContainText('leaves every company')
  await ask.getByTestId('set-face-confirm-ok').click()
  await expect(ask.getByTestId('set-face-confirm-error')).toContainText("Move or remove this model's cameras first")
  delete s.reply['DELETE /settings/face-servers/1']
  await ask.getByTestId('set-face-confirm-ok').click()
  await expect(page.getByTestId('set-face-1')).toHaveCount(0)
  await expect(page.getByTestId('set-face-confirm')).toHaveCount(0)
})
