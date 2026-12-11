// Phase 15 B smoke: the performance pages open; HR launches a small cycle (one department, made here) through the API;
// a shop-floor worker does the self review on a 390 px phone; the manager reviews on the screen; HR calibrates and
// releases; the worker sees the rating and acknowledges it.
import { test, expect, apiAs, apiLogin, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const DEPT = `Perf Line ${TAG}`
const WORKER_KEYS = ['attendance', 'skill', 'safety', 'quality', 'teamwork']
const iso = (d) => d.toISOString().slice(0, 10)
const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d) }
let admin, mgrCreds, workerCreds, mgr, worker, workerId, cycleId, formId
const made = []

test.describe.configure({ mode: 'serial' })

async function person(body) {
  // joined two years ago: a new hire starts on probation (39), and people on probation are left out of a cycle
  const r = await admin.post('/api/employees', { data: { password: 'Welcome@123', designation: 'Operator', department: DEPT,
    join_date: `${new Date().getFullYear() - 2}-01-02`, ...body } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const p = await r.json()
  made.push(p.id)
  return p
}

async function phone(browser, creds, user) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const { token, refresh } = await apiLogin(creds)
  await page.addInitScript(([t, r, u]) => {
    localStorage.setItem('token', t); localStorage.setItem('refresh_token', r); localStorage.setItem('user', JSON.stringify(u))
  }, [token, refresh, user])
  return { ctx, page }
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  mgrCreds = { email: `perf.mgr.${TAG}@company.com`, password: 'Welcome@123' }
  workerCreds = { email: `perf.worker.${TAG}@company.com`, password: 'Welcome@123' }
  const m = await person({ name: `Perf Manager ${TAG}`, email: mgrCreds.email, role: 'manager' })
  workerId = (await person({ name: `Perf Worker ${TAG}`, email: workerCreds.email, role: 'employee', pay_basis: 'daily', pay_rate: 700,
    reporting_manager_id: m.id })).id
  mgr = await apiAs(mgrCreds)
  worker = await apiAs(workerCreds)
})

test.afterAll(async () => {
  if (cycleId) await admin.post(`/api/performance/cycles/${cycleId}/close`)
  for (const id of made) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
})

test('the pages open without errors', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/performance')
  await expect(page.getByTestId('performance-page')).toBeVisible()
  await page.getByTestId('perf-tab-cycles').click()
  await expect(page.getByTestId('perf-cycles').or(page.getByTestId('perf-cycles-empty'))).toBeVisible()
  await page.getByTestId('perf-new-open').click()
  await page.getByTestId('perf-new-save').click()                        // empty name: the field says so
  await expect(page.locator('#pc-name-error')).toBeVisible()
  await expect(page.locator('#pc-name')).toBeFocused()
  expect(errors).toEqual([])
})

test('HR launches a small cycle (one department)', async () => {
  const templates = await (await admin.get('/api/performance/templates')).json()
  const staff = templates.find((t) => t.kind === 'staff')
  const shop = templates.find((t) => t.kind === 'worker')
  const depts = await (await admin.get('/api/departments')).json()
  const dept = depts.departments.find((d) => d.name === DEPT)
  expect(dept, 'the department made with the people').toBeTruthy()
  const year = new Date().getFullYear()
  const r = await admin.post('/api/performance/cycles', { data: {
    name: `Smoke review ${TAG}`, period_start: `${year}-01-01`, period_end: `${year}-12-31`, template_id: staff.id,
    worker_template_id: shop.id, department_ids: [dept.id], self_due: inDays(7), manager_due: inDays(14),
    calibration_due: inDays(21), release_due: inDays(28) } })
  expect(r.status(), await r.text()).toBe(201)
  cycleId = (await r.json()).id
  const preview = await (await admin.get(`/api/performance/cycles/${cycleId}/preview`)).json()
  expect(preview.count).toBe(2)
  expect(preview.workers).toBe(1)
  const launched = await admin.post(`/api/performance/cycles/${cycleId}/launch`)
  expect(launched.ok(), await launched.text()).toBeTruthy()
  const me = await (await worker.get('/api/performance/me')).json()
  formId = me.forms.find((f) => f.cycle.id === cycleId).id
  expect(me.forms.find((f) => f.id === formId).worker).toBe(true)
  for (const [who, kind, text] of [[admin, 'praise', `Steady hands on the press ${TAG}`], [mgr, 'suggestion', `Log the downtime as it happens ${TAG}`]]) {
    const f = await who.post('/api/feedback', { data: { to_id: workerId, kind, text, is_public: false } })
    expect(f.status(), await f.text()).toBe(201)
  }
})

