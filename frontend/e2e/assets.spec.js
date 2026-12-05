// Phase 14 C: HR adds a laptop with a serial to the register (the same serial again is refused), hands it
// over to a worker, the worker confirms "I have received it" on a phone, HR takes it back as damaged (a note
// is needed) and sends it to repair. The QR labels come back as a PDF.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const SERIAL = `SN-E2E-${TAG}`
let admin, worker, assetId

test.describe.configure({ mode: 'serial' })

async function person(role, extra = {}) {
  const email = `as.${role}.${TAG}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `As ${role} ${TAG}`, email, password: 'Welcome@123', role,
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
  worker = await person('employee')
})

test.afterAll(async () => {
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })   // the asset can stay
  await admin.dispose()
})

async function fillLaptop(page) {
  await page.locator('#af-category').selectOption({ label: 'Laptop' })
  await page.locator('#af-name').fill(`E2E Latitude ${TAG}`)
  await page.locator('#af-serial').fill(SERIAL)
  await page.locator('#af-purchase').fill(dayFrom(-200))
  await page.locator('#af-cost').fill('60000')
}

test('HR adds a laptop with a serial; the same serial again is refused', async ({ page, loginAs }) => {
  await loginAs('admin', '/asset-register')
  await expect(page.getByTestId('assets-page')).toBeVisible()
  await page.getByTestId('as-add').click()
  await page.getByTestId('af-save').click()                                // nothing chosen: inline errors
  await expect(page.locator('#af-category')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#af-category')).toBeFocused()
  await fillLaptop(page)
  await page.getByTestId('af-save').click()
  await expect(page.getByTestId('as-added')).toBeVisible()
  await expect(page.getByTestId('as-added')).toContainText('LAP-')
  assetId = Number((await page.getByTestId('as-added-link').getAttribute('href')).match(/asset-register\/(\d+)/)[1])

  await page.getByTestId('as-add').click()
  await fillLaptop(page)
  await page.getByTestId('af-save').click()
  await expect(page.locator('#af-serial')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#af-serial-error')).toContainText(new RegExp(`serial ${SERIAL}`))
  await expect(page.locator('#af-serial')).toBeFocused()

  await page.locator('#as-search').fill(SERIAL)
  await expect(page.getByTestId(`as-row-${assetId}`)).toBeVisible()
  await expect(page.getByTestId(`as-status-${assetId}`)).toContainText('In stock')
  await expect(page.getByTestId('as-list').locator('li')).toHaveCount(1)
})

test('HR hands it over to the worker', async ({ page, loginAs }) => {
  await loginAs('admin', `/asset-register/${assetId}`)
  await expect(page.getByTestId('asset-status')).toContainText('In stock')
  await expect(page.getByTestId('asset-book-value')).toBeVisible()
  await page.getByTestId('asset-assign').click()
  await page.getByTestId('aa-save').click()                                // no one chosen
  await expect(page.locator('#aa-person')).toHaveAttribute('aria-invalid', 'true')
  await page.locator('#aa-person-search').fill(TAG)
  await page.locator('#aa-person').selectOption(String(worker.id))
  await page.locator('#aa-note').fill('With charger and bag')
  await page.getByTestId('aa-save').click()
  await expect(page.getByTestId('asset-status')).toContainText('Assigned')
  await expect(page.getByTestId('asset-history')).toContainText('Handed over')
})

test('the worker confirms "I have received it" on a phone', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  await signIn(page, worker.creds, '/my-assets')
  await expect(page.getByTestId('myassets-page')).toBeVisible()
  await expect(page.getByTestId(`myasset-${assetId}`)).toContainText(SERIAL)
  await expect(page.getByTestId('myassets-waiting')).toBeVisible()
  await page.getByTestId(`myasset-ack-${assetId}`).click()
  await expect(page.getByTestId(`myasset-acked-${assetId}`)).toBeVisible()
  await expect(page.getByTestId(`myasset-ack-${assetId}`)).toHaveCount(0)
  // "Report it lost" needs a note (opened and cancelled: nothing is sent)
  await page.getByTestId(`myasset-lost-${assetId}`).click()
  await page.getByTestId(`myasset-lost-yes-${assetId}`).click()
  await expect(page.locator(`#ma-lost-note-${assetId}`)).toHaveAttribute('aria-invalid', 'true')
  await page.getByRole('button', { name: 'Cancel' }).click()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  await ctx.close()
})

test('HR takes it back as damaged (a note is needed) and sends it to repair', async ({ page, loginAs }) => {
  await loginAs('admin', `/asset-register/${assetId}`)
  await expect(page.getByTestId('asset-status')).toContainText('Assigned')
  await page.getByTestId('asset-return').click()
  await page.locator('#ar-condition').selectOption('damaged')
  await page.getByTestId('ar-save').click()
  await expect(page.locator('#ar-note')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#ar-note')).toBeFocused()
  await page.locator('#ar-note').fill('Screen cracked at the hinge')
  await page.locator('#ar-to').selectOption('repair')
  await page.getByTestId('ar-save').click()
  await expect(page.getByTestId('asset-status')).toContainText('In repair')
  await expect(page.getByTestId('asset-history')).toContainText('Screen cracked at the hinge')
  await expect(page.getByTestId('asset-repair-back')).toBeVisible()
  await expect(page.getByTestId('asset-label')).toBeVisible()
})

test('the QR labels come back as a PDF', async () => {
  const r = await admin.get(`/api/assets/labels.pdf?ids=${assetId}`)
  expect(r.status(), await r.text()).toBe(200)
  expect(r.headers()['content-type']).toContain('application/pdf')
  expect((await r.body()).subarray(0, 4).toString()).toBe('%PDF')
})
