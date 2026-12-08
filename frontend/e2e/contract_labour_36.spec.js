// 36 A-B smoke: HR keeps a contractor's licence, a site's registration, a work order and a worker's register
// entry; the card PDF downloads; "Check now" raises the licence alert; the worker gets their own card.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, agency, worker, site

test.describe.configure({ mode: 'serial' })

const inDays = (n) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10)

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const a = await admin.post('/api/agencies', { data: { name: `CL Agency ${TAG}` } })
  expect(a.ok(), await a.text()).toBeTruthy()
  agency = await a.json()
  site = (await (await admin.get('/api/locations')).json()).find((l) => l.is_active !== false)
  const w = await admin.post('/api/employees', { data: {
    name: `CL Worker ${TAG}`, email: `cl.worker.${TAG}@company.com`, password: 'Welcome@123', role: 'employee',
    employment_type: 'contract', agency_id: agency.id, location_id: site.id, designation: 'Loader' } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
})

test.afterAll(async () => {
  if (worker && (await admin.delete(`/api/employees/${worker.id}`)).status() !== 204) {
    await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  }
  if (agency) await admin.put(`/api/agencies/${agency.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('HR records the licence and the site registration', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour')
  await expect(page.getByRole('heading', { name: 'Contract labour' })).toBeVisible()
  const row = page.getByTestId(`cl-agency-${agency.id}`)
  await expect(row).toContainText('No licence')
  await page.getByTestId(`cl-licence-${agency.id}`).click()
  const m = page.getByTestId('cl-licence-modal')
  await m.locator('#cl-lic-no').fill(`LIC/${TAG}`)
  await m.locator('#cl-lic-max').fill('1')
  await m.locator('#cl-lic-from').fill(inDays(-300))
  await m.locator('#cl-lic-to').fill(inDays(20))
  await m.locator('#cl-lic-state').fill('Maharashtra')
  await page.getByTestId('cl-licence-save').click()
  await expect(page.getByText('Licence saved')).toBeVisible()
  await expect(row).toContainText('Ending soon')
  await expect(row).toContainText(`LIC/${TAG}`)

  const s = page.getByTestId(`cl-site-${site.id}`)
  const reg = s.getByLabel(`Registration no. at ${site.name}`)
  const before = await reg.inputValue()
  await reg.fill(`PE/${TAG}`)
  await reg.blur()
  await expect(page.getByText(`${site.name} saved`)).toBeVisible()
  await admin.put(`/api/contract-labour/sites/${site.id}`, { data: { pe_registration_no: before || null } })
})

test('HR adds a work order and fills the worker\'s register entry', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=orders')
  await page.getByTestId('cl-new-order').click()
  const m = page.getByTestId('cl-order-modal')
  await m.locator('#cl-o-agency').selectOption(String(agency.id))
  await m.locator('#cl-o-site').selectOption(String(site.id))
  await m.locator('#cl-o-number').fill(`WO-${TAG}`)
  await m.locator('#cl-o-max').fill('5')
  await m.locator('#cl-o-from').fill(inDays(-10))
  await m.locator('#cl-o-work').fill('Loading and unloading')
  await page.getByTestId('cl-order-save').click()
  await expect(page.getByText('Work order saved')).toBeVisible()
  await expect(page.getByRole('row', { name: new RegExp(`WO-${TAG}`) })).toContainText('Running')

  await page.getByTestId('cl-tab-workers').click()
  const row = page.getByTestId(`cl-worker-${worker.id}`)
  await expect(row).toContainText('missing')
  await page.getByTestId(`cl-edit-${worker.id}`).click()
  const w = page.getByTestId('cl-worker-modal')
  const order = (await (await admin.get('/api/contract-labour/work-orders')).json()).rows.find((o) => o.number === `WO-${TAG}`)
  await w.locator('#cl-w-order').selectOption(String(order.id))
  await w.locator('#cl-w-rel').fill('Ram Kumar')
  await w.locator('#cl-w-relation').selectOption('father')
  await w.locator('#cl-w-aadhaar').fill('4321')
  await w.locator('#cl-w-address').fill('Village Rampur, District Nashik')
  await page.getByTestId('cl-worker-save').click()
  await expect(page.getByText(`CL Worker ${TAG} saved`)).toBeVisible()
  await expect(row).toContainText(`WO-${TAG}`)
  const download = page.waitForEvent('download')
  await row.getByRole('button', { name: `Employment card for CL Worker ${TAG}` }).click()
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/)
})

test('"Check now" raises the licence alert; the worker gets their own card', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=alerts')
  await page.getByTestId('cl-check-now').click()
  await expect(page.getByText(/\d+ open, \d+ cleared/)).toBeVisible()
  await expect(page.locator('[data-testid^="cl-alert-"]', { hasText: `CL Agency ${TAG}` }).first()).toBeVisible()

  const me = await apiAs({ email: `cl.worker.${TAG}@company.com`, password: 'Welcome@123' })
  expect(await (await me.get('/api/contract-labour/me')).json()).toMatchObject({ contract_worker: true })
  const card = await me.get('/api/contract-labour/me/card.pdf')
  expect(card.status()).toBe(200)
  expect((await card.body()).subarray(0, 4).toString()).toBe('%PDF')
  expect((await me.get('/api/contract-labour/overview')).status()).toBe(403)
  await me.dispose()
})
