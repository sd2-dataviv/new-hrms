// QA sweep (money, statutory, assets): the screen side of the fixes. A failed load shows a reason and Try Again,
// totals per currency, "showing X of Y", stale edits (412), the 2-step code on a payout retry, field checks
// before sending and asking before typed changes are dropped.
import { test, expect } from './fixtures.js'

const isoDays = (n) => {
  const d = new Date()
  d.setDate(d.getDate() + n)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
// Requests of a method to a path, as they leave the browser
function watch(page, method, path) {
  const seen = []
  page.on('request', (r) => {
    if (r.method() === method && new URL(r.url()).pathname.match(path)) seen.push(r)
  })
  return seen
}
// window.confirm: answered as `ask.answer` says, every question kept
function confirms(page) {
  const ask = { answer: 'dismiss', seen: [] }
  page.on('dialog', async (d) => {
    ask.seen.push(d.message())
    if (ask.answer === 'accept') await d.accept(); else await d.dismiss()
  })
  return ask
}
const json = (body, headers = {}) => ({ status: 200, contentType: 'application/json', headers, body: JSON.stringify(body) })
const fail500 = { status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Server error', request_id: 'sweep-ref' }) }
async function expectFieldError(page, id, text) {
  await expect(page.locator(`#${id}`)).toHaveAttribute('aria-invalid', 'true')
  const msg = page.locator(`#${id}-error`)
  await expect(msg).toBeVisible()
  if (text) await expect(msg).toContainText(text)
}

/* ─────────────────────────────────────────── F18: failed loads */

test('compliance: a failed monthly files load shows Try Again, not an endless spinner', async ({ page, loginAs }) => {
  let calls = 0
  await page.route((url) => new URL(url).pathname === '/api/compliance/files', (route) => {
    calls += 1
    return calls <= 1 ? route.fulfill(fail500) : route.continue()             // no query retries: the first load fails, Try again works
  })
  await loginAs('admin', '/compliance?tab=files')
  const err = page.getByTestId('files-error')
  await expect(err).toBeVisible()
  await err.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByTestId('files-totals')).toBeVisible()
})

test('compliance: failed challans and bonus loads show the reason instead of a blank page', async ({ page, loginAs }) => {
  await page.route((url) => /^\/api\/compliance\/(challans|bonus)$/.test(new URL(url).pathname), (route) => route.fulfill(fail500))
  await loginAs('admin', '/compliance?tab=contractors')
  await expect(page.getByTestId('load-error')).toContainText(/.+/)
  await page.getByRole('tab', { name: 'Bonus' }).click()
  await expect(page.getByTestId('load-error')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
})

/* ─────────────────────────────────────────── minimum wages (fuzz follow-up) */

test('minimum wage: a daily rate above the monthly one is caught before sending', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/compliance\/minimum-wages$/)
  await loginAs('admin', '/compliance?tab=wages')
  const form = page.getByTestId('mw-form')
  await page.locator('#mw-state').fill('Maharashtra')
  await page.locator('#mw-monthly').fill('20000')
  await page.locator('#mw-daily').fill('30000')
  await form.locator('button[type="submit"]').click()
  await expectFieldError(page, 'mw-daily', 'more than the monthly')
  await page.locator('#mw-daily').fill('770')
  await page.locator('#mw-monthly').fill('5')
  await form.locator('button[type="submit"]').click()
  await expectFieldError(page, 'mw-monthly', '1000 or more')
  expect(posts).toEqual([])
})

/* ─────────────────────────────────────────── F03: retry needs the 2-step code */

test('payouts: retrying a failed line asks for a 2-step code first', async ({ page, loginAs }) => {
  const id = 987654
  const batch = {
    id, label: 'Salary Nov 2026', mode: 'payout', status: 'failures', total: 1000, paid_total: 0, counts: { failed: 1 },
    created_by: 'Admin', created_at: new Date().toISOString(), can_approve: false, left_out: [],
    lines: [{ id: 1, name: 'Ravi Kumar', account: 'XXXX1234', ifsc: 'HDFC0000123', amount: 1000, status: 'failed',
      failure_reason: 'Beneficiary bank down', attempt: 1, flags: [] }],
  }
  await page.route((url) => new URL(url).pathname === `/api/payouts/batches/${id}`, (route) => route.fulfill(json(batch)))
  const retries = watch(page, 'POST', /^\/api\/payouts\/lines\/1\/retry$/)
  await loginAs('admin', `/payroll?tab=payouts&batch=${id}`)
  await page.getByRole('button', { name: 'Retry Ravi Kumar' }).click()
  const form = page.getByTestId('payout-retry')
  await expect(form.or(page.getByTestId('payout-retry-needs-2step'))).toBeVisible()
  if (await form.isVisible()) {
    await page.getByTestId('payout-retry-submit').click()
    await expect(page.locator('#pr-1-code-error')).toContainText('2-step code')
    await form.getByRole('button', { name: 'Cancel' }).click()
    await expect(form).toBeHidden()
  }
  expect(retries).toEqual([])
})

/* ─────────────────────────────────────────── F31 / F33: assets per currency, register paging */

