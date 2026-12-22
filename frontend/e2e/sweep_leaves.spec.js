// Leave sweep (QA L1-L36): the screen fixes. Tabs in the URL, load errors with Try Again, the Leave Types form
// (half days, muster codes, rules fixed once used, discard prompt, counts before switching off, 412 on a stale
// edit), switched-off balances, the monthly summary by type, and finalising a month early with a reason.
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const CODE = `sweep_${tag}`
const OTHER = `sweepb_${tag}`
const PW = 'Welcome@123'
const staffCreds = { email: `sw.staff.${tag}@company.com`, password: PW }
let admin, staff
const people = []

test.describe.configure({ mode: 'serial' })

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const nextMonday = (weeks = 0) => {
  const d = new Date(); d.setDate(d.getDate() + 1)
  while (d.getDay() !== 1) d.setDate(d.getDate() + 1)
  d.setDate(d.getDate() + 7 * weeks)
  while (d.getFullYear() > new Date().getFullYear()) d.setDate(d.getDate() - 7)   // balances are per year
  return d
}
async function expectFieldError(page, id, text) {
  await expect(page.locator(`#${id}`)).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator(`#${id}-error`)).toContainText(text)
}
async function addPerson(name, extra = {}) {
  const r = await admin.post('/api/employees', { data: { name: `${name} ${tag}`, email: `sw.${name.toLowerCase()}.${tag}@company.com`,
    password: PW, role: 'employee', designation: 'Operator', ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const e = await r.json()
  people.push(e)
  return e
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  staff = await addPerson('Staff', { ...staffCreds })
  for (const [code, name] of [[CODE, 'Sweep Leave'], [OTHER, 'Sweep Other Leave']]) {
    const r = await admin.post('/api/leaves/types', { data: { code, names: { en: `${name} ${tag}` }, kind: 'yearly', days: 3 } })
    expect(r.status(), await r.text()).toBe(201)
  }
})

test.afterAll(async () => {
  for (const code of [CODE, OTHER]) await admin.delete(`/api/leaves/types/${code}`)
  for (const e of people.reverse()) {
    if ((await admin.delete(`/api/employees/${e.id}`)).status() !== 204) await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('the Leaves tab is in the URL: a link opens it and a reload keeps it', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves?tab=types')
  await expect(page.getByTestId('leave-types-admin')).toBeVisible()
  await page.getByRole('tab', { name: 'My History', exact: true }).click()
  await expect(page).toHaveURL(/tab=history/)
  await page.reload()
  await expect(page.getByRole('tab', { name: 'My History', exact: true })).toHaveAttribute('aria-selected', 'true')
})

test('a list that fails to load says so and offers Try Again', async ({ page, loginAs }) => {
  let fail = true
  await page.route('**/api/leaves/history/**', (r) => (fail ? r.fulfill({ status: 500, body: '{"detail":"boom"}' }) : r.continue()))
  await loginAs(staffCreds, '/leaves?tab=history')
  const box = page.getByTestId('leave-history-error')
  await expect(box).toBeVisible()
  await expect(page.getByText('No Leave Requests Yet')).toHaveCount(0)
  fail = false
  await box.getByRole('button', { name: /Try again/i }).click()
  await expect(page.getByText('No Leave Requests Yet')).toBeVisible()
})

test('the type form wants half days and refuses the muster codes of the register', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves?tab=types')
  await page.getByTestId(`lt-edit-${CODE}`).locator('visible=true').click()
  await page.locator('#lt-days').fill('1.3')
  await page.locator('#lt-muster').fill('PL')
  await page.getByTestId('lt-save').click()
  await expectFieldError(page, 'lt-days', 'Use whole or half days')
  await expectFieldError(page, 'lt-muster', "the muster's own")
})

test('typed changes are not lost when another row is opened', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves?tab=types')
  await page.getByTestId(`lt-edit-${CODE}`).locator('visible=true').click()
  await page.locator('#lt-name-en').fill(`Sweep Leave Renamed ${tag}`)
  page.once('dialog', (d) => { expect(d.message()).toContain('Close without saving'); d.dismiss() })
  await page.getByTestId(`lt-edit-${OTHER}`).locator('visible=true').click()
  await expect(page.locator('#lt-name-en')).toHaveValue(`Sweep Leave Renamed ${tag}`)
  page.once('dialog', (d) => d.accept())
  await page.getByTestId(`lt-edit-${OTHER}`).locator('visible=true').click()
  await expect(page.locator('#lt-name-en')).toHaveValue(`Sweep Other Leave ${tag}`)
})

test('once leave is taken the pay rules are fixed, and new days reach the balances', async ({ page, loginAs }) => {
  const me = await apiAs(staffCreds)
  const r = await me.post('/api/leaves/request', { data: { leave_type: CODE, start_date: iso(nextMonday(2)), end_date: iso(nextMonday(2)),
    reason: 'Sweep check' } })
  expect(r.status(), await r.text()).toBe(201)
  await me.dispose()

  await loginAs('admin', '/leaves?tab=types')
  await page.getByTestId(`lt-edit-${CODE}`).locator('visible=true').click()
  await expect(page.getByTestId('lt-locked-note')).toBeVisible()
  await expect(page.locator('#lt-pay')).toBeDisabled()
  await expect(page.locator('#lt-basis')).toBeDisabled()
  await page.locator('#lt-days').fill('5')
  await page.getByTestId('lt-save').click()
  await expect(page.getByText(/Updated this year's balance of \d+ person/)).toBeVisible()

  const bal = await (await admin.get(`/api/leaves/balance/${staff.id}`)).json()
  expect(bal.find((b) => b.leave_type === CODE).total_days).toBe(5)
})

test('a stale edit of a type is refused with 412', async () => {
  const types = (await (await admin.get('/api/leaves/types/admin')).json()).types
  const v = types.find((x) => x.code === OTHER).version
  const ok = await admin.put(`/api/leaves/types/${OTHER}`, { data: { days: 4 }, headers: { 'If-Match': `"${v}"` } })
  expect(ok.ok(), await ok.text()).toBeTruthy()
  const stale = await admin.put(`/api/leaves/types/${OTHER}`, { data: { days: 6 }, headers: { 'If-Match': `"${v}"` } })
  expect(stale.status()).toBe(412)
  expect((await stale.json()).code).toBe('edit_conflict')
})

test('switching off a type in use names the counts; the card stays, marked Switched Off', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves?tab=types')
  await page.getByTestId(`lt-off-${CODE}`).locator('visible=true').click()
  await expect(page.getByTestId('confirm-dialog')).toContainText('1 request(s) are waiting')
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText(`Sweep Leave ${tag} switched off`)).toBeVisible()

  await loginAs(staffCreds, '/leaves?tab=balance')
  await expect(page.getByTestId(`leave-balance-off-${CODE}`)).toHaveText('Switched Off')
  await expect(page.getByTestId(`leave-balance-pending-${CODE}`)).toContainText('1 day(s) waiting for approval')
})

test('the monthly summary shows every type by its name', async ({ page, loginAs }) => {
  await page.route('**/api/attendance/monthly-report/**', (r) => r.fulfill({ status: 200, contentType: 'application/json',
    body: JSON.stringify({ employee_id: staff.id, employee_name: staff.name, employee_email: staffCreds.email, month: 1, year: 2026,
      working_days: 20, present_days: 15, absent_days: 0, late_count: 0, half_days: 0, overtime_hours: 0, holiday_count: 1,
      weekend_days: 4, attendance_percentage: 100, sick_leave_days: 0, casual_leave_days: 1, paid_leave_days: 0,
      unpaid_leave_days: 0.5, leave_days: 4, leave_by_type: { casual: 1, [CODE]: 3 }, wfh_days: 0 }) }))
  await loginAs(staffCreds, '/attendance')
  const cards = page.getByTestId('monthly-leave-cards')
  await expect(cards).toContainText(`Sweep Leave ${tag}`)
  await expect(cards).toContainText('Casual Leave')
  await expect(cards).toContainText('Leave Days')
  await expect(cards).toContainText('Unpaid Leave')
})

test('the monthly summary that fails offers Try Again', async ({ page, loginAs }) => {
  await page.route('**/api/attendance/monthly-report/**', (r) => r.fulfill({ status: 500, body: '{"detail":"boom"}' }))
  await loginAs(staffCreds, '/attendance')
  await expect(page.getByTestId('monthly-report-error')).toBeVisible()
})

test('HR pages the waiting requests', async () => {
  const r = await admin.get('/api/leaves/pending', { params: { page: 1, size: 1 } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const d = await r.json()
  expect(d.items.length).toBeLessThanOrEqual(1)
  expect(d.total).toBeGreaterThanOrEqual(1)
})

test('a month is finalised before it ends only with a reason', async () => {
  const now = new Date()
  // the last weekday before today: a weekend day counts as no attendance
  const day = new Date(now)
  do { day.setDate(day.getDate() - 1) } while (day.getMonth() === now.getMonth() && [0, 6].includes(day.getDay()))
  test.skip(day.getMonth() !== now.getMonth(), 'no earlier working day of this month to log')
  const p = await addPerson('Early', { monthly_salary: 30000, join_date: '2024-01-01' })
  const d = iso(day)
  const logged = await admin.post('/api/attendance/log', { data: { employee_id: p.id, date: d, login_time: `${d}T09:00:00`, logout_time: `${d}T18:00:00` } })
  expect(logged.ok(), await logged.text()).toBeTruthy()
  const c = await admin.post(`/api/payroll/compute/${p.id}/${now.getMonth() + 1}/${now.getFullYear()}`, { data: {} })
  expect(c.ok(), await c.text()).toBeTruthy()
  const rec = await c.json()
  const refused = await admin.post('/api/payroll/finalise', { data: { record_ids: [rec.id] } })
  expect(refused.status()).toBe(409)
  expect((await refused.json()).code).toBe('month_not_over')
  const noReason = await admin.post('/api/payroll/finalise', { data: { record_ids: [rec.id], early: true } })
  expect(noReason.status()).toBe(422)
  const ok = await admin.post('/api/payroll/finalise', { data: { record_ids: [rec.id], early: true, reason: 'Leaves this week' } })
  expect(ok.ok(), await ok.text()).toBeTruthy()
  expect((await ok.json()).finalised).toBe(1)
  await admin.post(`/api/payroll/records/${rec.id}/reopen`)
})
