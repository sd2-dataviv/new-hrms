// Internships in the browser. HR starts an internship (the form checks the dates), the
// mentor sets goals and does the final review on a phone (every goal must be marked),
// the intern sees goals and outcomes but no ratings, HR completes it and the certificate
// is released; and HR offers a job to another intern (a joiner is made for the same person).
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PW = 'Welcome@123'
let admin, mentor, intern, second, made = []

test.describe.configure({ mode: 'serial' })

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d }

async function person(role, extra = {}) {
  const email = `in.${role}.${TAG}.${made.length}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `IN ${role} ${TAG} ${made.length}`, email, password: PW, role,
    designation: 'Trainee', phone: `+9195${Math.floor(10_000_000 + Math.random() * 89_999_999)}`, ...extra } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const p = await r.json()
  made.push(p.id)
  return { ...p, login: { email, password: PW } }
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const sites = await (await admin.get('/api/locations')).json()
  const site = (Array.isArray(sites) ? sites : sites.locations)[0]
  mentor = await person('manager', { location_id: site.id })
  // 39 (BUG-22): an internship is only for people added as interns
  intern = await person('employee', { reporting_manager_id: mentor.id, location_id: site.id, employment_type: 'intern' })
  second = await person('employee', { reporting_manager_id: mentor.id, location_id: site.id, employment_type: 'intern' })
})

test.afterAll(async () => {
  for (const id of made.reverse()) {
    if ((await admin.delete(`/api/employees/${id}`)).status() !== 204) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('HR starts an internship; the form checks the dates', async ({ page, loginAs }) => {
  await loginAs('admin', '/interns')
  await page.getByTestId('intern-start').click()
  const form = page.getByTestId('is-form')
  await expect(form).toBeVisible()
  await page.getByTestId('is-employee').selectOption(String(intern.id))
  await page.getByTestId('is-start').fill(iso(new Date()))
  await page.getByTestId('is-end').fill(iso(inDays(-5)))
  await page.getByTestId('is-submit').click()
  await expect(form).toContainText(/after the start|end/i)
  await page.getByTestId('is-end').fill(iso(inDays(5)))
  await page.getByTestId('is-mentor').selectOption(String(mentor.id))
  await page.getByTestId('is-stipend').fill('8000')
  await page.getByTestId('is-submit').click()
  await expect(page.getByTestId('is-form')).toHaveCount(0)
  const list = await (await admin.get('/api/internships?status=open')).json()
  expect(list.some((x) => x.employee.id === intern.id && x.stipend === 8000)).toBeTruthy()
})

test('the mentor sets goals and does the final review on a phone', async ({ page, loginAs }) => {
  const i = (await (await admin.get('/api/internships?status=open')).json()).find((x) => x.employee.id === intern.id)
  await page.setViewportSize({ width: 390, height: 844 })
  await loginAs(mentor.login, `/interns/${i.id}`)
  await page.getByTestId('ir-goals-edit').click()
  await page.getByTestId('ir-goals-text').fill('Build the stock report\nLearn the ERP')
  await page.getByTestId('ir-goals-save').click()
  await expect(page.getByTestId('ir-goals-edit')).toBeVisible()
  const full = await (await admin.get(`/api/internships/${i.id}`)).json()
  const final = full.reviews.find((r) => r.kind === 'final')
  const [g1, g2] = full.goals
  await page.goto(`/interns/${i.id}?review=${final.id}`)
  await expect(page.getByTestId('ir-review-form')).toBeVisible()
  for (const [k, v] of [['learning', 4], ['quality', 3], ['attitude', 5], ['attendance', 4]]) await page.getByTestId(`ir-rate-${k}-${v}`).click()
  await page.getByTestId(`ir-goal-${g1.id}-achieved`).click()
  await page.getByTestId('ir-review-submit').click()
  await expect(page.getByTestId('ir-review-form')).toContainText(/mark|goal/i)          // every goal on the final
  await page.getByTestId(`ir-goal-${g2.id}-partly`).click()
  await page.getByTestId('ir-comment').fill('Careful and quick')
  await page.getByTestId('ir-review-submit').click()
  await expect(page.getByTestId(`ir-review-done-${final.id}`)).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
})

test('the intern sees goals and outcomes, not the ratings; HR completes it', async ({ page, loginAs }) => {
  await loginAs(intern.login, '/dashboard')
  const card = page.getByTestId('my-internship')
  await expect(card).toBeVisible()
  await expect(page.getByTestId('my-intern-goals')).toContainText('Build the stock report')
  await expect(page.getByText('Careful and quick')).toHaveCount(0)

  const i = (await (await admin.get('/api/internships?status=open')).json()).find((x) => x.employee.id === intern.id)
  await loginAs('admin', `/interns/${i.id}`)
  await page.getByTestId('ir-complete').click()
  await page.getByTestId('ir-complete-confirm').click()
  await expect(page.getByTestId('ir-certificate')).toBeVisible()
  const done = await (await admin.get(`/api/internships/${i.id}`)).json()
  expect(done.status).toBe('completed')
  expect(done.certificate_id).toBeTruthy()
})

test('HR offers a job to an intern', async ({ page, loginAs }) => {
  const r = await admin.post('/api/internships', { data: { employee_id: second.id, end_date: iso(inDays(40)), mentor_id: mentor.id, stipend: 9000 } })
  expect(r.ok(), await r.text()).toBeTruthy()
  const i = await r.json()
  await loginAs('admin', `/interns/${i.id}`)
  await page.getByTestId('ir-convert').click()
  await page.getByTestId('ir-convert-date').fill(iso(inDays(10)))
  await page.getByTestId('ir-convert-designation').fill('Junior analyst')
  await page.getByTestId('ir-convert-confirm').click()
  await expect(page.getByTestId('ir-convert-done')).toBeVisible()
  await expect(page.getByTestId('ir-convert-link')).toHaveAttribute('href', /\/joiners\/\d+/)
  const after = await (await admin.get(`/api/internships/${i.id}`)).json()
  expect(after.converted_candidate_id).toBeTruthy()
  await admin.post(`/api/candidates/${after.converted_candidate_id}/drop`, { data: { reason: 'test clean-up' } })
})
