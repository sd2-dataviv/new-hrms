// Roadmap 37, the items round 1 left to unit tests: leave across the new year (B2), reporting loops in bulk
// import (A3), a joining date before today in hiring (B7) and deleting a review cycle (B5). Own people and data (TAG).
import { test, expect, apiAs, apiLogin, dbValue, ensureDepartment } from './fixtures.js'
import { openVacancy, hrApplicant, newPhone } from './recruit.js'

const TAG = Math.random().toString(36).slice(2, 7)
const CODE = TAG.toUpperCase()
const PASS = 'Welcome@123'
const DEPT = `QA37x ${TAG}`
const CYCLE_DEPT = `QA37x Cycle ${TAG}`
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const fromToday = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d) }
const TODAY = fromToday(0)
const Y = Number(TODAY.slice(0, 4))

let admin
const people = []
const made = { leaves: [], candidates: [], vacancies: [], cycles: [], applications: [] }

async function person(key, extra = {}) {
  const email = `q37x.${key}.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Q37x ${key} ${TAG}`, email, password: PASS, role: 'employee',
    designation: 'QA', department: DEPT, monthly_salary: 20000, join_date: '2026-01-05', ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const p = { ...(await r.json()), creds: { email, password: PASS } }
  people.push(p)
  return p
}

async function signIn(page, creds, path) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  await ensureDepartment(admin, CYCLE_DEPT)
})

test.afterAll(async () => {
  for (const id of made.leaves) await admin.put(`/api/leaves/${id}/cancel`, { data: { note: 'test clean-up' } }).catch(() => {})
  for (const id of made.applications) {           // a joiner a failed check let through
    try { const c = dbValue(`select candidate_id from applications where id = ${id}`); if (c) made.candidates.push(Number(c)) } catch { /* kept */ }
  }
  for (const id of new Set(made.candidates)) await admin.post(`/api/candidates/${id}/drop`, { data: { reason: 'test clean-up' } }).catch(() => {})
  for (const id of made.vacancies) {
    await admin.post(`/api/recruit/vacancies/${id}/status`, { data: { status: 'closed', reject_open: true, message: `Closed (${TAG}).` } }).catch(() => {})
  }
  for (const id of made.cycles) {
    try { dbValue(`delete from review_forms where cycle_id = ${id}; delete from review_cycles where id = ${id}`) } catch { /* kept */ }
  }
  for (const p of people) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } }).catch(() => {})
  await admin.dispose()
})

/* ── B2 leave across the new year: each year's own balance ──────────────── */

const FROM = `${Y}-12-30`
const TO = `${Y + 1}-01-04`

function yearBalance(id, year) {
  return JSON.parse(dbValue(`select row_to_json(b) from (select total_days, used_days, lop_days from leave_balances
    where employee_id = ${id} and leave_type = 'casual' and year = ${year}) b`) || 'null')
}

// The employee books casual leave over the new year on Request Leave; returns the request and its days per year
async function bookOverNewYear(page, who) {
  await signIn(page, who.creds, '/leaves')
  await page.getByRole('button', { name: 'Request Leave', exact: true }).click()
  await page.locator('#leave-type').selectOption('casual')
  await page.locator('#leave-start').fill(FROM)
  await page.locator('#leave-end').fill(TO)
  await page.locator('#leave-reason').fill(`Year end trip ${TAG}`)
  await page.getByRole('button', { name: 'Submit Request' }).click()
  await expect(page.getByText('Leave request submitted!')).toBeVisible()
  const row = page.locator('tbody tr').filter({ hasText: FROM })
  await expect(row).toContainText(TO)
  const lv = (await (await admin.get(`/api/leaves/history/${who.id}`)).json()).find((x) => x.start_date === FROM)
  made.leaves.push(lv.id)
  const years = JSON.parse(dbValue(`select ledger from leave_requests where id = ${lv.id}`)).years
  const part = Object.fromEntries(years.map((p) => [p.year, p]))
  expect(Object.keys(part).map(Number)).toEqual([Y, Y + 1])
  expect(part[Y].days + part[Y + 1].days).toBe(lv.days_requested)
  return { lv, row, part }
}

