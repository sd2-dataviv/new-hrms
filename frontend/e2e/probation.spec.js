// Phase 12: probation in the browser. A manager does the day-30 check-in (due today) on a phone
// (all four ratings needed), then recommends an extension (the days are checked against
// what is left); HR approves it on the person's page; the employee sees only the outcome
// and the letter on their dashboard.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PW = 'Welcome@123'
let admin, boss, worker, made = []

test.describe.configure({ mode: 'serial' })

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return d }

async function person(role, extra = {}) {
  const email = `pb.${role}.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `PB ${role} ${TAG}`, email, password: PW, role, designation: 'Welder', ...extra } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const p = await r.json()
  made.push(p.id)
  return { ...p, login: { email, password: PW } }
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id, join_date: iso(daysAgo(35)) })
  const s = await admin.post(`/api/probation/employees/${worker.id}/start`, { data: {} })
  // 39: a new hire's probation already starts on create
  expect(s.ok() || s.status() === 409, await s.text()).toBeTruthy()
})

test.afterAll(async () => {
  for (const id of made.reverse()) {
    if ((await admin.delete(`/api/employees/${id}`)).status() !== 204) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('the manager does the check-in on a phone', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await loginAs(boss.login, '/probation')
  await page.getByTestId('prob-tab-all').click()
  const row = page.getByTestId(`prob-row-${worker.id}`)
  await expect(row).toBeVisible()
  await expect(page.getByTestId(`prob-row-overdue-${worker.id}`)).toHaveCount(0)   // HR started it late: nothing overdue
  await page.getByTestId(`prob-row-next-${worker.id}`).click()
  await expect(page.getByTestId('pr-checkin-form')).toBeVisible()
  await expect(page.getByTestId('pr-attendance')).toBeVisible()
  await page.getByTestId('pr-rate-attendance-4').click()
  await page.getByTestId('pr-submit').click()
  await expect(page.getByTestId('pr-checkin-form')).toContainText(/Rate skill/i)       // all four are needed
  for (const [k, v] of [['skill', 3], ['safety', 5], ['behaviour', 4]]) await page.getByTestId(`pr-rate-${k}-${v}`).click()
  await page.getByTestId('pr-comment').fill('Quick learner; forgets gloves')
  await page.getByTestId('pr-submit').click()
  await expect(page.getByTestId('pr-status')).toContainText(/submitted|sent|done/i)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
})

test('the manager recommends an extension; HR approves it', async ({ page, loginAs }) => {
  const view = await (await admin.get(`/api/probation/employees/${worker.id}`)).json()
  const decision = view.reviews.find((r) => r.kind === 'decision')
  await loginAs(boss.login, `/probation/reviews/${decision.id}`)
  await expect(page.getByTestId('pr-recommend-form')).toBeVisible()
  await page.getByTestId('pr-outcome-extend').check()
  await page.getByTestId('pr-extend-days').fill('999')
  await page.getByTestId('pr-recommend-submit').click()
  await expect(page.getByTestId('pr-recommend-form')).toContainText(/up to|1 to/i)
  await page.getByTestId('pr-extend-days').fill('30')
  await page.getByTestId('pr-reason').fill('More time on the press line')
  await page.getByTestId('pr-recommend-submit').click()
  await expect(page.getByTestId('pr-decision-done')).toBeVisible()

  await loginAs('admin', `/probation/employees/${worker.id}`)
  await expect(page.getByTestId('pp-pending')).toBeVisible()
  await page.getByTestId('pp-approve').click()
  await page.getByTestId('pp-approve-confirm').click()
  await expect(page.getByTestId('pp-pending')).toHaveCount(0)
  await expect(page.getByTestId('pp-decisions')).toContainText(/extend/i)
  const after = await (await admin.get(`/api/probation/employees/${worker.id}`)).json()
  expect(after.extended_days).toBe(30)
})

test('the employee sees the outcome, not the ratings', async ({ page, loginAs }) => {
  await loginAs(worker.login, '/dashboard')
  const card = page.getByTestId('my-probation')
  await expect(card).toBeVisible()
  await expect(card).toContainText(/extended|probation/i)
  await expect(page.getByText('forgets gloves')).toHaveCount(0)
  await expect(page.getByText('press line')).toHaveCount(0)
})
