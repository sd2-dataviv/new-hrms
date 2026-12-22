// Phase 5 B + C: agencies and contract pay, scheduled timesheet reports and
// broadcasts. Own agency and contract worker (June 2025 for their days).
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
let admin, worker, agency

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
})

test.afterAll(async () => {
  if (worker && (await admin.delete(`/api/employees/${worker.id}`)).status() !== 204) {
    await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  }
  if (agency) await admin.put(`/api/agencies/${agency.id}`, { data: { is_active: false } })
  for (const s of await (await admin.get('/api/reports/schedules')).json()) {
    if (s.name.endsWith(tag)) await admin.delete(`/api/reports/schedules/${s.id}`)
  }
  await admin.dispose()
})

test('HR adds an agency; its daily-rate staff show in the month summary', async ({ page, loginAs }) => {
  await loginAs('admin', '/agencies')
  await page.getByRole('button', { name: 'New agency' }).click()
  const modal = page.getByTestId('agency-modal')
  await modal.locator('#ag-name').fill(`Swift Staffing ${tag}`)
  await modal.locator('#ag-gstin').fill('27AAPFU0939F1ZV')
  await modal.locator('#ag-contact').fill('Ravi')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`Swift Staffing ${tag} saved`)).toBeVisible()
  agency = (await (await admin.get('/api/agencies')).json()).find((a) => a.name === `Swift Staffing ${tag}`)

  const w = await admin.post('/api/employees', { data: {
    name: `Daily Dev ${tag}`, email: `daily.${tag}@company.com`, password: 'Welcome@123', role: 'employee',
    employment_type: 'contract', agency_id: agency.id, pay_basis: 'daily', pay_rate: 1200 } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
  for (const d of ['2025-06-02', '2025-06-03', '2025-06-04']) {
    expect((await admin.post('/api/attendance/log', { data: {
      employee_id: worker.id, date: d, login_time: `${d}T10:00:00`, logout_time: `${d}T19:00:00` } })).ok()).toBeTruthy()
  }
  await page.reload()
  const row = page.getByTestId(`agency-${agency.id}`)
  await expect(row).toContainText('27AAPFU0939F1ZV')
  await row.getByRole('button', { name: 'Month summary' }).click()
  const summary = page.getByTestId('agency-summary')
  await summary.locator('#ag-month').fill('2025-06')
  await expect(summary.getByTestId(`agency-row-${worker.id}`)).toContainText('Daily')
  await expect(summary.getByTestId('agency-total')).toHaveText('₹3,600')
  const download = page.waitForEvent('download')
  await summary.getByRole('button', { name: 'Excel' }).click()
  expect((await download).suggestedFilename()).toMatch(/_2025-06\.xlsx$/)
})

test('HR sets how a contract worker is paid on the Employees page', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  await page.getByPlaceholder(/^Search by name, email/).fill(`Daily Dev ${tag}`)
  await page.getByRole('button', { name: `Edit Daily Dev ${tag}` }).click()
  await expect(page.locator('#emp-agency')).toHaveValue(String(agency.id))
  await expect(page.locator('#emp-pay-basis')).toHaveValue('daily')
  await expect(page.locator('#emp-pay-rate')).toHaveValue('1200')
  await page.locator('#emp-pay-rate').fill('1250')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Changes saved')).toBeVisible()
  const me = await (await admin.get(`/api/employees/${worker.id}`)).json()
  expect([me.pay_basis, me.pay_rate, me.agency_id]).toEqual(['daily', 1250, agency.id])
  await admin.put(`/api/employees/${worker.id}`, { data: { pay_rate: 1200 } })      // back, for the next tests
})

test('the payroll of agency staff is a contractor statement', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=one')
  await page.locator('label:has-text("Employee") + select').selectOption(String(worker.id))
  await page.locator('label:has-text("Month") + select').selectOption('6')
  await page.locator('label:has-text("Year") + input').fill('2025')
  await page.getByRole('button', { name: 'Compute Payroll' }).click()
  const box = page.getByTestId('payroll-contract')
  await expect(box).toContainText('Contractor statement: no PF, ESI or TDS')
  await expect(box).toContainText('× 3 days worked')
})

test('HR schedules a weekly report, sends it now and downloads it', async ({ page, loginAs }) => {
  await loginAs('admin', '/reports')
  await page.getByRole('button', { name: 'New schedule' }).click()
  const form = page.getByTestId('schedule-form')
  await form.locator('#rs-name').fill(`Weekly HQ ${tag}`)
  await form.locator('#rs-freq').selectOption('weekly')
  await form.locator('#rs-to').fill('admin@company.com, alice@company.com')       // employees: reports never go outside
  await form.getByRole('button', { name: 'Save schedule' }).click()
  await expect(page.getByText(`Weekly HQ ${tag} scheduled`)).toBeVisible()
  await page.getByRole('button', { name: `Send Weekly HQ ${tag} now` }).click()
  await expect(page.getByText(/not e-mailed: E-mail \(SMTP\) is not set up/)).toBeVisible()

  await page.getByRole('tab', { name: 'History' }).click()
  const runs = page.getByTestId('report-runs')
  await expect(runs).toContainText(`Weekly HQ ${tag}`)
  await expect(runs).toContainText('Not e-mailed')
  const download = page.waitForEvent('download')
  await runs.getByRole('row', { name: new RegExp(`Weekly HQ ${tag}`) }).getByRole('button').click()
  expect((await download).suggestedFilename()).toMatch(/^Weekly_HQ_.*\.xlsx$/)
})

test('HR downloads a timesheet for any range, and broadcasts a message', async ({ page, loginAs }) => {
  await loginAs('admin', '/reports')
  await page.getByRole('tab', { name: 'Download' }).click()
  const download = page.waitForEvent('download')
  await page.getByTestId('download-any').getByRole('button', { name: 'Download' }).click()
  expect((await download).suggestedFilename()).toMatch(/^timesheet_.*\.xlsx$/)

  await page.getByRole('tab', { name: 'Broadcast' }).click()
  const form = page.getByTestId('broadcast-form')
  await form.locator('#bc-title').fill(`Town hall on Friday ${tag}`)
  await form.locator('#bc-message').fill('11:00 in the main hall')
  await form.getByRole('button', { name: 'Broadcast' }).click()
  await expect(page.getByText(/^Sent to \d+ people$/)).toBeVisible()
  const alice = await apiAs('alice')
  const mine = (await (await alice.get('/api/notifications/me?limit=20')).json()).notifications
  expect(mine.some((n) => n.title === `Town hall on Friday ${tag}`)).toBe(true)
  await alice.dispose()
})
