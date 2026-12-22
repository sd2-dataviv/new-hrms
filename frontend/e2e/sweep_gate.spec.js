// QA sweep (gate and agencies): a failed load shows the reason and Try Again (never a crash or an endless
// spinner), the agency dialog (role, focus in and back, Esc), asking before an agency in use is switched off,
// "Showing X of Y" on capped gate records, the return date's limit, the visitor's language and ID checks.
import { test, expect } from './fixtures.js'

const fail500 = { status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Boom', request_id: 'sweep-gate' }) }
const path = (re) => (url) => re.test(new URL(url).pathname)
function watch(page, method, re) {
  const seen = []
  page.on('request', (r) => { if (r.method() === method && re.test(new URL(r.url()).pathname)) seen.push(r.url()) })
  return seen
}
function noCrash(page) {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  return errors
}

test('agencies: the list failing shows the reason and Try Again, not "No Agencies Yet"', async ({ page, loginAs }) => {
  const errors = noCrash(page)
  let fail = true
  await page.route(path(/^\/api\/agencies$/), (route) => (fail && route.request().method() === 'GET' ? route.fulfill(fail500) : route.continue()))
  await loginAs('admin', '/agencies')
  await expect(page.getByTestId('agencies-error')).toBeVisible()
  await expect(page.getByText('No Agencies Yet')).toHaveCount(0)
  fail = false
  await page.getByTestId('agencies-error').getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByTestId('agencies-error')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('agencies: a month summary that fails, or a month before 2020, never crashes the page', async ({ page, loginAs }) => {
  const errors = noCrash(page)
  await page.route(path(/^\/api\/agencies$/), (route) => route.fulfill({ status: 200, contentType: 'application/json',
    body: JSON.stringify([{ id: 990001, name: 'Sweep Staffing', is_active: true, staff: 0, open_orders: 0 }]) }))
  await page.route(path(/^\/api\/agencies\/990001\/summary$/), (route) => route.fulfill(fail500))
  await loginAs('admin', '/agencies')
  await page.getByRole('button', { name: 'Month Summary' }).click()
  await expect(page.getByTestId('agency-summary-error')).toBeVisible()
  await expect(page.getByTestId('agency-summary-error').getByRole('button', { name: 'Try again' })).toBeVisible()
  const asks = watch(page, 'GET', /\/api\/agencies\/990001\/summary$/)
  await page.getByTestId('agency-month').fill('2019-12')
  await expect(page.locator('#ag-month')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#ag-month-error')).toContainText('Jan 2020')
  await expect(page.getByTestId('agency-summary')).toBeVisible()
  expect(asks).toEqual([])
  expect(errors).toEqual([])
})

test('agencies: the dialog is a dialog; focus goes in and comes back; Esc closes it from anywhere', async ({ page, loginAs }) => {
  await loginAs('admin', '/agencies')
  const open = page.getByRole('button', { name: 'New Agency' }).first()
  await open.click()
  const dialog = page.getByRole('dialog', { name: 'New Agency' })
  await expect(dialog).toHaveAttribute('aria-modal', 'true')
  await expect(page.locator('#ag-name')).toBeFocused()
  await page.evaluate(() => document.activeElement?.blur())
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('agency-modal')).toHaveCount(0)
  await expect(open).toBeFocused()
})

test('agencies: switching off an agency with staff or open work orders asks first', async ({ page, loginAs }) => {
  const row = { id: 990002, name: 'Busy Labour', is_active: true, staff: 3, open_orders: 1, contact_person: null, email: null,
    phone: null, gstin: null, default_shift_id: null, notes: null, licence_no: null, licence_expiry: null, service_charge_pct: null }
  await page.route(path(/^\/api\/agencies$/), (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([row]) }))
  const puts = watch(page, 'PUT', /\/api\/agencies\/990002$/)
  await loginAs('admin', '/agencies')
  await page.getByRole('button', { name: 'Edit Busy Labour' }).click()
  await page.getByTestId('agency-modal').getByLabel('Active').uncheck()
  await page.getByTestId('agency-modal').getByRole('button', { name: 'Save', exact: true }).click()
  const ask = page.getByTestId('confirm-dialog')
  await expect(ask).toContainText('3 active staff')
  await expect(ask).toContainText('1 open work order')
  await page.getByTestId('confirm-dialog-cancel').click()
  await expect(ask).toBeHidden()
  expect(puts).toEqual([])
  await expect(page.getByTestId('agency-modal')).toBeVisible()
})

test('gate desk: a failed desk shows the reason and Try Again, not a spinner for ever', async ({ page, loginAs }) => {
  const errors = noCrash(page)
  await page.route(path(/^\/api\/gate\/desk$/), (route) => route.fulfill(fail500))
  await loginAs('admin', '/gate/desk')
  await expect(page.getByTestId('gate-desk-error')).toBeVisible({ timeout: 20_000 })
  expect(errors).toEqual([])
})

test('gate records: a capped list says how many there are; a failed month report says so', async ({ page, loginAs }) => {
  const errors = noCrash(page)
  const pass = { id: 990003, employee: { id: 1, name: 'Sweep Person' }, kind: 'personal', day: '2026-12-02', out_time: '12:00',
    back_time: '13:00', status: 'back', minutes: 60, over_allowance: false }
  await page.route(path(/^\/api\/gate\/records$/), (route) => route.fulfill({ status: 200, contentType: 'application/json',
    headers: { 'X-Total-Count': '5000' }, body: JSON.stringify([pass]) }))
  await page.route(path(/^\/api\/gate\/report$/), (route) => route.fulfill(fail500))
  await loginAs('admin', '/gate?tab=records')
  await expect(page.getByTestId('gate-records-capped')).toContainText('Showing the newest 1 of 5,000')
  await expect(page.getByTestId('gate-report-error')).toBeVisible()
  await expect(page.getByText('No gate passes used this month.')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('material pass: the return date stops a year ahead', async ({ page, loginAs }) => {
  await loginAs('alice', '/gate?tab=material')
  const back = page.getByTestId('gate-m-back')
  const max = await back.getAttribute('max')
  const min = await back.getAttribute('min')
  expect(max).toBeTruthy()
  const days = (new Date(max) - new Date(min)) / 86_400_000
  expect(days).toBe(366)
})

test('invite: the visitor\'s language; only the host\'s own sites', async ({ page, loginAs }) => {
  const posts = []
  await page.route(path(/^\/api\/gate\/visitors\/invite$/), async (route) => {
    posts.push(route.request().postDataJSON())
    await route.fulfill({ status: 201, contentType: 'application/json', body: JSON.stringify({ id: 990004, name: 'Lang Guest', code: '123456', status: 'expected' }) })
  })
  await loginAs('alice', '/gate?tab=visitors')
  const me = await page.evaluate(async () => {
    const r = await fetch('/api/gate/me', { headers: { Authorization: `Bearer ${localStorage.getItem('token')}` } })
    return r.json()
  })
  const own = new Set([me.site?.id, ...me.desk_sites.map((s) => s.id)].filter(Boolean))
  const options = await page.getByTestId('gate-invite-site').locator('option').evaluateAll((els) => els.map((e) => Number(e.value)))
  expect(options.every((id) => own.has(id))).toBe(true)
  await page.getByTestId('gate-invite-name').fill('Lang Guest')
  await page.getByTestId('gate-invite-purpose').fill('Supplier meeting')
  await page.getByTestId('gate-invite-language').selectOption('hi')
  await page.getByTestId('gate-invite-send').click()
  await expect.poll(() => posts.length).toBe(1)
  expect(posts[0].language).toBe('hi')
})

test('gate desk: an ID with under 4 letters or digits, or a phone with letters, is said under the field', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/gate\/visitors$/)
  await loginAs('admin', '/gate/desk')
  await page.getByTestId('gate-reg-name').fill('Short Id')
  await page.getByTestId('gate-host-search').fill('Car')
  await page.getByTestId('gate-host-list').locator('button').first().click()
  await page.getByTestId('gate-reg-id_last4').fill('ab')
  await page.getByTestId('gate-reg-phone').fill('call 9820000')
  await page.getByTestId('gate-reg-send').click()
  await expect(page.locator('#gd-id_last4-error')).toContainText('last 4 letters or digits')
  await expect(page.locator('#gd-phone-error')).toContainText('7 to 15 digits')
  expect(posts).toEqual([])
})
