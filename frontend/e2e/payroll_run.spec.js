// Run payroll: HR runs a month for one site, sees who failed, finalises the OK
// ones (locked), and the monthly files then count them. Own records (January 2025).
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
let admin, site, people = []

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  site = await (await admin.post('/api/locations', { data: { name: `QA Run ${tag}`, timezone: 'Asia/Kolkata' } })).json()
  for (const [name, days] of [['Nisha', ['2025-01-06', '2025-01-07']], ['Omkar', ['2025-01-08']], ['Pooja', []]]) {
    const r = await admin.post('/api/employees', { data: { name: `${name} ${tag}`, email: `${name.toLowerCase()}.${tag}@company.com`,
      password: 'Welcome@123', role: 'employee', designation: 'Operator', monthly_salary: 25000, location_id: site.id } })
    const e = await r.json()
    for (const d of days) {
      await admin.post('/api/attendance/log', { data: { employee_id: e.id, date: d, login_time: `${d}T10:00:00`, logout_time: `${d}T19:00:00` } })
    }
    people.push(e)
  }
})

test.afterAll(async () => {
  for (const e of people) await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('HR runs a month for a site and finalises the OK payslips', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=run')
  const box = page.getByTestId('payroll-run')
  await box.locator('#run-month').selectOption('1')
  await box.locator('#run-year').fill('2025')
  await box.locator('#run-scope').selectOption(`s:${site.id}`)
  await box.getByRole('button', { name: 'Run payroll' }).click()
  await expect(page.getByText('Payroll run started: January 2025')).toBeVisible()
  const result = page.getByTestId('run-result')
  await expect(result.getByTestId('run-progress')).toHaveText('3 / 3', { timeout: 30000 })
  await expect(result).toContainText('Done')
  const [nisha, omkar, pooja] = people
  await expect(page.getByTestId(`run-row-${pooja.id}`)).toContainText('Failed')
  await expect(page.getByTestId(`run-row-${pooja.id}`)).toContainText('No attendance')
  await expect(page.getByTestId(`run-row-${nisha.id}`)).toContainText('Draft')

  await result.getByRole('button', { name: /Finalise all OK \(2\)/ }).click()
  await expect(page.getByText('2 payslip(s) final')).toBeVisible()
  await expect(page.getByTestId(`run-row-${nisha.id}`)).toContainText('Final')
  await expect(page.getByTestId(`run-row-${omkar.id}`)).toContainText('Final')

  // Locked: computing one again is refused
  const c = await admin.post(`/api/payroll/compute/${nisha.id}/1/2025`, { data: {} })
  expect(c.status()).toBe(409)
  await expect(page.getByTestId('run-history')).toContainText('January 2025')
})
