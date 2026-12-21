// 36 A-B as a manual tester: contractor and licence forms, work orders, the register, caps and expiry alerts,
// the worker's card in My documents, who may open the page, empty lists and the phone layout.
import fs from 'node:fs'
import { test, expect, apiAs, dbValue, ensureDepartment, openMenu } from './fixtures.js'

const TAG = Date.now().toString(36).slice(-6)
const AGENCY = `CL36b Agency ${TAG}`
const DEPT = `Contract Ops ${TAG}`
const WO_A = `WOA-${TAG}`
const WO_B = `WOB-${TAG}`
const WO_C = `WOC-${TAG}`
const WO_D = `WOD-${TAG}`
const PW = 'Welcome@123'
let admin, site, agencyId
const workers = []

test.describe.configure({ mode: 'serial' })

const inDays = (n) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10)
const field = (page, id) => page.locator(`#${id}`)
async function expectFieldError(page, id, text) {
  await expect(field(page, id)).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator(`#${id}-error`)).toContainText(text)
}
const orderId = async (number) => (await (await admin.get('/api/contract-labour/work-orders')).json()).rows.find((o) => o.number === number)?.id
const alertRow = (page, text) => page.locator('[data-testid^="cl-alert-"]', { hasText: text })
async function checkNow(page) {
  await page.getByTestId('cl-check-now').click()
  await expect(page.getByText(/\d+ open, \d+ cleared/).first()).toBeVisible()
}
async function noSidewaysScroll(page) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(over, 'page scrolls sideways').toBeLessThanOrEqual(1)
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  const locs = await (await admin.get('/api/locations')).json()
  site = locs.find((l) => l.is_active !== false && l.name === 'Pune Plant') || locs.find((l) => l.is_active !== false)
})

test.afterAll(async () => {
  const ids = workers.map((w) => w.id)
  if (ids.length) dbValue(`delete from attendance_logs where employee_id in (${ids.join(',')})`)
  const open = (await (await admin.get('/api/contract-labour/alerts')).json()).rows
  for (const a of open.filter((x) => x.agency_id === agencyId && ['over_licence', 'over_order', 'after_order'].includes(x.kind))) {
    await admin.post(`/api/contract-labour/alerts/${a.id}/seen`)
  }
  for (const w of workers) {
    if ((await admin.delete(`/api/employees/${w.id}`)).status() !== 204) await admin.put(`/api/employees/${w.id}`, { data: { is_active: false } })
  }
  for (const n of [WO_A, WO_B, WO_C, WO_D]) {
    const id = await orderId(n)
    if (id) await admin.put(`/api/contract-labour/work-orders/${id}`, { data: { is_active: false } })
  }
  if (agencyId) await admin.put(`/api/agencies/${agencyId}`, { data: { is_active: false } })
  await admin.post('/api/contract-labour/alerts/check')
  await admin.dispose()
})

test('a new contractor needs a name; a bad GSTIN or e-mail shows under its field', async ({ page, loginAs }) => {
  await loginAs('admin', '/agencies')
  await page.getByRole('button', { name: 'New Agency' }).click()
  const m = page.getByTestId('agency-modal')
  await expect(m.locator('label[for="ag-name"]')).toHaveClass(/label-req/)
  await m.getByRole('button', { name: 'Save', exact: true }).click()
  await expectFieldError(page, 'ag-name', 'Name is required')
  await field(page, 'ag-name').fill(AGENCY)
  await expect(field(page, 'ag-name')).not.toHaveAttribute('aria-invalid', 'true')
  await field(page, 'ag-gstin').fill('27ABCDE12')
  await field(page, 'ag-email').fill('contractor@nowhere')
  await m.getByRole('button', { name: 'Save', exact: true }).click()
  await expectFieldError(page, 'ag-gstin', 'GSTIN is 15 characters')
  await expectFieldError(page, 'ag-email', 'Enter a valid email address')
  await field(page, 'ag-gstin').fill('27ABCDE1234F1Z5')
  await field(page, 'ag-email').fill(`ops.${TAG}@contractor.in`)
  await m.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText(`${AGENCY} saved`)).toBeVisible()
  await expect(m).toBeHidden()
  const a = (await (await admin.get('/api/agencies')).json()).find((x) => x.name === AGENCY)
  expect(a?.gstin).toBe('27ABCDE1234F1Z5')
  agencyId = a.id
  await expect(page.getByTestId(`agency-${agencyId}`)).toContainText(AGENCY)
})

