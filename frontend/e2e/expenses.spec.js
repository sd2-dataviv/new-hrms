// Phase 14 A: an employee claims food on a phone (over the day's limit: a flag), attaches a photo
// of the bill and sends it; the manager approves from the Inbox; HR cuts the line to the limit
// with a reason and approves; the employee sees it approved. Travel: the employee asks for a trip
// with an advance, the manager approves (API), HR approves on the page and marks the advance paid,
// and the employee starts a claim for the trip.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
// a tiny JPEG: the server only checks the first bytes
const JPEG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(256)])
let admin, boss, worker, claimId, lineId, tripId

test.describe.configure({ mode: 'serial' })

async function person(role, extra = {}) {
  const email = `xp.${role}.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Xp ${role} ${TAG}`, email, password: 'Welcome@123', role,
    designation: 'Fitter', monthly_salary: 30000, ...extra } })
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

const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const dayFrom = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return isoDay(d) }

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
})

test.afterAll(async () => { await admin.dispose() })

test('the employee claims food on a phone, attaches the bill and sends it', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  await signIn(page, worker.creds, '/expenses')
  await expect(page.getByTestId('expenses-page')).toBeVisible()
  await page.getByTestId('exp-new-claim').click()
  await page.getByTestId('exp-claim-create').click()                    // no name: an inline error
  await expect(page.locator('#ec-title')).toHaveAttribute('aria-invalid', 'true')
  await page.locator('#ec-title').fill(`Site visit ${TAG}`)
  await page.getByTestId('exp-claim-create').click()
  await expect(page.getByTestId('claim-detail')).toBeVisible()
  await expect(page.getByTestId('claim-status')).toContainText('Draft')
  claimId = Number(page.url().match(/claims\/(\d+)/)[1])

  await page.getByTestId('el-add').click()
  await page.locator('#el-date').fill(dayFrom(1))                          // tomorrow: refused before it is sent
  await page.locator('#el-category').selectOption('food')
  await expect(page.getByTestId('el-policy-hint')).toContainText(/a day/)
  await page.locator('#el-description').fill('Lunch for the install team')
  await page.locator('#el-merchant').fill(`Hotel Saravana ${TAG}`)
  await page.locator('#el-amount').fill('1500')
  await page.getByTestId('el-save').click()
  await expect(page.locator('#el-date')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#el-date')).toBeFocused()
  await page.locator('#el-date').fill(dayFrom(-1))
  await page.getByTestId('el-save').click()
  await expect(page.getByTestId('el-form')).toHaveCount(0)
  await expect(page.getByTestId('claim-flags')).toContainText(/over the/i)   // over the food limit for the day
  await expect(page.getByTestId('claim-flags')).toContainText(/receipt/i)

  const me = await apiAs(worker.creds)
  lineId = (await (await me.get(`/api/expenses/claims/${claimId}`)).json()).lines[0].id
  await me.dispose()
  // a wrong file is refused on the phone, before any upload
  await page.getByTestId(`line-receipt-input-${lineId}`).setInputFiles({ name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('hello') })
  await expect(page.getByTestId(`line-receipt-error-${lineId}`)).toContainText(/photo|PDF/)
  await page.getByTestId(`line-receipt-input-${lineId}`).setInputFiles({ name: 'bill.jpg', mimeType: 'image/jpeg', buffer: JPEG })
  await expect(page.getByTestId(`line-has-receipt-${lineId}`)).toBeVisible()
  await expect(page.getByTestId('claim-flags')).not.toContainText(/receipt is needed/i)
  await page.getByTestId(`line-receipt-${lineId}`).click()
  await expect(page.getByTestId('receipt-viewer')).toBeVisible()
  await page.getByTestId('receipt-close').click()

  await page.getByTestId('claim-submit').click()
  await expect(page.getByTestId('claim-submit-warnings')).toContainText(/over the/i)
  await page.getByTestId('claim-submit-yes').click()
  await expect(page.getByTestId('claim-status')).toContainText('With the manager')
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  await ctx.close()
})

test('the manager approves it from the Inbox', async ({ page }) => {
  await signIn(page, boss.creds, '/inbox')
  await page.getByTestId('inbox-filter-expense').click()
  await page.getByRole('button', { name: new RegExp(`^Approve .*${worker.name}`) }).click()
  await expect(page.getByText(/Approved/).first()).toBeVisible()
  await expect.poll(async () => (await (await admin.get(`/api/expenses/claims/${claimId}`)).json()).status).toBe('pending_hr')
})

