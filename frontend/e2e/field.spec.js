// 34 I1: HR makes a worker field staff; on a phone the worker punches in, agrees on /field, starts a visit at a
// new customer place and ends it; trail points are sent (the app's first one, then one through the API); HR's
// /field/team day map shows the route and the visit; the day's GPS km is offered on a new mileage line.
// Own site, worker and place, retired after.
import { test, expect, apiAs, apiLogin, setFace } from './fixtures.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
const SITE = { latitude: 17.4474, longitude: 78.3762 }                 // HITEC City
const CUSTOMER = { latitude: 17.4528, longitude: 78.3762, accuracy: 10 } // ~600 m north
let admin, site, worker, creds

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const s = await admin.post('/api/locations', { data: { name: `${TAG} Field site`, timezone: 'Asia/Kolkata', ...SITE, radius_m: 300 } })
  expect(s.status(), await s.text()).toBe(201)
  site = await s.json()
  creds = { email: `e2e34.field.${Date.now() % 1e8}@company.com`, password: 'Welcome@123' }
  const w = await admin.post('/api/employees', { data: { name: `${TAG} Rider`, ...creds, role: 'employee', designation: 'Sales executive',
    location_id: site.id, monthly_salary: 30000 } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
})

test.afterAll(async () => {
  const places = await (await admin.get('/api/field/places?all=true')).json()
  for (const p of places.filter((x) => x.name?.startsWith(TAG))) await admin.put(`/api/field/places/${p.id}`, { data: { is_active: false } })
  if (worker) {
    await admin.put(`/api/field/staff/${worker.id}`, { data: { enabled: false } })
    await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

async function phone(browser, where) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    permissions: ['geolocation', 'camera'], geolocation: where })
  const page = await ctx.newPage()
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  return { ctx, page }
}

test('HR turns on field visits for the worker', async ({ page, loginAs }) => {
  await loginAs('admin', '/field/team?tab=staff')
  await expect(page.getByTestId('field-team-page')).toBeVisible()
  await page.getByLabel('Search people').fill(`${TAG} Rider`)
  await expect(page.locator('#fs-who option', { hasText: `${TAG} Rider` })).toHaveCount(1)
  await page.locator('#fs-who').selectOption(String(worker.id))
  await page.getByTestId('field-staff-add').click()
  await expect(page.getByText('Saved')).toBeVisible()
  const row = page.getByTestId('field-staff').locator('tr', { hasText: `${TAG} Rider` })
  await expect(row).toContainText('Not yet')
})

test('the worker punches in, agrees, visits a new customer and sends points', async ({ browser }) => {
  const errors = []
  const { ctx, page } = await phone(browser, { ...SITE, accuracy: 10 })
  page.on('pageerror', (e) => errors.push(e.message))
  await setFace(creds.email)
  await page.goto('/punch')
  await expect(page.getByTestId('punch-state')).toHaveText('You are punched out')
  await page.getByRole('button', { name: 'Punch In', exact: true }).click()
  await expect(page.getByTestId('punch-state')).toHaveText(/You are punched in/)
  // the emulated fix keeps the time it was set at: a fresh one after the punch-in
  await ctx.setGeolocation({ ...SITE, accuracy: 10 })

  await page.goto('/field')
  await expect(page.getByTestId('field-consent')).toBeVisible()
  await expect(page.getByTestId('field-pill')).toHaveCount(0)                  // nothing is taken before consent
  await page.getByTestId('field-agree').click()
  await expect(page.getByTestId('field-status')).toBeVisible()
  await expect(page.getByTestId('field-pill')).toBeVisible()
  // the app sends its first point at once
  await expect.poll(async () => (await (await admin.get(`/api/field/day?employee_id=${worker.id}`)).json()).points.length,
    { timeout: 20_000 }).toBeGreaterThanOrEqual(1)

  await ctx.setGeolocation(CUSTOMER)
  await page.reload()
  await expect(page.getByTestId('field-visit')).toBeVisible()
  await expect(page.getByTestId('field-gps')).toContainText(/\d/)
  await page.getByTestId('field-place').selectOption('new')
  await page.locator('#fv-name').fill(`${TAG} Customer`)
  await page.locator('#fv-address').fill('Madhapur, Hyderabad')
  await page.locator('#fv-note').fill('Demo of the new model')
  await page.getByTestId('field-start').click()
  await expect(page.getByTestId('field-open-visit')).toContainText(`${TAG} Customer`)
  await page.getByTestId('field-end').click()
  await expect(page.getByTestId('field-open-visit')).toHaveCount(0)
  await expect(page.getByTestId('field-today')).toContainText(`${TAG} Customer`)

  // one more trail point a minute on at the customer (the app's own timer is 2-5 minutes)
  const me = await apiAs(creds)
  const sent = await (await me.post('/api/field/points', { data: { points: [{ client_uuid: `e2e34-${Date.now()}`, lat: CUSTOMER.latitude,
    lng: CUSTOMER.longitude, accuracy: 10, captured_at: new Date(Date.now() + 60_000).toISOString() }] } })).json()
  await me.dispose()
  expect(sent.kept, JSON.stringify(sent)).toBe(1)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  expect(errors).toEqual([])
  await ctx.close()
})

test('HR sees the day map with the route and the visit', async ({ page, loginAs }) => {
  await loginAs('admin', '/field/team?tab=seen')
  await expect(page.getByTestId('field-last-seen')).toContainText(`${TAG} Rider`)
  await page.getByTestId('field-tab-day').click()
  await page.getByTestId('field-day-who').selectOption(String(worker.id))
  const km = page.getByTestId('field-day-km')
  await expect(km).toContainText('1 visits')
  const [, kmNum, pts] = (await km.innerText()).match(/([\d.]+) km · (\d+) points/)
  expect(Number(kmNum)).toBeGreaterThan(0.4)
  expect(Number(pts)).toBeGreaterThanOrEqual(2)
  await expect(page.locator('.leaflet-container')).toBeVisible()
  await expect(page.locator('.leaflet-interactive').first()).toBeAttached()     // the route / visit markers
  await expect(page.getByText(`${TAG} Customer`).first()).toBeVisible()
})

test('a new mileage line offers the day\'s GPS kilometres', async ({ browser }) => {
  const { ctx, page } = await phone(browser, CUSTOMER)
  await page.goto('/expenses')
  await page.getByTestId('exp-new-claim').click()
  await page.locator('#ec-title').fill(`${TAG} Field trip`)
  await page.getByTestId('exp-claim-create').click()
  await expect(page.getByTestId('claim-detail')).toBeVisible()
  const claimId = Number(page.url().match(/claims\/(\d+)/)[1])
  await page.getByTestId('el-add').click()
  await page.locator('#el-category').selectOption('mileage')
  const hint = page.getByTestId('el-field-km')
  await expect(hint).toContainText(/0\.[4-9]\d* km|[1-9][\d.]* km/)
  await hint.getByRole('button').click()
  await expect(page.locator('#el-km')).toHaveValue(/^(0\.[4-9]|[1-9])/)
  await page.getByTestId('claim-cancel').click()
  await page.getByTestId('claim-cancel-yes').click()
  await expect(page.getByTestId('claim-status')).toContainText('Cancelled')
  expect((await (await admin.get(`/api/expenses/claims/${claimId}`)).json()).status).toBe('cancelled')
  await ctx.close()
})
