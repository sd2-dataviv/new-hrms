// §66 phase 3 (roadmap 69): a confidential termination stays with HR until Release; the exit meeting invite
// reaches My Exit (phone, Arabic); End Access Now ends the login and gives IT, Security and Finance a task;
// a death case: next of kin, the F&F paid to them, an open loan waived; a retirement alert starts the exit.
import AxeBuilder from '@axe-core/playwright'
import { request } from '@playwright/test'
import { test, expect, apiAs, apiLogin, dbValue } from './fixtures.js'

const API_URL = process.env.E2E_API_URL || 'http://127.0.0.1:8051'
const TAG = Math.random().toString(36).slice(2, 7)
let admin, boss, worker, gone, retiring, exitId

test.describe.configure({ mode: 'serial' })

const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10) }

async function person(role, extra = {}) {
  const email = `p3.${role}.${TAG}.${Math.random().toString(36).slice(2, 5)}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `P3 ${role} ${TAG}`, email, password: 'Welcome@123', role,
    designation: 'QA', monthly_salary: 30000, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  return { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
}

async function signIn(page, creds, path, lang) {
  const s = await apiLogin(creds)
  await page.addInitScript(({ s, lang }) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
    if (lang) localStorage.setItem('lang', lang)
  }, { s, lang })
  await page.goto(path)
}

async function axe(page) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

async function as(creds) {
  const s = await apiLogin(creds)
  return request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${s.token}` } })
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
  gone = await person('employee', { reporting_manager_id: boss.id })
  retiring = await person('employee')
})

test.afterAll(async () => { await admin.dispose() })

test('a confidential termination stays with HR until Release, then the meeting invite goes out', async ({ page, loginAs }) => {
  const r = await admin.post('/api/exits', { data: { employee_id: worker.id, kind: 'termination', reason: `Policy breach ${TAG}`,
    last_day: day(5), confidential: true } })
  expect(r.status(), await r.text()).toBe(201)
  exitId = (await r.json()).id
  const me = await as(worker.creds)
  expect((await (await me.get('/api/exits/me')).json()).exit).toBeNull()
  expect((await me.get(`/api/exits/${exitId}`)).status()).toBe(404)
  const mgr = await as(boss.creds)
  expect((await (await mgr.get('/api/exits')).json()).map((x) => x.id)).not.toContain(exitId)

  await loginAs('admin', '/exits')
  await expect(page.getByTestId(`exit-hidden-${exitId}`)).toBeVisible()
  await page.goto(`/exits/${exitId}`)
  await expect(page.getByTestId('exit-hidden-badge')).toBeVisible()
  await expect(page.getByTestId('ex-status')).toHaveText('Approved')             // not "on notice" yet
  await expect(page.getByTestId('ex-letters-hidden')).toBeVisible()
  await axe(page)
  await page.getByTestId('exit-release').click()
  await page.getByTestId('exit-release-confirm-ok').click()
  await expect(page.getByTestId('exit-hidden-badge')).toHaveCount(0)
  expect((await (await me.get('/api/exits/me')).json()).exit.id).toBe(exitId)

  await page.getByTestId('exit-meeting-at').fill(`${day(2)}T15:00`)
  await page.getByTestId('exit-meeting-place').fill('HR Room 2')
  await page.getByTestId('exit-meeting-send').click()
  await expect(page.getByTestId('exit-meeting-sent')).toBeVisible()
  await me.dispose()
  await mgr.dispose()
})

test('the person sees the meeting on My Exit on a phone, also in Arabic', async ({ browser }) => {
  for (const lang of [null, 'ar']) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
    const page = await ctx.newPage()
    await signIn(page, worker.creds, '/my-exit', lang)
    await expect(page.getByTestId('myexit-meeting')).toBeVisible()
    await expect(page.getByTestId('myexit-meeting-place')).toContainText('HR Room 2')
    if (lang === 'ar') await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(wide).toBeLessThanOrEqual(1)
    await axe(page)
    await ctx.close()
  }
})