test('licence: most workers must be a whole number of 1 or more', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour')
  await expect(page.getByTestId(`cl-agency-${agencyId}`)).toContainText('No licence')
  await page.getByTestId(`cl-licence-${agencyId}`).click()
  const m = page.getByTestId('cl-licence-modal')
  await expect(m.getByRole('heading', { name: `${AGENCY}: Licence` })).toBeVisible()
  await field(page, 'cl-lic-max').fill('0')
  await page.getByTestId('cl-licence-save').click()
  await expectFieldError(page, 'cl-lic-max', '1 or more')
  await field(page, 'cl-lic-max').fill('2.5')
  await page.getByTestId('cl-licence-save').click()
  await expectFieldError(page, 'cl-lic-max', 'A whole number')
  await expect(m).toBeVisible()
  page.once('dialog', (d) => d.accept())
  await m.getByRole('button', { name: 'Cancel' }).click()
  await expect(m).toBeHidden()
})

test('licence saved in full: the overview shows it valid, with the workers against the cap', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour')
  await page.getByTestId(`cl-licence-${agencyId}`).click()
  const m = page.getByTestId('cl-licence-modal')
  await field(page, 'cl-lic-no').fill(`LIC/${TAG}`)
  await field(page, 'cl-lic-max').fill('1')
  await field(page, 'cl-lic-from').fill(inDays(-300))
  await field(page, 'cl-lic-to').fill(inDays(200))
  await field(page, 'cl-lic-state').fill('Maharashtra')
  await field(page, 'cl-lic-work').fill('Loading and unloading')
  await field(page, 'cl-pf').fill(`MHPUN${TAG}`.toUpperCase())
  await field(page, 'cl-esic').fill('31000123450001')
  await field(page, 'cl-deposit').fill('₹50,000 paid on 2 Apr 2026')
  await page.getByTestId('cl-licence-save').click()
  await expect(page.getByText('Licence saved')).toBeVisible()
  await expect(m).toBeHidden()
  const row = page.getByTestId(`cl-agency-${agencyId}`)
  await expect(row).toContainText('Valid')
  await expect(row).toContainText(`LIC/${TAG}`)
  await expect(row).toContainText(inDays(200))
  await expect(row.locator('td').nth(3)).toHaveText('0 / 1')
  await page.getByTestId(`cl-licence-${agencyId}`).click()
  await expect(field(page, 'cl-esic')).toHaveValue('31000123450001')
  await expect(field(page, 'cl-lic-state')).toHaveValue('Maharashtra')
})

test('work order form: required fields, dates, the cap and the core-activity reason', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=orders')
  await page.getByTestId('cl-new-order').click()
  const m = page.getByTestId('cl-order-modal')
  for (const id of ['cl-o-agency', 'cl-o-site', 'cl-o-number', 'cl-o-from', 'cl-o-work']) {
    await expect(m.locator(`label[for="${id}"]`)).toHaveClass(/label-req/)
  }
  await page.getByTestId('cl-order-save').click()
  await expectFieldError(page, 'cl-o-agency', 'Pick the contractor')
  await expectFieldError(page, 'cl-o-site', 'Pick the site')
  await expectFieldError(page, 'cl-o-number', 'Work order no. is required')
  await expectFieldError(page, 'cl-o-from', 'Starts on is required')
  await expectFieldError(page, 'cl-o-work', 'Nature of work is required')
  await expect(field(page, 'cl-o-agency')).toBeFocused()

  await field(page, 'cl-o-agency').selectOption(String(agencyId))
  await field(page, 'cl-o-site').selectOption(String(site.id))
  await field(page, 'cl-o-number').fill(WO_A)
  await field(page, 'cl-o-work').fill('ab')
  await field(page, 'cl-o-max').fill('0')
  await field(page, 'cl-o-from').fill(inDays(-5))
  await field(page, 'cl-o-to').fill(inDays(-10))
  await page.getByTestId('cl-o-core').check()
  await expect(m.locator('label[for="cl-o-reason"]')).toHaveClass(/label-req/)
  await page.getByTestId('cl-order-save').click()
  await expectFieldError(page, 'cl-o-work', 'At least 3 characters')
  await expectFieldError(page, 'cl-o-max', '1 or more')
  await expectFieldError(page, 'cl-o-to', 'Ends on is before Starts on')
  await expectFieldError(page, 'cl-o-reason', 'The listed case is required')
  await field(page, 'cl-o-reason').fill('short')
  await page.getByTestId('cl-order-save').click()
  await expectFieldError(page, 'cl-o-reason', 'At least 10 characters')
  await expect(m).toBeVisible()
  expect(await orderId(WO_A)).toBeUndefined()
})

