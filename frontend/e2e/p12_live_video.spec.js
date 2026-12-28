// §78 L (ADR 0020): live video from a site gateway. Group HR sets the default model's gateway and picks the mode on
// Devices → Face Models; a camera gets its stream name; Live Picture sends the browser's offer to the HRMS, which
// passes it to the gateway (the face stub plays one) and the player shows its state; with live video off a camera
// gives one picture when asked. The mode, the gateway and the camera are put back in afterAll.
import { test, expect, apiAs, FACE_STUB_URL } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const GATEWAY = process.env.E2E_GATEWAY_URL || 'http://face-stub:9000'      // the stub, as the backend reaches it
const NAME = `Live Gate ${tag}`
let admin, model, before, site, cam

test.describe.configure({ mode: 'serial' })

const liveMode = async () => (await (await admin.get('/api/face/live')).json()).mode

test.beforeAll(async () => {
  admin = await apiAs('admin')
  before = await liveMode()
  model = (await (await admin.get('/api/devices/servers')).json()).find((s) => s.is_default)
  if (!model || (model.gateway_url && model.gateway_url !== GATEWAY)) return      // a real gateway: left alone
  site = await (await admin.post('/api/locations', { data: { name: `Live Site ${tag}`, timezone: 'Asia/Kolkata' } })).json()
  const made = await admin.post('/api/devices/cameras', { data: { name: NAME, location_id: site.id, direction: 'watch',
    url: `rtsp://admin:pass123@192.168.9.${10 + Math.floor(Math.random() * 200)}:554/Streaming/Channels/101` } })
  expect(made.status()).toBe(201)
  cam = await made.json()
})

