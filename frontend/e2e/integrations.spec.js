// Phase 8 B and 8 C: HR makes an ERP API key (shown once), adds a webhook to the
// test receiver and sends a test, sees a balanced payroll journal and downloads
// it for Tally; the factory dashboard for HR and a manager.
import { test, expect, apiAs, FACE_STUB_URL } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const RECEIVER = `http://face-stub:9000/stub/webhook/ui${TAG}`
let admin, entity, site, worker
const keys = [], hooks = []

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  entity = await (await admin.post('/api/org/entities', { data: { name: `QA Ledger ${TAG}`, country: 'IN', rules: { finalise_checker: false } } })).json()
  site = await (await admin.post('/api/locations', { data: { name: `QA Ledger site ${TAG}`, timezone: 'Asia/Kolkata', entity_id: entity.id } })).json()
  worker = await (await admin.post('/api/employees', { data: { name: `Ledger ${TAG}`, email: `ledger.${TAG}@company.com`, password: 'Welcome@123',
    role: 'employee', designation: 'Operator', monthly_salary: 24000, location_id: site.id, join_date: '2020-01-01' } })).json()
  for (const d of ['2025-01-06', '2025-01-07', '2025-01-08']) {
    await admin.post('/api/attendance/log', { data: { employee_id: worker.id, date: d, login_time: `${d}T10:00:00`, logout_time: `${d}T19:00:00` } })
  }
  const rec = await (await admin.post(`/api/payroll/compute/${worker.id}/1/2025`, { data: {} })).json()
  await admin.post('/api/payroll/finalise', { data: { record_ids: [rec.id] } })
})

