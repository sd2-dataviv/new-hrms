// Phase 17 C smoke: HR sub-roles (an HR assistant can't open payroll and sees a salary masked; an auditor reads
// but can't change), the consent notice (published by HR, agreed on a 390px phone, not asked again), "my data",
// HR's retention preview. The notice is taken down at the end so other specs and the demo accounts aren't blocked.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PASSWORD = `Pv-${TAG}-Strong-2026!`
let admin, assistant, auditor, worker, assistantCreds, auditorCreds, workerCreds, noticeId

test.describe.configure({ mode: 'serial' })

async function makeUser(name, email, role, extra = {}) {
  const r = await admin.post('/api/employees', { data: { name, email, password: PASSWORD, role, designation: 'Staff', monthly_salary: 23456, ...extra } })
  expect(r.ok(), await r.text()).toBeTruthy()
  return r.json()
}

async function takeDownNotice() {
  if (!noticeId || !admin) return
  await admin.post(`/api/privacy/notices/${noticeId}/archive`)
  noticeId = null
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  assistantCreds = { email: `pv.assistant.${TAG}@company.com`, password: PASSWORD }
  auditorCreds = { email: `pv.auditor.${TAG}@company.com`, password: PASSWORD }
  workerCreds = { email: `pv.worker.${TAG}@company.com`, password: PASSWORD }
  const a = await makeUser(`Privacy Assistant ${TAG}`, assistantCreds.email, 'admin')
  const b = await makeUser(`Privacy Auditor ${TAG}`, auditorCreds.email, 'admin')
  await makeUser(`Privacy Worker ${TAG}`, workerCreds.email, 'employee')
  for (const [u, sub] of [[a, 'assistant'], [b, 'auditor']]) {
    const r = await admin.put(`/api/employees/${u.id}`, { data: { hr_role: sub } })
    expect(r.ok(), await r.text()).toBeTruthy()
    expect((await r.json()).hr_role).toBe(sub)
  }
  assistant = await apiAs(assistantCreds)
  auditor = await apiAs(auditorCreds)
  worker = await apiAs(workerCreds)
})

test.afterAll(async () => {
  await takeDownNotice()                                                   // never leave the gate up
  for (const u of [assistant, auditor, worker]) if (u?.user) await admin.put(`/api/employees/${u.user.id}`, { data: { is_active: false } })
})

test('an HR assistant: no payroll, salaries masked', async ({ page, loginAs }) => {
  expect((await assistant.get('/api/payroll/runs')).status()).toBe(403)
  expect((await assistant.get('/api/tax/declarations')).status()).toBe(403)
  const list = await (await assistant.get('/api/employees')).json()
  const w = list.find((e) => e.id === worker.user.id)
  expect(w.monthly_salary).toBe('••••')
  expect(w.masked_fields).toContain('monthly_salary')
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(assistantCreds, '/employees')
  // the list pages 50 at a time by name: find the worker as a tester would
  await page.getByPlaceholder(/Search by name/).fill(`Privacy Worker ${TAG}`)
  await expect(page.getByTestId(`emp-salary-masked-${worker.user.id}`)).toBeVisible()
  expect(errors).toEqual([])
})

test('an auditor reads but cannot change', async () => {
  expect((await auditor.get('/api/employees')).status()).toBe(200)
  const r = await auditor.put(`/api/employees/${worker.user.id}`, { data: { designation: 'Changed' } })
  expect(r.status()).toBe(403)
  expect((await auditor.post('/api/privacy/notices', { data: {} })).status()).toBe(403)
})

