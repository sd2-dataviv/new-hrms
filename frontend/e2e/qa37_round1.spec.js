// Roadmap 37: the QA round 1 fixes as a tester meets them. Leave withdraw / cancel, HR's Log Attendance rules,
// employee master checks (loops, stale edits, limits, departments), exits, review cycles, vacancies, expenses
// and negative net pay. Own people and data (TAG), the demo people are left alone.
import { test, expect, apiAs, apiLogin, dbValue, ensureDepartment } from './fixtures.js'
import { openVacancy, hrApplicant, newPhone, closeVacancy } from './recruit.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PASS = 'Welcome@123'
const DEPT = `QA37 ${TAG}`
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const fromToday = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d) }
const TODAY = fromToday(0)

let admin
const P = {}                     // the people made here
let HOLIDAYS = new Set()

// Weekdays (Mon-Fri, not a Pune holiday) after or before today: workdays(+1)[0] is the next one
function workdays(dir, count) {
  const out = []
  const d = new Date()
  while (out.length < count) {
    d.setDate(d.getDate() + dir)
    const day = iso(d)
    if (d.getDay() !== 0 && d.getDay() !== 6 && !HOLIDAYS.has(day)) out.push(day)
  }
  return out
}

async function person(key, role, extra = {}) {
  const email = `q37.${key}.${TAG}@company.com`.toLowerCase()
  const r = await admin.post('/api/employees', { data: { name: `Q37 ${key} ${TAG}`, email, password: PASS, role,
    designation: 'QA', department: DEPT, monthly_salary: 20000, join_date: '2026-01-05', ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  P[key] = { ...(await r.json()), creds: { email, password: PASS } }
  return P[key]
}

async function signIn(page, creds, path) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
}

// An EmployeePick: type the name in its search box, then choose the person
async function pick(page, selectId, who) {
  await page.locator(`#${selectId} + input[type=search]`).fill(who.name)
  await page.locator(`#${selectId}`).selectOption(String(who.id))
}

async function leave(creds, start, end = start, type = 'casual') {
  const me = await apiAs(creds)
  const r = await me.post('/api/leaves/request', { data: { leave_type: type, start_date: start, end_date: end, reason: `QA37 ${TAG}` } })
  expect(r.status(), await r.text()).toBe(201)
  const out = await r.json()
  await me.dispose()
  return out
}

async function balance(api, id, type = 'casual') {
  return (await (await api.get(`/api/leaves/balance/${id}`)).json()).find((b) => b.leave_type === type)
}

const fieldError = (page, id) => page.locator(`#${id}-error`)


test.beforeAll(async () => {
  admin = await apiAs('admin')
  HOLIDAYS = new Set(dbValue("select coalesce(string_agg(date::text, ','), '') from holidays where location_id = 1 or location_id is null")
    .split(',').filter(Boolean))
  await ensureDepartment(admin, DEPT)
  await person('boss', 'manager')
  await person('staff', 'employee', { reporting_manager_id: P.boss.id })
  await person('att', 'employee')
  await person('mone', 'manager')
  await person('mtwo', 'manager', { reporting_manager_id: P.mone.id })
  await person('edit', 'employee')
  await person('joiner', 'employee', { join_date: fromToday(30) })
  await person('claims', 'employee')
  await person('pay', 'employee', { join_date: '2026-06-01' })
})

test.afterAll(async () => {
  try { if (P.pay) dbValue(`delete from payroll_records where employee_id = ${P.pay.id} and status <> 'final'`) } catch { /* kept */ }
  for (const p of Object.values(P)) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } }).catch(() => {})
  await admin.dispose()
})

/* ── A1 leave withdraw / cancel ─────────────────────────────────────────── */

test('the employee withdraws a pending leave from My History', async ({ page }) => {
  const [day] = workdays(1, 12).slice(-1)
  const lv = await leave(P.staff.creds, day)
  await signIn(page, P.staff.creds, '/leaves')
  await page.getByRole('tab', { name: 'My History' }).click()
  const btn = page.getByTestId(`leave-cancel-${lv.id}`)
  await expect(btn).toHaveText('Withdraw')
  await btn.click()
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText('Leave cancelled')).toBeVisible()
  await expect(btn).toHaveCount(0)
  await expect(page.locator('tbody tr').filter({ hasText: day })).toContainText('cancelled')
  const row = (await (await admin.get(`/api/leaves/history/${P.staff.id}`)).json()).find((x) => x.id === lv.id)
  expect(row.status).toBe('cancelled')
  expect(row.cancelled_by).toBe(P.staff.id)
})