test('leave over the new year with one day left this year: this year\'s extra days are unpaid (LOP), next year\'s are paid', async ({ page, loginAs, browser }) => {
  test.skip(TODAY.slice(5, 7) !== '12', 'needs December: a December joiner has 1 casual day this year')
  const p = await person('dec', { join_date: `${Y}-12-01` })
  const casual = (await (await admin.get(`/api/leaves/balance/${p.id}`)).json()).find((b) => b.leave_type === 'casual')
  expect(casual.total_days).toBe(1)

  const ctx = await browser.newContext()
  const mine = await ctx.newPage()
  const { lv, row, part } = await bookOverNewYear(mine, p)
  expect(part[Y].days).toBeGreaterThan(1)
  expect(part[Y].lop).toBe(part[Y].days - 1)                    // only 1 day this year
  expect(part[Y + 1].lop).toBe(0)                               // next year has the full 12
  expect(lv.is_lop).toBe(true)
  expect(lv.lop_days).toBe(part[Y].days - 1)
  await expect(row).toContainText(`${part[Y].days - 1}d LOP`)
  await expect(row).toContainText('pending')

  // HR sees the unpaid part in the queue and approves it
  await loginAs('admin', '/leaves')
  await expect(page.getByRole('button', { name: 'Pending Approvals' })).toHaveAttribute('aria-pressed', 'true')
  const queued = page.locator('tbody tr').filter({ hasText: p.name })
  await expect(queued).toContainText(`${part[Y].days - 1}d LOP`)
  await queued.getByRole('button', { name: 'Approve' }).click()
  await expect(queued).toHaveCount(0)
  expect((await (await admin.get(`/api/leaves/history/${p.id}`)).json()).find((x) => x.id === lv.id).status).toBe('approved')

  // each year drops by its own days: this year 1 paid + the rest unpaid, next year all paid
  await mine.reload()
  await mine.getByRole('button', { name: 'My Balance' }).click()
  const card = mine.locator('div[data-testid^="leave-balance-"]').filter({ hasText: 'Casual Leave' })
  await expect(card).toContainText('Used: 1')
  await expect(card).toContainText(`LOP: ${part[Y].days - 1}d`)
  await expect(card).toContainText('/ 1 days')
  await ctx.close()
  expect(yearBalance(p.id, Y)).toEqual({ total_days: 1, used_days: 1, lop_days: part[Y].days - 1 })
  expect(yearBalance(p.id, Y + 1)).toEqual({ total_days: 12, used_days: part[Y + 1].days, lop_days: 0 })
})

test('leave over the new year with enough days in both years is paid, and each year\'s balance drops by its own days', async ({ page }) => {
  test.skip(TODAY.slice(5, 10) > '12-29', 'the leave starts on 30 Dec')
  const p = await person('both')
  const { lv, row, part } = await bookOverNewYear(page, p)
  expect(lv.is_lop).toBe(false)
  expect(part[Y].lop + part[Y + 1].lop).toBe(0)
  await expect(row).not.toContainText('LOP')
  expect(yearBalance(p.id, Y + 1)).toEqual({ total_days: 12, used_days: 0, lop_days: 0 })    // booked, not yet used

  const ok = await admin.put(`/api/leaves/${lv.id}/approve`)
  expect(ok.status(), await ok.text()).toBe(200)
  expect((await ok.json()).status).toBe('approved')

  await page.getByRole('button', { name: 'My Balance' }).click()
  const card = page.locator('div[data-testid^="leave-balance-"]').filter({ hasText: 'Casual Leave' })
  await expect(card).toContainText(`Used: ${part[Y].days}`)
  await expect(card).toContainText(String(12 - part[Y].days))
  await expect(card).not.toContainText('LOP')
  expect(yearBalance(p.id, Y)).toEqual({ total_days: 12, used_days: part[Y].days, lop_days: 0 })
  expect(yearBalance(p.id, Y + 1)).toEqual({ total_days: 12, used_days: part[Y + 1].days, lop_days: 0 })
})

/* ── A3 reporting loops in bulk import ──────────────────────────────────── */

const csvFile = (lines) => ({ name: `loop-${TAG}.csv`, mimeType: 'text/csv', buffer: Buffer.from(lines.join('\n')) })

async function checkFile(page, file) {
  await page.goto('/employees/import')
  await expect(page.getByTestId('import-form-employees')).toBeVisible()
  await page.locator('#import-file-employees').setInputFiles(file)
  await page.getByRole('button', { name: 'Check File' }).click()
  await expect(page.getByTestId('import-summary')).toBeVisible()
  return page.getByTestId('import-errors').locator('tbody tr')
}

test('bulk import: two new people who report to each other get a row error each, and nothing is saved', async ({ page, loginAs }) => {
  const A = `Q37XA${CODE}`, B = `Q37XB${CODE}`
  const file = csvFile(['employee_code,name,department,join_date,manager_code',
    `${A},Loop A ${TAG},${DEPT},${TODAY},${B}`,
    `${B},Loop B ${TAG},${DEPT},${TODAY},${A}`])
  await loginAs('admin', '/dashboard')
  const errors = await checkFile(page, file)
  await expect(errors).toHaveCount(2)
  for (const [i, n] of [[0, '2'], [1, '3']]) {
    await expect(errors.nth(i).locator('td').nth(0)).toHaveText(n)
    await expect(errors.nth(i).locator('td').nth(1)).toHaveText("Manager's employee code")
    await expect(errors.nth(i).locator('td').nth(2)).toContainText('reporting loop')
  }
  await expect(page.getByTestId('import-preview')).toHaveCount(0)
  await expect(page.getByTestId('import-run')).toBeDisabled()
  await expect(page.getByTestId('import-run')).toContainText('Import 0 Rows')
  expect(dbValue(`select count(*) from employees where employee_code in ('${A}', '${B}')`)).toBe('0')

  // the import itself (a caller that skips the check) saves nothing either
  const run = await admin.post('/api/imports/employees', { multipart: { file, mode: 'valid_only' } })
  expect(run.status()).toBe(400)
  expect(await run.text()).toContain('No row can be imported')
  expect(dbValue(`select count(*) from employees where employee_code in ('${A}', '${B}')`)).toBe('0')
})