test('End Access Now ends the login and tells IT, Security and Finance', async ({ page, loginAs }) => {
  await loginAs('admin', `/exits/${exitId}`)
  await page.getByTestId('exit-end-now').click()
  await page.getByTestId('exit-end-now-confirm-ok').click()
  await expect.poll(async () => (await (await admin.get(`/api/exits/${exitId}`)).json()).status).toBe('completed')
  const x = await (await admin.get(`/api/exits/${exitId}`)).json()
  const j = await (await admin.get(`/api/journeys/${x.journey_id}`)).json()
  const urgent = j.tasks.filter((t) => t.title.startsWith('Urgent exit')).map((t) => t.owner).sort()
  expect(urgent).toEqual(['finance', 'it', 'security'])
  const ctx = await request.newContext({ baseURL: API_URL })
  expect((await ctx.post('/api/auth/login', { data: worker.creds })).ok()).toBe(false)
  await ctx.dispose()
})

test('a death: next of kin, the F&F paid to them and an open loan waived', async ({ page, loginAs }) => {
  const now = new Date()
  const loan = await admin.post('/api/compliance/loans', { data: { employee_id: gone.id, kind: 'advance', amount: 6000,
    instalment: 1000, start_year: now.getFullYear(), start_month: now.getMonth() + 1 } })
  expect(loan.status(), await loan.text()).toBe(201)
  const loanId = (await loan.json()).id
  const r = await admin.post('/api/exits', { data: { employee_id: gone.id, kind: 'death', last_day: day(-1) } })
  expect(r.status(), await r.text()).toBe(201)
  const id = (await r.json()).id

  await loginAs('admin', `/exits/${id}`)
  await expect(page.getByTestId('ex-status')).toHaveText('Recorded')
  await expect(page.getByTestId('ex-letters-refused')).toBeVisible()
  await expect(page.getByTestId('exit-notice-post')).toBeVisible()
  await page.getByTestId('exit-kin-edit').click()
  await page.getByTestId('exit-kin-name').fill(`Meera ${TAG}`)
  await page.getByTestId('exit-kin-relation').fill('Wife')
  await page.getByTestId('exit-kin-phone').fill('+919800000002')
  await page.getByTestId('exit-kin-save').click()
  await expect(page.getByTestId('exit-kin-shown')).toContainText(`Meera ${TAG}`)
  await axe(page)

  const made = await admin.post(`/api/exits/${id}/settlement`, { data: { override: 'The family asked to settle now' } })
  expect(made.status(), await made.text()).toBe(201)
  const sid = (await made.json()).settlement_id
  await page.goto('/compliance?tab=fnf')
  await expect(page.getByTestId(`ff-payee-${sid}`)).toContainText(`Meera ${TAG}`)
  await page.getByTestId(`ff-loan-reason-${loanId}`).fill('Family hardship, approved by the HR Head')
  await page.getByTestId(`ff-loan-waive-${loanId}`).click()
  await expect(page.getByTestId(`ff-loan-note-${loanId}`)).toBeVisible()
  const s = (await (await admin.get('/api/compliance/settlements')).json()).find((x) => x.id === sid)
  expect(s.items.find((i) => i.code === `loan:${loanId}`)).toMatchObject({ amount: 0, decision: 'waive' })
})

test('a retirement alert starts the retirement exit', async ({ page, loginAs }) => {
  const aid = dbValue(`insert into exit_alerts (employee_id, kind, on_date, days, status, created_at)
    values (${retiring.id}, 'retirement', current_date + 60, 0, 'open', now()) returning id`).split('\n')[0]
  await loginAs('admin', '/exits?tab=alerts')
  await expect(page.getByTestId(`alert-row-${aid}`)).toBeVisible()
  await axe(page)
  await page.getByTestId(`alert-start-${aid}`).click()
  await page.getByTestId('alert-start-confirm-ok').click()
  await expect(page).toHaveURL(/\/exits\/\d+$/)
  const started = (await (await admin.get('/api/exits/alerts', { params: { status: 'started' } })).json())
    .find((a) => String(a.id) === aid)
  expect(started.exit_id).toBeTruthy()
  expect((await (await admin.get(`/api/exits/${started.exit_id}`)).json()).kind).toBe('retirement')
})