test('an approved leave cancelled before it starts gives the days back to the balance', async ({ page }) => {
  const [a, b] = workdays(1, 6).slice(-2)
  test.skip(b.slice(0, 4) !== TODAY.slice(0, 4), 'the balance screen shows this year only')
  const before = (await balance(admin, P.staff.id)).used_days
  const lv = await leave(P.staff.creds, a, b)
  const boss = await apiAs(P.boss.creds)
  const ok = await boss.put(`/api/leaves/${lv.id}/approve`)
  expect(ok.status(), await ok.text()).toBe(200)
  expect((await ok.json()).status).toBe('approved')
  // the manager can't cancel it for them
  expect((await boss.put(`/api/leaves/${lv.id}/cancel`, { data: {} })).status()).toBe(403)
  await boss.dispose()

  await signIn(page, P.staff.creds, '/leaves')
  const card = page.locator('div[data-testid^="leave-balance-"]').filter({ hasText: 'Casual Leave' })
  await expect(card).toContainText(`Used: ${before + 2}`)
  await page.getByRole('tab', { name: 'My History' }).click()
  const btn = page.getByTestId(`leave-cancel-${lv.id}`)
  await expect(btn).toHaveText('Cancel Leave')
  await btn.click()
  await expect(page.getByTestId('confirm-dialog')).toContainText('go back to the balance')
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText('Leave cancelled')).toBeVisible()
  await page.getByRole('tab', { name: 'My Balance' }).click()
  await expect(card).toContainText(`Used: ${before}`)
  expect((await balance(admin, P.staff.id)).used_days).toBe(before)
})

test('a started leave: no button and a 409 for the employee, HR cancels it from their history', async ({ page, loginAs, browser }) => {
  const [day] = workdays(-1, 4).slice(-1)
  test.skip(day.slice(0, 7) !== TODAY.slice(0, 7), 'needs a weekday earlier this month')
  const lv = await leave(P.staff.creds, day)
  const boss = await apiAs(P.boss.creds)
  expect((await (await boss.put(`/api/leaves/${lv.id}/approve`)).json()).status).toBe('approved')
  await boss.dispose()
  const used = (await balance(admin, P.staff.id)).used_days

  const me = await apiAs(P.staff.creds)
  const own = await me.put(`/api/leaves/${lv.id}/cancel`, { data: {} })
  expect(own.status()).toBe(409)
  expect(await own.text()).toContain('ask HR to cancel it')
  await me.dispose()

  const ctx = await browser.newContext()
  const mine = await ctx.newPage()
  await signIn(mine, P.staff.creds, '/leaves')
  await mine.getByRole('tab', { name: 'My History' }).click()
  await expect(mine.locator('tbody tr').filter({ hasText: day })).toContainText('approved')
  await expect(mine.getByTestId(`leave-cancel-${lv.id}`)).toHaveCount(0)
  await ctx.close()

  const hr = await loginAs('admin', '/leaves')
  await expect(page.getByRole('tab', { name: 'Pending Approvals' })).toHaveAttribute('aria-selected', 'true')
  await page.getByRole('tab', { name: 'My History' }).click()
  await pick(page, 'leave-history-of', P.staff)
  const btn = page.getByTestId(`leave-cancel-${lv.id}`)
  await expect(btn).toHaveText('Cancel Leave')
  await btn.click()
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText('Leave cancelled')).toBeVisible()
  await expect(page.locator('tbody tr').filter({ hasText: day })).toContainText('cancelled')
  const row = (await (await admin.get(`/api/leaves/history/${P.staff.id}`)).json()).find((x) => x.id === lv.id)
  expect(row.status).toBe('cancelled')
  expect(row.cancelled_by).toBe(hr.id)
  expect((await balance(admin, P.staff.id)).used_days).toBe(used - 1)
})

