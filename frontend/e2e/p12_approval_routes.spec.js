// §78 A: approval routes. HR designs "Long Leave: Reporting Manager → Department Head → HR" on the Workflow page and
// tries a request; a worker's 5-day leave then goes step by step (the worker sees "Step 1 of 3"), the department head
// can't jump the queue, the manager approves on the Leaves page and the head in the Inbox; HR saves reminder times
// for the other kinds too (the old bug dropped them).
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const DEPT = `Routes ${TAG}`
const ROUTE = `Long Leave ${TAG}`
let admin, boss, head, worker, routeId, leaveId, slaBefore
const made = []

test.describe.configure({ mode: 'serial' })

async function person(role, extra = {}) {
  const email = `rt.${role}.${TAG}.${made.length}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Rt ${role} ${TAG}${made.length}`, email,
    password: 'Welcome@123', role, designation: 'QA', department: DEPT, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.push(p.id)
  return { ...p, creds: { email, password: 'Welcome@123' } }
}

// A Monday to Friday next year (inside the booking limit)
function week() {
  const d = new Date(Date.UTC(new Date().getUTCFullYear() + 1, 2 + Math.floor(Math.random() * 6), 1 + Math.floor(Math.random() * 20)))
  while (d.getUTCDay() !== 1) d.setUTCDate(d.getUTCDate() + 1)
  const end = new Date(d); end.setUTCDate(end.getUTCDate() + 4)
  return [d.toISOString().slice(0, 10), end.toISOString().slice(0, 10)]
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  slaBefore = await (await admin.get('/api/workflow/sla')).json()
  await ensureDepartment(admin, DEPT)
  boss = await person('manager')
  head = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
  const dept = (await (await admin.get('/api/departments')).json()).departments.find((d) => d.name === DEPT)
  const r = await admin.put(`/api/departments/${dept.id}`, { data: { head_id: head.id } })
  expect(r.status(), await r.text()).toBe(200)
})

test.afterAll(async () => {
  await admin.put('/api/workflow/sla', { data: slaBefore })
  if (routeId) await admin.delete(`/api/workflow/routes/${routeId}`)
  if (leaveId) await admin.put(`/api/leaves/${leaveId}/cancel`, { data: {} })
  for (const id of made.reverse()) {
    const r = await admin.delete(`/api/employees/${id}`)
    if (r.status() !== 204) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('HR designs a leave route and tries a request on it', async ({ page, loginAs }) => {
  await loginAs('admin', '/workflow?tab=routes')
  await expect(page.getByTestId('routes-page')).toBeVisible()
  await page.getByTestId('route-new-leave').click()
  const form = page.getByTestId('route-form')
  await expect(form).toBeVisible()
  // a name and a step name are needed before anything is sent
  await page.locator('#rt-step-0-name').fill('')
  await page.getByTestId('route-save').click()
  await expect(page.locator('#rt-name-error')).toBeVisible()
  await expect(page.locator('#rt-step-0-name-error')).toBeVisible()

  await page.getByTestId('route-name').fill(ROUTE)
  await page.getByTestId('route-add-cond').click()
  await page.locator('#rt-cond-field-0').selectOption('days')
  await page.locator('#rt-cond-op-0').selectOption('gt')
  await page.locator('#rt-cond-value-0').fill('3')
  await page.getByTestId('route-add-cond').click()
  await page.locator('#rt-cond-field-1').selectOption('department')
  await page.locator('#rt-cond-value-1').selectOption({ label: DEPT })
  await page.locator('#rt-step-0-name').fill('Reporting Manager')
  await page.locator('#rt-step-0-who').selectOption('manager')
  await page.getByTestId('rt-step-add').click()
  await page.locator('#rt-step-1-name').fill('Department Head')
  await page.locator('#rt-step-1-who').selectOption('department_head')
  await page.getByTestId('rt-step-add').click()
  await expect(page.locator('#rt-step-2-who')).toHaveValue('hr')
  await page.getByTestId('route-save').click()
  await expect(page.getByText(`${ROUTE} saved`)).toBeVisible()

  const routes = (await (await admin.get('/api/workflow/routes')).json()).routes
  const mine = routes.find((r) => r.name === ROUTE)
  expect(mine.steps.map((s) => s.who)).toEqual(['manager', 'department_head', 'hr'])
  routeId = mine.id
  await expect(page.getByTestId(`route-steps-${routeId}`)).toContainText('1. Reporting Manager → 2. Department Head → 3. HR')

  // Try a Request: 5 days takes the route (with the people at each step); 2 days the built-in steps
  const tryBox = page.getByTestId('route-try')
  await page.getByTestId('try-kind').selectOption('leave')
  await page.getByTestId('try-employee-search').fill(worker.name)
  await expect(page.locator(`#try-employee option[value="${worker.id}"]`)).toHaveCount(1)
  await page.locator('#try-employee').selectOption(String(worker.id))
  await page.getByTestId('try-fact-days').fill('5')
  await tryBox.getByTestId('try-go').click()
  const result = page.getByTestId('try-result')
  await expect(result).toContainText(`Route: ${ROUTE}`)
  await expect(page.getByTestId('try-step-1')).toContainText(boss.name)
  await expect(page.getByTestId('try-step-2')).toContainText(head.name)
  await page.getByTestId('try-fact-days').fill('2')
  await tryBox.getByTestId('try-go').click()
  await expect(result).toContainText('No route applies')
})

test('the leave goes manager, department head, HR; the worker sees the step', async ({ page, loginAs, browser }) => {
  test.skip(!routeId, 'the route was not made')
  const [start, end] = week()
  const w = await apiAs(worker.creds)
  const lv = await w.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: start, end_date: end, reason: 'Family function' } })
  expect(lv.status(), await lv.text()).toBe(201)
  leaveId = (await lv.json()).id
  await w.dispose()

  // the worker sees "Step 1 of 3" on their own leave
  await loginAs(worker.creds, '/leaves?tab=history')
  await expect(page.getByTestId(`leave-step-${leaveId}`)).toHaveText('Step 1 of 3: Reporting Manager')

  // the department head can't decide before the manager
  const h = await apiAs(head.creds)
  expect((await h.put(`/api/leaves/${leaveId}/approve`, { data: {} })).status()).toBe(403)

  // the manager sees the steps on the Leaves page and approves their step
  const ctx = await browser.newContext()
  const p2 = await ctx.newPage()
  const s = await (await import('./fixtures.js')).apiLogin(boss.creds)
  await p2.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await p2.goto('/leaves?tab=pending')
  await expect(p2.getByTestId(`pending-route-${leaveId}-1`)).toHaveAttribute('data-state', 'current')
  await p2.getByTestId(`leave-approve-${leaveId}`).click()
  await expect(p2.getByTestId(`leave-not-mine-${leaveId}`)).toBeVisible()
  await expect(p2.getByTestId(`pending-route-${leaveId}-1`)).toHaveAttribute('data-state', 'approved')
  await ctx.close()

  // the department head approves from the Inbox
  const ctx2 = await browser.newContext()
  const p3 = await ctx2.newPage()
  const s2 = await (await import('./fixtures.js')).apiLogin(head.creds)
  await p3.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s2)
  await p3.goto('/inbox')
  const row = p3.getByTestId(`inbox-leave-${leaveId}`)
  await expect(row).toContainText('step 2 of 3: Department Head')
  await row.getByRole('button', { name: /^Approve/ }).click()
  await expect(p3.getByText(/^Approved:/)).toBeVisible()
  await ctx2.close()
  await h.dispose()

  // HR's step, then it is approved and the history keeps every step
  const ok = await admin.put(`/api/leaves/${leaveId}/approve`, { data: {} })
  expect(ok.status(), await ok.text()).toBe(200)
  expect((await ok.json()).status).toBe('approved')
  const flow = await (await admin.get(`/api/workflow/flows/leave/${leaveId}`)).json()
  expect(flow.status).toBe('approved')
  expect(flow.steps.map((x) => x.state)).toEqual(['approved', 'approved', 'approved'])
  leaveId = null
})