test('HR adds work orders; a number used twice for one contractor is refused', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour?tab=orders')
  const add = async (number, from, max, to) => {
    await page.getByTestId('cl-new-order').click()
    await field(page, 'cl-o-agency').selectOption(String(agencyId))
    await field(page, 'cl-o-site').selectOption(String(site.id))
    await field(page, 'cl-o-number').fill(number)
    await field(page, 'cl-o-max').fill(String(max))
    await field(page, 'cl-o-from').fill(from)
    if (to) await field(page, 'cl-o-to').fill(to)
    await field(page, 'cl-o-work').fill('Loading and unloading')
    await page.getByTestId('cl-order-save').click()
  }
  await add(WO_A, inDays(-30), 1)
  await expect(page.getByText('Work order saved')).toBeVisible()
  await expect(page.getByTestId('cl-order-modal')).toBeHidden()
  const rowA = page.getByTestId(`cl-order-${await orderId(WO_A)}`)
  await expect(rowA).toContainText('Running')
  await expect(rowA).toContainText(`${inDays(-30)} → open`)
  await expect(rowA.locator('td').nth(5)).toHaveText('0 / 1')

  await add(WO_B, inDays(-30), 5, inDays(30))
  await expect(page.getByTestId('cl-order-modal')).toBeHidden()
  await expect(page.getByTestId(`cl-order-${await orderId(WO_B)}`)).toContainText('Running')
  await add(WO_D, inDays(5), 3)
  await expect(page.getByTestId('cl-order-modal')).toBeHidden()
  await expect(page.getByTestId(`cl-order-${await orderId(WO_D)}`)).toContainText('Not started')

  await add(WO_A.toLowerCase(), inDays(-1), 2)
  await expectFieldError(page, 'cl-o-number', `already has work order ${WO_A.toLowerCase()}`)   // a field error since the sweep
  await expect(page.getByTestId('cl-order-modal')).toBeVisible()
})

test('editing a work order: the contractor stays, an end date in the past ends it, unticking Active closes it', async ({ page, loginAs }) => {
  const r = await admin.post('/api/contract-labour/work-orders', { data: { agency_id: agencyId, location_id: site.id, number: WO_C,
    nature_of_work: 'Housekeeping', starts_on: inDays(-5) } })
  expect(r.status(), await r.text()).toBe(201)
  await loginAs('admin', '/contract-labour?tab=orders')
  await page.getByRole('button', { name: `Edit ${WO_B}`, exact: true }).click()
  const m = page.getByTestId('cl-order-modal')
  await expect(m.getByRole('heading', { name: `Work Order ${WO_B}` })).toBeVisible()
  await expect(field(page, 'cl-o-agency')).toBeDisabled()
  await field(page, 'cl-o-to').fill(inDays(-1))
  await page.getByTestId('cl-order-save').click()
  await expect(page.getByText('Work order saved')).toBeVisible()
  const rowB = page.getByTestId(`cl-order-${await orderId(WO_B)}`)
  await expect(rowB).toContainText('Ended')
  await expect(rowB).toContainText(`${inDays(-30)} → ${inDays(-1)}`)

  await page.getByRole('button', { name: `Edit ${WO_C}`, exact: true }).click()
  await m.getByLabel('Active', { exact: true }).uncheck()
  await page.getByTestId('cl-order-save').click()
  await expect(page.getByTestId(`cl-order-${await orderId(WO_C)}`)).toContainText('Closed')
})

