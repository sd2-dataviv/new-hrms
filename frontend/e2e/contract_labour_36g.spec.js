// 36 G: search and filters on the Contract Labour page (kept in the URL), a work order's "Over the Cap" rule
// (warn / refuse new workers) and the work order ending alert through Check Now.
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'

const TAG = Date.now().toString(36).slice(-6)
const AG_A = `G36 Alpha ${TAG}`
const AG_B = `G36 Beta ${TAG}`
const DEPT = `Contract Ops ${TAG}`
const WO_A1 = `GA1-${TAG}`
const WO_A2 = `GA2-${TAG}`
const WO_B1 = `GB1-${TAG}`
const WO_R = `GR-${TAG}`
const WO_E = `GE-${TAG}`
const PW = 'Welcome@123'
const UAN = `7${String(Date.now()).slice(-11)}`
let admin, site, agA, agB
const ws = {}

test.describe.configure({ mode: 'serial' })

const inDays = (n) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10)
const field = (page, id) => page.locator(`#${id}`)
const urlParam = (page, k) => new URL(page.url()).searchParams.get(k)
const orderId = async (number) => (await (await admin.get('/api/contract-labour/work-orders')).json()).rows.find((o) => o.number === number)?.id
const alertRow = (page, text) => page.locator('[data-testid^="cl-alert-"]', { hasText: text })
async function expectFieldError(page, id, text) {
  await expect(field(page, id)).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator(`#${id}-error`)).toContainText(text)
}
async function noSidewaysScroll(page) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(over, 'page scrolls sideways').toBeLessThanOrEqual(1)
}
async function addOrder(agency, number, extra = {}) {
  const r = await admin.post('/api/contract-labour/work-orders', { data: { agency_id: agency.id, location_id: site.id, number,
    nature_of_work: 'Loading and unloading', starts_on: inDays(-20), ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  return r.json()
}
async function addWorker(key, agency, first, register) {
  const res = await admin.post('/api/employees', { data: {
    name: `G36 ${first} ${TAG}`, email: `g36.${key}.${TAG}@company.com`, password: PW, role: 'employee',
    employee_code: `G36-${key}-${TAG}`.toUpperCase(), employment_type: 'contract', agency_id: agency.id, location_id: site.id,
    designation: 'Loader', department: DEPT } })
  expect(res.status(), await res.text()).toBe(201)
  ws[key] = await res.json()
  expect(ws[key].employee_code).toBe(`G36-${key}-${TAG}`.toUpperCase())
  const r = await admin.put(`/api/contract-labour/workers/${ws[key].id}`, { data: register })
  expect(r.ok(), await r.text()).toBeTruthy()
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  const locs = await (await admin.get('/api/locations')).json()
  site = locs.find((l) => l.is_active !== false && l.name === 'Pune Plant') || locs.find((l) => l.is_active !== false)
  for (const [name, set] of [[AG_A, (a) => { agA = a }], [AG_B, (a) => { agB = a }]]) {
    const r = await admin.post('/api/agencies', { data: { name } })
    expect(r.ok(), await r.text()).toBeTruthy()
    set(await r.json())
  }
  const a1 = await addOrder(agA, WO_A1)
  const a2 = await addOrder(agA, WO_A2)
  const b1 = await addOrder(agB, WO_B1, { nature_of_work: 'Housekeeping' })
  await addWorker('ravi', agA, 'Ravi', { work_order_id: a1.id, aadhaar_last4: '4826' })
  await addWorker('sunil', agA, 'Sunil', { work_order_id: a2.id })
  await addWorker('mohan', agA, 'Mohan', {})
  await addWorker('kiran', agB, 'Kiran', { work_order_id: b1.id })
  const u = await admin.put(`/api/compliance/employees/${ws.sunil.id}/statutory`, { data: { uan: UAN } })
  expect(u.ok(), await u.text()).toBeTruthy()
})

test.afterAll(async () => {
  for (const w of Object.values(ws)) {
    if ((await admin.delete(`/api/employees/${w.id}`)).status() !== 204) await admin.put(`/api/employees/${w.id}`, { data: { is_active: false } })
  }
  for (const n of [WO_A1, WO_A2, WO_B1, WO_R, WO_E]) {
    const id = await orderId(n)
    if (id) await admin.put(`/api/contract-labour/work-orders/${id}`, { data: { is_active: false } })
  }
  for (const a of [agA, agB]) if (a) await admin.put(`/api/agencies/${a.id}`, { data: { is_active: false } })
  await admin.post('/api/contract-labour/alerts/check')
  await admin.dispose()
})

test('workers: the search box finds a worker by name, code, Aadhaar last 4 and UAN; a reload keeps it', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=workers')
  const row = (k) => page.getByTestId(`cl-worker-${ws[k].id}`)
  await expect(row('ravi')).toBeVisible()
  await expect(row('kiran')).toBeVisible()
  const box = page.getByTestId('cl-search-workers')
  await expect(box).toHaveAttribute('aria-label', 'Search Workers')

  await box.fill(`Ravi ${TAG}`)
  await expect.poll(() => urlParam(page, 'q')).toBe(`Ravi ${TAG}`)
  await expect(row('ravi')).toBeVisible()
  await expect(row('sunil')).toHaveCount(0)
  await expect(page.getByTestId('cl-worker-count')).toContainText('1 contract worker(s) match')
  await page.reload()
  await expect(page.getByTestId('cl-search-workers')).toHaveValue(`Ravi ${TAG}`)
  await expect(row('ravi')).toBeVisible()
  await expect(row('kiran')).toHaveCount(0)

  for (const [text, who] of [[ws.mohan.employee_code, 'mohan'], ['4826', 'ravi'], [UAN, 'sunil']]) {
    await page.getByTestId('cl-search-workers').fill(text)
    await expect.poll(() => urlParam(page, 'q')).toBe(text)
    await expect(row(who)).toBeVisible()
    for (const other of ['ravi', 'sunil', 'mohan', 'kiran'].filter((k) => k !== who)) await expect(row(other)).toHaveCount(0)
  }
  await page.getByTestId('cl-search-workers').fill('')
  await expect.poll(() => urlParam(page, 'q')).toBeNull()
  await expect(row('kiran')).toBeVisible()
})

test('workers: contractor and work order filters, kept in the URL; no match offers Clear Filters', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=workers')
  const row = (k) => page.getByTestId(`cl-worker-${ws[k].id}`)
  const agency = page.getByTestId('cl-filter-agency')
  const order = page.getByTestId('cl-filter-order')
  await agency.selectOption(String(agB.id))
  await expect.poll(() => urlParam(page, 'agency')).toBe(String(agB.id))
  await expect(row('kiran')).toBeVisible()
  await expect(row('ravi')).toHaveCount(0)
  await expect(order.locator('option')).toHaveText(['All Work Orders', WO_B1])

  await agency.selectOption(String(agA.id))
  await order.selectOption(String(await orderId(WO_A2)))
  await expect.poll(() => urlParam(page, 'order')).toBe(String(await orderId(WO_A2)))
  await expect(row('sunil')).toBeVisible()
  await expect(row('ravi')).toHaveCount(0)
  await expect(row('mohan')).toHaveCount(0)
  await page.reload()
  await expect(page.getByTestId('cl-filter-agency')).toHaveValue(String(agA.id))
  await expect(page.getByTestId('cl-filter-order')).toHaveValue(String(await orderId(WO_A2)))
  await expect(row('sunil')).toBeVisible()
  await expect(row('ravi')).toHaveCount(0)

  await page.getByTestId('cl-filter-agency').selectOption(String(agB.id))     // the order is A's: it is dropped
  await expect.poll(() => urlParam(page, 'order')).toBeNull()
  await page.getByTestId('cl-search-workers').fill(`Ravi ${TAG}`)
  await expect(page.getByText('No Matches', { exact: true })).toBeVisible()
  await page.getByTestId('cl-clear-filters').click()
  await expect.poll(() => page.url()).toMatch(/\?tab=workers$/)
  await expect(page.getByTestId('cl-search-workers')).toHaveValue('')
  await expect(row('ravi')).toBeVisible()
  await expect(row('kiran')).toBeVisible()
})

