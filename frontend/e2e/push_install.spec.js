// 34 E1: the "Install the app" page; the phone notifications card on My profile, turned on with the browser's
// permission (the device is saved on the server) and a test sent; the last payslip read offline as a saved copy.
// Own worker with one final payslip, retired after.
import crypto from 'node:crypto'
import { test, expect, apiAs, apiLogin } from './fixtures.js'
import app from '../src/i18n/messages/app.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
let admin, worker, creds

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  creds = { email: `e2e34.push.${Date.now() % 1e8}@company.com`, password: 'Welcome@123' }
  const w = await admin.post('/api/employees', { data: { name: `${TAG} Pusher`, ...creds, role: 'employee', designation: 'Operator',
    monthly_salary: 21000, join_date: '2024-01-01' } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
  for (const d of ['2025-06-02', '2025-06-03']) {
    await admin.post('/api/attendance/log', { data: { employee_id: worker.id, date: d, login_time: `${d}T09:00:00`, logout_time: `${d}T18:00:00` } })
  }
  const rec = await admin.post(`/api/payroll/compute/${worker.id}/6/2025`, { data: {} })
  expect(rec.ok(), await rec.text()).toBeTruthy()
  expect((await admin.post('/api/payroll/finalise', { data: { record_ids: [(await rec.json()).id] } })).ok()).toBeTruthy()
})

test.afterAll(async () => {
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  await admin.dispose()
})

async function signedIn(browser, opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, ...opts })
  const page = await ctx.newPage()
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  return { ctx, page }
}

test('the install page shows the steps for each kind of phone', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser)
  await page.goto('/install-app')
  await expect(page.getByTestId('install-app-page')).toBeVisible()
  await expect(page.getByRole('heading', { name: app.en['app.install.title'] })).toBeVisible()
  for (const k of ['android', 'iphone', 'desktop']) {
    const box = page.getByTestId(`install-steps-${k}`)
    await expect(box).toBeVisible()
    expect(await box.locator('li').count()).toBeGreaterThan(1)
  }
  await expect(page.getByTestId('push-card')).toBeVisible()
  await ctx.close()
})

// a device as a phone's browser would send it (the test browser itself refuses push: see below)
function fakeDevice() {
  const { publicKey } = crypto.generateKeyPairSync('ec', { namedCurve: 'prime256v1' })
  const jwk = publicKey.export({ format: 'jwk' })
  const raw = Buffer.concat([Buffer.from([4]), Buffer.from(jwk.x, 'base64url'), Buffer.from(jwk.y, 'base64url')])
  return { endpoint: `https://fcm.googleapis.com/fcm/send/e2e34-${Date.now()}`,
    keys: { p256dh: raw.toString('base64url'), auth: crypto.randomBytes(16).toString('base64url') } }
}

test('My profile: phone notifications are turned on, the device is saved and a test is sent', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser, { permissions: ['notifications'] })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/my-profile')
  const card = page.getByTestId('push-card')
  await expect(card).toBeVisible()
  await expect(card.getByTestId('push-state')).toHaveText(app.en['app.push.off'])
  await expect(card.getByTestId('push-install-link')).toHaveAttribute('href', '/install-app')
  await page.waitForFunction(async () => !!(await navigator.serviceWorker.ready), null, { timeout: 20_000 })
  await card.getByTestId('push-turn-on').click()
  const ok = page.getByText(app.en['app.push.turned_on'])
  const failed = page.getByText(app.en['app.push.failed'])
  await expect(ok.or(failed).first()).toBeVisible({ timeout: 30_000 })
  const me = await apiAs(creds)
  if (await ok.isVisible()) {
    expect((await (await me.get('/api/push/me')).json()).devices.length).toBe(1)
    await expect(card.getByTestId('push-state')).toContainText(app.en['app.push.on'])
    await card.getByTestId('push-test').click()
    await expect(page.getByText(app.en['app.push.test_sent'])).toBeVisible()
  } else {
    // headless Chromium answers "Registration failed - permission denied" to pushManager.subscribe: the card says
    // so plainly, and the server side is checked with the device a phone would send
    test.info().annotations.push({ type: 'note', description: 'the test browser refuses push subscriptions; server checked through the API' })
    expect((await me.post('/api/push/test')).status()).toBe(409)                // nothing to send to yet
    const sub = await me.post('/api/push/subscribe', { data: fakeDevice() })
    expect(sub.ok(), await sub.text()).toBeTruthy()
    const push = await sub.json()
    expect(push.enabled).toBeTruthy()
    expect(push.devices.length).toBe(1)
    await page.reload()
    await expect(card.getByTestId('push-state')).toContainText('1')                // the saved device is counted
    const sent = await me.post('/api/push/test')
    expect(sent.status(), await sent.text()).toBe(200)
    expect((await sent.json()).ok).toBeTruthy()
  }
  const off = await me.put('/api/push/me', { data: { enabled: false } })
  expect((await off.json()).enabled).toBeFalsy()
  await me.dispose()
  expect(errors).toEqual([])
  await ctx.close()
})

test('offline, My payslips shows the saved copy', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser)
  await page.goto('/payroll')
  await expect(page.getByTestId('my-payslips')).toBeVisible()
  // the service worker must control the page before it can serve the app offline
  await page.waitForFunction(async () => !!(await navigator.serviceWorker.ready), null, { timeout: 20_000 })
  if (!(await page.evaluate(() => !!navigator.serviceWorker.controller))) await page.reload()
  await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller), { timeout: 15_000 }).toBeTruthy()
  await expect(page.getByTestId('my-payslips')).toBeVisible()
  await ctx.setOffline(true)
  await page.reload()
  await expect(page.getByTestId('my-payslips-saved-copy')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId('my-payslips-saved-copy')).toContainText("You're offline")
  await expect(page.getByTestId('my-payslips')).toContainText(/2025/)
  await ctx.setOffline(false)
  await ctx.close()
})