test('the register form checks Aadhaar, the joining day and the leaving day', async ({ page, loginAs }) => {
  for (const n of [1, 2, 3]) {
    const res = await admin.post('/api/employees', { data: {
      name: `CL36b Worker${n} ${TAG}`, email: `cl36b.w${n}.${TAG}@company.com`, password: PW, role: 'employee',
      employment_type: 'contract', agency_id: agencyId, location_id: site.id, designation: 'Loader', department: DEPT } })
    expect(res.status(), await res.text()).toBe(201)
    const w = await res.json()
    workers.push(w)
    const u = await admin.put(`/api/employees/${w.id}`, { data: { gender: 'male', date_of_birth: '1995-05-01' } })
    expect(u.ok(), await u.text()).toBeTruthy()
  }
  const [w1] = workers
  await loginAs('admin', '/contract-labour?tab=workers')
  const row = page.getByTestId(`cl-worker-${w1.id}`)
  await expect(row).toContainText('missing')
  await page.getByTestId(`cl-edit-${w1.id}`).click()
  const m = page.getByTestId('cl-worker-modal')
  await expect(m.getByRole('heading', { name: `${w1.name}: Register` })).toBeVisible()
  await expect(m.locator('#cl-w-order option')).toHaveCount(3)    // None + the running and the not-started order (sweep: no ended or closed ones)
  await field(page, 'cl-w-aadhaar').fill('12')
  await field(page, 'cl-w-joined').fill(inDays(3))
  await page.getByTestId('cl-worker-save').click()
  await expectFieldError(page, 'cl-w-aadhaar', 'Keep only the last 4 digits')
  await expectFieldError(page, 'cl-w-joined', 'Joined the site on is in the future')
  await field(page, 'cl-w-joined').fill(inDays(-10))
  await field(page, 'cl-w-left').fill(inDays(-20))
  await page.getByTestId('cl-worker-save').click()
  await expectFieldError(page, 'cl-w-left', 'Left the site on is before the day they joined')
  await field(page, 'cl-w-left').fill('')
  await field(page, 'cl-w-aadhaar').fill('4321')
  await field(page, 'cl-w-order').selectOption(String(await orderId(WO_A)))
  await field(page, 'cl-w-rel').fill('Ram Kumar')
  await field(page, 'cl-w-relation').selectOption('father')
  await field(page, 'cl-w-address').fill('Village Rampur, District Nashik')
  await page.getByTestId('cl-worker-save').click()
  await expect(page.getByText(`${w1.name} saved`)).toBeVisible()
  await expect(row).toContainText(WO_A)
  await expect(row).toContainText('Loading and unloading')
  await expect(row).toContainText(inDays(-10))
  await expect(row.getByText('1 missing')).toHaveAttribute('title', 'Missing: UAN')
})

test('a second worker on a one-person work order is shown over the cap', async ({ page, loginAs }) => {
  const [, w2, w3] = workers
  // sweep: no one joins an ended order, so WO_B runs again while w3 joins it, then ends as before
  const idB = await orderId(WO_B)
  expect((await admin.put(`/api/contract-labour/work-orders/${idB}`, { data: { ends_on: inDays(30) } })).ok()).toBeTruthy()
  await loginAs('admin', '/contract-labour?tab=workers')
  for (const [w, wo] of [[w2, WO_A], [w3, WO_B]]) {
    await page.getByTestId(`cl-edit-${w.id}`).click()
    await field(page, 'cl-w-order').selectOption(String(await orderId(wo)))
    await page.getByTestId('cl-worker-save').click()
    await expect(page.getByText(`${w.name} saved`)).toBeVisible()
    await expect(page.getByTestId(`cl-worker-${w.id}`)).toContainText(wo)
  }
  expect((await admin.put(`/api/contract-labour/work-orders/${idB}`, { data: { ends_on: inDays(-1) } })).ok()).toBeTruthy()
  await page.getByTestId('cl-tab-orders').click()
  await expect(page.getByTestId(`cl-order-${await orderId(WO_A)}`).locator('td').nth(5)).toHaveText('2 / 1')
  await page.getByTestId('cl-tab-overview').click()
  await expect(page.getByTestId(`cl-agency-${agencyId}`).locator('td').nth(3)).toHaveText('3 / 1')
})

