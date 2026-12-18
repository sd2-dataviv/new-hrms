// 38 A+B: HR adds a leave type of their own (Marriage Leave), an employee asks for it, the manager approves,
// the balance card follows, cancel gives the days back, and a half-pay type pays half in payroll.
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const CODE = `marriage_${tag}`
const HALF = `halfpay_${tag}`
const FULL = `fullpay_${tag}`
const PW = 'Welcome@123'
const bossCreds = { email: `lt.boss.${tag}@company.com`, password: PW }
const staffCreds = { email: `lt.staff.${tag}@company.com`, password: PW }
let admin, boss, staff, leaveId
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
// Two weekdays in a row, in the past (inside the 31-day back-dating window) and in one month
const pastPair = () => {
  for (let back = 3; back < 28; back++) {
    const a = new Date(); a.setDate(a.getDate() - back - 1)
    const b = new Date(a); b.setDate(b.getDate() + 1)
    if (a.getDay() >= 1 && b.getDay() <= 5 && b.getDay() >= 1 && a.getMonth() === b.getMonth()) return [a, b]
  }
  throw new Error('no weekday pair')
}
async function expectFieldError(page, id, text) {
  await expect(page.locator(`#${id}`)).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator(`#${id}-error`)).toContainText(text)
}
async function noSidewaysScroll(page) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(over, 'page scrolls sideways').toBeLessThanOrEqual(1)
}
async function addPerson(name, extra = {}) {
  const r = await admin.post('/api/employees', { data: { name: `${name} ${tag}`, email: `lt.${name.toLowerCase()}.${tag}@company.com`,
    password: PW, role: 'employee', designation: 'Operator', ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const e = await r.json()
  people.push(e)
  return e
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await addPerson('Boss', { ...bossCreds, role: 'manager', designation: 'Supervisor' })
  staff = await addPerson('Staff', { ...staffCreds, reporting_manager_id: boss.id })
})

test.afterAll(async () => {
  for (const code of [CODE, HALF, FULL]) await admin.delete(`/api/leaves/types/${code}`)
  for (const e of people.reverse()) {
    if ((await admin.delete(`/api/employees/${e.id}`)).status() !== 204) await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('HR adds Marriage Leave on the Leave Types tab, with field checks', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves')
  await page.getByRole('button', { name: 'Leave Types', exact: true }).click()
  await expect(page.getByTestId('leave-types-admin')).toBeVisible()
  await expect(page.getByTestId('lt-row-casual')).toContainText('Casual Leave')
  await expect(page.getByTestId('lt-row-casual')).toContainText('Built-in')

  await page.getByTestId('lt-add').click()
  await page.getByTestId('lt-save').click()
  await expectFieldError(page, 'lt-name-en', 'Enter a name')
  await expectFieldError(page, 'lt-code', 'Start with a letter')
  await expectFieldError(page, 'lt-days', 'Enter days from 0.5 to 366')
  await expect(page.locator('#lt-name-en')).toBeFocused()

  await page.locator('#lt-name-en').fill('Marriage Leave')
  await page.locator('#lt-code').fill('casual')
  await page.locator('#lt-days').fill('400')
  await page.locator('#lt-muster').fill('M L!')
  await page.getByTestId('lt-save').click()
  await expectFieldError(page, 'lt-code', 'This code is taken')
  await expectFieldError(page, 'lt-days', 'Enter days from 0.5 to 366')
  await expectFieldError(page, 'lt-muster', 'Up to 8 letters')

  await page.locator('#lt-code').fill(CODE)
  await page.locator('#lt-days').fill('5')
  await page.locator('#lt-muster').fill('ML')
  await page.getByTestId('lt-half_day_allowed').uncheck()
  await page.getByTestId('lt-save').click()
  await expect(page.getByText('Marriage Leave added')).toBeVisible()
  const row = page.getByTestId(`lt-row-${CODE}`)
  for (const text of ['Marriage Leave', CODE, 'Yearly Balance', '5 day(s)', 'Full Pay', 'All Companies', 'Active']) {
    await expect(row).toContainText(text)
  }

  // The same code again: the server's answer lands on the field
  await page.getByTestId('lt-add').click()
  await page.locator('#lt-name-en').fill('Marriage Leave')
  await page.locator('#lt-code').fill(CODE)
  await page.locator('#lt-days').fill('5')
  await page.getByTestId('lt-save').click()
  await expectFieldError(page, 'lt-code', 'already exists')
  page.once('dialog', (d) => d.accept())
  await page.getByTestId('lt-cancel').click()
  await expect(page.getByTestId('lt-form')).toHaveCount(0)
})

test('on a phone the Leave Types tab shows cards and does not scroll sideways', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await loginAs('admin', '/leaves')
  await page.getByRole('button', { name: 'Leave Types', exact: true }).click()
  await expect(page.getByTestId(`lt-card-${CODE}`)).toContainText('Marriage Leave')
  await noSidewaysScroll(page)
  await page.getByTestId(`lt-card-${CODE}`).getByTestId(`lt-edit-${CODE}`).click()
  await expect(page.getByTestId('lt-form')).toBeVisible()
  await noSidewaysScroll(page)
})

test('an employee asks for Marriage Leave, in whole days', async ({ page, loginAs }) => {
  await loginAs(staffCreds, '/leaves')
  await expect(page.getByTestId(`leave-balance-${CODE}`)).toContainText('Marriage Leave')
  await expect(page.getByTestId(`leave-balance-${CODE}`)).toContainText('/ 5 days')
  await page.getByRole('button', { name: 'Request Leave' }).click()
  await page.locator('#leave-type').selectOption(CODE)
  await expect(page.locator('#leave-duration')).toHaveCount(0)
  await page.locator('#leave-start').fill(iso(nextMonday(2)))
  const tue = nextMonday(2); tue.setDate(tue.getDate() + 1)
  await page.locator('#leave-end').fill(iso(tue))
  await page.getByRole('button', { name: /Submit/ }).click()
  await expect(page.getByText('Leave request submitted!')).toBeVisible()
  const me = await apiAs(staffCreds)
  const mine = await (await me.get(`/api/leaves/history/${staff.id}`)).json()
  const req = mine.find((r) => r.leave_type === CODE)
  expect(req.days_requested).toBe(2)
  expect(req.status).toBe('pending')
  leaveId = req.id
  await me.dispose()
})

test('the manager approves it and the balance card shows 3 of 5 left', async ({ page, loginAs }) => {
  await loginAs(bossCreds, '/leaves')
  await page.getByRole('button', { name: 'Pending Approvals' }).click()
  const row = page.locator('tr', { hasText: `Staff ${tag}` })
  await expect(row).toContainText('Marriage Leave')
  await row.getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByText('Approved', { exact: true })).toBeVisible()

  const me = await apiAs(staffCreds)
  expect((await (await me.get(`/api/leaves/history/${staff.id}`)).json()).find((r) => r.id === leaveId).status).toBe('approved')
  await me.dispose()

  await loginAs(staffCreds, '/leaves')
  const card = page.getByTestId(`leave-balance-${CODE}`)
  await expect(card).toContainText('3')
  await expect(card).toContainText('/ 5 days')
  await expect(card).toContainText('Used: 2')
})

test('cancelling the approved leave puts the days back on the card', async ({ page, loginAs }) => {
  await loginAs(staffCreds, '/leaves')
  await page.getByRole('button', { name: 'My History' }).click()
  page.once('dialog', (d) => d.accept())
  await page.getByTestId(`leave-cancel-${leaveId}`).click()
  await expect(page.getByText('Leave cancelled')).toBeVisible()
  await page.getByRole('button', { name: 'My Balance' }).click()
  const card = page.getByTestId(`leave-balance-${CODE}`)
  await expect(card).toContainText('Used: 0')
  await expect(card).toContainText('5')
})

test('a half-pay leave type pays half for its days in payroll', async () => {
  for (const [code, name, pay] of [[HALF, 'Half Pay Leave', 'half'], [FULL, 'Full Pay Leave', 'full']]) {
    const r = await admin.post('/api/leaves/types', { data: { code, names: { en: `${name} ${tag}` }, kind: 'none', pay } })
    expect(r.status(), await r.text()).toBe(201)
  }
  const [a, b] = pastPair()
  const out = {}
  for (const [key, code] of [['half', HALF], ['full', FULL]]) {
    const e = await addPerson(`Pay${key}`, { monthly_salary: 30000 })
    const r = await admin.post('/api/leaves/request', { data: { employee_id: e.id, leave_type: code, start_date: iso(a), end_date: iso(b),
      reason: 'Payroll check' } })
    expect(r.status(), await r.text()).toBe(201)
    const req = await r.json()
    const ok = await admin.put(`/api/leaves/${req.id}/approve`, { data: {} })
    expect(ok.ok(), await ok.text()).toBeTruthy()
    const c = await admin.post(`/api/payroll/compute/${e.id}/${a.getMonth() + 1}/${a.getFullYear()}`, { data: {} })
    expect(c.ok(), await c.text()).toBeTruthy()
    out[key] = { days: req.days_requested, pay: await c.json() }
  }
  expect(out.half.days).toBe(out.full.days)
  expect(out.full.pay.paid_days - out.half.pay.paid_days).toBeCloseTo(0.5 * out.half.days, 5)
  expect(out.half.pay.gross_salary).toBeLessThan(out.full.pay.gross_salary)
})
