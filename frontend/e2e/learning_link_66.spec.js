// §66 phase 1: a course with an outside link and no quiz is not passed by opening it; the learner reads why on a
// phone and HR marks it complete with a note. Own worker and course, removed after.
import { test, expect, apiAs, apiLogin } from './fixtures.js'
import learning from '../src/i18n/messages/learning.js'

const TAG = `E2E66 ${Math.random().toString(36).slice(2, 7)}`
let admin, worker, courseId, asgId

test.describe.configure({ mode: 'serial' })

const row = async () => (await (await admin.get('/api/learning/admin/assignments', { params: { course_id: courseId } })).json())[0]

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const email = `e2e66.lrn.${Date.now() % 1e8}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `${TAG} Learner`, email, password: 'Welcome@123', role: 'employee',
    designation: 'Support Agent', monthly_salary: 22000 } })
  expect(r.status(), await r.text()).toBe(201)
  worker = { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
  const c = await admin.post('/api/learning/admin/courses', { data: { title: `${TAG} Outside course`, items: [
    { kind: 'text', body: 'Do this course on the learning site, then come back.' },
    { kind: 'link', title: 'Open the course', url: 'https://example.com/course/42' }] } })
  expect(c.status(), await c.text()).toBe(201)
  courseId = (await c.json()).id
  const a = await admin.post('/api/learning/assign', { data: { course_id: courseId, employee_ids: [worker.id] } })
  expect(a.ok(), await a.text()).toBeTruthy()
  asgId = (await row()).id
})

test.afterAll(async () => {
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (courseId) await admin.delete(`/api/learning/admin/courses/${courseId}`)
  await admin.dispose()
})

test('opening every item does not pass it; the learner reads why', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const s = await apiLogin(worker.creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(`/learning/${asgId}`)
  await expect(page.getByTestId('learning-hr-marks')).toHaveText(learning.en['learning.hr_marks'])
  await page.getByTestId('lrn-next').click()
  await page.getByTestId('lrn-next').click()
  await expect.poll(row).toMatchObject({ status: 'in_progress', all_seen: true, hr_marks: true })
  await expect(page.getByText(learning.en['learning.finished'])).toHaveCount(0)
  await ctx.close()
})

test('HR marks it complete with a note', async ({ page, loginAs }) => {
  await loginAs('admin', '/learning/admin?tab=people')
  await page.getByTestId('lrn-admin-tab-people').click()
  const line = page.getByTestId(`lrn-asg-${asgId}`)
  await expect(line).toContainText('waiting for HR')
  await page.getByTestId(`lrn-complete-open-${asgId}`).click()
  await page.getByTestId('lrn-complete-save').click()
  await expect(page.locator('#lrn-complete-note-error')).toBeVisible()
  await page.locator('#lrn-complete-note').fill('Certificate seen on the course site')
  await expect(page.locator('#lrn-complete-note-error')).toHaveCount(0)
  await page.getByTestId('lrn-complete-save').click()
  await expect(page.getByText('Marked as completed')).toBeVisible()
  await expect(line).toContainText('Passed')
  expect(await row()).toMatchObject({ status: 'passed' })
})