test('a day over the licence and the work order, and work after an ended order, raise alerts; Seen clears an event', async ({ page, loginAs }) => {
  for (const w of workers) {
    dbValue(`insert into attendance_logs (employee_id, date, login_time, worked_minutes) values (${w.id}, current_date, now(), 240)`)
  }
  await loginAs('admin', '/contract-labour?tab=orders')
  const todayA = page.getByTestId(`cl-order-${await orderId(WO_A)}`).locator('td').nth(6)
  await expect(todayA).toHaveText('2')
  await expect(todayA).toHaveClass(/text-rose-700/)
  await page.getByTestId('cl-tab-alerts').click()
  await checkNow(page)
  const overLic = alertRow(page, `${AGENCY}: 3 workers on`)
  await expect(overLic).toContainText('Over the licence')
  await expect(overLic).toContainText('the licence allows 1')
  const overWo = alertRow(page, `work order ${WO_A}: 2 workers on`)
  await expect(overWo).toContainText('Over the work order')
  await expect(overWo).toContainText('the order allows 1')
  const after = alertRow(page, `after work order ${WO_B} ended`)
  await expect(after).toContainText('After the work order')
  await expect(after).toContainText(workers[2].name)
  await expect(page.getByTestId('cl-tab-alerts')).toContainText(/Alerts \(\d+\)/)
  await overWo.getByRole('button', { name: 'Seen' }).click()
  await expect(overWo).toHaveCount(0)
  await page.getByLabel('Show cleared').check()
  await expect(overWo).toBeVisible()
  await expect(overWo.getByRole('button', { name: 'Seen' })).toHaveCount(0)
})

test('licence ending, then lapsed, then renewed: the alerts follow and clear themselves', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour')
  const row = page.getByTestId(`cl-agency-${agencyId}`)
  const setExpiry = async (d) => {
    await page.getByTestId('cl-tab-overview').click()
    await page.getByTestId(`cl-licence-${agencyId}`).click()
    await field(page, 'cl-lic-to').fill(d)
    await page.getByTestId('cl-licence-save').click()
    await expect(page.getByText('Licence saved').first()).toBeVisible()
    await expect(page.getByTestId('cl-licence-modal')).toBeHidden()
  }
  await setExpiry(inDays(20))
  await expect(row).toContainText('Ending soon')
  await expect(row).toContainText('20 days left')
  await page.getByTestId('cl-tab-alerts').click()
  await checkNow(page)
  const ending = alertRow(page, `${AGENCY}: the contract labour licence ends on`)
  await expect(ending).toContainText('Licence ending')
  await expect(ending).toContainText('(20 days)')
  await expect(ending.getByRole('button', { name: 'Seen' })).toHaveCount(0)

  await setExpiry(inDays(-1))
  await expect(row).toContainText('Lapsed')
  await page.getByTestId('cl-tab-alerts').click()
  await checkNow(page)
  const lapsed = alertRow(page, `${AGENCY}: the contract labour licence ended on`)
  await expect(lapsed).toContainText('Licence lapsed')
  await expect(lapsed).toContainText('3 of its workers are still active')
  await expect(ending).toHaveCount(0)

  await setExpiry(inDays(400))
  await expect(row).toContainText('Valid')
  await page.getByTestId('cl-tab-alerts').click()
  await checkNow(page)
  await expect(lapsed).toHaveCount(0)
  await page.getByLabel('Show cleared').check()
  await expect(lapsed).toBeVisible()
  await expect(ending).toBeVisible()
})

test('the HR inbox carries the contract labour alerts', async ({ page, loginAs }) => {
  await loginAs('admin', '/inbox')
  const item = page.getByTestId('inbox-list').locator('li', { hasText: `${AGENCY}: 3 workers on` })
  await expect(item.first()).toBeVisible()
  await expect(item.first()).toContainText('Contract labour', { ignoreCase: true })
  await expect(item.first()).toContainText('Overdue')
})