test('work orders: search and the contractor filter; the Workers count opens the register for that order', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=orders')
  const row = async (n) => page.getByTestId(`cl-order-${await orderId(n)}`)
  await page.getByTestId('cl-search-orders').fill(WO_A2)
  await expect.poll(() => urlParam(page, 'q')).toBe(WO_A2)
  await expect(await row(WO_A2)).toBeVisible()
  await expect(await row(WO_A1)).toHaveCount(0)
  await page.getByTestId('cl-search-orders').fill('Housekeeping')
  await expect(await row(WO_B1)).toBeVisible()
  await page.getByTestId('cl-search-orders').fill('')
  await page.getByTestId('cl-filter-agency').selectOption(String(agA.id))
  await expect(await row(WO_A1)).toBeVisible()
  await expect(await row(WO_B1)).toHaveCount(0)
  await page.reload()
  await expect(page.getByTestId('cl-filter-agency')).toHaveValue(String(agA.id))
  await expect(await row(WO_B1)).toHaveCount(0)

  await (await row(WO_A1)).getByRole('button', { name: `Workers on ${WO_A1}` }).click()
  await expect(page.getByTestId('cl-tab-workers')).toHaveAttribute('aria-selected', 'true')
  expect([urlParam(page, 'agency'), urlParam(page, 'order')]).toEqual([String(agA.id), String(await orderId(WO_A1))])
  await expect(page.getByTestId(`cl-worker-${ws.ravi.id}`)).toBeVisible()
  await expect(page.getByTestId(`cl-worker-${ws.sunil.id}`)).toHaveCount(0)
})

