// Roadmap 17 smoke: sign in with a code and "Forgot password". The stack's messaging provider is
// "test"; the message log API masks sign-in codes, so the code is read from the database
// (E2E_DB_CONTAINER). HR turns codes on through the API first and off again at the end, so
// the other specs see the plain sign-in page.
//   - a worker (own employee, own phone) signs in with a code on a 390 px phone
//   - the same worker resets a forgotten password and signs in with it
//   - an HR account is refused code-only sign-in (no code is ever sent to it)
import { request } from '@playwright/test'
import { test, expect, apiAs, signInCode, API_URL } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const DIGITS = String(Math.floor(10_000_000 + Math.random() * 89_999_999))
const PHONE = `+9197${DIGITS}`
const HR_PHONE = `+9196${DIGITS}`
const PASSWORD = 'Welcome@123'
const NEW_PASSWORD = `Loom-Saffron-${TAG}`
const PHONE_SIZE = { width: 390, height: 844 }
let admin, worker, hr, before

async function person(kind, role, phone) {
  const data = { name: `Otp ${kind} ${TAG}`, email: `otp.${kind}.${TAG}@company.com`, password: PASSWORD, role, phone,
    designation: role === 'admin' ? 'HR Executive' : 'Fitter' }
  const r = await admin.post('/api/employees', { data })
  expect(r.ok(), await r.text()).toBeTruthy()
  return { ...data, id: (await r.json()).id }
}

/** The newest code sent to this person for `event` (login_code / reset_code), or null. */
async function codeFor(emp, event) {
  return signInCode(emp.id, event)
}

async function rawLogin(email, password) {
  const ctx = await request.newContext({ baseURL: API_URL })
  const r = await ctx.post('/api/auth/login', { data: { email, password } })
  const status = r.status()
  await ctx.dispose()
  return status
}

async function noSideways(page) {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(wide).toBeLessThanOrEqual(1)
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  before = await (await admin.get('/api/security/codes')).json()
  const on = await admin.put('/api/security/codes', { data: { enabled: true, reset_enabled: true, channels: ['whatsapp', 'sms', 'email'],
    location_ids: [], entity_ids: [] } })
  expect(on.ok(), await on.text()).toBeTruthy()
  worker = await person('worker', 'employee', PHONE)
  hr = await person('hr', 'admin', HR_PHONE)
})

test.afterAll(async () => {
  for (const p of [worker, hr]) if (p?.id) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
  // back to how it was (off by default), so the other specs see the old sign-in page
  await admin.put('/api/security/codes', { data: { enabled: false, reset_enabled: false, channels: before?.channels } })
})

test('a worker signs in with a code on a phone', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.setViewportSize(PHONE_SIZE)
  await page.goto('/login')
  await page.getByTestId('signin-tab-code').click()
  await page.getByTestId('code-login-login').fill(PHONE)
  await page.getByTestId('code-login-send').click()
  await expect(page.getByTestId('code-step-sent')).toBeVisible()
  await expect(page.getByTestId('code-step-resend')).toBeDisabled()          // the 60 s countdown
  const input = page.getByTestId('code-step-input')
  await expect(input).toBeFocused()
  await expect(input).toHaveAttribute('autocomplete', 'one-time-code')
  await expect(input).toHaveAttribute('inputmode', 'numeric')
  await noSideways(page)

  // a wrong code: the error is on the field
  const code = await codeFor(worker, 'login_code')
  expect(code).toMatch(/^\d{6}$/)
  await input.fill(code === '000000' ? '111111' : '000000')
  await page.getByTestId('code-step-verify').click()
  await expect(page.locator('#code-step-input-error')).toContainText('not right')

  await input.fill(code)
  await page.getByTestId('code-step-verify').click()
  await expect(page).toHaveURL(/\/dashboard/)
  await noSideways(page)
  expect(errors).toEqual([])
})

test('the worker resets a forgotten password and signs in with it', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.setViewportSize(PHONE_SIZE)
  await page.goto('/login')
  await page.getByTestId('login-forgot').click()
  await expect(page).toHaveURL(/\/forgot-password/)
  await page.getByTestId('forgot-login-login').fill(PHONE)                     // by phone: the code goes to the phone
  await page.getByTestId('forgot-login-send').click()
  await expect(page.getByTestId('forgot-code-sent')).toBeVisible()
  const code = await codeFor(worker, 'reset_code')
  expect(code).toMatch(/^\d{6}$/)
  await page.getByTestId('forgot-code-input').fill(code)
  await page.getByTestId('forgot-code-verify').click()
  await expect(page.getByTestId('forgot-new')).toBeVisible()
  await page.getByTestId('forgot-pw').fill(NEW_PASSWORD)
  await page.getByTestId('forgot-pw2').fill(`${NEW_PASSWORD}x`)
  await page.getByTestId('forgot-save').click()
  await expect(page.locator('#forgot-pw2-error')).toBeVisible()               // the two don't match
  await page.getByTestId('forgot-pw2').fill(NEW_PASSWORD)
  await page.getByTestId('forgot-save').click()
  await expect(page.getByTestId('forgot-done')).toBeVisible()
  await noSideways(page)

  expect(await rawLogin(worker.email, PASSWORD)).toBe(401)                    // the old one is gone
  await page.getByTestId('forgot-to-login').click()
  await page.locator('#email').fill(worker.email)
  await page.locator('#password').fill(NEW_PASSWORD)
  await page.locator('#password').press('Enter')
  await expect(page).toHaveURL(/\/dashboard/)
  expect(errors).toEqual([])
})

test('an HR account is refused code-only sign-in', async ({ page }) => {
  // the same answer as for anyone, but no code is ever sent to HR
  const ctx = await request.newContext({ baseURL: API_URL })
  const sent = await ctx.post('/api/auth/code/send', { data: { login: HR_PHONE, purpose: 'login' } })
  expect(sent.status()).toBe(200)
  expect(await sent.json()).toMatchObject({ sent: true })
  expect(await codeFor(hr, 'login_code')).toBeNull()
  const guess = await ctx.post('/api/auth/code/verify', { data: { login: HR_PHONE, code: '123456', purpose: 'login' } })
  expect(guess.status()).toBe(422)
  await ctx.dispose()

  await page.setViewportSize(PHONE_SIZE)
  await page.goto('/login')
  await page.getByTestId('signin-tab-code').click()
  await expect(page.getByText('HR accounts sign in with their password.')).toBeVisible()
  // HR still signs in with the password
  expect(await rawLogin(hr.email, PASSWORD)).toBe(200)
})
