// Phase 3: correction requests, monthly sign-off, TimeGuard exceptions, the payroll warning.
//
// A new manager and a new employee reporting to them are made for this file
// (and retired afterwards), so the demo accounts are untouched.
import { test, expect, apiAs, apiLogin, openMenu } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const iso = (d) => d.toISOString().slice(0, 10)
const addDays = (isoDay, n) => { const d = new Date(`${isoDay}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return iso(d) }

let admin, boss, worker, bossCreds, workerCreds, today, yesterday, twoAgo, prevLast

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  bossCreds = { email: `ts.boss.${tag}@company.com`, password: 'Welcome@123' }
  workerCreds = { email: `ts.worker.${tag}@company.com`, password: 'Welcome@123' }
  const b = await admin.post('/api/employees', { data: { name: `Manny Manager ${tag}`, ...bossCreds, role: 'manager', designation: 'Lead' } })
  expect(b.status(), await b.text()).toBe(201)
  boss = await b.json()
  const w = await admin.post('/api/employees', { data: {
    name: `Wendy Worker ${tag}`, ...workerCreds, role: 'employee', designation: 'Field staff',
    monthly_salary: 40000, reporting_manager_id: boss.id } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()

  today = (await (await admin.get('/api/attendance/punch-state')).json()).date
  yesterday = addDays(today, -1)
  twoAgo = addDays(today, -2)
  prevLast = [addDays(`${today.slice(0, 8)}01`, -1), addDays(today, -3)].sort()[0]     // last month, never yesterday or twoAgo
  const log = (date, extra) => admin.post('/api/attendance/log', { data: {
    employee_id: worker.id, date, active_minutes: 0, idle_minutes: 0, ...extra } })
  expect((await log(yesterday, { login_time: `${yesterday}T10:40:00` })).ok()).toBeTruthy()          // late, no check-out
  expect((await log(twoAgo, { login_time: `${twoAgo}T10:00:00` })).ok()).toBeTruthy()               // missing check-out
  expect((await log(prevLast, { login_time: `${prevLast}T10:00:00`, logout_time: `${prevLast}T19:00:00`,
    active_minutes: 480 })).ok()).toBeTruthy()
})

test.afterAll(async () => {
  for (const p of [worker, boss]) {
    if (p && (await admin.delete(`/api/employees/${p.id}`)).status() !== 204) {
      await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
    }
  }
  await admin.dispose()
})

async function openAs(page, creds, path) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token)
    localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
}

const workerRow = (page) => page.getByRole('row').filter({ hasText: workerCreds.email })

test('employee asks for a correction, their manager approves it', async ({ page, browser }) => {
  await openAs(page, workerCreds, '/attendance')
  await page.locator('input[type="date"]').first().fill(yesterday)
  await expect(workerRow(page)).toContainText('10:40')
  await workerRow(page).getByRole('button', { name: 'Request a correction' }).click()
  const times = page.getByPlaceholder('HH:MM')
  await times.nth(0).fill('10:00')
  await times.nth(2).fill('19:00')
  await page.locator('#corr-reason').fill('The face camera was down in the morning')
  await page.getByRole('button', { name: 'Send request' }).click()
  await expect(page.getByText('Correction requested')).toBeVisible()
  await expect(page.getByTestId('my-corrections')).toContainText('pending')

  const mgr = await browser.newPage()
  await openAs(mgr, bossCreds, '/timesheets')
  await expect(mgr.getByRole('heading', { name: 'Timesheets' })).toBeVisible()
  const card = mgr.locator('[data-testid^="correction-"]').filter({ hasText: worker.name })
  await expect(card).toContainText('10:40')
  await expect(card).toContainText('10:00 · — · 19:00')
  await card.getByRole('textbox').fill('Checked with security')
  await card.getByRole('button', { name: 'Approve' }).click()
  await expect(mgr.getByText(/Approved: .*Wendy Worker/)).toBeVisible()
  await mgr.close()

  await page.reload()
  await page.locator('input[type="date"]').first().fill(yesterday)
  await expect(workerRow(page)).toContainText('10:00')
  await expect(workerRow(page)).toContainText('19:00')
  await expect(page.getByTestId('my-corrections')).toContainText('approved')
  await expect(page.getByTestId('my-corrections')).toContainText('Checked with security')
})

test('payroll warns until the month is signed off', async ({ page }) => {
  await openAs(page, { email: 'admin@company.com', password: 'admin123' }, '/payroll?tab=one')
  const [y, m] = prevLast.split('-').map(Number)
  await page.locator('label:has-text("Employee") + select').selectOption(String(worker.id))
  await page.locator('label:has-text("Month") + select').selectOption(String(m))
  await page.locator('label:has-text("Year") + input').fill(String(y))
  await page.getByRole('button', { name: 'Compute Payroll' }).click()
  await expect(page.getByTestId('payroll-warning').filter({ hasText: 'not signed off' })).toBeVisible()
})

test('the manager signs off last month; it is locked until HR reopens it', async ({ page, browser }) => {
  await openAs(page, bossCreds, '/timesheets')
  await page.getByRole('tab', { name: 'Sign-off' }).click()
  await expect(page.locator('#ts-month')).toHaveValue(prevLast.slice(0, 7))
  const row = page.getByTestId(`ts-row-${worker.id}`)
  await expect(row).toContainText('Open')
  await row.getByLabel(`Select ${worker.name}`).check()
  await page.getByRole('button', { name: /Sign Off 1/ }).click()
  await expect(page.getByText('Signed off 1 timesheet')).toBeVisible()
  await expect(row).toContainText(`Signed by ${boss.name}`)
  await expect(page.getByRole('button', { name: /Reopen/ })).toHaveCount(0)      // managers can't reopen

  const hr = await browser.newPage()
  await openAs(hr, { email: 'admin@company.com', password: 'admin123' }, '/attendance')
  await hr.locator('input[type="date"]').first().fill(prevLast)
  await hr.getByRole('searchbox', { name: 'Search people on this day' }).fill(worker.name)      // the register shows 100 a page
  await expect(hr.getByTestId(`locked-${worker.id}`)).toBeVisible()
  await hr.goto('/timesheets')
  await hr.getByRole('tab', { name: 'Sign-off' }).click()
  await hr.getByTestId(`ts-row-${worker.id}`).getByLabel(`Select ${worker.name}`).check()
  await hr.locator('#ts-reason').fill('Late overtime correction')         // a reason and a yes since the sweep
  await hr.getByRole('button', { name: /Reopen 1/ }).click()
  await hr.getByTestId('confirm-dialog-ok').click()
  await expect(hr.getByText('Reopened 1 timesheet')).toBeVisible()
  await expect(hr.getByTestId(`ts-row-${worker.id}`)).toContainText('Open')
  await hr.close()
})

test('TimeGuard lists the exception, the manager marks it OK, and summarises', async ({ page }) => {
  test.setTimeout(240_000)          // the AI summary comes from the live Ollama model
  await openAs(page, bossCreds, '/timesheets')
  await page.getByRole('tab', { name: 'Exceptions' }).click()
  await page.locator('#tg-start').fill(twoAgo)
  await page.locator('#tg-end').fill(today)
  const exc = page.locator('[data-testid^="exc-noout:"]').filter({ hasText: worker.name })
  await expect(exc).toContainText('Missing check-out')
  await expect(exc).toContainText('never checked out')
  await page.getByRole('button', { name: 'AI summary' }).click()
  // Streamed from the AI model (or the rule-based fallback): wait for the real text, not the placeholder
  const text = page.getByTestId('tg-summary-text')
  await expect(text).not.toContainText('is reading the exceptions', { timeout: 180_000 })
  await expect(text).toHaveText(/\w{3,}/)
  await exc.getByRole('button', { name: 'OK' }).click()
  await expect(page.getByText('Marked OK')).toBeVisible()
  await expect(exc).toHaveCount(0)
})

test('employees have no Timesheets page', async ({ page }) => {
  await openAs(page, workerCreds, '/dashboard')
  await openMenu(page)
  await expect(page.getByRole('link', { name: 'Timesheets' })).toHaveCount(0)
  await page.goto('/timesheets')
  await expect(page).toHaveURL(/\/dashboard/)
})