test('leave can be booked up to the end of next year, not later', async () => {
  const next = Number(TODAY.slice(0, 4)) + 1
  const me = await apiAs(P.staff.creds)
  const late = await me.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: `${next + 1}-01-04`, end_date: `${next + 1}-01-05` } })
  expect(late.status()).toBe(400)
  expect(await late.text()).toContain(`31 Dec ${next}`)
  const ok = await me.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: `${next}-12-14`, end_date: `${next}-12-14` } })
  // 42: a year with no holidays yet waits for HR's list
  if (ok.status() === 400) { expect(await ok.text()).toContain(`${next} holidays aren't set up`); await me.dispose(); return }
  expect(ok.status(), await ok.text()).toBe(201)
  expect((await me.put(`/api/leaves/${(await ok.json()).id}/cancel`, { data: {} })).status()).toBe(200)
  await me.dispose()
})

/* ── A2 HR Log Attendance ───────────────────────────────────────────────── */

async function openLog(page) {
  await page.goto('/attendance')
  await page.getByRole('button', { name: 'Log Attendance' }).first().click()
  await expect(page.getByRole('dialog', { name: 'Log Attendance' })).toBeVisible()
}

test('Log Attendance: check-out before check-in and a future date are caught on the form', async ({ page, loginAs }) => {
  await loginAs('admin', '/dashboard')
  await openLog(page)
  const dlg = page.getByRole('dialog', { name: 'Log Attendance' })
  await pick(page, 'log-emp', P.att)
  await page.locator('#log-date').fill(fromToday(3))
  await page.locator('#log-in').fill('18:00')
  await page.locator('#log-out').fill('09:00')
  await dlg.getByRole('button', { name: 'Log Attendance' }).click()
  await expect(page.locator('#log-date')).toHaveAttribute('aria-invalid', 'true')
  await expect(fieldError(page, 'log-date')).toContainText('future')
  await expect(page.locator('#log-out')).toHaveAttribute('aria-invalid', 'true')
  await expect(fieldError(page, 'log-out')).toHaveText('Check-out must be after check-in')
  expect(dbValue(`select count(*) from attendance_logs where employee_id = ${P.att.id}`)).toBe('0')
})

test('Log Attendance: a day on approved leave is refused, a day with times asks to replace them', async ({ page, loginAs }) => {
  const [relogDay, leaveDay] = workdays(-1, 3).slice(1)
  const lv = await leave(P.att.creds, leaveDay)
  expect((await (await admin.put(`/api/leaves/${lv.id}/approve`)).json()).status).toBe('approved')
  const first = await admin.post('/api/attendance/log', { data: { employee_id: P.att.id, date: relogDay,
    login_time: `${relogDay}T09:00:00`, logout_time: `${relogDay}T18:00:00` } })
  expect(first.status(), await first.text()).toBe(200)

  await loginAs('admin', '/dashboard')
  await openLog(page)
  const dlg = page.getByRole('dialog', { name: 'Log Attendance' })
  await pick(page, 'log-emp', P.att)
  await page.locator('#log-date').fill(leaveDay)
  await page.locator('#log-in').fill('09:30')
  await page.locator('#log-out').fill('18:30')
  await dlg.getByRole('button', { name: 'Log Attendance' }).click()
  await expect(page.getByTestId('log-error')).toContainText(/approved casual leave/i)
  await expect(dlg).toBeVisible()

  await page.locator('#log-date').fill(relogDay)
  await page.locator('#log-in').fill('10:00')
  await page.locator('#log-out').fill('19:00')
  await dlg.getByRole('button', { name: 'Log Attendance' }).click()
  await expect(page.getByTestId('confirm-dialog')).toContainText('Replace them?')
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText('Logged!')).toBeVisible()
  expect(dbValue(`select to_char(login_time, 'HH24:MI') from attendance_logs where employee_id = ${P.att.id} and date = '${relogDay}'`)).toBe('10:00')
})