test('HR publishes a notice; a worker agrees on a phone and is not asked again', async ({ browser }) => {
  for (const n of (await (await admin.get('/api/privacy/notices')).json()).notices.filter((x) => x.status === 'draft')) {
    await admin.delete(`/api/privacy/notices/${n.id}`)                    // one open draft at a time
  }
  const d = await admin.post('/api/privacy/notices', { data: {} })
  expect(d.status(), await d.text()).toBe(201)
  noticeId = (await d.json()).id
  const p = await admin.post(`/api/privacy/notices/${noticeId}/publish`)
  expect(p.ok(), await p.text()).toBeTruthy()

  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const s = await apiLogin(workerCreds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token)
    localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto('/dashboard')
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toHaveAttribute('aria-modal', 'true')
  await expect(page.getByTestId('consent-title')).toBeFocused()
  await expect(page.getByTestId('consent-purpose-attendance')).toBeVisible()
  await page.getByTestId('consent-opt-whatsapp').check()
  await page.getByTestId('consent-agree').click()
  await expect(page.getByTestId('consent-gate')).toHaveCount(0)
  await page.reload()
  await page.waitForLoadState('networkidle')
  await expect(page.getByTestId('consent-gate')).toHaveCount(0)              // doesn't come back
  const me = await (await worker.get('/api/privacy/me')).json()
  expect(me.required).toBe(false)
  expect(me.record.purposes).toContain('whatsapp')

  // my privacy page: the answer, and "download my data"
  await page.goto('/privacy')
  await expect(page.getByTestId('pv-consent-summary')).toContainText('agreed on')
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByTestId('pv-download-btn').click()])
  expect(download.suggestedFilename()).toMatch(/^my-data-.*\.zip$/)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
  expect(errors).toEqual([])
  await ctx.close()
})

test('my data is a ZIP of mine', async () => {
  const r = await worker.get('/api/privacy/me/export')
  expect(r.status()).toBe(200)
  expect(r.headers()['content-type']).toContain('application/zip')
  const body = await r.body()
  expect(body.subarray(0, 2).toString()).toBe('PK')
})

test('round 3: 3 downloads in 24 hours; the page counts them and says when the next one opens', async ({ page, loginAs }) => {
  const left = (await (await worker.get('/api/privacy/me')).json()).exports_left_today
  for (let i = 1; i < left; i++) expect((await worker.get('/api/privacy/me/export')).status()).toBe(200)
  await loginAs(workerCreds, '/privacy')
  await expect(page.getByTestId('pv-left')).toHaveText('1 of 3 left in 24 hours')
  const dl = page.waitForEvent('download')
  await page.getByTestId('pv-download-btn').click()
  await dl
  await expect(page.getByTestId('pv-left')).toContainText('You have used your 3 downloads for 24 hours. The next one opens on ')
  await expect(page.getByTestId('pv-download-btn')).toBeDisabled()
  const me = await (await worker.get('/api/privacy/me')).json()
  const hours = (new Date(me.next_export_at) - Date.now()) / 3600e3
  expect(hours).toBeGreaterThan(23)                                     // 24 h after the first of the 3, not midnight
  expect(hours).toBeLessThanOrEqual(24)
  await page.screenshot({ path: test.info().outputPath('privacy-limit.png') })
})

test('HR sees the retention preview and the admin page opens', async ({ page, loginAs }) => {
  const r = await admin.get('/api/privacy/retention/preview')
  expect(r.ok()).toBeTruthy()
  const p = await r.json()
  expect(p.counts).toHaveProperty('anonymise')
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await takeDownNotice()                                                   // so HR's own screens aren't gated
  await loginAs('admin', '/privacy/admin')
  await expect(page.getByTestId('pa-notices')).toBeVisible()
  await page.getByTestId('pa-tab-retention').click()
  await expect(page.getByTestId('pa-preview-counts')).toBeVisible()
  await page.getByTestId('pa-tab-breaches').click()
  await expect(page.getByTestId('pa-breaches')).toBeVisible()
  expect(errors).toEqual([])
})

test('the notice is taken down: nobody is asked', async () => {
  await takeDownNotice()
  const me = await (await worker.get('/api/privacy/me')).json()
  expect(me.required).toBe(false)
  const notices = await (await admin.get('/api/privacy/notices')).json()
  expect(notices.current_version).toBeNull()
})