test('HR downloads the employment card (Hindi) and, once the worker has left, the service certificate', async ({ page, loginAs }) => {
  const w3 = workers[2]
  await loginAs('admin', '/contract-labour?tab=workers')
  const row = page.getByTestId(`cl-worker-${w3.id}`)
  await expect(row.getByRole('button', { name: `Service certificate for ${w3.name}` })).toHaveCount(0)
  await page.getByLabel('Language of the card').selectOption('hi')
  let dl = page.waitForEvent('download')
  await row.getByRole('button', { name: `Employment card for ${w3.name}` }).click()
  let file = await dl
  expect(file.suggestedFilename()).toMatch(/card-.+\.pdf$/)
  expect(fs.readFileSync(await file.path()).subarray(0, 4).toString()).toBe('%PDF')

  await page.getByTestId(`cl-edit-${w3.id}`).click()
  await field(page, 'cl-w-left').fill(new Date().toISOString().slice(0, 10))
  await page.getByTestId('cl-worker-save').click()
  await expect(page.getByText(`${w3.name} saved`)).toBeVisible()
  await expect(row).toContainText('left ')
  dl = page.waitForEvent('download')
  await row.getByRole('button', { name: `Service certificate for ${w3.name}` }).click()
  file = await dl
  expect(file.suggestedFilename()).toMatch(/certificate-.+\.pdf$/)
  expect(fs.readFileSync(await file.path()).subarray(0, 4).toString()).toBe('%PDF')
})

test('"Show those who left" brings back a worker who is no longer active', async ({ page, loginAs }) => {
  const w3 = workers[2]
  const r = await admin.put(`/api/employees/${w3.id}`, { data: { is_active: false } })
  expect(r.ok(), await r.text()).toBeTruthy()
  await loginAs('admin', '/contract-labour?tab=workers')
  await expect(page.getByTestId(`cl-worker-${workers[0].id}`)).toBeVisible()
  await expect(page.getByTestId(`cl-worker-${w3.id}`)).toHaveCount(0)
  await page.getByLabel('Show those who left').check()
  await expect(page.getByTestId(`cl-worker-${w3.id}`)).toBeVisible()
  await expect(page.getByTestId(`cl-worker-${w3.id}`)).toHaveClass(/is-off/)
  await page.getByLabel('Show those who left').uncheck()
  await expect(page.getByTestId(`cl-worker-${w3.id}`)).toHaveCount(0)
})

test('the contract worker downloads their employment card from My documents', async ({ page, loginAs }) => {
  const w1 = workers[0]
  await loginAs({ email: `cl36b.w1.${TAG}@company.com`, password: PW }, '/my-documents')
  const card = page.getByTestId('my-contract-card')
  await expect(card).toBeVisible()
  await expect(card).toContainText('Employment Card')
  await expect(card).toContainText(AGENCY)
  const dl = page.waitForEvent('download')
  await card.getByRole('button', { name: 'Download Card' }).click()
  const file = await dl
  expect(file.suggestedFilename()).toBe('employment-card.pdf')
  expect(fs.readFileSync(await file.path()).subarray(0, 4).toString()).toBe('%PDF')
  const me = await apiAs({ email: `cl36b.w1.${TAG}@company.com`, password: PW })
  expect((await me.get(`/api/contract-labour/workers/${w1.id}/card.pdf`)).status()).toBe(403)
  expect((await me.get('/api/contract-labour/workers')).status()).toBe(403)
  await me.dispose()
})

test('an employee cannot open contract labour, in the app or the API, and has no card', async ({ page, loginAs }) => {
  await loginAs('alice', '/contract-labour')
  await expect(page).toHaveURL(/\/dashboard/)
  await openMenu(page)
  await expect(page.getByRole('link', { name: 'Contract Labour' })).toHaveCount(0)
  const me = page.waitForResponse((r) => r.url().includes('/api/contract-labour/me'))
  await page.goto('/my-documents')
  expect(await (await me).json()).toEqual({ contract_worker: false })
  await expect(page.getByTestId('mydocs-page')).toBeVisible()
  await expect(page.getByTestId('my-contract-card')).toHaveCount(0)

  for (const who of ['alice', 'carol']) {
    const api = await apiAs(who)
    for (const path of ['/api/contract-labour/overview', '/api/contract-labour/work-orders', '/api/contract-labour/workers',
      '/api/contract-labour/alerts', '/api/contract-labour/parity', `/api/contract-labour/workers/${workers[0].id}/card.pdf`]) {
      expect((await api.get(path)).status(), `${who} ${path}`).toBe(403)
    }
    expect((await api.post('/api/contract-labour/alerts/check')).status()).toBe(403)
    expect((await api.post('/api/contract-labour/work-orders', { data: { agency_id: agencyId } })).status()).toBe(403)
    expect((await api.get('/api/contract-labour/me/card.pdf')).status()).toBe(404)
    await api.dispose()
  }
})