test('the Log Attendance API keeps the day editor rules and audits each save', async () => {
  const [day] = workdays(-1, 5).slice(-1)
  const log = (extra) => admin.post('/api/attendance/log', { data: { employee_id: P.att.id, date: day, ...extra } })
  const field = async (r) => { expect(r.status()).toBe(422); return (await r.json()).detail[0] }

  expect((await field(await log({ date: fromToday(2), login_time: `${fromToday(2)}T09:00:00` }))).msg).toContain('future')
  expect((await field(await log({ date: '2025-12-31', login_time: '2025-12-31T09:00:00' }))).msg).toContain('joined on')
  const late = await field(await log({ login_time: `${day}T09:00:00`, logout_time: `${day}T08:00:00` }))
  expect(late.loc).toEqual(['body', 'logout_time'])
  const lunch = await field(await log({ login_time: `${day}T09:00:00`, lunch_time: `${day}T20:00:00`, logout_time: `${day}T18:00:00` }))
  expect(lunch.loc).toEqual(['body', 'lunch_time'])
  const busy = await field(await log({ login_time: `${day}T09:00:00`, logout_time: `${day}T10:00:00`, active_minutes: 50, idle_minutes: 20 }))
  expect(busy.loc).toEqual(['body', 'active_minutes'])
  expect((await log({ active_minutes: 2000 })).status()).toBe(422)

  const ok = await log({ login_time: `${day}T09:00:00`, logout_time: `${day}T18:00:00` })
  expect(ok.status(), await ok.text()).toBe(200)
  const again = await log({ login_time: `${day}T08:00:00`, logout_time: `${day}T17:00:00` })
  expect(again.status()).toBe(409)
  expect((await again.json()).code).toBe('day_has_times')
  const replaced = await log({ login_time: `${day}T08:00:00`, logout_time: `${day}T17:00:00`, replace: true })
  expect(replaced.status(), await replaced.text()).toBe(200)
  const audits = dbValue(`select count(*) from audit_logs where action = 'attendance_logged' and details->>'employee_id' = '${P.att.id}' and details->>'date' = '${day}'`)
  expect(Number(audits)).toBe(2)
})

/* ── A3 / A5 / B3 employee master ───────────────────────────────────────── */

async function openEdit(page, who) {
  await page.goto('/employees')
  await page.getByLabel('Search employees').fill(who.name)
  await page.getByRole('button', { name: `Edit ${who.name}`, exact: true }).click()
  await expect(page.locator('#edit-user-form')).toBeVisible()
}

test('a reporting loop is refused on the Edit form, under Reports to', async ({ page, loginAs }) => {
  await loginAs('admin', '/dashboard')
  await openEdit(page, P.mone)
  await pick(page, 'emp-manager', P.mtwo)                  // Two already reports to One
  await page.getByRole('button', { name: 'Save Changes' }).click()
  await expect(page.locator('#emp-manager')).toHaveAttribute('aria-invalid', 'true')
  await expect(fieldError(page, 'emp-manager')).toContainText('loop')
  expect((await (await admin.get(`/api/employees/${P.mone.id}`)).json()).reporting_manager_id).toBeNull()
})

test('the API refuses reporting loops and inactive managers on create and edit', async () => {
  const loop = await admin.put(`/api/employees/${P.mone.id}`, { data: { reporting_manager_id: P.mtwo.id } })
  expect(loop.status()).toBe(422)
  expect((await loop.json()).detail[0].loc).toEqual(['body', 'reporting_manager_id'])
  const self = await admin.put(`/api/employees/${P.mone.id}`, { data: { reporting_manager_id: P.mone.id } })
  expect(self.status()).toBe(422)
  const gone = await admin.post('/api/employees', { data: { name: `Q37 gone ${TAG}`, email: `q37.gone.${TAG}@company.com`,
    password: PASS, role: 'manager', department: DEPT } })
  expect(gone.status()).toBe(201)
  const g = await gone.json()
  expect((await admin.put(`/api/employees/${g.id}`, { data: { is_active: false } })).status()).toBe(200)
  const under = await admin.post('/api/employees', { data: { name: `Q37 under ${TAG}`, email: `q37.under.${TAG}@company.com`,
    password: PASS, role: 'employee', department: DEPT, reporting_manager_id: g.id } })
  expect(under.status()).toBe(422)
  expect(await under.text()).toContain('not active')
})

