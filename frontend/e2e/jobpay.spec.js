// Phase 15 D smoke: Job changes, Pay grades and Pay revisions open without errors; HR makes a grade and a
// promotion with a pay rise for a test worker (from today), approves it, and the employee page's history shows
// it; a small pay revision with one line goes draft → open → (the manager proposes) → review → approved.
import { test, expect, apiAs, apiLogin, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const DEPT = `Paint ${TAG}`
let admin, carol, worker, gradeId

const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  carol = await apiAs('carol')
  const r = await admin.post('/api/employees', { data: {
    name: `Jobpay Worker ${TAG}`, email: `jp.worker.${TAG}@company.com`, password: 'Welcome@123', role: 'employee',
    designation: 'Painter', department: DEPT, monthly_salary: 20000, reporting_manager_id: carol.user.id,
  } })
  expect(r.ok(), await r.text()).toBeTruthy()
  worker = await r.json()
})

test.afterAll(async () => {
  if (worker?.id) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (gradeId) await admin.put(`/api/pay-grades/${gradeId}`, { data: { is_active: false } })
})

test('the pages open without errors', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/job-changes')
  await expect(page.getByTestId('jobchanges-page')).toBeVisible()
  await page.goto('/pay-grades')
  await expect(page.getByTestId('paygrades-page')).toBeVisible()
  await page.goto('/pay-revisions')
  await expect(page.getByTestId('payrevisions-page')).toBeVisible()
  expect(errors).toEqual([])
})

test('a manager sees Job changes and Pay revisions', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('carol', '/job-changes')
  await expect(page.getByTestId('jobchanges-page')).toBeVisible()
  await page.goto('/pay-revisions')
  await expect(page.getByTestId('payrevisions-page')).toBeVisible()
  expect(errors).toEqual([])
  const r = await (await apiAs('alice')).get('/api/job-changes')
  expect(r.status()).toBe(403)                                             // an employee: their own history only
})

test('HR makes a grade and a promotion with a rise; the employee page shows it', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/pay-grades')
  await page.getByTestId('pg-new').click()
  await page.getByTestId('pg-name').fill(`P${TAG}`)
  await page.getByTestId('pg-min_pay').fill('18000')
  await page.getByTestId('pg-mid_pay').fill('22000')
  await page.getByTestId('pg-max_pay').fill('26000')
  const [saved] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/pay-grades') && r.request().method() === 'POST'),
    page.getByTestId('pg-save').click(),
  ])
  expect(saved.status()).toBe(201)
  gradeId = (await saved.json()).id
  await expect(page.getByTestId(`pg-row-${gradeId}`)).toBeVisible()

  await page.goto(`/job-changes?employee=${worker.id}`)
  await expect(page.getByTestId('jc-form')).toBeVisible()
  await page.getByTestId('jc-kind-promotion').click()
  await page.getByTestId('jc-date').fill(today())
  await page.getByTestId('jc-designation').fill(`Lead Painter ${TAG}`)
  await page.getByTestId('jc-grade_id').selectOption(String(gradeId))
  await page.getByTestId('jc-monthly_salary').fill('23000')
  await expect(page.getByTestId('jc-band')).toContainText('compa-ratio')
  const [made] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/job-changes') && r.request().method() === 'POST'),
    page.getByTestId('jc-send').click(),
  ])
  expect(made.status(), await made.text()).toBe(201)
  const change = await made.json()
  await page.getByTestId(`jc-approve-${change.id}`).click()
  await expect(page.getByTestId(`jc-row-${change.id}`)).toHaveCount(0)            // left "To approve"
  const now = await (await admin.get(`/api/employees/${worker.id}`)).json()
  expect(now.designation).toBe(`Lead Painter ${TAG}`)
  expect(now.monthly_salary).toBe(23000)

  await page.goto(`/employees/${worker.id}`)
  const history = page.getByTestId('job-history')
  await expect(history).toContainText('Promotion')
  await expect(history).toContainText(`Lead Painter ${TAG}`)
  await expect(page.getByTestId('jh-grade')).toContainText(`P${TAG}`)
  expect(errors).toEqual([])

  const mine = await (await apiAs({ email: `jp.worker.${TAG}@company.com`, password: 'Welcome@123' })).get(`/api/job-changes/employee/${worker.id}`)
  expect(mine.ok()).toBeTruthy()                                         // the person sees their own history
  const empty = await admin.post('/api/job-changes', { data: { employee_id: worker.id, kind: 'pay_change', effective_date: today(), after: { monthly_salary: 23000 } } })
  expect(empty.status()).toBe(422)                                       // the same pay: nothing changes
})

