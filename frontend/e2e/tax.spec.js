// Phase 14 E: a worker's income tax declaration on a phone (the regime lock, HR's unlock, the old
// regime with PPF and rent, the landlord PAN rule, a proof, send to HR), then HR checks the proof
// (accepting only part needs a note).
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const JPG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(200, 0x37)])
let admin, worker, declId, proofId

test.describe.configure({ mode: 'serial' })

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
  const email = `tx.worker.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Tax Worker ${TAG}`, email, password: 'Welcome@123', role: 'employee',
    designation: 'QA', monthly_salary: 60000 } })
  expect(r.status(), await r.text()).toBe(201)
  worker = { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
})

test.afterAll(async () => {
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('the regime is locked until HR unlocks it, then the worker declares on a phone', async ({ browser }) => {
  const me = await apiAs(worker.creds)
  const first = await (await me.put('/api/tax/me', { data: { items: {} } })).json()
  declId = first.id
  await me.dispose()
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  await signIn(page, worker.creds, '/tax')
  await expect(page.getByTestId('tax-page')).toBeVisible()
  if (first.regime_locked) {
    await expect(page.getByTestId('tax-locked')).toBeVisible()
    expect((await admin.post(`/api/tax/declarations/${declId}/unlock`)).status()).toBe(200)
    await page.reload()
    await expect(page.getByTestId('tax-unlocked')).toBeVisible()
  }
  await page.getByTestId('tax-regime-old').click()
  await page.locator('#tx-80c_ppf').fill('50000')
  await page.locator('#tx-rent-monthly').fill('30000')
  await page.locator('#tx-rent-months').fill('12')
  await page.locator('#tx-rent-metro').check()
  await page.locator('#tx-rent-name').fill('R. Shah')
  await page.getByTestId('tax-save').click()
  await expect(page.locator('#tx-rent-pan-error')).toContainText(/PAN/)
  await page.locator('#tx-rent-pan').fill('ABCDE1234F')
  await page.getByTestId('tax-save').click()
  await expect(page.getByTestId('tax-breakdown')).toContainText(/HRA exemption/)
  await expect(page.getByTestId('tax-monthly-tds')).toBeVisible()

  await page.getByTestId('proof-add').click()
  await page.locator('#pf-item').selectOption('80c_ppf')
  await page.locator('#pf-amount').fill('50000')
  await page.locator('#pf-file').setInputFiles({ name: 'ppf.jpg', mimeType: 'image/jpeg', buffer: JPG })
  await page.getByTestId('proof-save').click()
  await expect(page.getByTestId('tax-proofs').locator('[data-testid^="proof-status-"]')).toContainText(/Waiting for HR/)
  await page.getByTestId('tax-submit').click()
  await expect(page.getByTestId('tax-sent-text')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  await ctx.close()
  const mine = await apiAs(worker.creds)
  const d = await (await mine.get('/api/tax/me')).json()
  expect(d.regime).toBe('old')
  expect(d.status).toBe('submitted')
  proofId = d.proofs[0].id
  await mine.dispose()
})

test('HR accepts part of the proof with a note', async ({ page, loginAs }) => {
  await loginAs('admin', '/tax/admin')
  await expect(page.getByTestId('taxadmin-page')).toBeVisible()
  await page.locator('#tax-search').fill(TAG)
  await page.getByTestId(`taxadmin-row-${declId}`).click()
  await expect(page.getByTestId('taxdecl-page')).toBeVisible()
  await expect(page.getByTestId('taxdecl-regime')).toContainText(/Old regime/)
  await page.getByTestId(`proof-accept-${proofId}`).click()
  await page.locator(`#rv-amount-${proofId}`).fill('40000')
  await page.getByTestId(`proof-review-save-${proofId}`).click()
  await expect(page.locator(`#rv-note-${proofId}-error`)).toContainText(/part/)
  await page.locator(`#rv-note-${proofId}`).fill('One receipt is from last year')
  await page.getByTestId(`proof-review-save-${proofId}`).click()
  await expect(page.getByTestId(`proof-status-${proofId}`)).toContainText(/Part accepted/)
})

test('HR settings and rules show their checks', async ({ page, loginAs }) => {
  await loginAs('admin', '/tax/admin?tab=settings')
  const before = await (await admin.get('/api/tax/settings')).json()
  await page.locator('#ts-proof-end').fill('2-15')
  await page.getByTestId('ts-save').click()
  await expect(page.locator('#ts-proof-end-error')).toContainText(/MM-DD/)
  await page.locator('#ts-proof-end').fill(before.proof_end)
  await page.goto('/tax/admin?tab=rules')
  await expect(page.getByTestId('taxadmin-rules')).toBeVisible()
  await expect(page.getByTestId('tr-limits')).toBeVisible()
})
