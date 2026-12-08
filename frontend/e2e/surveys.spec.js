// Phase 16 A smoke: the survey pages open; HR makes an anonymous pulse survey (the 5 pulse questions and the eNPS
// question) for a small test department of 6 workers made here, through the API, and opens it; 5 workers answer through
// the API and one on a 390 px phone through the screen (the 0-10 scale fits); HR sees the results and the eNPS; a survey
// with only 4 answers shows "Fewer than 5 answers".
import { test, expect, apiAs, apiLogin, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const DEPT = `Survey Line ${TAG}`
const iso = (d) => d.toISOString().slice(0, 10)
const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d) }
let admin, deptId, pulseId, smallId
const made = []
const people = []                                     // [{ creds, api, user }]

test.describe.configure({ mode: 'serial' })

async function phone(browser, creds, user) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const { token, refresh } = await apiLogin(creds)
  await page.addInitScript(([t, r, u]) => {
    localStorage.setItem('token', t); localStorage.setItem('refresh_token', r); localStorage.setItem('user', JSON.stringify(u))
  }, [token, refresh, user])
  return { ctx, page }
}

async function answerByApi(p, sid, enps, comment) {
  const v = await (await p.api.get(`/api/surveys/${sid}`)).json()
  const answers = {}
  for (const q of v.questions) {
    if (q.kind === 'rating') answers[q.id] = 4
    if (q.kind === 'enps') answers[q.id] = enps
    if (q.kind === 'text' && comment) answers[q.id] = comment
  }
  return p.api.post(`/api/surveys/${sid}/answer`, { data: { answers } })
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  for (let i = 0; i < 6; i++) {
    const creds = { email: `sv.worker${i}.${TAG}@company.com`, password: 'Welcome@123' }
    const r = await admin.post('/api/employees', { data: { name: `Survey Worker ${i} ${TAG}`, ...creds, role: 'employee',
      designation: 'Operator', department: DEPT, pay_basis: 'daily', pay_rate: 700 } })
    expect(r.ok(), await r.text()).toBeTruthy()
    made.push((await r.json()).id)
    const api = await apiAs(creds)
    people.push({ creds, api, user: api.user })
  }
  const depts = await (await admin.get('/api/departments')).json()
  deptId = depts.departments.find((d) => d.name === DEPT)?.id
  expect(deptId, 'the department made with the people').toBeTruthy()
})

test.afterAll(async () => {
  for (const sid of [pulseId, smallId]) if (sid) await admin.post(`/api/surveys/admin/${sid}/close`, { data: { stop_repeat: true } })
  for (const id of made) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
})

test('the pages open without errors', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/surveys')
  await expect(page.getByTestId('surveys-page')).toBeVisible()
  await page.getByTestId('sv-manage').click()
  await expect(page.getByTestId('surveys-admin-page')).toBeVisible()
  await page.getByTestId('sv-new-open').click()
  await page.getByTestId('sv-tpl-pulse').click()
  await expect(page.getByTestId('sb-form')).toBeVisible()
  await expect(page.getByTestId('sb-questions').locator('li')).toHaveCount(5)
  await page.getByTestId('sb-title').fill('')
  await page.getByTestId('sb-save').click()                              // no title: the field says so
  await expect(page.locator('#sb-title-error')).toBeVisible()
  await expect(page.locator('#sb-title')).toBeFocused()
  expect(errors).toEqual([])
})

test('HR makes an anonymous pulse survey for the test department and opens it', async () => {
  const t = await (await admin.get('/api/surveys/admin/templates')).json()
  const pulse = t.templates.find((x) => x.key === 'pulse')
  const enps = t.templates.find((x) => x.key === 'enps')
  const questions = [...pulse.questions.filter((q) => q.kind !== 'text'), enps.questions[0], pulse.questions.find((q) => q.kind === 'text')]
  const r = await admin.post('/api/surveys/admin', { data: { title: `Smoke pulse ${TAG}`, kind: 'pulse', questions,
    department_ids: [deptId], closes_on: inDays(5), repeat: 'none' } })
  expect(r.status(), await r.text()).toBe(201)
  const s = await r.json()
  pulseId = s.id
  expect(s.anonymous).toBe(true)
  const audience = await (await admin.post('/api/surveys/admin/audience', { data: { department_ids: [deptId] } })).json()
  expect(audience.count).toBe(6)
  const opened = await admin.post(`/api/surveys/admin/${pulseId}/open`)
  expect(opened.ok(), await opened.text()).toBeTruthy()
  expect((await opened.json()).invited).toBe(6)
  // a second one that only 4 will answer
  const small = await admin.post('/api/surveys/admin', { data: { template: 'enps', title: `Smoke eNPS ${TAG}`, department_ids: [deptId],
    closes_on: inDays(5), repeat: 'none' } })
  expect(small.status(), await small.text()).toBe(201)
  smallId = (await small.json()).id
  expect((await admin.post(`/api/surveys/admin/${smallId}/open`)).ok()).toBeTruthy()
})

