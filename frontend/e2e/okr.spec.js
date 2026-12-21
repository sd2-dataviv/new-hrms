// Phase 15 C smoke: OKRs, Feedback and 1:1s open without errors. A worker on a 390px phone creates a personal
// objective aligned to a company one, with 2 key results, and checks in; the manager sees it on the team tab.
// Someone gives praise and it shows in the feed. A 1:1 with a private note: the report never sees the note.
import { test, expect, apiAs, apiLogin, openMenu, openProfileMenu } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PRIVATE = `Ready for shift lead ${TAG}`
let admin, boss, worker, peer, bossApi, workerApi, company, nextId

test.describe.configure({ mode: 'serial' })

async function person(role, label, extra = {}) {
  const email = `okr.${label}.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Okr ${label} ${TAG}`, email, password: 'Welcome@123', role,
    designation: 'Fitter', monthly_salary: 30000, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  return { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
}

async function phone(browser, creds, path) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
  return { ctx, page, errors }
}

const noSideScroll = async (page) => expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await person('manager', 'boss')
  worker = await person('employee', 'worker', { reporting_manager_id: boss.id })
  peer = await person('employee', 'peer')
  bossApi = await apiAs(boss.creds)
  workerApi = await apiAs(worker.creds)
  const r = await admin.post('/api/okrs', { data: { title: `Zero lost-time accidents ${TAG}`, level: 'company' } })
  expect(r.status(), await r.text()).toBe(201)
  company = await r.json()
})

test.afterAll(async () => {
  for (const p of [worker, peer, boss]) if (p?.id) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
})

test('the pages open without errors', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/okrs')
  await expect(page.getByTestId('okrs-page')).toBeVisible()
  await page.getByTestId('okr-tab-company').click()
  await expect(page.getByTestId(`okr-node-${company.id}`)).toBeVisible()
  await page.goto(`/okrs/${company.id}`)
  await expect(page.getByTestId('okr-title')).toContainText(TAG)
  await page.goto('/feedback')
  await expect(page.getByTestId('feedback-page')).toBeVisible()
  await page.goto('/one-on-ones')
  await expect(page.getByTestId('oneonones-page')).toBeVisible()
  expect(errors).toEqual([])
})

test('on a phone: a worker sets an aligned objective with 2 key results and checks in; the manager sees it', async ({ browser, page, loginAs }) => {
  const { ctx, page: m, errors } = await phone(browser, worker.creds, '/okrs')
  await m.getByTestId('okr-new').click()
  await m.getByTestId('okr-new-save').click()                                    // empty: the title says what it needs
  await expect(m.locator('#okr-new-title-error')).toBeVisible()
  await expect(m.locator('#okr-new-title')).toBeFocused()
  await m.getByTestId('okr-new-title').fill(`Safer line 2 ${TAG}`)
  await m.getByTestId('okr-new-parent').selectOption(String(company.id))
  await m.getByTestId('okr-new-kr-title-0').fill('Near-miss reports')
  await m.getByTestId('okr-new-kr-target-0').fill('8')
  await m.getByTestId('okr-new-kr-title-1').fill('Safety walks')
  await m.getByTestId('okr-new-kr-target-1').fill('4')
  await m.getByTestId('okr-new-save').click()
  await expect(m.getByTestId('okr-detail-page')).toBeVisible()
  await expect(m.getByTestId('okr-parent')).toContainText(company.title)
  const id = Number(m.url().split('/').pop())
  const o = await (await workerApi.get(`/api/okrs/${id}`)).json()
  expect(o.key_results.length).toBe(2)
  await m.getByTestId(`ci-kr-${o.key_results[0].id}`).fill('4')
  await m.getByTestId(`ci-kr-${o.key_results[1].id}`).fill('4')
  await m.getByTestId('ci-confidence-at_risk').check({ force: true })
  await m.getByTestId('ci-note').fill('Two walks missed for the audit')
  await m.getByTestId('ci-save').click()
  await expect(m.getByTestId('okr-confidence')).toContainText('At risk')
  await expect(m.getByTestId('okr-progress')).toHaveAttribute('aria-valuenow', '75')     // (50% + 100%) / 2
  await expect(m.getByTestId('okr-history')).toContainText('Two walks missed')
  await noSideScroll(m)
  expect(errors).toEqual([])
  await ctx.close()

  // a colleague does not see it; the manager does, on the team tab
  const peerApi = await apiAs(peer.creds)
  expect((await peerApi.get(`/api/okrs/${id}`)).status()).toBe(404)
  const errs = []
  page.on('pageerror', (e) => errs.push(e.message))
  await loginAs(boss.creds, '/okrs?tab=team')
  await expect(page.getByTestId(`okr-card-${id}`)).toBeVisible()
  await expect(page.getByTestId(`okr-card-${id}`)).toContainText('At risk')
  expect(errs).toEqual([])
})

