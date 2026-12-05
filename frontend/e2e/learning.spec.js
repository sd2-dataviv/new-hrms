// 34 J: HR writes a course (a text item and 2 quiz questions, 70 % to pass) and assigns it to a worker; on a phone
// the worker reads it, fails once, passes, downloads the certificate; the public QR page says valid; the worker's
// screens in Hindi. Own worker and course, removed after.
import { test, expect, apiAs, apiLogin } from './fixtures.js'
import learning from '../src/i18n/messages/learning.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
const COURSE = `${TAG} Safety basics`
let admin, worker, courseId, asgId

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const email = `e2e34.lrn.${Date.now() % 1e8}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `${TAG} Learner`, email, password: 'Welcome@123', role: 'employee',
    designation: 'Machine Operator', monthly_salary: 22000 } })
  expect(r.status(), await r.text()).toBe(201)
  worker = { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
})

test.afterAll(async () => {
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (courseId) await admin.delete(`/api/learning/admin/courses/${courseId}`)
  await admin.dispose()
})

async function phone(browser, creds, path) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
  return { ctx, page }
}

test('HR writes a course with a text item and two quiz questions', async ({ page, loginAs }) => {
  await loginAs('admin', '/learning/admin')
  await page.getByTestId('lrn-new-course').click()
  await expect(page.getByTestId('lrn-course-editor')).toBeVisible()
  await page.getByTestId('lc-title').fill(COURSE)
  await expect(page.locator('#lc-pass')).toHaveValue('70')
  await expect(page.locator('#lc-att')).toHaveValue('3')
  await page.locator('#lc-min').fill('10')
  await page.getByTestId('lrn-add-text').click()
  await page.getByLabel('Title of item 1', { exact: true }).fill('Fire exits')
  await page.getByLabel('Text of item 1', { exact: true }).fill('When the alarm rings, leave by the nearest green exit and go to the assembly point.')
  const question = async (i, q, right, wrong) => {
    await page.getByTestId('lrn-add-question').click()
    await page.getByLabel(`Question ${i}`, { exact: true }).fill(q)
    await page.getByLabel(`Answer 1 of question ${i}`, { exact: true }).fill(right)
    await page.getByLabel(`Answer 2 of question ${i}`, { exact: true }).fill(wrong)
    await page.getByTestId(`lrn-item-${i - 1}`).getByLabel('Answer 1 is right').check()
  }
  await question(2, 'Where do you go when the alarm rings?', 'The assembly point', 'The canteen')
  await question(3, 'What do you wear on the shop floor?', 'Safety shoes', 'Slippers')
  await page.getByTestId('lc-save').click()
  await expect(page.getByText('Course saved')).toBeVisible()
  await page.waitForURL(/\/learning\/admin\/courses\/\d+$/)
  courseId = Number(page.url().match(/courses\/(\d+)/)[1])
  const c = await (await admin.get(`/api/learning/admin/courses/${courseId}`)).json()
  expect(c.items.map((x) => x.kind)).toEqual(['text', 'question', 'question'])
  expect(c.pass_mark).toBe(70)
})

test('HR assigns it to the worker', async ({ page, loginAs }) => {
  await loginAs('admin', '/learning/admin?tab=people')
  await page.getByTestId('lrn-admin-tab-people').click()
  await page.getByTestId('lrn-assign-open').click()
  await page.locator('#la-course').selectOption({ label: COURSE })
  await page.locator('#lrn-pp-q').fill(`${TAG} Learner`)
  await page.getByRole('button', { name: new RegExp(`^${TAG} Learner`) }).click()
  await expect(page.getByRole('button', { name: `Remove ${TAG} Learner` })).toBeVisible()
  await page.getByRole('button', { name: 'Assign', exact: true }).click()
  await expect(page.getByText('Assigned to 1; already had it: 0')).toBeVisible()
  const me = await apiAs(worker.creds)
  const mine = await (await me.get('/api/learning/me')).json()
  await me.dispose()
  const list = Array.isArray(mine) ? mine : [...(mine.due || []), ...(mine.done || []), ...(mine.items || [])]
  asgId = list.find((a) => a.title === COURSE)?.id
  expect(asgId, JSON.stringify(mine).slice(0, 300)).toBeTruthy()
})

test('on a phone the worker reads it, fails once, then passes and gets the certificate', async ({ browser }) => {
  const errors = []
  const { ctx, page } = await phone(browser, worker.creds, '/learning')
  page.on('pageerror', (e) => errors.push(e.message))
  await expect(page.getByTestId('learning-page')).toBeVisible()
  await page.getByTestId(`lrn-row-${asgId}`).getByRole('link').click()
  await expect(page.getByTestId('learning-player')).toBeVisible()
  await expect(page.getByText('Step 1 of 2')).toBeVisible()
  await expect(page.getByText('leave by the nearest green exit')).toBeVisible()
  await page.getByTestId('lrn-next').click()
  const quiz = page.getByTestId('lrn-quiz')
  await expect(quiz).toContainText('70')
  await page.getByTestId('lrn-submit').click()                                // nothing ticked
  await expect(quiz.getByRole('alert')).toHaveText('Answer every question first.')
  await quiz.getByLabel('The canteen').check()                                // wrong
  await quiz.getByLabel('Safety shoes').check()
  await page.getByTestId('lrn-submit').click()
  await expect(page.getByTestId('lrn-result')).toContainText('50')
  await expect(page.getByTestId('lrn-result')).toContainText('2')              // attempts left
  await page.getByRole('button', { name: /Try again/ }).click()
  await quiz.getByLabel('The assembly point').check()
  await quiz.getByLabel('Safety shoes').check()
  await page.getByTestId('lrn-submit').click()
  await expect(page.getByTestId('lrn-result')).toContainText('100')
  await expect(page.getByTestId('lrn-done')).toBeVisible()
  const dl = page.waitForEvent('download')
  await page.getByTestId('lrn-download').click()
  const d = await dl
  expect(d.suggestedFilename()).toMatch(/^certificate-.+\.pdf$/)
  const buf = await (await import('node:fs')).promises.readFile(await d.path())
  expect(buf.subarray(0, 5).toString()).toBe('%PDF-')
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  expect(errors).toEqual([])
  await ctx.close()
})

test('the certificate check page (the QR) says valid; a wrong key finds nothing', async ({ page }) => {
  const me = await apiAs(worker.creds)
  const a = await (await me.get(`/api/learning/assignments/${asgId}`)).json()
  await me.dispose()
  expect(a.status).toBe('passed')
  const m = a.check_url.match(/certificate\/([^?]+)\?k=(\w+)/) || a.check_url.match(/^CERT (\S+) (\w+)$/)
  expect(m, a.check_url).toBeTruthy()
  await page.goto(`/certificate/${m[1]}?k=${m[2]}`)
  const res = page.getByTestId('cert-result')
  await expect(res).toContainText('Valid')
  await expect(res).toContainText(`${TAG} Learner`)
  await expect(res).toContainText(COURSE)
  await expect(res).toContainText(m[1])
  await page.goto(`/certificate/${m[1]}?k=000000000000`)
  await expect(page.getByTestId('cert-not-found')).toBeVisible()
})

test('the worker sees learning in Hindi', async ({ browser }) => {
  await admin.put(`/api/employees/${worker.id}`, { data: { language: 'hi' } })
  const { ctx, page } = await phone(browser, worker.creds, '/learning')
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi')
  await expect(page.getByRole('heading', { name: learning.hi['learning.title'] })).toBeVisible()
  await expect(page.getByTestId(`lrn-row-${asgId}`)).toContainText(COURSE)
  await page.getByTestId(`lrn-row-${asgId}`).getByRole('link').click()
  await expect(page.getByText(learning.hi['learning.back'])).toBeVisible()
  await expect(page.getByTestId('lrn-download')).toContainText(learning.hi['learning.download'])
  await expect(page.locator('body')).not.toContainText(/learning\.[a-z_]+/)
  await ctx.close()
})
