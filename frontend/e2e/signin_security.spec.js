// Phase 17 A smoke: an HR user sets up two-step sign-in on Sign-in security and signs in again
// with a code from the app (computed here: RFC 6238 with node:crypto); 5 wrong passwords lock an
// employee for 15 minutes; a worker without MFA signs in as before; the sessions list signs one out.
import crypto from 'node:crypto'
import { request } from '@playwright/test'
import { test, expect, apiAs, API_URL } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PASSWORD = 'Welcome@123'
let admin, hr, worker, locky

/** base32 secret -> the 6-digit code at unix time `at` (seconds), as an authenticator app shows it */
function totp(secret, at = Date.now() / 1000) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  let bits = ''
  for (const ch of secret.replace(/[\s=]/g, '').toUpperCase()) bits += alphabet.indexOf(ch).toString(2).padStart(5, '0')
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)))
  const counter = Buffer.alloc(8)
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 30)))
  const mac = crypto.createHmac('sha1', key).update(counter).digest()
  const offset = mac[mac.length - 1] & 0x0f
  return String((mac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, '0')
}

async function person(kind, role) {
  const creds = { email: `sec.${kind}.${TAG}@company.com`, password: PASSWORD }
  const r = await admin.post('/api/employees', { data: { name: `Sec ${kind} ${TAG}`, ...creds, role, designation: role === 'admin' ? 'HR Executive' : 'Fitter' } })
  expect(r.ok(), await r.text()).toBeTruthy()
  return { ...creds, id: (await r.json()).id }
}

async function rawLogin(creds, extra = {}) {
  const ctx = await request.newContext({ baseURL: API_URL })
  const r = await ctx.post('/api/auth/login', { data: { email: creds.email, password: creds.password, ...extra } })
  const out = { status: r.status(), body: await r.json().catch(() => ({})), wait: Number(r.headers()['retry-after']) || 0 }
  await ctx.dispose()
  return out
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  expect(totp('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ', 59)).toBe('287082')        // RFC 6238 test vector
  admin = await apiAs('admin')
  hr = await person('hr', 'admin')
  worker = await person('worker', 'employee')
  locky = await person('locky', 'employee')
})

test.afterAll(async () => {
  for (const p of [hr, worker, locky]) if (p?.id) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
})

test('an HR user sets up two-step sign-in, then signs in with the code', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  // inside the grace period the sign-in still works and says from when it is required
  const first = await rawLogin(hr)
  expect(first.status).toBe(200)
  expect(first.body.access_token).toBeTruthy()
  expect(first.body.mfa_setup_due).toMatch(/^\d{4}-\d{2}-\d{2}$/)

  await loginAs(hr, '/security')
  await expect(page.getByTestId('sec-mfa-required')).toBeVisible()
  await page.getByTestId('sec-mfa-setup').click()
  await expect(page.getByTestId('mfa-qr')).toBeVisible()
  const secret = (await page.getByTestId('mfa-secret').innerText()).replace(/\s/g, '')
  await page.getByTestId('mfa-setup-code').fill(totp(secret))
  await page.getByTestId('mfa-setup-confirm').click()
  await expect(page.getByTestId('mfa-code-item')).toHaveCount(10)
  await page.getByTestId('mfa-codes-saved').check()
  await page.getByTestId('mfa-codes-continue').click()
  await expect(page.getByTestId('sec-mfa-status')).toContainText('On since')
  await expect(page.getByTestId('sec-codes-left')).toContainText('10 of 10')
  hr.secret = secret
  expect(errors).toEqual([])
})

test('the HR user signs in again: password, then the code', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const secret = hr.secret
  expect(secret).toBeTruthy()
  // a fresh browser: the password, then the code (the next 30-second step; the one used is spent)
  await page.goto('/login')
  await page.locator('#email').fill(hr.email)
  await page.locator('#password').fill(hr.password)
  await page.getByRole('button', { name: 'Sign In', exact: true }).last().click()
  await expect(page.getByTestId('mfa-step')).toBeVisible()
  await page.getByTestId('mfa-code').fill('000000' === totp(secret, Date.now() / 1000 + 30) ? '111111' : '000000')
  await page.getByTestId('mfa-verify').click()
  await expect(page.getByRole('alert').filter({ hasText: 'not right' })).toBeVisible()
  await page.getByTestId('mfa-code').fill(totp(secret, Date.now() / 1000 + 30))
  await page.getByTestId('mfa-verify').click()
  await expect(page).toHaveURL(/\/dashboard/)

  // the API alone gets no tokens now
  const challenge = await rawLogin(hr)
  expect(challenge.body.mfa_required).toBe(true)
  expect(challenge.body.access_token).toBeUndefined()
  expect(errors).toEqual([])
})

test('5 wrong passwords lock an employee for 15 minutes', async () => {
  // from the 3rd wrong try a short wait (2, 4 ... seconds) comes before the next one
  const wrong = async (i) => {
    for (;;) {
      const r = await rawLogin({ ...locky, password: `wrong-${i}-password` })
      if (r.status !== 429) return r
      expect(i).toBeGreaterThanOrEqual(3)
      expect(r.wait).toBeGreaterThan(0)
      await new Promise((ok) => setTimeout(ok, r.wait * 1000 + 300))
    }
  }
  for (let i = 0; i < 4; i++) expect((await wrong(i)).status).toBe(401)
  const fifth = await wrong(5)
  expect(fifth.status).toBe(423)
  expect(JSON.stringify(fifth.body)).toContain('15 more minutes')
  expect((await rawLogin(locky)).status).toBe(423)                       // even with the right password
  const card = await (await admin.get(`/api/security/employees/${locky.id}`)).json()
  expect(card.locked_minutes).toBeGreaterThan(0)
  expect((await admin.post(`/api/security/employees/${locky.id}/unlock`)).ok()).toBeTruthy()
  expect((await rawLogin(locky)).status).toBe(200)
})

test('a worker without two-step sign-in signs in as before', async ({ page }) => {
  await page.goto('/login')
  await page.locator('#email').fill(worker.email)
  await page.locator('#password').fill(worker.password)
  await page.getByRole('button', { name: 'Sign In', exact: true }).last().click()
  await expect(page).toHaveURL(/\/dashboard/)
  await expect(page.getByTestId('mfa-step')).toHaveCount(0)
})

test('the sessions list shows where you are signed in and signs one out', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const other = await rawLogin(worker)
  expect(other.status).toBe(200)
  const ctx = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${other.body.access_token}` } })
  const mine = (await (await ctx.get('/api/security/sessions')).json()).find((s) => s.current)
  await ctx.dispose()
  expect(mine).toBeTruthy()

  await loginAs(worker, '/security')
  await expect(page.getByTestId('sec-sessions')).toBeVisible()
  await expect(page.getByTestId('sec-session-current')).toHaveCount(1)
  await expect(page.getByTestId(`sec-session-${mine.id}`)).toBeVisible()
  await page.getByTestId(`sec-session-signout-${mine.id}`).click()
  await expect(page.getByTestId(`sec-session-${mine.id}`)).toHaveCount(0)
  const anon = await request.newContext({ baseURL: API_URL })
  const refreshed = await anon.post('/api/auth/refresh', { data: { refresh_token: other.body.refresh_token } })
  expect(refreshed.status()).toBe(401)
  await anon.dispose()
  await expect(page.getByTestId('sec-signins')).toContainText('Signed in')
  expect(errors).toEqual([])
})
