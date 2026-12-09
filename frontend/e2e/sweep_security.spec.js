// 2026-12-08 security sweep: signing out in one tab signs out the other tabs (L1); a failed sign-in
// says the same thing for a wrong password and an unknown email, and points to Forgot Password (M3).
import { request } from '@playwright/test'
import { test, expect, apiAs, API_URL } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const HINT = /If you have not set a password yet, use Forgot Password/
let admin, temp

async function rawLogin(email, password) {
  const ctx = await request.newContext({ baseURL: API_URL })
  const r = await ctx.post('/api/auth/login', { data: { email, password } })
  const out = { status: r.status(), body: await r.json().catch(() => ({})) }
  await ctx.dispose()
  return out
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const email = `sweep.sec.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Sweep Sec ${TAG}`, email, password: 'Welcome@123', role: 'employee', designation: 'Fitter' } })
  expect(r.ok(), await r.text()).toBeTruthy()
  temp = { email, id: (await r.json()).id }
})

test.afterAll(async () => {
  if (temp?.id) await admin.put(`/api/employees/${temp.id}`, { data: { is_active: false } })
  await admin?.dispose()
})

test('signing out in one tab signs out the other tab', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  await expect(page).not.toHaveURL(/\/login/)
  const other = await page.context().newPage()
  await other.goto('/dashboard')
  await expect(other).not.toHaveURL(/\/login/)
  await other.getByRole('button', { name: 'Sign out' }).first().click()
  await expect(other).toHaveURL(/\/login/)
  await expect(page).toHaveURL(/\/login/)
  await other.close()
})

test('a wrong password and an unknown email get the same message, with the Forgot Password hint', async ({ page }) => {
  const wrong = await rawLogin(temp.email, 'Not-the-password-1')
  const unknown = await rawLogin(`nobody.${TAG}@company.com`, 'Not-the-password-1')
  expect(wrong.status).toBe(401)
  expect(unknown.status).toBe(401)
  expect(wrong.body.detail).toBe(unknown.body.detail)
  expect(String(wrong.body.detail)).toMatch(HINT)

  await page.goto('/login')
  await page.locator('#email').fill(`nobody.${TAG}@company.com`)
  await page.locator('#password').fill('Not-the-password-1')
  await page.getByRole('button', { name: 'Sign In', exact: true }).last().click()
  await expect(page.getByText(HINT).first()).toBeVisible()
})