test('a stale edit is refused (412) instead of overwriting the other change', async ({ page, loginAs }) => {
  await loginAs('admin', '/dashboard')
  await openEdit(page, P.edit)
  const other = await admin.put(`/api/employees/${P.edit.id}`, { data: { designation: `Fitter ${TAG}` } })
  expect(other.status()).toBe(200)
  await page.locator('#emp-designation').fill(`Welder ${TAG}`)
  await page.getByRole('button', { name: 'Save Changes' }).click()
  await expect(page.getByText(/was changed by someone else after you opened them/)).toBeVisible()
  expect((await (await admin.get(`/api/employees/${P.edit.id}`)).json()).designation).toBe(`Fitter ${TAG}`)

  // the version in the body works like If-Match; callers that send neither still save
  const now = await (await admin.get(`/api/employees/${P.edit.id}`)).json()
  expect((await admin.put(`/api/employees/${P.edit.id}`, { data: { designation: 'Old copy', version: 'not-the-version' } })).status()).toBe(412)
  expect((await admin.put(`/api/employees/${P.edit.id}`, { data: { designation: `Turner ${TAG}`, version: now.version } })).status()).toBe(200)
  expect((await admin.put(`/api/employees/${P.edit.id}`, { data: { designation: `Turner2 ${TAG}` } })).status()).toBe(200)
  const audit = JSON.parse(dbValue(`select details from audit_logs where action = 'employee_updated' and resource_id = '${P.edit.id}' order by id desc limit 1`))
  expect(audit.changes.designation).toEqual({ from: `Turner ${TAG}`, to: `Turner2 ${TAG}` })
})

test('Add Employee shows field errors for <, salary over 1 crore and a joining day out of range', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Add Employee' }).first().click()
  await expect(page.locator('#create-user-form')).toBeVisible()
  await expect(page.locator('#emp-name')).toHaveAttribute('maxlength', '100')
  await expect(page.locator('label[for="emp-name"]')).toHaveClass(/label-req/)
  await page.locator('#emp-name').fill('<b>Ravi</b>')
  await page.locator('#emp-email').fill(`q37.form.${TAG}@company.com`)
  await page.locator('#emp-monthly-salary').fill('10000001')
  await page.locator('#emp-joined').fill('1949-12-31')
  await page.getByRole('button', { name: 'Add Employee' }).last().click()
  await expect(page.locator('#emp-name')).toHaveAttribute('aria-invalid', 'true')
  await expect(fieldError(page, 'emp-name')).toHaveText("Can't contain < or >")
  await expect(page.locator('#emp-monthly-salary')).toHaveAttribute('aria-invalid', 'true')
  await expect(fieldError(page, 'emp-monthly-salary')).toContainText('or less')
  await expect(page.locator('#emp-joined')).toHaveAttribute('aria-invalid', 'true')
  await expect(fieldError(page, 'emp-joined')).toContainText('from 1950 to 180 days from today')
  await expect(page.locator('#emp-name')).toBeFocused()
  expect(dbValue(`select count(*) from employees where email = 'q37.form.${TAG}@company.com'`)).toBe('0')
})

test('Add Employee refuses an unknown department under the field; once added under Departments it saves', async ({ page, loginAs }) => {
  const dept = `QA37 New ${TAG}`
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Add Employee' }).first().click()
  await page.locator('#emp-name').fill(`Q37 newdept ${TAG}`)
  await page.locator('#emp-email').fill(`q37.newdept.${TAG}@company.com`)
  await page.locator('#emp-department').fill(dept)
  await page.getByRole('button', { name: 'Add Employee' }).last().click()
  await expect(page.locator('#emp-department')).toHaveAttribute('aria-invalid', 'true')
  await expect(fieldError(page, 'emp-department')).toContainText('add it under Organisation')
  await ensureDepartment(admin, dept)
  await page.locator('#emp-department').fill(dept.toLowerCase())             // any case
  await page.getByRole('button', { name: 'Add Employee' }).last().click()
  await expect(page.getByRole('heading', { name: 'User Created' })).toBeVisible()
  const id = Number(dbValue(`select id from employees where email = 'q37.newdept.${TAG}@company.com'`))
  P.newdept = { id }
  expect((await (await admin.get(`/api/employees/${id}`)).json()).department).toBe(dept)
})