test('praise goes to the feed; a suggestion stays private; no feedback to yourself', async ({ page, loginAs }) => {
  const self = await workerApi.post('/api/feedback', { data: { to_id: worker.id, kind: 'praise', text: 'Me' } })
  expect(self.status()).toBe(422)
  const sug = await (await bossApi.post('/api/feedback', { data: { to_id: worker.id, kind: 'suggestion', text: `Log downtime ${TAG}`, is_public: true } })).json()
  expect(sug.is_public).toBe(false)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(peer.creds, '/feedback?tab=give')
  await page.getByTestId('fb-to-q').fill(`Okr worker ${TAG}`)
  await page.getByTestId(`fb-to-pick-${worker.id}`).click()
  await page.getByTestId('fb-text').fill(`Caught the gauge fault ${TAG}`)
  await page.getByTestId('fb-send').click()
  await expect(page.getByTestId('fb-feed')).toContainText(`Caught the gauge fault ${TAG}`)
  await expect(page.getByTestId('fb-feed')).not.toContainText(`Log downtime ${TAG}`)
  expect(errors).toEqual([])
  const peerApi = await apiAs(peer.creds)
  const seen = await (await peerApi.get(`/api/feedback/employee/${worker.id}`)).json()
  expect(seen.some((f) => f.id === sug.id)).toBe(false)                        // not her manager: no suggestion
  const mine = await (await workerApi.get('/api/feedback/received')).json()
  expect(mine.map((f) => f.kind).sort()).toEqual(['praise', 'suggestion'])
})

test('a 1:1 with a private note: the report never sees it', async ({ browser, page, loginAs }) => {
  const day = new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10)
  const r = await bossApi.post('/api/one-on-ones', { data: { report_id: worker.id, scheduled_at: `${day}T10:00:00`, cadence: 'weekly',
    agenda: ['Overtime next month'] } })
  expect(r.status(), await r.text()).toBe(201)
  const one = await r.json()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(boss.creds, `/one-on-ones/${one.id}`)
  await page.getByTestId('o3-private').fill(PRIVATE)
  await page.getByTestId('o3-private-save').click()
  await expect(page.getByTestId('o3-private-save')).toBeDisabled()
  expect(errors).toEqual([])

  const asReport = await workerApi.get(`/api/one-on-ones/${one.id}`)
  expect(await asReport.text()).not.toContain(PRIVATE)
  expect(await (await workerApi.get('/api/one-on-ones')).text()).not.toContain(PRIVATE)
  const { ctx, page: m, errors: mErr } = await phone(browser, worker.creds, `/one-on-ones/${one.id}`)
  await expect(m.getByTestId('o3-title')).toBeVisible()
  await expect(m.getByTestId('o3-private')).toHaveCount(0)
  await expect(m.locator('body')).not.toContainText(PRIVATE)
  await m.getByTestId('o3-add-agenda-text').fill('Training on the new press')
  await m.getByTestId('o3-add-agenda-save').click()
  await expect(m.getByTestId('o3-agenda')).toContainText('Training on the new press')
  await noSideScroll(m)
  expect(mErr).toEqual([])
  await ctx.close()

  const done = await (await bossApi.post(`/api/one-on-ones/${one.id}/complete`)).json()
  expect(done.next_id).toBeTruthy()                                            // weekly: the next one is booked
  nextId = done.next_id
})

test('round 3: a 1:1 is cancelled only with a reason; the manager reads it and marks it read in one click', async ({ page, loginAs }) => {
  expect((await workerApi.post(`/api/one-on-ones/${nextId}/cancel`, { data: {} })).status()).toBe(422)
  await loginAs(worker.creds, `/one-on-ones/${nextId}`)
  await expect((await openMenu(page)).getByRole('link', { name: 'Exits', exact: true })).toHaveCount(0)
  await openProfileMenu(page)                                                  // an employee resigns from the profile menu
  await expect(page.getByTestId('sidebar-leaving-link')).toHaveAttribute('href', '/my-exit')
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('profile-menu')).toHaveCount(0)
  await page.getByTestId('o3-cancel').click()
  await page.getByTestId('o3-cancel-yes').click()
  await expect(page.locator('#o3-cancel-reason-error')).toContainText('Say why')
  await expect(page.getByTestId('o3-status')).not.toContainText(/cancel/i)
  await page.getByTestId('o3-cancel-reason').fill(`On leave that week ${TAG}`)
  await page.getByTestId('o3-cancel-yes').click()
  await expect(page.getByText('Cancelled. The next one is booked.')).toBeVisible()
  await page.goto(`/one-on-ones/${nextId}`)
  await expect(page.getByTestId('o3-cancelled')).toContainText(`On leave that week ${TAG}`)

  await loginAs(boss.creds, '/dashboard')
  const menu = await openMenu(page, { space: 'manage' })                       // a manager: the team's exits, Manage › People
  await expect(menu.getByRole('link', { name: 'Exits', exact: true })).toHaveAttribute('href', '/exits')
  const bell = page.getByRole('button', { name: /^Notifications, \d+ unread/ }).first()
  await bell.click()
  await expect(page.getByText(`Reason: On leave that week ${TAG}`).first()).toBeVisible()
  await page.route('**/api/notifications/me/read-all', async (r) => { await new Promise((ok) => setTimeout(ok, 1500)); await r.continue() })
  await page.getByTestId('bell-mark-all').click()
  await expect(page.getByRole('button', { name: 'Notifications', exact: true }).first()).toBeVisible({ timeout: 1000 })   // at once, before the server answers
  await expect.poll(async () => (await (await bossApi.get('/api/notifications/me/unread-count')).json()).unread_count).toBe(0)
})
