// §76: Supplies. The root switches the opt-in module on; HR adds a store, a storekeeper and a buyer; an employee asks
// for more than the store has (on a phone); the manager approves from the Inbox; the storekeeper issues in part (the
// rest back-ordered) and the app suggests an order; the buyer approves it within the department's budget; the
// storekeeper receives it and issues the back-order; a count above the limit waits for the buyer; Arabic and axe.
// Own people, store and item; the module is switched off again after.
import AxeBuilder from '@axe-core/playwright'
import { test, expect, apiAs, apiLogin, rootApi, rootOff, canBeRoot, ensureDepartment, waitForModuleCache } from './fixtures.js'
import supplies from '../src/i18n/messages/supplies.js'

const TAG = `E2E76 ${Math.random().toString(36).slice(2, 7)}`
const EN = supplies.en
const MONTH = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }).slice(0, 7)
let admin, root, company, offBefore, site, dept, store, item, mona, eva, sam, bina, requestId, orderId

test.describe.configure({ mode: 'serial' })
test.skip(!canBeRoot(), 'needs a stack where the suite can act as the system root')

async function person(name, extra = {}) {
  const email = `e2e76.${name.toLowerCase()}.${Date.now() % 1e8}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `${TAG} ${name}`, email, password: 'Welcome@123', role: 'employee',
    designation: 'Staff', monthly_salary: 20000, location_id: site.id, department_id: dept.id, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  return { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
}

async function signedIn(browser, who, path, { phone = false } = {}) {
  const ctx = await browser.newContext(phone ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } : { viewport: { width: 1280, height: 860 } })
  const page = await ctx.newPage()
  const s = await apiLogin(who.creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
  return { ctx, page }
}

async function axe(page) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([])
}

test.beforeAll(async () => {
  root = await rootApi()
  const list = await (await root.get('/api/system/companies')).json()
  company = list.find((c) => c.is_default) || list[0]
  offBefore = company.modules_off
  const on = await root.put(`/api/system/companies/${company.id}`, { data: { modules_off: offBefore.filter((m) => m !== 'supplies') } })
  expect(on.status(), await on.text()).toBe(200)
  await waitForModuleCache()
  admin = await apiAs('admin')
  await ensureDepartment(admin, `${TAG} Admin`)
  const setup = await (await admin.get('/api/supplies/setup')).json()
  site = setup.sites.find((s) => s.entity_id === company.id) || setup.sites[0]
  dept = setup.departments.find((d) => d.name === `${TAG} Admin`)
  const s = await admin.post('/api/supplies/setup/stores', { data: { location_id: site.id, name: `${TAG} Store`, department_id: dept.id, is_default: true } })
  expect(s.status(), await s.text()).toBe(201)
  store = await s.json()
  mona = await person('Mona', { role: 'manager' })
  eva = await person('Eva', { reporting_manager_id: mona.id })
  sam = await person('Sam')
  bina = await person('Bina')
  for (const body of [{ employee_id: sam.id, role: 'storekeeper', store_id: store.id }, { employee_id: bina.id, role: 'buyer', entity_id: company.id }]) {
    const g = await admin.post('/api/supplies/setup/staff', { data: body })
    expect(g.status(), await g.text()).toBe(201)
  }
  const sup = await (await admin.post('/api/supplies/suppliers', { data: { entity_id: company.id, name: `${TAG} Paper Mart`, lead_time_days: 5 } })).json()
  const it = await admin.post('/api/supplies/items', { data: { entity_id: company.id, code: `P${Date.now() % 1e7}`, name: `${TAG} Pen`, unit: 'piece', pack_size: 10, price: 12, supplier_id: sup.id } })
  expect(it.status(), await it.text()).toBe(201)
  item = await it.json()
  const st = await admin.put(`/api/supplies/setup/settings/${company.id}`, { data: { adjust_limit: 10 } })
  expect(st.status(), await st.text()).toBe(200)
})

test.afterAll(async () => {
  if (company) await root.put(`/api/system/companies/${company.id}`, { data: { modules_off: offBefore } })
  for (const p of [eva, mona, sam, bina]) if (p) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
  await admin?.dispose()
  await root?.dispose()
  rootOff()
})

test('the storekeeper counts the opening stock and sets a reorder point', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser, sam, '/supplies/desk?tab=counts')
  await expect(page.getByRole('heading', { name: 'Supplies Desk' })).toBeVisible()
  await page.getByTestId(`sup-count-${item.id}`).fill('3')
  await page.getByTestId('sup-count-save').click()
  await expect(page.getByTestId(`sup-count-reason-${item.id}`)).toBeVisible()        // a difference needs a reason
  await page.getByTestId(`sup-count-reason-${item.id}`).fill('Opening count')
  await page.getByTestId('sup-count-save').click()
  await expect(page.getByText('Count saved: 0 posted, 1 waiting')).toBeVisible()      // 3 x 12 = 36, above the limit of 10
  const buyer = await apiAs(bina.creds)
  const sid = (await (await buyer.get('/api/supplies/adjustments?status=waiting')).json()).find((a) => a.item_id === item.id).id
  await buyer.dispose()
  await ctx.close()
  const b = await signedIn(browser, bina, '/supplies/desk?tab=counts')
  await b.page.getByTestId(`sup-adj-approve-${sid}`).click()
  await b.page.getByTestId('sup-adj-decide-save').click()
  await expect(b.page.getByText('Approved and posted')).toBeVisible()
  await b.page.getByTestId('sup-tab-stock').click()
  await expect(b.page.getByTestId(`sup-stock-${item.id}`)).toContainText('3')
  await b.page.getByTestId(`sup-levels-${item.id}`).click()
  await b.page.getByTestId('sup-levels-reorder_point').fill('5')
  await b.page.getByTestId('sup-levels-save').click()
  await expect(b.page.getByTestId(`sup-stock-state-${item.id}`)).toHaveText('Below Reorder Point')
  await axe(b.page)
  await b.ctx.close()
})

test('an employee asks for more than the store has, on a phone', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser, eva, '/supplies', { phone: true })
  await expect(page.getByRole('heading', { name: EN['supplies.title'] })).toBeVisible()
  await expect(page.getByTestId(`supplies-avail-${item.id}`)).toHaveText(EN['supplies.in_stock'])
  await page.getByTestId(`supplies-add-${item.id}`).click()
  await page.getByTestId(`supplies-qty-${item.id}`).fill('5')
  await page.getByTestId('supplies-send').click()
  await expect(page.getByText(EN['supplies.sent'])).toBeVisible()
  const mine = page.getByTestId('supplies-mine').locator('li[data-testid^="supplies-request-"]').first()
  requestId = Number((await mine.getAttribute('data-testid')).split('-').pop())
  await expect(page.getByTestId(`supplies-status-${requestId}`)).toHaveText(EN['supplies.status.submitted'])
  const width = await page.evaluate(() => document.documentElement.scrollWidth)
  expect(width).toBeLessThanOrEqual(390)
  await axe(page)
  await ctx.close()
})

test('the manager approves it from the Inbox', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser, mona, '/inbox')
  const row = page.getByTestId(`inbox-supplies_request-${requestId}`)
  await expect(row).toContainText('Supplies')
  await row.getByRole('button', { name: /^Approve/ }).click()
  await expect(row).toHaveCount(0)
  await ctx.close()
})

test('the storekeeper issues what is there; the rest is back-ordered and an order is suggested', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser, sam, '/supplies/desk?tab=issue')
  const card = page.getByTestId(`sup-issue-${requestId}`)
  await expect(card).toContainText('Ready to Issue')
  const line = card.locator('input[type="number"]').first()
  await expect(line).toHaveValue('3')                                                  // what is on hand
  await card.getByRole('button', { name: 'Issue' }).click()
  await expect(page.getByText('Issued in part: the rest is back-ordered')).toBeVisible()
  await expect(card).toContainText('Back-Ordered')
  await page.getByTestId('sup-tab-orders').click()
  await page.getByTestId('sup-orders-f-suggested').click()
  const row = page.locator('[data-testid^="sup-order-"]').filter({ hasText: `${TAG} Store` }).first()
  await expect(row).toContainText('Suggested by the app')
  orderId = Number((await row.getAttribute('data-testid')).split('-').pop())
  await ctx.close()
  const e = await signedIn(browser, eva, `/supplies?tab=mine&request=${requestId}`)
  await expect(e.page.getByTestId(`supplies-status-${requestId}`)).toHaveText(EN['supplies.status.partly_issued'])
  await expect(e.page.getByTestId(`supplies-request-${requestId}`)).toContainText(EN['supplies.line.back_ordered'])
  await e.ctx.close()
})

test('the buyer approves the order only within the budget and gets the purchase order', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser, bina, `/supplies/desk?tab=orders&order=${orderId}`)
  const panel = page.getByTestId('sup-order')
  await expect(panel.getByTestId('sup-o-budget')).toContainText('No budget')
  await panel.getByTestId('sup-o-approve').click()
  await expect(page.getByText(/No budget for/)).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByTestId('sup-tab-budgets').click()
  await page.getByTestId(`sup-b-${dept.id}-${MONTH}`).click()
  await page.getByTestId('sup-budget-amount').fill('1000')
  await page.getByTestId('sup-budget-save').click()
  await expect(page.getByText('Budget saved')).toBeVisible()
  await page.goto(`/supplies/desk?tab=orders&order=${orderId}`)
  await panel.getByTestId('sup-o-approve').click()
  await expect(panel.getByTestId('sup-order-status')).toHaveText('Approved')
  await expect(page.getByRole('heading', { name: /Purchase Order PO-\d{4}-\d{4}/ })).toBeVisible()
  const pdf = page.waitForEvent('download')
  await panel.getByTestId('sup-o-pdf').click()
  expect((await pdf).suggestedFilename()).toMatch(/^PO-\d{4}-\d{4}\.pdf$/)
  await axe(page)
  await ctx.close()
})

test('the storekeeper receives the order and issues the back-order', async ({ browser }) => {
  const { ctx, page } = await signedIn(browser, sam, '/supplies/desk?tab=receive')
  const card = page.getByTestId(`sup-receive-${orderId}`)
  await card.locator('input[type="number"]').first().fill('10')
  await card.getByTestId(`sup-receive-btn-${orderId}`).click()
  await expect(page.getByText('Received in full')).toBeVisible()
  await page.getByTestId('sup-tab-issue').click()
  const issue = page.getByTestId(`sup-issue-${requestId}`)
  await expect(issue.locator('input[type="number"]').first()).toHaveValue('2')
  await issue.getByRole('button', { name: 'Issue' }).click()
  await expect(page.getByText('Issued', { exact: true })).toBeVisible()
  await expect(issue).toHaveCount(0)
  await ctx.close()
  const e = await signedIn(browser, eva, `/supplies?tab=mine&request=${requestId}`)
  await expect(e.page.getByTestId(`supplies-status-${requestId}`)).toHaveText(EN['supplies.status.issued'])
  await e.ctx.close()
})

test('HR sees the setup; the employee page in Arabic is right to left', async ({ browser, page, loginAs }) => {
  await loginAs('admin', '/supplies/setup')
  await expect(page.getByTestId('sup-stores')).toContainText(`${TAG} Store`)
  await page.getByTestId('sup-setup-tab-staff').click()
  await expect(page.getByTestId('sup-staff')).toContainText(`${TAG} Bina`)
  await axe(page)
  await admin.put(`/api/employees/${eva.id}`, { data: { language: 'ar' } })
  const { ctx, page: ar } = await signedIn(browser, eva, '/supplies?tab=mine', { phone: true })
  await expect(ar.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(ar.getByRole('heading', { name: supplies.ar['supplies.title'] })).toBeVisible()
  await axe(ar)
  await ctx.close()
})