test.afterAll(async () => {
  for (const k of keys) await admin.delete(`/api/integrations/api-keys/${k}`)
  for (const h of hooks) await admin.delete(`/api/integrations/webhooks/${h}`)
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('HR sees a balanced payroll journal and downloads it for Tally', async ({ page, loginAs }) => {
  await loginAs('admin', '/integrations')
  await page.locator('#jr-entity').selectOption(String(entity.id))
  await page.locator('#jr-month').fill('2025-01')
  const j = page.getByTestId('journal')
  await expect(j).toContainText('Salaries Payable')
  await expect(page.getByTestId('journal-totals')).toContainText('Balanced')
  const dl = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Tally XML' }).click()
  expect((await dl).suggestedFilename()).toBe(`Tally_payroll_2025_01_${entity.id}.xml`)
})

test('HR makes an API key for the ERP; it is shown once and works', async ({ page, loginAs }) => {
  await loginAs('admin', '/integrations?tab=api-keys')
  const form = page.getByTestId('api-key-form')
  await form.locator('#ak-name').fill(`ERP ${TAG}`)
  await form.locator('#ak-scope-employees').check()
  await form.getByRole('button', { name: 'Create key' }).click()
  const box = page.getByTestId('new-api-key')
  await expect(box).toContainText("won't be shown again")
  const key = (await box.getByLabel(`New key for ERP ${TAG}`).innerText()).trim()
  expect(key).toMatch(/^hrms_[0-9a-f]{8}_/)
  const list = await (await admin.get('/api/integrations/api-keys')).json()
  keys.push(list.find((k) => k.name === `ERP ${TAG}`).id)
  const erp = await (await import('@playwright/test')).request.newContext({ extraHTTPHeaders: { 'X-API-Key': key } })
  const base = process.env.E2E_API_URL || 'http://127.0.0.1:8051'
  expect((await erp.get(`${base}/api/v1/employees?limit=1`)).status()).toBe(200)
  expect((await erp.get(`${base}/api/v1/payroll?year=2025&month=1`)).status()).toBe(403)     // no payroll scope
  await page.getByRole('button', { name: `Revoke ERP ${TAG}` }).click()
  await page.getByRole('button', { name: 'Yes, revoke' }).click()
  await expect(page.getByText('Key revoked')).toBeVisible()
  expect((await erp.get(`${base}/api/v1/employees?limit=1`)).status()).toBe(401)
  await erp.dispose()
})

// 39 (BUG-09): the receiver sits on the docker network, a private address, so the test is refused when sent
test('HR adds a webhook; a test to a private network is refused', async ({ page, loginAs }) => {
  await loginAs('admin', '/integrations?tab=webhooks')
  const form = page.getByTestId('webhook-form')
  await form.locator('#wh-name').fill(`ERP hook ${TAG}`)
  await form.locator('#wh-url').fill(RECEIVER)
  await form.locator('#wh-event-employee\\.created').check()
  await form.getByRole('button', { name: 'Add webhook' }).click()
  await expect(page.getByTestId('new-webhook-secret')).toContainText('X-HRMS-Signature')
  const hook = (await (await admin.get('/api/integrations/webhooks')).json()).find((h) => h.name === `ERP hook ${TAG}`)
  hooks.push(hook.id)
  await page.getByRole('button', { name: `Send test to ERP hook ${TAG}` }).click()
  await expect(page.getByText(/Test failed: That address is not allowed/)).toBeVisible()
  const got = await (await (await import('@playwright/test')).request.newContext()).get(`${FACE_STUB_URL}/stub/webhook/ui${TAG}`)
  expect((await got.json()).some((d) => d.headers['x-hrms-event'] === 'ping')).toBe(false)
  await page.getByTestId(`webhook-${hook.id}`).getByRole('button', { name: 'Deliveries' }).click()
  await expect(page.getByTestId(`deliveries-${hook.id}`)).toContainText('ping')
})

test('the factory dashboard for HR and for a manager', async ({ page, loginAs }) => {
  await loginAs('admin', '/factory')
  await page.locator('#fd-date').fill('2025-01-07')
  await page.locator('#fd-site').selectOption(String(site.id))
  await expect(page.getByTestId('fd-kpi-present')).toContainText('1 of 1')
  await expect(page.getByTestId(`fd-site-${site.id}`)).toBeVisible()
  await expect(page.getByTestId('fd-safety')).toBeVisible()
  await loginAs('carol', '/factory')
  await expect(page.getByTestId('fd-kpis')).toBeVisible()
  await expect(page.locator('#fd-site')).toHaveCount(0)            // managers: no site picker
})

test('HR turns on Tally cost centres and makes a key that can write', async ({ page, loginAs }) => {
  await loginAs('admin', '/integrations')
  const cc = page.getByTestId('tally-cost-centres')
  await cc.locator('#tally-cc').check()
  await cc.locator('#tally-category').fill(`Departments ${TAG}`)
  await page.getByTestId('ledger-form').getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Ledger names saved')).toBeVisible()
  const acc = await (await admin.get('/api/integrations/accounting')).json()
  expect(acc.tally_cost_centres).toBe(true)
  expect(acc.cost_category).toBe(`Departments ${TAG}`)
  await admin.put('/api/integrations/accounting', { data: { tally_cost_centres: false, cost_category: 'Primary Cost Category' } })

  await page.getByRole('tab', { name: 'API keys' }).click()
  const form = page.getByTestId('api-key-form')
  await form.locator('#ak-name').fill(`ERP write ${TAG}`)
  await form.locator('#ak-scope-punches_write').check()
  await form.getByRole('button', { name: 'Create key' }).click()
  await expect(page.getByTestId('new-api-key')).toBeVisible()
  const k = (await (await admin.get('/api/integrations/api-keys')).json()).find((x) => x.name === `ERP write ${TAG}`)
  keys.push(k.id)
  expect(k.scopes).toEqual(['punches_write'])
  await expect(page.getByTestId('api-howto')).toContainText('POST /api/v1/punches')
})

test('an employee has neither page', async ({ page, loginAs }) => {
  await loginAs('alice', '/factory')
  await expect(page).not.toHaveURL(/\/factory/)
  await page.goto('/integrations')
  await expect(page).not.toHaveURL(/\/integrations/)
})
