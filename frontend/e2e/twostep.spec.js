// Roadmap 18 smoke: two-step sign-in choices, official accounts and verified email.
// The stack's messaging provider is "test", so a code sent to a PHONE is read from the database
// (E2E_DB_CONTAINER; the message log API masks sign-in codes), as in otp.spec.js. Codes sent by EMAIL can't be read back on the stack
// (no SMTP; only a hash is stored), so:
//   - the HR test user verifies and uses their PHONE for the code way;
//   - registration is checked up to the code step (a non-company email refused, a company email gets
//     "we sent a code"); creating the account with the right email code is covered by the unit tests
//     (backend/tests/test_twostep.py: test_registration_only_after_the_email_code).
// Settings changed here (allowed domains) are put back at the end (domains empty, codes to all
// channels, HR may use either way), so the other specs see the usual sign-in.
//   - an HR test user chooses codes by email and phone instead of the authenticator, and signs in with it
//   - registration with a non-company email is refused; with a company email the code is sent
//   - an employee-code worker still signs in (the domain rule is for email sign-ins only)
import { test, expect, apiAs, signInCode } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const DIGITS = String(Math.floor(10_000_000 + Math.random() * 89_999_999))
const HR_PHONE = `+9195${DIGITS}`
const WORKER_PHONE = `+9194${DIGITS}`
const PASSWORD = 'Welcome@123'
const PHONE_SIZE = { width: 390, height: 844 }
const COMPANY = 'company.com'                 // the demo logins' domain: it stays allowed
let admin, hr, worker, signupAllowed = false

async function person(kind, role, phone, extra = {}) {
  const data = { name: `Twostep ${kind} ${TAG}`, email: `twostep.${kind}.${TAG}@${COMPANY}`, password: PASSWORD, role, phone,
    designation: role === 'admin' ? 'HR Executive' : 'Fitter', ...extra }
  const r = await admin.post('/api/employees', { data })
  expect(r.ok(), await r.text()).toBeTruthy()
  return { ...data, id: (await r.json()).id }
}

/** The newest code sent to this person's phone (event login_code), or null. */
async function phoneCode(emp, notThis = null) {
  for (let i = 0; i < 20; i += 1) {
    const code = signInCode(emp.id)
    if (code && code !== notThis) return code
    await new Promise((r) => setTimeout(r, 250))
  }
  return null
}

async function noSideways(page) {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(wide).toBeLessThanOrEqual(1)
}

async function passwordSignIn(page, loginId) {
  await page.goto('/login')
  const passwordTab = page.getByTestId('signin-tab-password')
  if (await passwordTab.isVisible().catch(() => false)) await passwordTab.click()
  await page.locator('#email').fill(loginId)
  await page.locator('#password').fill(PASSWORD)
  await page.locator('#password').press('Enter')
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const cfg = await (await admin.get('/api/auth/portal-config')).json()
  signupAllowed = !!cfg.allow_signup
  hr = await person('hr', 'admin', HR_PHONE)
  worker = await person('worker', 'employee', WORKER_PHONE, { employee_code: `TS${DIGITS.slice(0, 6)}` })
})

test.afterAll(async () => {
  for (const p of [hr, worker]) if (p?.id) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
  // back to the defaults, so the other specs see the usual sign-in
  const r = await admin.put('/api/security/accounts', { data: { allowed_domains: [], deliver_to: 'all', hr_must_use_app: false } })
  expect(r.ok(), await r.text()).toBeTruthy()
})

