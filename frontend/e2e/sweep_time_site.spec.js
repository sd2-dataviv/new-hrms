// 2026-12-08 QA sweep, time and site: the screen fixes. Load errors with Try again, confirms before removing,
// field errors under the field, the roster on keyboard, the reopen reason, the canteen checks, a safe Camera Log CSV.
import fs from 'node:fs'
import { test, expect, apiAs } from './fixtures.js'

const RED = 'rgb(239, 68, 68)'
const sfx = () => Date.now().toString(36).slice(-5) + Math.random().toString(36).slice(2, 4)

async function expectFieldError(page, id, text) {
  const input = page.locator(`#${id}`)
  await expect(input).toHaveAttribute('aria-invalid', 'true')
  const msg = page.locator(`#${id}-error`)
  await expect(msg).toBeVisible()
  if (text) await expect(msg).toContainText(text)
  await expect.poll(() => input.evaluate((el) => getComputedStyle(el).borderTopColor)).toBe(RED)
}
function watch(page, method, path) {
  const seen = []
  page.on('request', (r) => {
    if (r.method() === method && new URL(r.url()).pathname.match(path)) seen.push(r.url())
  })
  return seen
}
function confirms(page) {
  const ask = { answer: 'dismiss', seen: [] }
  page.on('dialog', async (d) => {
    ask.seen.push(d.message())
    if (ask.answer === 'accept') await d.accept(); else await d.dismiss()
  })
  return ask
}
const isoDays = (n) => {
  const d = new Date()
  d.setDate(d.getDate() + n)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const json = (body, status = 200) => ({ status, contentType: 'application/json', body: JSON.stringify(body) })
async function mockGet(page, path, reply) {
  await page.route((url) => new URL(url).pathname === path, (route) =>
    (route.request().method() === 'GET' ? route.fulfill(reply) : route.continue()))
}

test('shifts: a failed list shows the error and Try again, not an empty state', async ({ page, loginAs }) => {
  await mockGet(page, '/api/shifts', json({ detail: 'Database is down' }, 500))
  await loginAs('admin', '/shifts')
  const box = page.getByTestId('shifts-load-error')
  await expect(box).toBeVisible()
  await expect(box.getByRole('button', { name: 'Try again' })).toBeVisible()
  await expect(page.getByText('No Shifts Yet')).toHaveCount(0)
})

test('new shift: overtime after below the half-day threshold is a field error, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/shifts$/)
  await loginAs('admin', '/shifts')
  await page.getByRole('button', { name: 'New Shift' }).first().click()
  const dlg = page.getByRole('dialog', { name: 'New Shift' })
  await expect(page.locator('#sf-name')).toBeFocused()                  // focus moves into the dialog
  await page.locator('#sf-name').fill(`Sweep ${sfx()}`)
  await page.locator('#sf-overtime_after_minutes').fill('60')
  await dlg.getByRole('button', { name: 'Create Shift' }).click()
  await expectFieldError(page, 'sf-overtime_after_minutes', 'at least the half-day threshold')
  expect(posts).toEqual([])
})

test('roster: From starts today, the search goes to the server, cell controls show on keyboard focus', async ({ page, loginAs }) => {
  const gets = watch(page, 'GET', /^\/api\/shifts\/roster$/)
  await loginAs('admin', '/shifts')
  await page.getByRole('tab', { name: 'Roster' }).click()
  await expect(page.locator('#ro-from')).toHaveValue(isoDays(0))
  const control = page.getByRole('button', { name: /^Make \d{4}-\d{2}-\d{2} .* for / }).first()
  await control.focus()
  await expect.poll(() => control.evaluate((el) => getComputedStyle(el.parentElement).opacity)).toBe('1')
  await page.getByTestId('roster-search').fill('zz-nobody-here')
  await expect.poll(() => gets.some((u) => new URL(u).searchParams.get('search') === 'zz-nobody-here')).toBe(true)
  await expect(page.getByText('Nobody Matches')).toBeVisible()
})