test.afterAll(async () => {
  const back = await admin.put('/api/face/live', { data: { mode: before || 'relay' } })
  expect(back.status()).toBe(200)
  expect((await back.json()).mode).toBe(before || 'relay')
  if (cam) {
    expect((await admin.put(`/api/devices/servers/${model.id}`, { data: { gateway_url: '' } })).status()).toBe(200)
    await admin.delete(`/api/devices/cameras/${cam.id}`)
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('Group HR sets the gateway (its sign-in never comes back) and picks live video from it', async ({ page, loginAs }) => {
  test.skip(!cam, 'needs the default face model without a gateway of its own')
  await loginAs('admin', '/devices?tab=servers')
  const form = page.getByTestId(`gateway-${model.id}`)
  await form.locator(`#gw-${model.id}-url`).fill('face-stub:9000')
  await form.getByRole('button', { name: `Save the video gateway of ${model.name}` }).click()
  await expect(form.locator(`#gw-${model.id}-url`)).toHaveAttribute('aria-invalid', 'true')
  await form.locator(`#gw-${model.id}-url`).fill(GATEWAY)
  await form.locator(`#gw-${model.id}-secret`).fill(`hrms:e2e-${tag}`)
  const put = page.waitForResponse((r) => r.url().endsWith(`/api/devices/servers/${model.id}`) && r.request().method() === 'PUT')
  await form.getByRole('button', { name: `Save the video gateway of ${model.name}` }).click()
  const saved = await put
  expect(saved.status()).toBe(200)
  const body = await saved.json()
  expect(body.gateway_url).toBe(GATEWAY)
  expect(body.gateway_secret_set).toBe(true)
  expect(JSON.stringify(body)).not.toContain(`e2e-${tag}`)
  await expect(page.getByTestId(`gateway-secret-set-${model.id}`)).toBeVisible()
  const listed = await (await admin.get('/api/devices/servers')).text()
  expect(listed).not.toContain(`e2e-${tag}`)

  const card = page.getByTestId('live-video')
  await card.getByTestId('live-mode-gateway').check()
  await expect.poll(liveMode).toBe('gateway')
  await expect(card.getByTestId('live-mode-gateway')).toBeChecked()
  await expect(page.getByTestId('live-no-gateway')).toHaveCount(0)
})

test('a camera gets its stream name; Live Picture asks the HRMS, the gateway answers, no picture is polled', async ({ page, loginAs }) => {
  test.skip(!cam, 'needs the default face model without a gateway of its own')
  await loginAs('admin', '/devices')
  const card = page.getByTestId(`camera-${cam.id}`)
  await card.getByRole('button', { name: `Edit ${NAME}` }).click()
  const m = page.getByTestId('camera-modal')
  await m.locator('#cam-live-path').fill('../gate')
  await m.getByRole('button', { name: 'Save' }).click()
  await expect(m.locator('#cam-live-path')).toHaveAttribute('aria-invalid', 'true')
  await m.locator('#cam-live-path').fill(`e2e-${tag}`)
  await m.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`${NAME} saved`)).toBeVisible()
  await expect.poll(async () => (await (await admin.get('/api/devices/cameras')).json()).find((c) => c.id === cam.id).live_path).toBe(`e2e-${tag}`)

  let pictures = 0
  page.on('request', (q) => { if (q.url().includes(`/api/devices/cameras/${cam.id}/snapshot`)) pictures += 1 })
  const asked = page.waitForResponse((r) => r.url().endsWith(`/api/face/live/${cam.id}/whep`) && r.request().method() === 'POST')
  await card.getByRole('button', { name: 'Live Picture' }).click()
  const r = await asked
  expect(r.status()).toBe(201)
  expect(r.request().headers()['content-type']).toContain('application/sdp')
  expect(r.request().postData()).toMatch(/^v=0/)
  expect(r.headers()['content-type']).toContain('application/sdp')
  expect(r.headers()['x-live-session']).toBeTruthy()
  const player = card.getByTestId(`live-player-${cam.id}`)
  await expect(player).toHaveAttribute('data-state', /^(connecting|playing|failed)$/)
  // the stub's fixed answer carries no video: the player ends with its reason and a Retry
  await expect(player.getByRole('button', { name: 'Retry' })).toBeVisible({ timeout: 25_000 })
  const calls = await (await fetch(`${FACE_STUB_URL}/stub/whep`)).json()
  expect(calls.some((c) => c.method === 'POST' && c.stream === `e2e-${tag}` && c.auth === 'Basic' && c.user === 'hrms')).toBeTruthy()
  await expect.poll(async () => (await (await fetch(`${FACE_STUB_URL}/stub/whep`)).json())
    .some((c) => c.method === 'DELETE' && c.stream === `e2e-${tag}`)).toBeTruthy()            // hung up
  expect(pictures).toBe(0)

  await page.goto('/face-attendance')
  await expect(page.getByText("straight from the site's video gateway")).toBeVisible()
  await expect(page.getByText('Recent Punches')).toHaveCount(0)                                 // not the relay
})

test('with live video off, a camera gives one picture when asked', async ({ page, loginAs }) => {
  test.skip(!cam, 'needs the default face model without a gateway of its own')
  await loginAs('admin', '/devices?tab=servers')
  await page.getByTestId('live-video').getByTestId('live-mode-off').check()
  await expect.poll(liveMode).toBe('off')
  await page.goto('/devices')
  const card = page.getByTestId(`camera-${cam.id}`)
  await expect(card.getByRole('button', { name: `Big view of ${NAME}` })).toHaveCount(0)
  await card.getByRole('button', { name: 'Picture', exact: true }).click()
  const pic = card.getByTestId(`camera-picture-${cam.id}`)
  const shot = page.waitForResponse((r) => r.url().endsWith(`/api/devices/cameras/${cam.id}/snapshot`))
  await pic.getByRole('button', { name: 'Take Picture' }).click()
  expect((await shot).status()).toBe(200)
  await expect(pic.getByRole('img', { name: 'Camera picture' })).toBeVisible()
  await expect(pic.getByRole('button', { name: 'Take Again' })).toBeVisible()
  await page.goto('/face-attendance')
  await expect(page.getByTestId('live-off')).toBeVisible()
})