test('an HR user chooses codes by email and phone instead of the authenticator', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.setViewportSize(PHONE_SIZE)
  await passwordSignIn(page, hr.email)

  const setupWays = page.getByTestId('mfa-setup-ways')
  await Promise.race([setupWays.waitFor(), page.waitForURL(/\/dashboard/)])
  if (await setupWays.isVisible().catch(() => false)) {
    // past the grace period: set it up during sign-in, by a code to the phone on record
    await page.getByTestId('mfa-setup-way-code').click()
    await page.getByTestId('mfa-setup-channel-phone').check()
    await page.getByTestId('mfa-setup-code-send').click()
    await expect(page.getByTestId('mfa-setup-code-sent')).toBeVisible()
    await page.getByTestId('mfa-setup-code-input').fill(await phoneCode(hr))
    await page.getByTestId('mfa-setup-code-confirm').click()
    await page.getByTestId('mfa-codes-saved').check()
    await page.getByTestId('mfa-codes-continue').click()
    await expect(page).toHaveURL(/\/dashboard/)
  } else {
    // in the grace period: signed in; set it up on Sign-in security
    await expect(page).toHaveURL(/\/dashboard/)
    await page.goto('/security')
    await expect(page.getByTestId('sec-way-code-on')).toBeDisabled()          // no verified address yet
    await page.getByTestId('verify-phone-open').click()
    await expect(page.getByTestId('verify-phone-form-sent')).toBeVisible()
    const input = page.getByTestId('verify-phone-form-input')
    await expect(input).toHaveAttribute('autocomplete', 'one-time-code')
    await expect(input).toHaveAttribute('inputmode', 'numeric')
    await input.fill(await phoneCode(hr))
    await page.getByTestId('verify-phone-form-confirm').click()
    await expect(page.getByTestId('verify-phone-badge')).toBeVisible()
    await page.getByTestId('sec-way-code-on').click()
    await page.getByTestId('mfa-codes-saved').check()                        // the recovery codes, shown once
    await page.getByTestId('mfa-codes-continue').click()
    await expect(page.getByTestId('sec-way-code-status')).toHaveText('On')
    await expect(page.getByTestId('sec-mfa-status')).toContainText('On since')
    await noSideways(page)
  }
  const first = await phoneCode(hr)

  // sign out, and in again: the code way is asked, sent to the verified phone
  await page.evaluate(() => { localStorage.removeItem('token'); localStorage.removeItem('refresh_token'); localStorage.removeItem('user') })
  await passwordSignIn(page, hr.email)
  await expect(page.getByTestId('mfa-step')).toBeVisible()
  await expect(page.getByTestId('mfa-hint')).toContainText(HR_PHONE.slice(-4))
  await expect(page.getByTestId('mfa-resend')).toBeDisabled()                // the 60 s countdown
  const input = page.getByTestId('mfa-code')
  await expect(input).toHaveAttribute('autocomplete', 'one-time-code')
  await noSideways(page)
  const code = await phoneCode(hr, first)
  expect(code).toMatch(/^\d{6}$/)
  await input.fill(code === '000000' ? '111111' : '000000')
  await page.getByTestId('mfa-verify').click()
  await expect(page.locator('#mfa-code-error')).toContainText('not right')
  await input.fill(code)
  await page.getByTestId('mfa-verify').click()
  await expect(page).toHaveURL(/\/dashboard/)
  expect(errors).toEqual([])
})

test('registration needs a company email, then the email code', async ({ page }) => {
  test.skip(!signupAllowed, 'self sign-up is off on this stack')
  const r = await admin.put('/api/security/accounts', { data: { allowed_domains: [COMPANY] } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.setViewportSize(PHONE_SIZE)
  await page.goto('/login')
  await page.getByRole('tab', { name: /Create account|Request access/i }).click()
  await page.locator('#su-name').fill(`Twostep Joiner ${TAG}`)
  await page.getByTestId('signup-email').fill(`twostep.${TAG}@gmail.com`)
  await page.locator('#su-password').fill(`Joiner-${TAG}-2026`)
  await page.locator('#su-confirm').fill(`Joiner-${TAG}-2026`)
  await page.getByTestId('signup-send-code').click()
  await expect(page.locator('#su-email-error')).toHaveText('Use your company email address')
  await expect(page.getByTestId('signup-email')).toBeFocused()
  await noSideways(page)

  await page.getByTestId('signup-email').fill(`twostep.joiner.${TAG}@${COMPANY}`)
  await page.getByTestId('signup-send-code').click()
  await expect(page.getByTestId('signup-code-sent')).toContainText(`twostep.joiner.${TAG}@${COMPANY}`)
  await expect(page.getByTestId('signup-code')).toHaveAttribute('inputmode', 'numeric')
  // a made-up code: refused on the field, nothing is created (the right code is in the email only)
  await page.getByTestId('signup-code').fill('000000')
  await page.getByTestId('signup-create').click()
  await expect(page.locator('#su-code-error')).toContainText('not right')
  await noSideways(page)
  expect(errors).toEqual([])
})

test('an employee-code worker still signs in with the domain rule on', async ({ page }) => {
  const r = await admin.put('/api/security/accounts', { data: { allowed_domains: [COMPANY] } })
  expect(r.ok(), await r.text()).toBeTruthy()
  await page.setViewportSize(PHONE_SIZE)
  await passwordSignIn(page, worker.employee_code)
  await expect(page).toHaveURL(/\/dashboard/)
  await noSideways(page)
})