test('timesheets: reopen needs a reason and a yes; sign-off with waiting corrections asks first', async ({ page, loginAs }) => {
  const now = new Date()
  const row = (id, name, extra) => ({ employee_id: id, name, department: 'Sweep', role: 'employee', present: 20, late: 0,
    half_day: 0, absent: 0, leave: 0.5, overtime_hours: 0, pending_corrections: 0, open_exceptions: 0, signed: false,
    signed_by: null, signed_at: null, can_sign: true, ...extra })
  await mockGet(page, '/api/timesheets', json({ year: now.getFullYear(), month: now.getMonth() + 1, ended: true, can_reopen: true,
    location_id: null, department: null, total: 2, page: 1, size: 500,
    rows: [row(990001, 'Sweep Signed', { signed: true, signed_by: 'HR', signed_at: now.toISOString() }),
      row(990002, 'Sweep Waiting', { pending_corrections: 1 })] }))
  const posts = watch(page, 'POST', /^\/api\/timesheets\/(sign|reopen)$/)
  const ask = page.getByTestId('confirm-dialog')
  await loginAs('admin', '/timesheets')
  await page.getByRole('tab', { name: 'Sign-off' }).click()
  await page.getByRole('checkbox', { name: 'Select Sweep Signed' }).check()
  await page.getByRole('button', { name: /^Reopen/ }).click()
  await expectFieldError(page, 'ts-reason', 'Say briefly why the month is reopened')
  await expect(page.locator('#ts-reason')).toBeFocused()
  await page.locator('#ts-reason').fill('Late correction')
  await page.getByRole('button', { name: /^Reopen/ }).click()
  await expect(ask).toContainText(/Reopen 1 timesheet/)
  await page.getByTestId('confirm-dialog-cancel').click()
  await expect(ask).toBeHidden()
  await page.getByRole('checkbox', { name: 'Select Sweep Signed' }).uncheck()
  await page.getByRole('checkbox', { name: 'Select Sweep Waiting' }).check()
  await page.getByRole('button', { name: /^Sign Off/ }).click()
  await expect(ask).toContainText(/Sign off anyway/)
  await page.getByTestId('confirm-dialog-cancel').click()
  await expect(ask).toBeHidden()
  expect(posts).toEqual([])                                              // both answered No
})

test('shop floor canteen: the price is required and the year is checked before any request', async ({ page, loginAs }) => {
  const puts = watch(page, 'PUT', /^\/api\/shopfloor\/canteen$/)
  const months = watch(page, 'GET', /^\/api\/shopfloor\/canteen\/month$/)
  await loginAs('admin', '/shop-floor?tab=canteen')
  await expect(page.getByTestId('canteen-list')).toBeVisible()
  await page.locator('#canteen-price').fill('')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expectFieldError(page, 'canteen-price', 'Price a Meal is required')
  await expect(page.locator('#canteen-price')).toBeFocused()
  expect(puts).toEqual([])
  await page.locator('#canteen-year').fill('1999')
  await expect(page.locator('#canteen-year-error')).toContainText('Pick a year from 2000 to 2100')
  expect(months.some((u) => new URL(u).searchParams.get('year') === '1999')).toBe(false)
})

test('holidays: removing one asks first, and No keeps it', async ({ page, loginAs }) => {
  const admin = await apiAs('admin')
  const year = new Date().getFullYear() + 1
  const name = `Sweep Day ${sfx()}`
  let made = null
  for (let d = 10; d <= 27 && !made; d += 1) {
    const r = await admin.post('/api/holidays', { data: { date: `${year}-03-${d}`, name } })
    if (r.ok()) made = await r.json()
  }
  expect(made, 'a free day in March next year').toBeTruthy()
  const deletes = watch(page, 'DELETE', /^\/api\/holidays\/\d+$/)
  try {
    await loginAs('admin', '/attendance')
    await page.getByRole('button', { name: 'Holidays', exact: true }).click()
    const dlg = page.getByRole('dialog', { name: 'Holidays' })
    await expect(page.locator('#hol-date')).toBeFocused()
    await dlg.getByRole('button', { name: 'Next year' }).click()
    await dlg.getByRole('button', { name: `Remove ${name}` }).click()
    const sure = page.getByTestId('confirm-dialog')
    await expect(sure).toContainText(`Remove ${name}`)
    await page.getByTestId('confirm-dialog-cancel').click()
    await expect(sure).toHaveCount(0)
    expect(deletes).toEqual([])
    await expect(dlg.getByText(name)).toBeVisible()
  } finally {
    await admin.delete(`/api/holidays/${made.id}`)
  }
})

test('camera log: CSV cells that start like a formula get a leading quote', async ({ page, loginAs }) => {
  const formula = '=HYPERLINK("http://x","y")'
  await mockGet(page, '/api/attendance/camera-log', json({ devices: [{ key: 'c1', name: '@Gate' }], rows: [{
    employee_id: 990003, name: formula, email: 'sweep@company.com', total: 1,
    devices: [{ key: 'c1', name: '@Gate', first: '09:00', last: '09:00', count: 1 }], first: '09:00', last: '09:00',
    check_in: null, check_out: null,
    sightings: [{ id: 1, time: '09:00', device: { name: '@Gate' }, outcome: 'check_in', label: 'Check-in', face_score: 0.91,
      flagged: false, has_photo: false }] }] }))
  await loginAs('admin', '/camera-log')
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Export CSV' }).click()])
  const text = fs.readFileSync(await download.path(), 'utf8')
  expect(text).toContain('"\'=HYPERLINK(""http://x"",""y"")"')
  expect(text).toContain('"\'@Gate"')
  expect(text).toContain('"What It Did"')
})