test('contractors and sites: the search narrows both tables', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour')
  await page.getByTestId('cl-search-overview').fill(AG_B)
  await expect.poll(() => urlParam(page, 'q')).toBe(AG_B)
  await expect(page.getByTestId(`cl-agency-${agB.id}`)).toBeVisible()
  await expect(page.getByTestId(`cl-agency-${agA.id}`)).toHaveCount(0)
  await expect(page.getByTestId(`cl-site-${site.id}`)).toHaveCount(0)
  await page.getByTestId('cl-search-overview').fill(site.name)
  await expect(page.getByTestId(`cl-site-${site.id}`)).toBeVisible()
  await expect(page.getByTestId(`cl-agency-${agB.id}`)).toHaveCount(0)
  await page.getByTestId('cl-tab-orders').click()                                // another tab starts clean
  await expect.poll(() => urlParam(page, 'q')).toBeNull()
})

test('Over the Cap: Warn by default; Refuse stops a new worker on a full order, under the field and in the API', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=orders')
  await page.getByTestId('cl-new-order').click()
  await expect(field(page, 'cl-o-cap')).toHaveValue('warn')
  await field(page, 'cl-o-agency').selectOption(String(agA.id))
  await field(page, 'cl-o-site').selectOption(String(site.id))
  await field(page, 'cl-o-number').fill(WO_R)
  await field(page, 'cl-o-max').fill('1')
  await field(page, 'cl-o-from').fill(inDays(-5))
  await field(page, 'cl-o-work').fill('Packing')
  await field(page, 'cl-o-cap').selectOption('refuse')
  await expect(page.locator('#cl-o-cap-hint')).toContainText('Attendance is never refused')
  await page.getByTestId('cl-order-save').click()
  await expect(page.getByText('Work order saved')).toBeVisible()
  const id = await orderId(WO_R)
  const cap = page.getByTestId(`cl-order-cap-${id}`)
  await expect(cap).toHaveText('Refuse')
  await expect(page.getByTestId(`cl-order-${id}`).locator('td').nth(5)).toHaveText('0 / 1')

  const r1 = await admin.put(`/api/contract-labour/workers/${ws.mohan.id}`, { data: { work_order_id: id } })
  expect(r1.ok(), await r1.text()).toBeTruthy()
  await page.reload()
  await expect(cap).toContainText('Full')

  await page.getByTestId('cl-tab-workers').click()
  await page.getByTestId(`cl-edit-${ws.ravi.id}`).click()
  await expect(field(page, 'cl-w-order').locator(`option[value="${id}"]`)).toContainText('(Full)')
  await field(page, 'cl-w-order').selectOption(String(id))
  await page.getByTestId('cl-worker-save').click()
  await expectFieldError(page, 'cl-w-order', 'This work order allows 1 worker and has 1')
  await expect(page.getByTestId('cl-worker-modal')).toBeVisible()
  page.once('dialog', (d) => d.accept())
  await page.getByTestId('cl-worker-modal').getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByTestId(`cl-worker-${ws.ravi.id}`)).toContainText(WO_A1)

  const r2 = await admin.put(`/api/contract-labour/workers/${ws.sunil.id}`, { data: { work_order_id: id } })
  expect(r2.status()).toBe(422)
  const body = await r2.json()
  expect(body.errors?.[0]?.field).toBe('work_order_id')
  expect(body.errors[0].message).toContain('allows 1 worker and has 1')
})

