// Phase 14 F smoke: My profile, the Directory, the Org chart and HR's Profile changes open without errors;
// a worker asks to change their address (and bank, with proof) and HR approves it through the screen.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const JPG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(200, 0x31)])
let admin, worker, creds

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  creds = { email: `pf.worker.${TAG}@company.com`, password: 'Welcome@123' }
  const r = await admin.post('/api/employees', { data: { name: `Profile Worker ${TAG}`, ...creds, role: 'employee', designation: 'Fitter' } })
  expect(r.ok(), await r.text()).toBeTruthy()
  worker = await apiAs(creds)
})

test.afterAll(async () => {
  if (worker?.user) await admin.put(`/api/employees/${worker.user.id}`, { data: { is_active: false } })
})

test('the pages open without errors', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(creds, '/my-profile')
  await expect(page.getByTestId('pf-groups')).toBeVisible()
  await expect(page.getByTestId('pf-name')).toHaveText(`Profile Worker ${TAG}`)
  await page.goto('/directory')
  await page.getByTestId('dir-q').fill(`Worker ${TAG}`)
  await expect(page.getByTestId('dir-count')).toHaveText('1 person')
  await page.goto('/org-chart')
  await expect(page.getByTestId('oc-tree')).toBeVisible()
  expect(errors).toEqual([])
})

test('a name or phone edit goes to HR, not straight in', async () => {
  const r = await worker.put(`/api/employees/${worker.user.id}`, { data: { name: 'Someone Else' } })
  expect(r.status()).toBe(422)
})

test('address and bank requests: HR approves on the screen, the worker sees them', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const a = await worker.post('/api/profile/requests', { multipart: {
    group: 'address', values: JSON.stringify({ line: `12 MG Road ${TAG}`, city: 'Pune', state: 'MH', pin: '411038' }) } })
  expect(a.status(), await a.text()).toBe(201)
  const noProof = await worker.post('/api/profile/requests', { multipart: {
    group: 'bank', values: JSON.stringify({ bank_name: 'State Bank', account: '123456789012', account_again: '123456789012', ifsc: 'SBIN0001234' }) } })
  expect(noProof.status()).toBe(422)
  const b = await worker.post('/api/profile/requests', { multipart: {
    group: 'bank', values: JSON.stringify({ bank_name: 'State Bank', account: '123456789012', account_again: '123456789012', ifsc: 'SBIN0001234' }),
    file: { name: 'cheque.jpg', mimeType: 'image/jpeg', buffer: JPG } } })
  expect(b.status(), await b.text()).toBe(201)
  const [addr, bank] = [await a.json(), await b.json()]
  expect(bank.new_values.account).toBe('••••••••9012')                   // the person sees it masked

  await loginAs('admin', '/profile-changes')
  await expect(page.getByTestId(`pc-new-${addr.id}`)).toContainText(`12 MG Road ${TAG}`)
  await page.getByTestId(`pc-approve-${addr.id}`).click()
  await expect(page.getByTestId(`pc-row-${addr.id}`)).toHaveCount(0)
  await page.getByTestId(`pc-approve-${bank.id}`).click()
  await expect(page.getByTestId(`pc-row-${bank.id}`)).toHaveCount(0)
  expect(errors).toEqual([])

  const me = await (await worker.get('/api/profile/me')).json()
  expect(me.current.address.line).toBe(`12 MG Road ${TAG}`)
  expect(me.current.bank.account).toBe('••••••••9012')
})

test('on a phone: the worker asks for a new emergency contact on the screen', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const { token } = await (await import('./fixtures.js')).apiLogin(creds)
  await page.addInitScript(([t, u]) => { localStorage.setItem('token', t); localStorage.setItem('user', JSON.stringify(u)) }, [token, worker.user])
  await page.goto('/my-profile')
  await page.getByTestId('pf-change-emergency').click()
  await page.getByTestId('pf-send-emergency').click()                    // empty: each field says what it needs
  await expect(page.locator('#pf-emergency-name-error')).toBeVisible()
  await expect(page.locator('#pf-emergency-name')).toBeFocused()
  await page.locator('#pf-emergency-name').fill('Sita Devi')
  await page.locator('#pf-emergency-relation').fill('Wife')
  await page.locator('#pf-emergency-phone').fill('+919800000001')
  await page.getByTestId('pf-send-emergency').click()
  await expect(page.getByTestId('pf-pending-emergency')).toContainText('Sita Devi')
  await page.getByTestId('pf-cancel-emergency').click()
  await expect(page.getByTestId('pf-pending-emergency')).toHaveCount(0)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
  expect(errors).toEqual([])
  await ctx.close()
})
