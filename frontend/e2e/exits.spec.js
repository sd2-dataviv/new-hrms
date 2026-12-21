// Phase 13: an employee resigns on a phone (and answers the exit interview anonymously),
// the manager acknowledges from the Inbox, HR approves with a notice shortfall, Stores
// records a charge in clearance, HR makes the F&F (clearance still open: with a reason)
// and the letters and ends access; the person then signs in as alumni and sees only
// their payslips and letters.
import { test, expect, apiAs, apiLogin, sidebar } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, boss, worker, exitId, journeyId

test.describe.configure({ mode: 'serial' })

async function person(role, extra = {}) {
  const email = `ex.${role}.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Ex ${role} ${TAG}`, email, password: 'Welcome@123', role,
    designation: 'QA', monthly_salary: 30000, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  return { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
}

async function signIn(page, creds, path) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
})

test.afterAll(async () => { await admin.dispose() })

test('the employee resigns on a phone and answers the exit interview', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  await signIn(page, worker.creds, '/my-exit')
  await expect(page.getByTestId('rs-notice')).toBeVisible()
  await page.locator('#rs-reason-code').selectOption('better_pay')
  await page.locator('#rs-reason').fill(`Better offer ${TAG}`)
  const d = new Date(); d.setDate(d.getDate() + 3)
  await page.locator('#rs-last-day').fill(d.toISOString().slice(0, 10))
  await page.getByTestId('rs-continue').click()
  await expect(page.getByTestId('rs-confirm')).toBeVisible()
  await page.getByTestId('rs-send').click()
  await expect(page.getByTestId('my-exit')).toBeVisible()

  await page.locator('#iv-main').selectOption('better_pay')
  await page.locator('label[for="iv-rate-pay-2"]').click()          // the round "2" button, as a person taps it
  await page.locator('label[for="iv-rate-manager-5"]').click()
  await expect(page.locator('#iv-rate-pay-2')).toBeChecked()
  await page.locator('#iv-comments').fill('Good team, low pay')
  await page.locator('#iv-anonymous').check()
  await page.getByTestId('iv-send').click()
  await expect(page.getByTestId('iv-thanks')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  await ctx.close()
  const me = await apiAs(worker.creds)
  exitId = (await (await me.get('/api/exits/me')).json()).exit.id
  await me.dispose()
})

test('the manager acknowledges it from the Inbox', async ({ page }) => {
  await signIn(page, boss.creds, '/inbox')
  await page.getByTestId('inbox-filter-exit').click()
  await page.getByRole('button', { name: new RegExp(`^Acknowledge .*${worker.name}`) }).click()
  await expect(page.getByText(/Acknowledged/).first()).toBeVisible()
})

test('HR approves with a shortfall, clearance gets a charge, F&F, letters, access off', async ({ page, loginAs }) => {
  await loginAs('admin', `/exits/${exitId}`)
  await expect(page.getByTestId('exit-detail')).toBeVisible()
  await expect(page.getByTestId('ex-interview')).toContainText(/Anonymous/i)       // HR sees totals only
  const d = new Date(); d.setDate(d.getDate() + 3)
  await page.locator('#ex-approve-day').fill(d.toISOString().slice(0, 10))
  await expect(page.getByTestId('ex-shortfall-hint')).toBeVisible()
  await page.locator('#ex-shortfall-recovered').check()
  await page.getByTestId('ex-approve-submit').click()
  await expect(page.getByTestId('ex-status')).toContainText(/Approved/i)

  journeyId = (await (await admin.get(`/api/exits/${exitId}`)).json()).journey_id
  const stores = (await (await admin.get(`/api/journeys/${journeyId}`)).json()).tasks.find((t) => t.owner === 'stores')
  await page.goto(`/journeys/${journeyId}`)
  await page.locator(`#jt-charge-${stores.id}`).fill('500')
  await page.locator(`#jt-charge-label-${stores.id}`).fill('Gloves not returned')
  await page.getByTestId(`jt-done-${stores.id}`).click()
  await expect(page.getByTestId(`jd-task-status-${stores.id}`)).toContainText(/Done/i)

  await page.goto(`/exits/${exitId}`)
  await expect(page.getByTestId('ex-charges')).toContainText('Gloves not returned')
  await page.getByTestId('ex-settlement-make').click()
  await expect(page.getByTestId('ex-settlement-blocked')).toContainText(/Clearance is not finished/)
  await page.locator('#ex-override').fill('IT and Admin finish on the last day')
  await page.getByTestId('ex-settlement-override').click()
  await expect(page.getByTestId('ex-settlement-total')).toBeVisible()
  await page.getByTestId('ex-letters-make').click()
  await expect(page.getByTestId('ex-letter-relieving')).toBeVisible()
  await page.getByTestId('ex-end-access').click()
  await page.getByTestId('ex-end-access-yes').click()
  await expect(page.getByTestId('ex-status')).toContainText(/Completed|Left/i)
})

test('as alumni they see only their payslips and letters', async ({ page }) => {
  await signIn(page, worker.creds, '/dashboard')
  await expect(page).toHaveURL(/\/alumni/)
  await expect(page.getByTestId('alumni-home')).toBeVisible()
  await expect(page.getByTestId('alumni-docs')).toContainText(/Relieving/i)
  await page.goto('/inbox')
  await expect(page).toHaveURL(/\/alumni/)                                           // everything else goes here
  await expect(page.getByRole('link', { name: /^Inbox/ })).toHaveCount(0)
  await expect(sidebar(page)).toHaveCount(0)                                          // the alumni page has no menu
})