test('HR switches the route off and deletes it', async ({ page, loginAs }) => {
  test.skip(!routeId, 'the route was not made')
  await loginAs('admin', '/workflow?tab=routes')
  const row = page.getByTestId(`route-${routeId}`)
  await row.getByTestId(`route-toggle-${routeId}`).click()
  await expect(page.getByText(`${ROUTE} is off`)).toBeVisible()
  await row.getByTestId(`route-delete-${routeId}`).click()
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText(`${ROUTE} deleted`)).toBeVisible()
  await expect(page.getByTestId(`route-${routeId}`)).toHaveCount(0)
  routeId = null
})

test('approval reminders keep the times for every kind', async () => {
  const r = await admin.put('/api/workflow/sla', { data: { expense: { remind_hours: 30, escalate_hours: 70 },
    travel_hr: { remind_hours: 11, escalate_hours: 22 }, headcount_plan: { remind_hours: 40, escalate_hours: 90 } } })
  expect(r.status(), await r.text()).toBe(200)
  const now = await (await admin.get('/api/workflow/sla')).json()
  expect(now.expense).toEqual({ remind_hours: 30, escalate_hours: 70 })
  expect(now.travel_hr).toEqual({ remind_hours: 11, escalate_hours: 22 })
  expect(now.headcount_plan.remind_hours).toBe(40)
})

test('the Approval Routes tab fits a phone @mobile', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await loginAs('admin', '/workflow?tab=routes')
  await expect(page.getByTestId('routes-page')).toBeVisible()
  await expect(page.getByTestId('routes-kind-leave')).toBeVisible()
  const over = await page.getByTestId('routes-page').evaluate((el) => el.scrollWidth - el.clientWidth)
  expect(over).toBeLessThanOrEqual(1)
  await page.getByTestId('route-new-expense').click()
  await expect(page.getByTestId('route-form')).toBeVisible()
  const formOver = await page.getByTestId('route-form').evaluate((el) => el.scrollWidth - el.clientWidth)
  expect(formOver).toBeLessThanOrEqual(1)
})
