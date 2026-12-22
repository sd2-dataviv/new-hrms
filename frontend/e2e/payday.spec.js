// Monthly pay by day (paid days / days in month, a late day 2 hours less) and
// half-day leave. Own staff member, retired afterwards; a past month (April 2025).
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const creds = { email: `payday.${tag}@company.com`, password: 'Welcome@123' }
let admin, staff

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const r = await admin.post('/api/employees', { data: {
    name: `Payday Pia ${tag}`, ...creds, role: 'employee', designation: 'Floor staff', monthly_salary: 30000 } })
  expect(r.status(), await r.text()).toBe(201)
  staff = await r.json()
  const log = (day, login, logout) => admin.post('/api/attendance/log', { data: {
    employee_id: staff.id, date: day, login_time: `${day}T${login}:00`, logout_time: `${day}T${logout}:00` } })
  for (const d of ['2025-04-07', '2025-04-08', '2025-04-09']) expect((await log(d, '09:00', '19:00')).ok()).toBeTruthy()   // on time for a 9:00 or 10:00 shift
  for (const d of ['2025-04-10', '2025-04-11', '2025-04-14', '2025-04-15']) {     // 4 late: 3 allowed, the 4th cut
    expect((await log(d, '11:15', '19:00')).ok()).toBeTruthy()
  }
})

test.afterAll(async () => {
  if (staff && (await admin.delete(`/api/employees/${staff.id}`)).status() !== 204) {
    await admin.put(`/api/employees/${staff.id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('payroll is paid by day; 3 late days are allowed, the 4th costs 2 hours', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=one')
  await page.locator('label:has-text("Employee") + select').selectOption(String(staff.id))
  await page.locator('label:has-text("Month") + select').selectOption('4')
  await page.locator('label:has-text("Year") + input').fill('2025')
  await page.getByRole('button', { name: 'Compute Payroll' }).click()
  const days = page.getByTestId('payroll-days')
  await expect(days).toContainText('Paid days')
  await expect(days).toContainText('/ 30')
  await expect(days).toContainText('Late days')
  await expect(days.getByText(/^4 \(3 allowed\) −₹/)).toBeVisible()   // 4 late, 3 allowed, what the 4th cost
  await expect(page.getByText(/Basic Salary \([\d.]+ of 30 days\)/)).toBeVisible()
})

test('an employee takes a half day of leave', async ({ page, loginAs }) => {
  const now = new Date()
  const monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() + (((8 - now.getDay()) % 7) || 7))
  const day = `${monday.getFullYear()}-${String(monday.getMonth() + 1).padStart(2, '0')}-${String(monday.getDate()).padStart(2, '0')}`
  await loginAs(creds, '/leaves')
  await page.getByRole('tab', { name: 'Request Leave' }).click()
  await page.locator('#leave-duration').selectOption('first')
  await expect(page.getByText('To', { exact: true })).toHaveCount(0)          // one day only
  await page.locator('label:has-text("Day") + input').fill(day)
  await page.getByRole('button', { name: /Submit/ }).click()
  await expect(page.getByText('Leave request submitted!')).toBeVisible()
  await expect(page.getByText('½ day (first half)')).toBeVisible()

  const [req] = (await (await admin.get(`/api/leaves/history/${staff.id}`)).json())
  expect(req.days_requested).toBe(0.5)
  expect(req.half_day).toBe('first')
})