test('Over the Cap set back to Warn: the same move is allowed and the list shows the order over its cap', async ({ page, loginAs }) => {
  const id = await orderId(WO_R)
  await loginAs('admin', '/contract-labour?tab=orders')
  await page.getByRole('button', { name: `Edit ${WO_R}`, exact: true }).click()
  await expect(field(page, 'cl-o-cap')).toHaveValue('refuse')
  await field(page, 'cl-o-cap').selectOption('warn')
  await page.getByTestId('cl-order-save').click()
  await expect(page.getByText('Work order saved')).toBeVisible()
  await expect(page.getByTestId(`cl-order-cap-${id}`)).toContainText('Warn')

  await page.getByTestId('cl-tab-workers').click()
  await page.getByTestId(`cl-edit-${ws.ravi.id}`).click()
  await field(page, 'cl-w-order').selectOption(String(id))
  await page.getByTestId('cl-worker-save').click()
  await expect(page.getByText(`${ws.ravi.name} saved`)).toBeVisible()
  await expect(page.getByTestId(`cl-worker-${ws.ravi.id}`)).toContainText(WO_R)
  await page.getByTestId('cl-tab-orders').click()
  await expect(page.getByTestId(`cl-order-${id}`).locator('td').nth(5)).toHaveText('2 / 1')
  await expect(page.getByTestId(`cl-order-cap-${id}`)).toContainText('Over')
})

test('a work order ending within 7 days raises an alert on Check Now; a later end date clears it', async ({ page, loginAs }) => {
  const o = await addOrder(agA, WO_E, { ends_on: inDays(7) })
  await loginAs('admin', '/contract-labour?tab=alerts')
  await page.getByTestId('cl-check-now').click()
  await expect(page.getByText(/\d+ open, \d+ cleared/).first()).toBeVisible()
  const ending = alertRow(page, `work order ${WO_E} at`)
  await expect(ending).toHaveCount(1)
  await expect(ending).toContainText('Work Order Ending')
  await expect(ending).toContainText(`${AG_A} work order ${WO_E}`)
  await expect(ending).toContainText(/\(\d+ days?\)/)
  await expect(ending.getByRole('button', { name: 'Seen' })).toHaveCount(0)
  await page.getByTestId('cl-check-now').click()                                  // no duplicate
  await expect(ending).toHaveCount(1)

  await page.getByTestId('cl-tab-orders').click()
  await page.getByRole('button', { name: `Edit ${WO_E}`, exact: true }).click()
  await field(page, 'cl-o-to').fill(inDays(90))
  await page.getByTestId('cl-order-save').click()
  await expect(page.getByText('Work order saved')).toBeVisible()
  await page.getByTestId('cl-tab-alerts').click()
  await expect(ending).toHaveCount(0)
  await page.getByLabel('Show cleared').check()
  await expect(ending).toBeVisible()
  const open = (await (await admin.get('/api/contract-labour/alerts')).json()).rows
  expect(open.filter((a) => a.kind === 'order_ending' && a.work_order_id === o.id)).toHaveLength(0)
})

test('on a 390x844 phone the filters fit without sideways scroll', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await loginAs('admin', `/contract-labour?tab=workers&agency=${agA.id}&q=G36`)
  await expect(page.getByTestId('cl-search-workers')).toHaveValue('G36')
  await expect(page.getByTestId('cl-filter-order')).toBeVisible()
  await noSidewaysScroll(page)
  for (const t of ['orders', 'overview']) {
    await page.getByTestId(`cl-tab-${t}`).click()
    await expect(page.getByTestId(`cl-tab-${t}`)).toHaveAttribute('aria-selected', 'true')
    await noSidewaysScroll(page)
  }
})