test('the employee API answers bad master data with 422 field errors, never 500', async () => {
  const base = { email: `q37.api.${TAG}@company.com`, password: PASS, role: 'employee', department: DEPT }
  const bad = async (data, field) => {
    const r = await admin.post('/api/employees', { data: { name: `Q37 api ${TAG}`, ...base, ...data } })
    expect(r.status(), `${field}: ${await r.text()}`).toBe(422)
    expect((await r.json()).detail.map((d) => d.loc.at(-1))).toContain(field)
  }
  await bad({ name: 'N'.repeat(101) }, 'name')
  await bad({ designation: 'D'.repeat(101) }, 'designation')
  await bad({ department: 'X'.repeat(101) }, 'department')
  await bad({ department: `Nowhere ${TAG}` }, 'department')
  await bad({ name: 'Ravi <script>' }, 'name')
  await bad({ designation: '=HYPERLINK("x")' }, 'designation')
  await bad({ monthly_salary: 10_000_001 }, 'monthly_salary')
  await bad({ join_date: '1949-12-31' }, 'join_date')
  await bad({ join_date: fromToday(181) }, 'join_date')
  const ok = await admin.post('/api/employees', { data: { name: `Q37 api ${TAG}`, ...base, monthly_salary: 10_000_000, join_date: fromToday(180) } })
  expect(ok.status(), await ok.text()).toBe(201)
  P.api = await ok.json()

  const email = await admin.put(`/api/employees/${P.api.id}`, { data: { email: `q37.other.${TAG}@company.com` } })
  expect(email.status()).toBe(422)
  expect(await email.text()).toContain('Change email')
  expect((await admin.put(`/api/employees/${P.api.id}`, { data: { email: base.email.toUpperCase() } })).status()).toBe(200)
  expect((await admin.put(`/api/employees/${P.api.id}`, { data: { name: 'A'.repeat(101) } })).status()).toBe(422)
  expect((await admin.put(`/api/employees/${P.api.id}`, { data: { phone: '9'.repeat(300) } })).status()).toBe(422)
})

/* ── B4 exits ────────────────────────────────────────────────────────────── */