test('each list says so when it is empty', async ({ page, loginAs }) => {
  const empty = (re, body) => page.route(re, (r) => (r.request().method() === 'GET' ? r.fulfill({ json: body }) : r.continue()))
  await empty(/\/api\/contract-labour\/overview(\?|$)/, { threshold: 50, agencies: [], sites: [], open_alerts: 0 })
  await empty(/\/api\/contract-labour\/work-orders(\?|$)/, { rows: [] })
  await empty(/\/api\/contract-labour\/workers(\?|$)/, { rows: [] })
  await empty(/\/api\/contract-labour\/parity(\?|$)/, { rows: [] })
  await empty(/\/api\/contract-labour\/alerts(\?|$)/, { rows: [] })
  await loginAs('admin', '/contract-labour')
  await expect(page.getByText('No Contractors Yet', { exact: true })).toBeVisible()
  await expect(page.getByText('No Sites Yet', { exact: true })).toBeVisible()
  await page.getByTestId('cl-tab-orders').click()
  await expect(page.getByText('No Work Orders Yet', { exact: true })).toBeVisible()
  await page.getByTestId('cl-tab-workers').click()
  await expect(page.getByText('No Contract Workers', { exact: true })).toBeVisible()
  await expect(page.getByText('0 contract worker(s)')).toBeVisible()
  await page.getByTestId('cl-tab-parity').click()
  await expect(page.getByText('No Gaps Found', { exact: true })).toBeVisible()
  await page.getByTestId('cl-tab-alerts').click()
  await expect(page.getByText('No Alerts', { exact: true })).toBeVisible()
  await expect(page.getByTestId('cl-tab-alerts')).toHaveText(/^\s*Alerts\s*$/)
})

test('on a 390x844 phone every tab and the work order form fit without sideways scroll', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await loginAs('admin', '/contract-labour')
  await expect(page.getByTestId(`cl-agency-${agencyId}`)).toBeVisible()
  await noSidewaysScroll(page)
  for (const t of ['orders', 'workers', 'parity', 'alerts']) {
    await page.getByTestId(`cl-tab-${t}`).click()
    await expect(page.getByTestId(`cl-tab-${t}`)).toHaveAttribute('aria-selected', 'true')
    await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {})
    await noSidewaysScroll(page)
  }
  await page.getByTestId('cl-tab-orders').click()
  await page.getByTestId('cl-new-order').click()
  const m = page.getByTestId('cl-order-modal')
  await expect(m).toBeVisible()
  const box = await m.boundingBox()
  expect(box.x).toBeGreaterThanOrEqual(0)
  expect(box.x + box.width).toBeLessThanOrEqual(390)
  await page.getByTestId('cl-order-save').click()
  await expectFieldError(page, 'cl-o-number', 'Work order no. is required')
  await noSidewaysScroll(page)
})

// Last: it needs the fix redeployed, and serial mode would skip what follows
test('licence: Valid to before Valid from is refused, on the form and by the API', async ({ page, loginAs }) => {
  await loginAs('admin', '/contract-labour')
  await page.getByTestId(`cl-licence-${agencyId}`).click()
  const m = page.getByTestId('cl-licence-modal')
  await field(page, 'cl-lic-from').fill(inDays(30))
  await field(page, 'cl-lic-to').fill(inDays(-30))
  await page.getByTestId('cl-licence-save').click()
  await expectFieldError(page, 'cl-lic-to', 'Valid to is before Valid from')
  await expect(m).toBeVisible()
  const r = await admin.put(`/api/agencies/${agencyId}`, { data: { licence_from: inDays(30), licence_expiry: inDays(-30) } })
  expect(r.status()).toBe(422)
  const a = (await (await admin.get('/api/agencies')).json()).find((x) => x.id === agencyId)
  expect([a.licence_from, a.licence_expiry]).toEqual([inDays(-300), inDays(400)])
})