test('bulk import: a row making a manager report to their own report is refused, and their record is unchanged', async ({ page, loginAs }) => {
  const lead = await person('lead', { role: 'manager', employee_code: `Q37XM${CODE}` })
  const crew = await person('crew', { employee_code: `Q37XR${CODE}`, reporting_manager_id: lead.id })
  const file = csvFile(['employee_code,designation,manager_code', `${lead.employee_code},Line Head ${TAG},${crew.employee_code}`])
  await loginAs('admin', '/dashboard')
  const errors = await checkFile(page, file)
  await expect(errors).toHaveCount(1)
  await expect(errors.first().locator('td').nth(0)).toHaveText('2')
  await expect(errors.first().locator('td').nth(1)).toHaveText("Manager's employee code")
  await expect(errors.first().locator('td').nth(2)).toContainText('reporting loop')
  await expect(page.getByTestId('import-run')).toBeDisabled()

  const run = await admin.post('/api/imports/employees', { multipart: { file, mode: 'valid_only' } })
  expect(run.status()).toBe(400)
  const now = await (await admin.get(`/api/employees/${lead.id}`)).json()
  expect(now.reporting_manager_id).toBeNull()
  expect(now.designation).toBe('QA')
  expect((await (await admin.get(`/api/employees/${crew.id}`)).json()).reporting_manager_id).toBe(lead.id)
})

/* ── B7 hiring: a joining date before today ─────────────────────────────── */