test('a pay revision with one line goes from draft to approved', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const r = await admin.post('/api/pay-revisions', { data: {
    name: `Revision ${TAG}`, effective_date: today(), budget_kind: 'percent', budget_value: 5, filters: { departments: [DEPT] },
  } })
  expect(r.status(), await r.text()).toBe(201)
  const rev = await r.json()
  expect(rev.summary.people).toBe(1)
  const lineId = rev.lines[0].id

  await loginAs('admin', `/pay-revisions/${rev.id}`)
  await expect(page.getByTestId('pr-status')).toHaveText('Draft')
  await page.getByTestId('pr-step-open').click()
  await expect(page.getByTestId('pr-status')).toHaveText('Managers proposing')

  const { token } = await apiLogin('carol')                              // the manager proposes on the screen
  const ctx = await page.context().browser().newContext()
  const mpage = await ctx.newPage()
  mpage.on('pageerror', (e) => errors.push(e.message))
  await mpage.addInitScript(([t, u]) => { localStorage.setItem('token', t); localStorage.setItem('user', JSON.stringify(u)) }, [token, carol.user])
  await mpage.goto(`/pay-revisions/${rev.id}`)
  await mpage.getByTestId(`pl-edit-${lineId}`).click()
  await mpage.getByTestId(`pl-pct-${lineId}`).fill('5')
  await mpage.getByTestId(`pl-save-${lineId}`).click()
  await expect(mpage.getByTestId(`pl-new-${lineId}`)).toContainText('24,150')       // 23,000 + 5 %
  await expect(mpage.getByTestId('pr-budget-text')).toContainText('1,150')
  await ctx.close()

  await page.reload()
  await page.getByTestId('pr-step-review').click()
  await expect(page.getByTestId('pr-status')).toHaveText('HR review')
  await page.getByTestId('pr-step-approve').click()
  await page.getByTestId('pr-approve-yes').click()
  await expect(page.getByTestId('pr-status')).toHaveText('Applied')
  const now = await (await admin.get(`/api/employees/${worker.id}`)).json()
  expect(now.monthly_salary).toBe(24150)
  const xlsx = await admin.get(`/api/pay-revisions/${rev.id}/export`)
  expect(xlsx.ok()).toBeTruthy()
  expect(errors).toEqual([])
})

test('on a phone: the worksheet scrolls inside its box, not the page', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const s = await apiLogin('admin')
  await page.addInitScript((x) => { localStorage.setItem('token', x.token); localStorage.setItem('user', JSON.stringify(x.user)) }, s)
  const list = await (await admin.get('/api/pay-revisions')).json()
  const rev = list.find((x) => x.name === `Revision ${TAG}`)
  await page.goto(`/pay-revisions/${rev.id}`)
  await expect(page.getByTestId('pr-sheet')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
  await page.goto('/job-changes')
  await page.getByTestId('jc-new').click()
  await page.getByTestId('jc-send').click()                              // nobody chosen: the field says so
  await expect(page.locator('#jc-employee_id-error')).toBeVisible()
  await expect(page.locator('#jc-employee_id')).toBeFocused()
  expect(errors).toEqual([])
  await ctx.close()
})
