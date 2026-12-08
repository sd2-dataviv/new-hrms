// Phase 5 A: short leave, comp-off, HR's second approval, the weekly-off
// scheduler and the year-end carry-forward. Own manager and staff member.
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const bossCreds = { email: `lx.boss.${tag}@company.com`, password: 'Welcome@123' }
const staffCreds = { email: `lx.staff.${tag}@company.com`, password: 'Welcome@123' }
let admin, boss, staff

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const nextMonday = (weeks = 0) => {
  const d = new Date(); d.setDate(d.getDate() + 1)
  while (d.getDay() !== 1) d.setDate(d.getDate() + 1)
  d.setDate(d.getDate() + 7 * weeks)
  return d
}
const lastSunday = () => { const d = new Date(); d.setDate(d.getDate() - (d.getDay() || 7)); return d }

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const mk = async (creds, role, extra = {}) => {
    const r = await admin.post('/api/employees', { data: { name: `LX ${role} ${tag}`, ...creds, role, designation: role, ...extra } })
    expect(r.status(), await r.text()).toBe(201)
    return r.json()
  }
  boss = await mk(bossCreds, 'manager')
  staff = await mk(staffCreds, 'employee', { reporting_manager_id: boss.id })
  const sun = iso(lastSunday())
  expect((await admin.post('/api/attendance/log', { data: {
    employee_id: staff.id, date: sun, login_time: `${sun}T10:00:00`, logout_time: `${sun}T19:00:00` } })).ok()).toBeTruthy()
})

test.afterAll(async () => {
  for (const e of [staff, boss]) {
    if (e && (await admin.delete(`/api/employees/${e.id}`)).status() !== 204) {
      await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
    }
  }
  await admin.dispose()
})

test('an employee asks for a short leave of a few hours', async ({ page, loginAs }) => {
  await loginAs(staffCreds, '/leaves')
  await expect(page.getByTestId('short-left')).toHaveText('4 h')
  await page.getByRole('button', { name: 'Request Leave' }).click()
  await page.locator('label:has-text("Leave Type") + select').selectOption('short')
  await expect(page.locator('#leave-duration')).toHaveCount(0)
  await page.locator('label:has-text("Day") + input').fill(iso(nextMonday(1)))
  await page.locator('#short-from').fill('10:00')
  await page.locator('#short-to').fill('12:00')
  await page.getByRole('button', { name: /Submit/ }).click()
  await expect(page.getByText('Leave request submitted!')).toBeVisible()
  await expect(page.getByText('2 h (10:00–12:00)')).toBeVisible()
})

test('a worked Sunday is claimed as comp-off and the manager approves it', async ({ page, loginAs, browser }) => {
  await loginAs(staffCreds, '/leaves')
  await page.getByRole('button', { name: 'Comp-off', exact: true }).click()
  const eligible = page.getByTestId('comp-off-eligible')
  await expect(eligible).toContainText(/Weekly off|Holiday/)      // a Sunday can also be a holiday (e.g. Diwali 2026)
  await eligible.getByRole('button', { name: 'Claim' }).click()
  await expect(page.getByTestId('comp-off-mine')).toContainText('pending')

  const ctx = await browser.newContext()
  const bp = await ctx.newPage()
  const { apiLogin } = await import('./fixtures.js')
  const s = await apiLogin(bossCreds)
  await bp.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await bp.goto(`${process.env.E2E_BASE_URL || 'http://localhost:5185'}/leaves`)
  await bp.getByRole('button', { name: 'Pending Approvals' }).click()
  const queue = bp.getByTestId('comp-off-queue')
  await expect(queue).toContainText(`LX employee ${tag}`)
  await queue.getByRole('button', { name: `Approve comp-off for LX employee ${tag}` }).click()
  await expect(bp.getByText('Comp-off approved')).toBeVisible()
  await ctx.close()

  await page.reload()                      // the manager approved it in another browser
  await page.getByRole('button', { name: 'My Balance' }).click()
  await expect(page.getByTestId('comp-off-left')).toHaveText('1')
})

test('a long leave needs HR after the manager', async ({ page, loginAs }) => {
  const me = await apiAs(staffCreds)
  const mon = nextMonday(2)
  const end = new Date(mon); end.setDate(end.getDate() + 3)
  const r = await me.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: iso(mon), end_date: iso(end) } })
  expect(r.status(), await r.text()).toBe(201)
  const leave = await r.json()
  const bossApi = await apiAs(bossCreds)
  expect((await (await bossApi.put(`/api/leaves/${leave.id}/approve`)).json()).status).toBe('pending_hr')
  await bossApi.dispose(); await me.dispose()

  await loginAs('admin', '/leaves')
  await expect(page.getByTestId(`pending-hr-${leave.id}`)).toContainText('needs HR')
  await page.getByTestId(`pending-hr-${leave.id}`).locator('xpath=ancestor::tr').getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByText('Approved', { exact: true })).toBeVisible()
  expect((await (await admin.get(`/api/leaves/history/${staff.id}`)).json()).find((x) => x.id === leave.id).status).toBe('approved')
})

test('HR moves one person\'s weekly off on the Roster', async ({ page, loginAs }) => {
  const sunday = new Date(nextMonday(1)); sunday.setDate(sunday.getDate() - 1)
  const monday = new Date(sunday); monday.setDate(monday.getDate() - 6)
  await loginAs('admin', '/shifts')
  await page.getByRole('tab', { name: 'Roster' }).click()
  await page.getByRole('button', { name: 'Next week' }).click()
  const cell = page.getByTestId(`cell-${staff.id}-${iso(sunday)}`)
  await expect(cell.getByText('Off', { exact: true })).toBeVisible()
  await cell.hover()
  await cell.getByRole('button', { name: `Make ${iso(sunday)} a working day for LX employee ${tag}` }).click()
  await expect(page.getByText(/is now a working day/)).toBeVisible()
  await expect(cell.getByText('Off', { exact: true })).toHaveCount(0)
  await cell.hover()
  await cell.getByRole('button', { name: `Reset ${iso(sunday)} for LX employee ${tag}` }).click()
  await expect(cell.getByText('Off', { exact: true })).toBeVisible()
  void monday
})

test('HR runs the year-end carry-forward', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves')
  const box = page.getByTestId('year-end')
  await box.locator('#ye-year').fill(String(new Date().getFullYear() + 1))
  await box.getByRole('button', { name: 'Run year-end' }).click()
  await expect(page.getByText(/Carried [\d.]+ day\(s\) from \d{4} into \d{4}/)).toBeVisible()
})