test('an exit with a last working day before the joining date is refused', async ({ page, loginAs }) => {
  await loginAs('admin', '/exits')
  await page.getByTestId('ex-start-open').click()
  const form = page.getByTestId('ex-start-form')
  await form.locator('#ex-employee').selectOption(String(P.joiner.id))
  await form.locator('#ex-kind').selectOption('end_of_contract')
  await form.locator('#ex-last-day').fill(fromToday(10))
  await page.getByTestId('ex-start-submit').click()
  await expect(form.locator('#ex-last-day')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#ex-last-day-error')).toContainText("can't be before they joined")
  expect(dbValue(`select count(*) from exit_cases where employee_id = ${P.joiner.id}`)).toBe('0')
})

/* ── B5 performance ──────────────────────────────────────────────────────── */

test('a review cycle: past due dates are refused, and a draft can be deleted', async ({ page, loginAs }) => {
  const name = `QA37 cycle ${TAG}`
  await loginAs('admin', '/performance?tab=cycles')
  await page.getByTestId('perf-new-open').click()
  const form = page.getByTestId('perf-new-cycle')
  await form.locator('#pc-name').fill(name)
  await form.locator('#pc-peer_due').fill(fromToday(-3))
  await page.getByTestId('perf-new-save').click()
  await expect(form.locator('#pc-peer_due')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#pc-peer_due-error')).toHaveText('A due date today or later')

  // the server says the same to a caller that skips the form
  const tpl = (await (await admin.get('/api/performance/templates')).json()).find((t) => t.kind === 'staff' && t.is_active)
  const year = TODAY.slice(0, 4)
  const api = await admin.post('/api/performance/cycles', { data: { name: `${name} api`, period_start: `${year}-01-01`, period_end: `${year}-12-31`,
    template_id: tpl.id, self_review: false, peer_due: fromToday(-3), manager_due: fromToday(20) } })
  expect(api.status()).toBe(422)
  expect((await api.json()).detail[0].loc.at(-1)).toBe('peer_due')

  await form.locator('#pc-peer_due').fill(fromToday(10))
  await page.getByTestId('perf-new-save').click()
  await expect(page).toHaveURL(/\/performance\/cycles\/\d+/)
  const id = Number(page.url().match(/cycles\/(\d+)/)[1])
  await page.getByTestId('cy-delete').click()
  await page.getByTestId('cy-delete-yes').click()
  await expect(page.getByText('Draft deleted')).toBeVisible()
  await expect(page).toHaveURL(/\/performance\?tab=cycles/)
  expect((await admin.get(`/api/performance/cycles/${id}`)).status()).toBe(404)
})

/* ── B7 hiring ───────────────────────────────────────────────────────────── */

test('closing a vacancy with an open applicant asks first, then closes it and rejects them', async ({ page, loginAs }) => {
  const v = await openVacancy(admin, `Q37${TAG}`, { questions: [] })
  const app = await hrApplicant(admin, { name: `Q37 Applicant ${TAG}`, phone: newPhone(), vacancy_id: v.id })
  try {
    const raw = await admin.post(`/api/recruit/vacancies/${v.id}/status`, { data: { status: 'closed' } })
    expect(raw.status()).toBe(409)
    expect((await raw.json()).detail.open_applications).toBe(1)

    await loginAs('admin', `/hiring/vacancies/${v.id}`)
    await page.getByTestId('vacancy-status-closed').click()
    await page.getByTestId('vacancy-status-confirm-ok').click()
    const ask = page.getByTestId('vacancy-reject-open')
    await expect(ask).toContainText('1 application is still open')
    await ask.getByTestId('vacancy-reject-msg').fill(`Thank you for applying (${TAG}); this role is now closed.`)
    await page.getByTestId('vacancy-reject-open-ok').click()
    await expect(page.getByTestId('vacancy-status')).toContainText(/closed/i)
    expect(dbValue(`select stage from applications where id = ${app.application_id}`)).toBe('rejected')
  } finally {
    await closeVacancy(admin, v.id)
  }
})

/* ── B6 expenses ─────────────────────────────────────────────────────────── */

test('expense lines with the same date, category and amount are flagged as possible duplicates', async ({ page }) => {
  const [day] = workdays(-1, 2).slice(-1)
  const me = await apiAs(P.claims.creds)
  const claim = async (title) => {
    const r = await me.post('/api/expenses/claims', { data: { title } })
    expect(r.status(), await r.text()).toBe(201)
    return r.json()
  }
  const line = async (c, merchant) => {
    const r = await me.post(`/api/expenses/claims/${c.id}/lines`, { data: { date: day, category: 'other', description: 'Stationery',
      merchant, amount: 240 } })
    expect(r.status(), await r.text()).toBe(201)
  }
  const first = await claim(`Q37 first ${TAG}`)
  await line(first, 'Shop A')
  await line(first, 'Shop B')
  const second = await claim(`Q37 second ${TAG}`)
  await line(second, 'Shop C')
  await me.dispose()

  await signIn(page, P.claims.creds, `/expenses/claims/${first.id}`)
  await expect(page.getByTestId('claim-flags')).toContainText('possible duplicate, the same date, category and amount as a line in this claim')
  await page.goto(`/expenses/claims/${second.id}`)
  await expect(page.getByTestId('claim-flags')).toContainText(`possible duplicate, the same date, category and amount as a line in claim #${first.id}`)
})

/* ── A6 negative net pay ─────────────────────────────────────────────────── */

// Deductions entered at compute are capped at 50 % of wages, so a negative net can't be typed in: the
// payslip is made negative in the database to check that finalise refuses it.
test('deductions over half the wages are capped with a warning; a negative net pay is not finalised', async ({ page, loginAs }) => {
  const logged = await admin.post('/api/attendance/log', { data: { employee_id: P.pay.id, date: '2026-07-01',
    login_time: '2026-07-01T09:00:00', logout_time: '2026-07-01T18:00:00' } })
  expect(logged.status(), await logged.text()).toBe(200)
  await loginAs('admin', '/payroll?tab=one')
  await pick(page, 'pay-employee', P.pay)
  await page.locator('#pay-month').selectOption('7')
  await page.locator('#pay-year').fill('2026')
  await page.locator('#pay-deductions').fill('100000')
  await page.getByRole('button', { name: 'Compute Payroll' }).click()
  await expect(page.getByTestId('payroll-warning').filter({ hasText: 'may not pass 50% of wages' })).toBeVisible()

  const rec = JSON.parse(dbValue(`select row_to_json(r) from (select id, gross_salary, net_salary from payroll_records
    where employee_id = ${P.pay.id} and month = 7 and year = 2026) r`))
  expect(rec.net_salary).toBeGreaterThanOrEqual(0)
  dbValue(`update payroll_records set net_salary = -500 where id = ${rec.id}`)
  const fin = await admin.post('/api/payroll/finalise', { data: { record_ids: [rec.id] } })
  expect(fin.status()).toBe(409)
  expect(await fin.text()).toContain('Net pay is negative')
  expect(dbValue(`select status from payroll_records where id = ${rec.id}`)).not.toBe('final')
})