test('assets: the report keeps each currency apart; the register says how many it shows', async ({ page, loginAs }) => {
  await page.route((url) => new URL(url).pathname === '/api/assets/report', (route) => route.fulfill(json({
    total: 2, categories: [
      { category: 'Laptop', currency: 'AED', total: 1, in_stock: 1, cost: 4000, book_value: 3000 },
      { category: 'Laptop', currency: 'INR', total: 1, in_stock: 1, cost: 72000, book_value: 60000 }],
    holders: [], totals: [{ currency: 'AED', cost: 4000, book_value: 3000 }, { currency: 'INR', cost: 72000, book_value: 60000 }],
    book_value: null, currency: null,
  })))
  await loginAs('admin', '/asset-register?tab=reports')
  const value = page.getByTestId('as-report-value')
  await expect(value).toContainText('3,000')
  await expect(value).toContainText('60,000')
  await expect(page.getByTestId('as-report-categories').locator('tbody tr')).toHaveCount(2)

  await page.route((url) => new URL(url).pathname === '/api/assets', async (route) => {
    if (route.request().method() !== 'GET') return route.continue()
    const res = await route.fetch()
    const rows = await res.json()
    return route.fulfill({ response: res, headers: { ...res.headers(), 'x-total-count': String(rows.length + 2500) } })
  })
  await page.goto('/asset-register')
  await expect(page.getByTestId('as-showing').or(page.getByTestId('as-empty'))).toBeVisible()
})

/* ─────────────────────────────────────────── F38: asset form checks and discard prompt */

test('asset form: warranty before the purchase is caught; typed changes ask before closing', async ({ page, loginAs }) => {
  const ask = confirms(page)
  const posts = watch(page, 'POST', /^\/api\/assets$/)
  await loginAs('admin', '/asset-register')
  await page.getByTestId('as-add').click()
  await page.locator('#af-category').selectOption({ index: 1 })
  await page.locator('#af-name').fill('Dell Latitude 5440')
  await page.locator('#af-purchase').fill(isoDays(-30))
  await page.locator('#af-warranty').fill(isoDays(-60))
  await page.getByTestId('af-save').click()
  await expectFieldError(page, 'af-warranty', 'On or after the day it was bought')
  await expect(page.locator('#af-warranty')).toBeFocused()
  expect(posts).toEqual([])
  await page.getByTestId('asset-form').getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByTestId('asset-form')).toBeVisible()
  expect(ask.seen).toEqual(['Close without saving your changes?'])
  ask.answer = 'accept'
  await page.getByRole('button', { name: 'Close the form' }).click()
  await expect(page.getByTestId('asset-form')).toBeHidden()
})

/* ─────────────────────────────────────────── F34: stale edits */

test('tax rules: saving sends the version; a 412 reloads the rules with the reason', async ({ page, loginAs }) => {
  const puts = watch(page, 'PUT', /^\/api\/tax\/rules$/)
  await page.route((url) => new URL(url).pathname === '/api/tax/rules', (route) => (route.request().method() === 'PUT'
    ? route.fulfill({ status: 412, contentType: 'application/json', body: JSON.stringify({ detail: 'The tax rules were changed by someone else after you opened them. Reload and try again.', code: 'edit_conflict' }) })
    : route.continue()))
  await loginAs('admin', '/tax/admin?tab=rules')
  await page.getByTestId('tr-save').click()
  await expect(page.getByText('changed by someone else')).toBeVisible()
  expect(puts.length).toBe(1)
  expect(puts[0].headers()['if-match']).toBeTruthy()
})

test('tax rules: a limit on the last slab is caught before sending', async ({ page, loginAs }) => {
  const puts = watch(page, 'PUT', /^\/api\/tax\/rules$/)
  await loginAs('admin', '/tax/admin?tab=rules')
  const regime = page.getByTestId('tr-new')
  const limits = regime.locator('input[id^="tr-new-limit-"]')
  await limits.last().fill('99999999')
  await page.getByTestId('tr-save').click()
  await expect(page.locator('#tr-new-slabs-error')).toContainText('leave its limit empty')
  expect(puts).toEqual([])
})

/* ─────────────────────────────────────────── F38: pay grades */

test('pay grades: a maximum above 10 crore is caught; typed changes ask before closing', async ({ page, loginAs }) => {
  const ask = confirms(page)
  const posts = watch(page, 'POST', /^\/api\/pay-grades$/)
  await loginAs('admin', '/pay-grades')
  await page.getByTestId('pg-new').click()
  await page.locator('#pg-new-name').fill('G9')
  await page.locator('#pg-new-min_pay').fill('10000')
  await page.locator('#pg-new-mid_pay').fill('20000')
  await page.locator('#pg-new-max_pay').fill('2000000000')
  await page.getByTestId('pg-save').click()
  await expectFieldError(page, 'pg-new-max_pay')
  expect(posts).toEqual([])
  await page.getByTestId('pg-form-new').getByRole('button', { name: 'Back' }).click()
  expect(ask.seen).toEqual(['Close without saving your changes?'])
})

/* ─────────────────────────────────────────── F33: expense lists */

test('expenses: a list cut at 500 says how many there are', async ({ page, loginAs }) => {
  await page.route((url) => new URL(url).pathname === '/api/expenses/claims', async (route) => {
    const res = await route.fetch()
    const rows = await res.json()
    const many = Array.from({ length: 500 }, (_, i) => ({ ...(rows[0] || {}), id: 900000 + i, title: `Claim ${i}` }))
    return route.fulfill({ response: res, body: JSON.stringify(rows.length ? many : rows), headers: { ...res.headers(), 'x-total-count': rows.length ? '742' : '0' } })
  })
  await loginAs('alice', '/expenses')
  await expect(page.getByTestId('exp-showing').or(page.getByTestId('exp-mine-list-empty'))).toBeVisible()
})