test('Joiners: a joining day before today is refused on Add a Joiner and by the API; today saves', async ({ page, loginAs }) => {
  const sites = await (await admin.get('/api/locations')).json()
  const site = (Array.isArray(sites) ? sites : sites.locations)[0]
  const yesterday = fromToday(-1)
  await loginAs('admin', '/joiners?add=1')
  await expect(page.getByTestId('joiner-form')).toBeVisible()
  await page.locator('#jn-name').fill(`Q37x Joiner ${TAG}`)
  await page.locator('#jn-phone').fill(newPhone())
  await page.locator('#jn-site').selectOption(String(site.id))
  await page.locator('#jn-designation').fill('Fitter')
  await page.locator('#jn-basis').selectOption('daily')
  await page.locator('#jn-rate').fill('650')
  await page.locator('#jn-joining').fill(yesterday)
  await page.getByTestId('jn-save').click()
  await expect(page.locator('#jn-joining')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#jn-joining-error')).toHaveText('Choose today or a later day.')
  await expect(page.locator('#jn-joining')).toBeFocused()
  expect(dbValue(`select count(*) from candidates where name = 'Q37x Joiner ${TAG}'`)).toBe('0')

  // the server says the same to a caller that skips the form
  const body = { name: `Q37x Api ${TAG}`, phone: newPhone(), location_id: site.id, designation: 'Fitter', pay_basis: 'daily', pay_rate: 650 }
  const raw = await admin.post('/api/candidates', { data: { ...body, joining_date: yesterday } })
  expect(raw.status()).toBe(422)
  expect((await raw.json()).detail[0]).toMatchObject({ loc: ['body', 'joining_date'], msg: 'Choose today or a later day' })

  await page.locator('#jn-joining').fill(TODAY)
  await page.getByTestId('jn-save').click()
  await expect(page.getByTestId('joiner-detail')).toBeVisible()
  const id = Number(page.url().match(/joiners\/(\d+)/)[1])
  made.candidates.push(id)
  // moving it into the past on an edit is refused too
  const moved = await admin.put(`/api/candidates/${id}`, { data: { joining_date: yesterday } })
  expect(moved.status()).toBe(422)
  expect((await moved.json()).detail[0].loc.at(-1)).toBe('joining_date')
  expect((await (await admin.get(`/api/candidates/${id}`)).json()).joining_date.slice(0, 10)).toBe(TODAY)
})

test('Hiring: Select with a joining date before today is refused under the field and makes no joiner', async ({ page, loginAs }) => {
  const v = await openVacancy(admin, `Q37X${CODE}`, { questions: [] })
  made.vacancies.push(v.id)
  const app = await hrApplicant(admin, { name: `Q37x Pick ${TAG}`, phone: newPhone(), vacancy_id: v.id })
  made.applications.push(app.application_id)
  const joinerOf = () => dbValue(`select coalesce(candidate_id::text, '') from applications where id = ${app.application_id}`)

  await loginAs('admin', `/hiring/applicants/${app.applicant.id}?application=${app.application_id}`)
  await page.getByTestId(`application-detail-${app.application_id}`).getByTestId('application-select').click()
  await expect(page.getByTestId('select-dialog')).toBeVisible()
  await page.getByTestId('select-joining').fill(fromToday(-1))
  await page.getByTestId('select-save').click()
  await expect(page.locator('#sel-joining_date')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#sel-joining_date-error')).toContainText('Choose today or a later day')
  await expect(page.getByTestId('select-done')).toHaveCount(0)
  expect(joinerOf()).toBe('')

  // the server says the same to a caller that skips the dialog
  const raw = await admin.post(`/api/recruit/interviews/applications/${app.application_id}/select`, {
    data: { joining_date: fromToday(-1), pay_basis: 'monthly', monthly_salary: 19000 } })
  expect(raw.status(), await raw.text()).toBe(422)
  expect((await raw.json()).detail[0].loc.at(-1)).toBe('joining_date')
  expect(joinerOf()).toBe('')

  await page.getByTestId('select-joining').fill(fromToday(14))
  await page.getByTestId('select-save').click()
  await expect(page.getByTestId('select-done')).toBeVisible()
  const href = await page.getByTestId('select-open-joiner').getAttribute('href')
  made.candidates.push(Number(href.match(/joiners\/(\d+)/)[1]))
  expect(joinerOf()).toBe(href.match(/joiners\/(\d+)/)[1])
})

/* ── B5 review cycles: only a draft is deleted ──────────────────────────── */

async function draftCycle(name, deptId) {
  const tpl = (await (await admin.get('/api/performance/templates')).json()).find((t) => t.kind === 'staff' && t.is_active)
  const r = await admin.post('/api/performance/cycles', { data: { name, period_start: `${Y}-01-01`, period_end: `${Y}-12-31`,
    template_id: tpl.id, department_ids: [deptId], self_review: false, manager_due: fromToday(20) } })
  expect(r.status(), await r.text()).toBe(201)
  const c = await r.json()
  made.cycles.push(c.id)
  return c
}

test('a launched review cycle has no Delete and the API answers 409; a draft deletes', async ({ page, loginAs }) => {
  const dept = (await (await admin.get('/api/departments')).json()).departments.find((d) => d.name === CYCLE_DEPT)
  const rated = await person('rated', { department: CYCLE_DEPT, join_date: '2025-01-06' })    // long past probation
  expect((await (await admin.get(`/api/employees/${rated.id}`)).json()).employment_status).not.toBe('probation')
  const live = await draftCycle(`QA37x live ${TAG}`, dept.id)

  await loginAs('admin', `/performance/cycles/${live.id}`)
  await expect(page.getByTestId('cy-preview-count')).toContainText('1 person')
  await expect(page.getByTestId('cy-delete')).toBeVisible()                 // a draft can be deleted
  await page.getByTestId('cy-launch').click()
  await page.getByTestId('cy-launch-yes').click()
  await expect(page.getByText('Launched: 1 people told')).toBeVisible()
  await expect(page.getByTestId('cy-status')).toContainText(/open/i)
  await page.getByTestId('cy-tab-setup').click()
  await expect(page.getByText('Launched: who is in it and the forms are fixed')).toBeVisible()
  await expect(page.getByTestId('cy-delete')).toHaveCount(0)

  const del = await admin.delete(`/api/performance/cycles/${live.id}`)
  expect(del.status()).toBe(409)
  expect(await del.text()).toContain('This cycle is open: only a draft can be deleted')
  const still = await admin.get(`/api/performance/cycles/${live.id}`)
  expect(still.status()).toBe(200)
  expect((await still.json()).status).toBe('open')
  expect(dbValue(`select count(*) from review_forms where cycle_id = ${live.id}`)).toBe('1')

  const draft = await draftCycle(`QA37x draft ${TAG}`, dept.id)
  await page.goto(`/performance/cycles/${draft.id}`)
  await page.getByTestId('cy-delete').click()
  await page.getByTestId('cy-delete-yes').click()
  await expect(page.getByText('Draft deleted')).toBeVisible()
  await expect(page).toHaveURL(/\/performance\?tab=cycles/)
  expect((await admin.get(`/api/performance/cycles/${draft.id}`)).status()).toBe(404)
  expect(dbValue(`select count(*) from audit_logs where action = 'review_cycle_deleted' and resource_id = '${draft.id}'`)).toBe('1')
})