test('5 workers answer through the API, once each', async () => {
  const scores = [10, 10, 9, 7, 3]
  for (let i = 0; i < 5; i++) {
    const r = await answerByApi(people[i], pulseId, scores[i], i % 2 ? `More fans on the line ${TAG} ${i}` : null)
    expect(r.ok(), await r.text()).toBeTruthy()
  }
  const again = await answerByApi(people[0], pulseId, 0)
  expect(again.status()).toBe(409)                                       // once; no editing after
  for (let i = 0; i < 4; i++) expect((await answerByApi(people[i], smallId, 8)).ok()).toBeTruthy()
  expect((await people[0].api.get(`/api/surveys/admin/${pulseId}/results`)).status()).toBe(403)
})

test('on a phone: the sixth worker answers on the screen', async ({ browser }) => {
  const p = people[5]
  const v = await (await p.api.get(`/api/surveys/${pulseId}`)).json()
  const { ctx, page } = await phone(browser, p.creds, p.user)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/surveys')
  await page.getByTestId(`sv-row-${pulseId}`).click()
  await expect(page.getByTestId('sa-anon')).toBeVisible()
  const first = v.questions[0]
  await page.getByTestId('sa-submit').click()                            // nothing answered: the first one says so
  await expect(page.locator(`#sq-${first.id}-error`)).toBeVisible()
  await expect(page.locator(`#sq-${first.id}`)).toBeFocused()
  for (const q of v.questions) {
    if (q.kind === 'rating') await page.getByTestId(`sq-${q.id}-4`).click()
    if (q.kind === 'enps') {
      await expect(page.getByTestId(`sq-${q.id}-10`)).toBeVisible()      // the 0-10 scale fits (two rows)
      await page.getByTestId(`sq-${q.id}-8`).click()
    }
    if (q.kind === 'text') await page.getByTestId(`sq-${q.id}`).fill(`Cold water please ${TAG}`)
  }
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
  await page.getByTestId('sa-submit').click()
  await expect(page.getByTestId('sa-thanks')).toBeVisible()
  await page.goto(`/surveys/${smallId}`)                                 // the eNPS survey fits too (not answered)
  await expect(page.getByTestId('sa-form')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)
  expect(errors).toEqual([])
  await ctx.close()
})

test('HR sees the results and the eNPS; 4 answers stay hidden', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', `/surveys/admin/${pulseId}`)
  await expect(page.getByTestId('sr-answered')).toHaveText('6')
  await expect(page.getByTestId('sr-rate')).toHaveText('100%')
  await expect(page.getByTestId('sr-enps-score')).toHaveText('+33')     // 3 promoters, 1 detractor of 6
  await expect(page.getByTestId('sr-comments')).toContainText(`Cold water please ${TAG}`)
  await expect(page.getByTestId('sr-comments')).not.toContainText('Survey Worker')   // no names
  await expect(page.getByTestId('sr-slice-department')).toContainText(DEPT)
  await page.goto(`/surveys/admin/${smallId}`)
  await expect(page.getByTestId('sr-answered')).toHaveText('4')
  await expect(page.getByTestId('sr-hidden')).toContainText('Fewer than 5 answers')
  await expect(page.getByTestId('sr-comments')).toHaveCount(0)
  const res = await (await admin.get(`/api/surveys/admin/${smallId}/results`)).json()
  expect(res.hidden).toBe(true)
  expect(res.questions).toEqual([])
  expect(errors).toEqual([])
})
