// QA sweep (contract labour): bad ids are field errors, a closed order is locked until reopened, the register
// refuses junk Aadhaar and future leaving days and offers no closed or ended orders, two tabs, paging.
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'

const TAG = Date.now().toString(36).slice(-6)
const AGENCY = `SW Contract ${TAG}`
const DEPT = `Sweep Ops ${TAG}`
const WO_RUN = `SWR-${TAG}`
const WO_SHUT = `SWS-${TAG}`
const WO_OVER = `SWE-${TAG}`
const PW = 'Welcome@123'
let admin, site, agency, worker

test.describe.configure({ mode: 'serial' })

const inDays = (n) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10)
const field = (page, id) => page.locator(`#${id}`)
const orderId = async (number) => (await (await admin.get('/api/contract-labour/work-orders')).json()).rows.find((o) => o.number === number)?.id
async function expectFieldError(page, id, text) {
  await expect(field(page, id)).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator(`#${id}-error`)).toContainText(text)
}
async function addOrder(number, extra = {}) {
  const r = await admin.post('/api/contract-labour/work-orders', { data: { agency_id: agency.id, location_id: site.id, number,
    nature_of_work: 'Loading and unloading', starts_on: inDays(-20), ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  return r.json()
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  const locs = await (await admin.get('/api/locations')).json()
  site = locs.find((l) => l.is_active !== false && l.name === 'Pune Plant') || locs.find((l) => l.is_active !== false)
  const a = await admin.post('/api/agencies', { data: { name: AGENCY } })
  expect(a.ok(), await a.text()).toBeTruthy()
  agency = await a.json()
  await addOrder(WO_RUN)
  const shut = await addOrder(WO_SHUT)
  expect((await admin.put(`/api/contract-labour/work-orders/${shut.id}`, { data: { is_active: false } })).ok()).toBeTruthy()
  await addOrder(WO_OVER, { starts_on: inDays(-60), ends_on: inDays(-2) })
  const res = await admin.post('/api/employees', { data: {
    name: `SW Worker ${TAG}`, email: `sw.cl.${TAG}@company.com`, password: PW, role: 'employee',
    employment_type: 'contract', agency_id: agency.id, location_id: site.id, designation: 'Loader', department: DEPT } })
  expect(res.status(), await res.text()).toBe(201)
  worker = await res.json()
})

test.afterAll(async () => {
  if (worker && (await admin.delete(`/api/employees/${worker.id}`)).status() !== 204) {
    await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  }
  for (const n of [WO_RUN, WO_SHUT, WO_OVER]) {
    const id = await orderId(n)
    if (id) await admin.put(`/api/contract-labour/work-orders/${id}`, { data: { is_active: false } })
  }
  if (agency) await admin.put(`/api/agencies/${agency.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('API: ids that are not numbers are field errors, not server errors', async () => {
  let r = await admin.post('/api/contract-labour/work-orders', { data: { agency_id: 'abc', location_id: site.id, number: `X-${TAG}`,
    nature_of_work: 'Loading', starts_on: inDays(0) } })
  expect(r.status()).toBe(422)
  expect((await r.json()).errors[0].field).toBe('agency_id')
  r = await admin.put(`/api/contract-labour/workers/${worker.id}`, { data: { work_order_id: 'x' } })
  expect(r.status()).toBe(422)
  r = await admin.put('/api/contract-labour/work-orders/99999999999', { data: {} })
  expect(r.status()).toBe(422)
  r = await admin.put(`/api/contract-labour/work-orders/${await orderId(WO_RUN)}`, { data: { is_active: 'false' } })
  expect(r.status()).toBe(422)
  r = await admin.post('/api/contract-labour/work-orders', { data: { agency_id: agency.id, location_id: site.id, number: `Y-${TAG}`,
    nature_of_work: 'Loading', starts_on: inDays(0), max_workers: 2.7 } })
  expect(r.status()).toBe(422)
  expect((await r.json()).errors[0].field).toBe('max_workers')
})

test('a closed work order is locked until Active is ticked again', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=orders')
  await page.getByRole('button', { name: `Edit ${WO_SHUT}`, exact: true }).click()
  const m = page.getByTestId('cl-order-modal')
  await expect(m.getByTestId('cl-order-locked')).toBeVisible()
  await expect(field(page, 'cl-o-number')).toBeDisabled()
  await expect(field(page, 'cl-o-from')).toBeDisabled()
  await m.getByTestId('cl-o-active').check()
  await expect(m.getByTestId('cl-order-locked')).toBeHidden()
  await expect(field(page, 'cl-o-number')).toBeEnabled()
  await m.getByTestId('cl-o-active').uncheck()
  await m.getByRole('button', { name: 'Cancel' }).click()
  await expect(m).toBeHidden()
  await expect(page.getByTestId(`cl-order-${await orderId(WO_SHUT)}`)).toContainText('Closed')
})

test('a work order starting in 2099 is refused under the field', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=orders')
  await page.getByTestId('cl-new-order').click()
  await field(page, 'cl-o-agency').selectOption(String(agency.id))
  await field(page, 'cl-o-site').selectOption(String(site.id))
  await field(page, 'cl-o-number').fill(`Z-${TAG}`)
  await field(page, 'cl-o-from').fill('2099-01-01')
  await field(page, 'cl-o-work').fill('Loading and unloading')
  await page.getByTestId('cl-order-save').click()
  await expectFieldError(page, 'cl-o-from', 'at most 2 years ahead')
  await field(page, 'cl-o-from').fill(inDays(-1))
  await field(page, 'cl-o-number').fill('=HYPERLINK(1)')
  await page.getByTestId('cl-order-save').click()
  await expectFieldError(page, 'cl-o-number', "Can't start with")
})

test('the register: junk Aadhaar and a future leaving day are refused; closed and ended orders are not offered', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=workers')
  await page.getByTestId(`cl-edit-${worker.id}`).click()
  const m = page.getByTestId('cl-worker-modal')
  const options = await m.locator('#cl-w-order option').allTextContents()
  expect(options.some((t) => t.startsWith(WO_RUN))).toBeTruthy()
  expect(options.some((t) => t.startsWith(WO_SHUT) || t.startsWith(WO_OVER))).toBeFalsy()
  await field(page, 'cl-w-aadhaar').fill('abcd')
  await field(page, 'cl-w-left').fill(inDays(5))
  await page.getByTestId('cl-worker-save').click()
  await expectFieldError(page, 'cl-w-aadhaar', 'Keep only the last 4 digits')
  await expectFieldError(page, 'cl-w-left', 'in the future')
  await field(page, 'cl-w-aadhaar').fill('0042')
  await field(page, 'cl-w-left').fill('')
  await field(page, 'cl-w-order').selectOption(String(await orderId(WO_RUN)))
  await page.getByTestId('cl-worker-save').click()
  await expect(page.getByText(`${worker.name} saved`)).toBeVisible()
  await expect(page.getByTestId(`cl-worker-${worker.id}`)).toContainText(WO_RUN)
})

test('two tabs: saving a register opened before someone else saved is refused', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=workers')
  await page.getByTestId(`cl-edit-${worker.id}`).click()
  await new Promise((r) => setTimeout(r, 1100))
  const other = await admin.put(`/api/contract-labour/workers/${worker.id}`, { data: { relative_name: 'Other Tab' } })
  expect(other.ok(), await other.text()).toBeTruthy()
  await field(page, 'cl-w-rel').fill('This Tab')
  await page.getByTestId('cl-worker-save').click()
  await expect(page.getByTestId('cl-worker-error')).toContainText('changed by someone else')
})

test('API: the register pages with a total', async () => {
  const r = await admin.get('/api/contract-labour/workers', { params: { agency_id: agency.id, limit: 1 } })
  expect(r.ok()).toBeTruthy()
  const body = await r.json()
  expect(body.rows.length).toBe(1)
  expect(body.total).toBeGreaterThanOrEqual(1)
  expect((await admin.get('/api/contract-labour/workers', { params: { limit: 0 } })).status()).toBe(422)
})