test('HR cuts the line to the limit with a reason and approves', async ({ page, loginAs }) => {
  await loginAs('admin', `/expenses/claims/${claimId}`)
  await expect(page.getByTestId('claim-decision')).toBeVisible()
  await page.locator(`#cut-amount-${lineId}`).fill('1000')
  await page.getByTestId('claim-approve').click()                         // a cut needs a reason
  await expect(page.locator(`#cut-note-${lineId}`)).toHaveAttribute('aria-invalid', 'true')
  await page.locator(`#cut-note-${lineId}`).fill('Food is up to 1,000 a day')
  await expect(page.getByTestId('cd-approve-total')).toContainText('1,000')
  await page.getByTestId('claim-approve').click()
  await expect(page.getByTestId('claim-status')).toContainText('Approved')
  await expect(page.getByTestId('claim-payable')).toContainText('1,000')
  await expect(page.getByTestId(`line-cut-note-${lineId}`)).toContainText('up to 1,000 a day')
  await page.goto('/expenses?tab=topay')
  await expect(page.getByTestId(`claim-${claimId}`)).toBeVisible()
})

test('the employee sees it approved', async ({ page }) => {
  await signIn(page, worker.creds, '/expenses')
  await expect(page.getByTestId(`claim-status-${claimId}`)).toContainText('Approved')
  await page.getByTestId(`claim-${claimId}`).getByRole('link').click()
  await expect(page.getByTestId('claim-payable')).toContainText('1,000')
  await expect(page.getByTestId('claim-paytext')).toContainText(/payroll|salary/i)
})

test('travel: a trip with an advance, approved, the advance paid, a claim for it', async ({ page, browser }) => {
  await signIn(page, worker.creds, '/expenses')
  await page.getByTestId('exp-new-trip').click()
  await page.locator('#tr-from').fill('Chennai')
  await page.locator('#tr-to').fill(`Pune ${TAG}`)
  await page.locator('#tr-start').fill(dayFrom(2))
  await page.locator('#tr-end').fill(dayFrom(4))
  await page.locator('#tr-purpose').fill('Machine installation at the customer')
  await page.locator('#tr-mode').selectOption('train')
  await page.locator('#tr-estimate').fill('5000')
  await page.locator('#tr-advance').fill('6000')                           // more than the estimate
  await page.getByTestId('tr-save').click()
  await expect(page.locator('#tr-advance')).toHaveAttribute('aria-invalid', 'true')
  await page.locator('#tr-advance').fill('3000')
  await page.getByTestId('tr-save').click()
  await expect(page.getByTestId('trip-detail')).toBeVisible()
  await expect(page.getByTestId('trip-status')).toContainText('With the manager')
  tripId = Number(page.url().match(/travel\/(\d+)/)[1])

  const mgr = await apiAs(boss.creds)
  const r = await mgr.post(`/api/expenses/travel/${tripId}/manager/approve`, { data: { note: 'OK' } })
  expect(r.status(), await r.text()).toBe(200)
  await mgr.dispose()

  const hrCtx = await browser.newContext()
  const hr = await hrCtx.newPage()
  await signIn(hr, { email: 'admin@company.com', password: 'admin123' }, `/expenses/travel/${tripId}`)
  await expect(hr.getByTestId('trip-status')).toContainText('With HR')
  await hr.locator('#td-advance').fill('2500')                             // HR lowers the advance
  await hr.getByTestId('trip-approve').click()
  await expect(hr.getByTestId('trip-status')).toContainText('Approved')
  await expect(hr.getByTestId('trip-advance-asked')).toContainText('2,500')
  await hr.getByTestId('trip-pay-advance').click()
  await expect(hr.locator('#tr-pay-amount')).toHaveValue('2500')
  await hr.getByTestId('trip-pay-advance-yes').click()
  await expect(hr.getByTestId('trip-advance-paid')).toContainText('2,500')
  await expect(hr.getByTestId('trip-advance-open')).toContainText('2,500')
  await expect(hr.getByTestId('trip-returned')).toBeVisible()
  await expect(hr.getByTestId('trip-recover')).toBeVisible()
  await hrCtx.close()

  await page.reload()
  await expect(page.getByTestId('trip-status')).toContainText('Approved')
  await page.getByTestId('trip-new-claim').click()
  await expect(page.getByTestId('claim-detail')).toBeVisible()
  await expect(page.getByTestId('claim-trip')).toContainText(`Pune ${TAG}`)
})