test('on a phone: the worker does the self review', async ({ browser }) => {
  const { ctx, page } = await phone(browser, workerCreds, worker.user)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/performance')
  await page.getByTestId(`perf-mine-${formId}`).click()
  await expect(page.getByTestId('self-form')).toBeVisible()
  await page.getByTestId('self-send').click()                            // nothing rated: the first one says so
  await expect(page.locator('#self-r-attendance-error')).toBeVisible()
  await expect(page.locator('#self-r-attendance-1')).toBeFocused()
  for (const k of WORKER_KEYS) await page.getByTestId(`self-r-${k}-4`).click()
  await page.getByTestId('self-send').click()
  await expect(page.getByTestId('rf-waiting')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
  expect(errors).toEqual([])
  await ctx.close()
})

test('the manager reviews on the screen', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(mgrCreds, '/performance?tab=team')
  await page.getByTestId(`perf-team-${formId}`).click()
  await expect(page.getByTestId('rf-self')).toBeVisible()                // their self review, read only
  await expect(page.getByTestId('perf-data')).toBeVisible()
  const list = page.getByTestId('perf-panel-feedback-list')                // round 3: every message, not just the counts
  await list.locator('summary').click()
  await expect(list).toContainText(`Steady hands on the press ${TAG}`)
  await expect(list).toContainText(`Log the downtime as it happens ${TAG}`)
  await expect(list).toContainText(`Perf Manager ${TAG}`)
  await list.scrollIntoViewIfNeeded()
  await page.screenshot({ path: test.info().outputPath('review-feedback.png') })
  await page.getByTestId('mgr-send').click()
  await expect(page.locator('#mgr-r-attendance-error')).toBeVisible()
  for (const k of WORKER_KEYS) await page.getByTestId(`mgr-r-${k}-3`).click()
  await page.getByTestId('mgr-comment').fill('Reliable on the line; keep the reject rate down next quarter.')
  await page.getByTestId('mgr-proposed-3').click()
  await page.getByTestId('mgr-potential-medium').click()
  await page.getByTestId('mgr-send').click()
  await expect(page.getByTestId('mgr-view')).toBeVisible()
  expect(errors).toEqual([])
})

test('HR calibrates with a reason and releases', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', `/performance/cycles/${cycleId}?tab=calibration`)
  await page.getByTestId(`cal-move-${formId}`).click()
  await page.locator(`#cal-${formId}-rating`).selectOption('4')
  await page.getByTestId(`cal-${formId}-save`).click()                   // no reason: refused on the field
  await expect(page.locator(`#cal-${formId}-reason-error`)).toBeVisible()
  await page.locator(`#cal-${formId}-reason`).fill(`Best attendance on the line ${TAG}`)
  await page.getByTestId(`cal-${formId}-save`).click()
  await expect(page.getByTestId('cal-changes')).toContainText(`Best attendance on the line ${TAG}`)
  await page.getByTestId('cy-tab-progress').click()
  await page.getByTestId('cy-release').click()
  await page.getByTestId('cy-release-yes').click()                       // the manager's own review is not done: left out
  await expect(page.getByTestId('cy-status')).toContainText('Released')
  expect(errors).toEqual([])
})

test('on a phone: the worker sees the rating and acknowledges it', async ({ browser }) => {
  const { ctx, page } = await phone(browser, workerCreds, worker.user)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto(`/performance/forms/${formId}`)
  await expect(page.getByTestId('result-rating')).toContainText('Exceeds expectations')
  await expect(page.getByTestId('result-comment')).toContainText('Reliable on the line')
  await page.getByTestId('ack-yes').click()
  await expect(page.getByTestId('ack-view')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
  expect(errors).toEqual([])
  await ctx.close()
  const mine = await (await worker.get(`/api/performance/forms/${formId}`)).json()
  expect(mine.status).toBe('acknowledged')
  expect(mine.final_rating).toBe(4)
})
