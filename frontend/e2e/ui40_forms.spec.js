// Roadmap 40: what a manual tester checks first on the main forms. Required marks, field errors (red border,
// message under the field, focus), format / range / date checks, server errors on the field, "Saving…" and no
// double send, asking before unsaved changes are lost, Title Case, empty states, a phone width, console errors.
import { test, expect, apiAs, dbValue, openMenu, sidebar } from './fixtures.js'

const RED = 'rgb(239, 68, 68)'          // Tailwind red-500: .input[aria-invalid="true"]
const PHONE = { width: 390, height: 844 }
const sfx = () => Date.now().toString(36).slice(-5) + Math.random().toString(36).slice(2, 4)
const IGNORE = [/Download the React DevTools/, /favicon/, /\[vite\]/, /service worker/i, /net::ERR_ABORTED/]

// A field with an error: red border, read out with its message, the message under it
async function expectFieldError(page, id, text) {
  const input = page.locator(`#${id}`)
  await expect(input).toHaveAttribute('aria-invalid', 'true')
  await expect(input).toHaveAttribute('aria-describedby', new RegExp(`${id}-error`))
  const msg = page.locator(`#${id}-error`)
  await expect(msg).toBeVisible()
  await expect(msg).toHaveClass(/field-error/)
  if (text) await expect(msg).toContainText(text)
  await expect.poll(() => input.evaluate((el) => getComputedStyle(el).borderTopColor)).toBe(RED)   // after the colour transition
}
async function expectFieldOk(page, id) {
  await expect(page.locator(`#${id}`)).not.toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator(`#${id}-error`)).toHaveCount(0)
}
// The label of a required field has the red * (CSS, not part of its name)
async function expectRequired(page, id) {
  const label = page.locator(`label[for="${id}"]`)
  await expect(label).toHaveClass(/label-req/)
  expect(await label.evaluate((el) => getComputedStyle(el, '::after').content)).toContain('*')
}
// Requests of a method to a path, as they leave the browser
function watch(page, method, path) {
  const seen = []
  page.on('request', (r) => {
    if (r.method() === method && new URL(r.url()).pathname.match(path)) seen.push(r.url())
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
const problem422 = (field, message) => ({
  status: 422, contentType: 'application/problem+json',
  body: JSON.stringify({ type: '/errors/validation_error', title: 'Unprocessable', status: 422, code: 'validation_error',
    detail: [{ loc: ['body', field], msg: message, type: 'value_error' }], errors: [{ field, message }], request_id: 'ui40-ref' }),
})
// Slow answer to a send (to see "Saving…"), then `reply` (a fulfill object) or the real server
async function slow(page, method, path, reply = null, ms = 1500) {
  await page.route((url) => new URL(url).pathname.match(path), async (route) => {
    if (route.request().method() !== method) return route.continue()
    await new Promise((r) => setTimeout(r, ms))
    return reply ? route.fulfill(reply) : route.continue()
  })
}
const isoDays = (n) => {
  const d = new Date()
  d.setDate(d.getDate() + n)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

// Title Case: every word starts upper case, except small words after the first
const SMALL = new Set(['a', 'an', 'and', 'as', 'at', 'by', 'for', 'in', 'of', 'on', 'or', 'per', 'the', 'to', 'vs', 'with'])
function lowerWords(text) {
  const words = String(text).replace(/\s+/g, ' ').trim().split(' ').filter(Boolean)
  return words.filter((w, i) => {
    const core = w.replace(/^[^\p{L}\d]+/u, '')
    if (!core || !/^\p{L}/u.test(core)) return false
    if (i > 0 && SMALL.has(core.replace(/[^\p{L}]+$/u, '').toLowerCase())) return false
    return core[0] !== core[0].toUpperCase()
  })
}
async function titleProblems(page, where) {
  const texts = await page.evaluate(() => {
    const seen = (el) => el.getClientRects().length > 0
    const text = (el) => { const c = el.cloneNode(true); c.querySelectorAll('.sr-only, [data-testid="inbox-badge"]').forEach((x) => x.remove()); return c.textContent.trim() }
    return [
      ...[...document.querySelectorAll('h1.page-title')].filter(seen).map((el) => ['title', text(el)]),
      ...[...document.querySelectorAll('[role="tab"]')].filter(seen).map((el) => ['tab', text(el)]),
      ...[...document.querySelectorAll('main th, table th')].filter(seen).map((el) => ['column', text(el)]),
    ]
  })
  return texts.filter(([, t]) => t && lowerWords(t).length).map(([k, t]) => `${where} ${k}: "${t}"`)
}
async function settle(page) {
  await page.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {})
  await page.waitForTimeout(300)
}
async function sideways(page) {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
}
// The elements that stick out past the right edge (not inside a sideways scroll box)
async function widest(page, root = 'body') {
  return page.evaluate((root) => {
    const box = document.querySelector(root).getBoundingClientRect()
    const edge = root === 'body' ? document.documentElement.clientWidth : box.right
    return [...document.querySelectorAll(`${root} *`)].filter((el) => {
      const r = el.getBoundingClientRect()
      const pos = getComputedStyle(el).position          // an absolute one can escape its scroll box
      if (!r.width || (pos !== 'absolute' && el.parentElement?.closest('[data-allow-scroll], .overflow-x-auto'))) return false
      return r.right + window.scrollX > edge + 1
    }).slice(0, 6).map((el) => `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''}.${String(el.className).split(' ').slice(0, 4).join('.')} right=${Math.round(el.getBoundingClientRect().right + window.scrollX)} ${getComputedStyle(el).position}`)
  }, root)
}
// A dialog at phone size: inside the screen, nothing wider than it, its main button reachable
async function expectFits(page, box, button) {
  await expect(box).toBeVisible()
  const vp = page.viewportSize()
  const b = await box.boundingBox()
  expect(b.x, 'dialog starts off screen').toBeGreaterThanOrEqual(-1)
  expect(b.x + b.width, 'dialog wider than the screen').toBeLessThanOrEqual(vp.width + 1)
  expect(b.height, 'dialog taller than the screen').toBeLessThanOrEqual(vp.height + 1)
  expect(await box.evaluate((el) => {         // a table in its own sideways scroll box is fine
    const edge = el.getBoundingClientRect().right
    return [...el.querySelectorAll('*')].filter((x) => {
      const r = x.getBoundingClientRect()
      return r.width && r.right > edge + 1 && !x.closest('.overflow-x-auto, [data-allow-scroll]')
    }).map((x) => `${x.tagName.toLowerCase()}.${String(x.className).split(' ').slice(0, 3).join('.')}`).slice(0, 5)
  }), 'parts of the dialog stick out sideways').toEqual([])
  await button.scrollIntoViewIfNeeded()
  const s = await button.boundingBox()
  expect(s.y >= -1 && s.y + s.height <= vp.height + 1 && s.x >= -1 && s.x + s.width <= vp.width + 1,
    `button out of reach at ${JSON.stringify(s)}`).toBe(true)
  expect(await sideways(page)).toBeLessThanOrEqual(1)
}

/* ─────────────────────────────────────────── empty submit: required fields */

test('create user: empty submit marks the required fields, focuses the first, sends nothing', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/employees$/)
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Create User', exact: true }).first().click()
  const dlg = page.getByRole('dialog', { name: 'Create User' })
  await expect(dlg).toBeVisible()
  await expectRequired(page, 'emp-name')
  await expectRequired(page, 'emp-email')
  await expect(page.locator('label[for="emp-phone"]')).not.toHaveClass(/label-req/)
  await dlg.getByRole('button', { name: 'Create User' }).click()
  await expectFieldError(page, 'emp-name', 'Full name is required')
  await expectFieldError(page, 'emp-email', 'Work email is required')
  await expect(page.locator('#emp-name')).toBeFocused()
  await expect(page.getByTestId('emp-form-error')).toHaveCount(0)
  expect(posts).toEqual([])
})

test('leave request: empty dates are required, focus goes to the first, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/leaves\/request$/)
  await loginAs('alice', '/leaves')
  await page.getByRole('button', { name: 'Request Leave', exact: true }).click()
  await expectRequired(page, 'leave-type')
  await expectRequired(page, 'leave-start')
  await expectRequired(page, 'leave-end')
  await page.getByRole('button', { name: 'Submit Request' }).click()
  await expectFieldError(page, 'leave-start', 'Select dates')
  await expectFieldError(page, 'leave-end', 'Select dates')
  await expect(page.locator('#leave-start')).toBeFocused()
  await page.locator('#leave-start').fill('2027-03-10')
  await expectFieldOk(page, 'leave-start')
  expect(posts).toEqual([])
})

test('log attendance: the employee is required (HR), focus goes there, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/attendance\/log$/)
  await loginAs('admin', '/attendance')
  await page.getByRole('button', { name: 'Log Attendance', exact: true }).click()
  const dlg = page.getByRole('dialog', { name: 'Log Attendance' })
  await expectRequired(page, 'log-emp')
  await expectRequired(page, 'log-date')
  await dlg.getByRole('button', { name: 'Log Attendance' }).click()
  await expectFieldError(page, 'log-emp', 'Choose the employee')
  await expect(page.locator('#log-emp')).toBeFocused()
  expect(posts).toEqual([])
})

test('new shift: a blank name is required, focus goes there, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/shifts$/)
  await loginAs('admin', '/shifts')
  await page.getByRole('button', { name: 'New Shift' }).first().click()
  const dlg = page.getByRole('dialog', { name: 'New Shift' })
  await expectRequired(page, 'sf-name')
  await dlg.getByRole('button', { name: 'Create Shift' }).click()
  await expectFieldError(page, 'sf-name', 'Shift name is required')
  await expect(page.locator('#sf-name')).toBeFocused()
  expect(posts).toEqual([])
})

test('holidays: date and name are required, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/holidays$/)
  await loginAs('admin', '/attendance')
  await page.getByRole('button', { name: 'Holidays', exact: true }).click()
  const dlg = page.getByRole('dialog', { name: 'Holidays' })
  await expectRequired(page, 'hol-date')
  await expectRequired(page, 'hol-name')
  await dlg.getByRole('button', { name: 'Add', exact: true }).click()
  await expectFieldError(page, 'hol-date', 'Date is required')
  await expectFieldError(page, 'hol-name', 'Name is required')
  await expect(page.locator('#hol-date')).toBeFocused()
  expect(posts).toEqual([])
})

test('add applicant: name and a phone or e-mail are required; a bad e-mail is caught', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/recruit\/applicants$/)
  await loginAs('admin', '/hiring/vacancies')
  await page.getByTestId('applicant-add').click()
  const dlg = page.getByTestId('applicant-add-form')
  await expectRequired(page, 'add-name')
  await page.getByTestId('add-save').click()
  await expectFieldError(page, 'add-name', 'Name is required')
  await expectFieldError(page, 'add-phone', 'A phone number or an e-mail')
  await expect(page.locator('#add-name')).toBeFocused()
  await page.locator('#add-name').fill(`UI40 Applicant ${sfx()}`)
  await page.getByTestId('add-email').fill('someone@nowhere')
  await page.getByTestId('add-save').click()
  await expectFieldError(page, 'add-email', 'Enter a valid email address')
  await page.getByTestId('add-email').fill('someone@nowhere.com')
  await expectFieldOk(page, 'add-email')
  await expect(dlg).toBeVisible()
  expect(posts).toEqual([])
})

test('expense claim: the name is required and focused; nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/expenses\/claims$/)
  await loginAs('alice', '/expenses')
  await page.getByTestId('exp-new-claim').click()
  await expectRequired(page, 'ec-title')
  await page.getByTestId('exp-claim-create').click()
  await expectFieldError(page, 'ec-title', 'Give the claim a name')
  await expect(page.locator('#ec-title')).toBeFocused()
  await page.locator('#ec-title').fill('Pune visit')
  await expectFieldOk(page, 'ec-title')
  expect(posts).toEqual([])
})

/* ─────────────────────────────────────────── format, range and date checks */

test('create user: bad email and phone show field messages; fixing them clears the errors', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/employees$/)
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Create User', exact: true }).first().click()
  const dlg = page.getByRole('dialog', { name: 'Create User' })
  await page.locator('#emp-name').fill('UI40 Format Check')
  await page.locator('#emp-email').fill('not-an-email@')
  await page.locator('#emp-phone').fill('98ab76')
  await page.locator('#emp-joined').fill('1949-12-31')
  await dlg.getByRole('button', { name: 'Create User' }).click()
  await expectFieldError(page, 'emp-email', 'Enter a valid email address')
  await expectFieldError(page, 'emp-phone', 'Use digits only, 7 to 15')
  await expectFieldError(page, 'emp-joined', 'Joining day: from 1950')
  await expectFieldOk(page, 'emp-name')
  await expect(page.locator('#emp-email')).toBeFocused()
  await page.locator('#emp-email').fill('ui40.format@company.com')
  await expectFieldOk(page, 'emp-email')
  await page.locator('#emp-phone').fill('+919876543210')
  await expectFieldOk(page, 'emp-phone')
  await page.locator('#emp-joined').fill(isoDays(0))
  await expectFieldOk(page, 'emp-joined')
  expect(posts).toEqual([])
})

test('payee: bad PAN, GSTIN and IFSC show field messages; fixing clears them', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/payees$/)
  await loginAs('admin', '/payroll?tab=payees&view=payees')
  await page.getByTestId('payee-new').click()
  await expectRequired(page, 'pp-name')
  await page.getByTestId('payee-save').click()
  await expectFieldError(page, 'pp-name', "The payee's name")
  await expect(page.locator('#pp-name')).toBeFocused()
  await page.locator('#pp-name').fill(`UI40 Payee ${sfx()}`)
  await page.locator('#pp-pan').fill('ABC123')
  await page.locator('#pp-gstin').fill('27ABCDE')
  await page.locator('#pp-bank_ifsc').fill('HDFC1234')
  await page.getByTestId('payee-save').click()
  await expectFieldError(page, 'pp-pan', 'A PAN such as ABCPS1234K')
  await expectFieldError(page, 'pp-gstin', 'GSTIN must be 15 characters')
  await expectFieldError(page, 'pp-bank_ifsc', 'An IFSC such as HDFC0001234')
  await expect(page.locator('#pp-pan')).toBeFocused()
  await page.locator('#pp-pan').fill('ABCPS1234K')
  await expectFieldOk(page, 'pp-pan')
  await page.locator('#pp-gstin').fill('27AAPFU0939F1ZV')
  await expectFieldOk(page, 'pp-gstin')
  await page.locator('#pp-bank_ifsc').fill('HDFC0001234')
  await expectFieldOk(page, 'pp-bank_ifsc')
  expect(posts).toEqual([])
  const ask = confirms(page)
  ask.answer = 'accept'
  await page.getByTestId('payee-form').getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByTestId('payee-form')).toBeHidden()
  expect(ask.seen).toEqual(['Close without saving your changes?'])
})

test('organisation entity: PAN / GSTIN lines are checked; the name is required', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/org\/entities$/)
  await loginAs('admin', '/organisation')
  await page.getByRole('button', { name: 'New Entity' }).click()
  const box = page.getByTestId('entity-modal')
  await expectRequired(page, 'en-name')
  await page.locator('#en-reg').fill('PAN: 12345')
  await box.getByRole('button', { name: 'Save', exact: true }).click()
  await expectFieldError(page, 'en-name', 'Name is required')
  await expectFieldError(page, 'en-reg', 'PAN is 10 characters')
  await expect(page.locator('#en-name')).toBeFocused()
  await page.locator('#en-name').fill(`UI40 Entity ${sfx()}`)
  await expectFieldOk(page, 'en-name')
  await page.locator('#en-reg').fill('GSTIN: 99X')
  await expectFieldOk(page, 'en-reg')
  await box.getByRole('button', { name: 'Save', exact: true }).click()
  await expectFieldError(page, 'en-reg', 'GSTIN is 15 characters')
  expect(posts).toEqual([])
  const ask = confirms(page)
  ask.answer = 'accept'
  await box.getByRole('button', { name: 'Cancel' }).click()
  await expect(box).toBeHidden()
  expect(ask.seen.length).toBe(1)
})

test('shift numbers out of range show the limits', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/shifts$/)
  await loginAs('admin', '/shifts')
  await page.getByRole('button', { name: 'New Shift' }).first().click()
  const dlg = page.getByRole('dialog', { name: 'New Shift' })
  await page.locator('#sf-name').fill(`UI40 Shift ${sfx()}`)
  await page.locator('#sf-grace_minutes').fill('300')
  await page.locator('#sf-overtime_multiplier').fill('0.5')
  await page.locator('#sf-ot_round_minutes').fill('-5')
  await dlg.getByRole('button', { name: 'Create Shift' }).click()
  await expectFieldError(page, 'sf-grace_minutes', '240 or less')
  await expectFieldError(page, 'sf-overtime_multiplier', '1 or more')
  await expectFieldError(page, 'sf-ot_round_minutes', '0 or more')
  await expectFieldOk(page, 'sf-name')
  await expect(page.locator('#sf-grace_minutes')).toBeFocused()
  await page.locator('#sf-grace_minutes').fill('15')
  await expectFieldOk(page, 'sf-grace_minutes')
  expect(posts).toEqual([])
})

test('log attendance: future date, minutes over a day and a bad time are caught', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/attendance\/log$/)
  await loginAs('admin', '/attendance')
  await page.getByRole('button', { name: 'Log Attendance', exact: true }).click()
  const dlg = page.getByRole('dialog', { name: 'Log Attendance' })
  await expect(page.locator('#log-emp option')).not.toHaveCount(1)
  await page.locator('#log-emp').selectOption({ index: 1 })
  await page.locator('#log-date').fill(isoDays(2))
  await page.locator('#log-in').fill('25:10')
  await page.locator('#log-active').fill('2000')
  await dlg.getByRole('button', { name: 'Log Attendance' }).click()
  await expectFieldError(page, 'log-date', "Can't be in the future")
  await expectFieldError(page, 'log-in', 'Use 24-hour HH:MM')
  await expectFieldError(page, 'log-active', '1,440 or less')
  await expectFieldOk(page, 'log-emp')
  await expect(page.locator('#log-date')).toBeFocused()
  await page.locator('#log-date').fill(isoDays(0))
  await expectFieldOk(page, 'log-date')
  await page.locator('#log-active').fill('480')
  await expectFieldOk(page, 'log-active')
  expect(posts).toEqual([])
})

test('dates out of range: a holiday after 2100, leave ending before it starts or after next year', async ({ page, loginAs }) => {
  await loginAs('alice', '/leaves')
  await page.getByRole('button', { name: 'Request Leave', exact: true }).click()
  await page.locator('#leave-start').fill('2027-03-10')
  await page.locator('#leave-end').fill('2027-03-05')
  await page.getByRole('button', { name: 'Submit Request' }).click()
  await expectFieldError(page, 'leave-end', 'End date must be on or after start date')
  await page.locator('#leave-end').fill(`${new Date().getFullYear() + 2}-01-05`)
  await expectFieldOk(page, 'leave-end')
  await page.getByRole('button', { name: 'Submit Request' }).click()
  await expectFieldError(page, 'leave-end', `On or before ${new Date().getFullYear() + 1}-12-31`)

  await loginAs('admin', '/attendance')         // the later sign-in wins
  await page.getByRole('button', { name: 'Holidays', exact: true }).click()
  await page.locator('#hol-date').fill('2101-01-01')
  await page.locator('#hol-name').fill('UI40 Far Day')
  await page.getByRole('dialog', { name: 'Holidays' }).getByRole('button', { name: 'Add', exact: true }).click()
  await expectFieldError(page, 'hol-date', 'On or before 2100-12-31')
  await expectFieldOk(page, 'hol-name')
  await page.locator('#hol-date').fill('2099-01-01')
  await expectFieldOk(page, 'hol-date')
})

test('edit employee: joining before 1950 is caught; the fixed form saves with "Saving…"', async ({ page, loginAs }) => {
  const admin = await apiAs('admin')
  const s = sfx()
  const r = await admin.post('/api/employees', { data: { name: `UI40 Edit ${s}`, email: `ui40.edit.${s}@company.com`,
    password: `Ui40-Strong-${s}-Pass!`, invite: false, role: 'employee' } })
  expect(r.status(), await r.text()).toBe(201)
  const emp = await r.json()
  try {
    const puts = watch(page, 'PUT', new RegExp(`^/api/employees/${emp.id}$`))
    await loginAs('admin', '/employees')
    await page.getByLabel('Search employees').fill(`UI40 Edit ${s}`)
    await page.getByRole('button', { name: `Edit UI40 Edit ${s}` }).click()
    const dlg = page.getByRole('dialog', { name: 'Edit User' })
    await expect(dlg).toBeVisible()
    await page.locator('#emp-joined').fill('1949-06-01')
    await dlg.getByRole('button', { name: 'Save Changes' }).click()
    await expectFieldError(page, 'emp-joined', 'Joining day: from 1950 to 180 days from today')
    await expect(page.locator('#emp-joined')).toBeFocused()
    expect(puts).toEqual([])
    await page.locator('#emp-joined').fill('2020-01-15')
    await expectFieldOk(page, 'emp-joined')
    await slow(page, 'PUT', new RegExp(`^/api/employees/${emp.id}$`))
    const save = dlg.getByRole('button', { name: /Save Changes|Saving/ })
    await save.click()
    await expect(save).toHaveText(/Saving…/)
    await expect(save).toBeDisabled()
    await save.click({ force: true, timeout: 1000 }).catch(() => {})
    await expect(dlg).toBeHidden({ timeout: 15000 })
    expect(puts.length).toBe(1)
    const after = await (await admin.get(`/api/employees/${emp.id}`)).json()
    expect(String(after.join_date).slice(0, 10)).toBe('2020-01-15')
  } finally {
    if ((await admin.delete(`/api/employees/${emp.id}`)).status() !== 204) await admin.put(`/api/employees/${emp.id}`, { data: { is_active: false } })
    await admin.dispose()
  }
})

/* ─────────────────────────────────────────── server errors land on the field */

test('create user: the server refusing an unknown department puts the message under Department', async ({ page, loginAs }) => {
  const s = sfx()
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Create User', exact: true }).first().click()
  const dlg = page.getByRole('dialog', { name: 'Create User' })
  await page.locator('#emp-name').fill(`UI40 Dept ${s}`)
  await page.locator('#emp-email').fill(`ui40.dept.${s}@company.com`)
  await page.locator('#emp-department').fill(`No Such Department ${s}`)
  const answer = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/employees' && r.request().method() === 'POST')
  await dlg.getByRole('button', { name: 'Create User' }).click()
  expect((await answer).status()).toBe(422)
  await expectFieldError(page, 'emp-department', 'No department')
  await expect(page.locator('#emp-department')).toBeFocused()
  await expect(page.getByTestId('emp-form-error')).toHaveCount(0)            // on the field, not only a general message
  await page.locator('#emp-department').fill('')
  await expectFieldOk(page, 'emp-department')
  expect(dbValue(`select count(*) from employees where email='ui40.dept.${s}@company.com'`)).toBe('0')
})

test('leave request: "pending" state blocks a second send, and a 422 lands on the date', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/leaves\/request$/)
  await slow(page, 'POST', /^\/api\/leaves\/request$/, problem422('start_date', 'Not enough casual leave left for these days'))
  await loginAs('alice', '/leaves')
  await page.getByRole('button', { name: 'Request Leave', exact: true }).click()
  await page.locator('#leave-start').fill('2027-03-10')
  await page.locator('#leave-end').fill('2027-03-10')
  const send = page.locator('form').getByRole('button', { name: /Submit Request|Sending/ })
  await send.click()
  await expect(send).toBeDisabled()
  await expect(send).toHaveText(/Sending…/)
  await page.locator('#leave-start').press('Enter')                // the form's Enter is blocked too
  await send.click({ force: true, timeout: 1000 }).catch(() => {})
  await expectFieldError(page, 'leave-start', 'Not enough casual leave left')
  await expect(page.locator('#leave-start')).toBeFocused()
  await expect(page.getByTestId('leave-form-error')).toHaveCount(0)
  await expect(send).toBeEnabled()
  expect(posts.length).toBe(1)
})

test('log attendance: "Saving…" while sending, one request only, the 422 under Check-in', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/attendance\/log$/)
  await slow(page, 'POST', /^\/api\/attendance\/log$/, problem422('login_time', 'Check-in is before the shift can start'))
  await loginAs('admin', '/attendance')
  await page.getByRole('button', { name: 'Log Attendance', exact: true }).click()
  const dlg = page.getByRole('dialog', { name: 'Log Attendance' })
  await expect(page.locator('#log-emp option')).not.toHaveCount(1)
  await page.locator('#log-emp').selectOption({ index: 1 })
  await page.locator('#log-date').fill(isoDays(-1))
  await page.locator('#log-in').fill('09:00')
  await page.locator('#log-out').fill('18:00')
  const save = dlg.getByRole('button', { name: /Log Attendance|Saving/ })
  await save.click()
  await expect(save).toHaveText(/Saving…/)
  await expect(save).toBeDisabled()
  await save.click({ force: true, timeout: 1000 }).catch(() => {})
  await expectFieldError(page, 'log-in', 'Check-in is before the shift can start')
  await expect(page.getByTestId('log-error')).toHaveCount(0)
  await expect(save).toHaveText('Log Attendance')
  expect(posts.length).toBe(1)
})

test('holiday add: "Saving…" while sending; a server 422 lands under the name', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/holidays$/)
  await slow(page, 'POST', /^\/api\/holidays$/, problem422('name', 'Keep the name to 100 characters'))
  await loginAs('admin', '/attendance')
  await page.getByRole('button', { name: 'Holidays', exact: true }).click()
  const dlg = page.getByRole('dialog', { name: 'Holidays' })
  await page.locator('#hol-date').fill(`${new Date().getFullYear() + 1}-08-15`)
  await page.locator('#hol-name').fill('UI40 Mock Holiday')
  const add = dlg.locator('form').getByRole('button', { name: /^(Add|Saving…)$/ })
  await add.click()
  await expect(add).toHaveText(/Saving…/)
  await expect(add).toBeDisabled()
  await expectFieldError(page, 'hol-name', 'Keep the name to 100 characters')
  await expect(page.locator('#hol-name')).toBeFocused()
  expect(posts.length).toBe(1)
})

/* ─────────────────────────────────────────── closing with unsaved changes */

test('create user: a clean dialog closes without asking; typed changes ask (cancel keeps, OK closes)', async ({ page, loginAs }) => {
  const ask = confirms(page)
  await loginAs('admin', '/employees')
  const open = () => page.getByRole('button', { name: 'Create User', exact: true }).first().click()
  const dlg = page.getByRole('dialog', { name: 'Create User' })
  await open()
  await dlg.getByRole('button', { name: 'Close' }).click()
  await expect(dlg).toBeHidden()
  await open()
  await page.keyboard.press('Escape')
  await expect(dlg).toBeHidden()
  expect(ask.seen).toEqual([])

  await open()
  await page.locator('#emp-name').fill('Half Typed Person')
  await page.keyboard.press('Escape')
  await expect(dlg).toBeVisible()
  await expect(page.locator('#emp-name')).toHaveValue('Half Typed Person')
  await dlg.getByRole('button', { name: 'Cancel' }).click()
  await expect(dlg).toBeVisible()
  expect(ask.seen).toEqual(['Close without saving your changes?', 'Close without saving your changes?'])
  ask.answer = 'accept'
  await dlg.getByRole('button', { name: 'Close' }).click()
  await expect(dlg).toBeHidden()
  expect(ask.seen.length).toBe(3)
})

test('shift and log-attendance dialogs ask before dropping changes', async ({ page, loginAs }) => {
  const ask = confirms(page)
  await loginAs('admin', '/shifts')
  await page.getByRole('button', { name: 'New Shift' }).first().click()
  const shift = page.getByRole('dialog', { name: 'New Shift' })
  await shift.getByRole('button', { name: 'Cancel' }).click()
  await expect(shift).toBeHidden()
  expect(ask.seen).toEqual([])
  await page.getByRole('button', { name: 'New Shift' }).first().click()
  await page.locator('#sf-name').fill('Typed Shift')
  await page.keyboard.press('Escape')
  await expect(shift).toBeVisible()
  ask.answer = 'accept'
  await shift.getByRole('button', { name: 'Cancel' }).click()
  await expect(shift).toBeHidden()
  expect(ask.seen.length).toBe(2)

  await page.goto('/attendance')
  ask.answer = 'dismiss'
  await page.getByRole('button', { name: 'Log Attendance', exact: true }).click()
  const log = page.getByRole('dialog', { name: 'Log Attendance' })
  await log.getByRole('button', { name: 'Close' }).click()
  await expect(log).toBeHidden()
  expect(ask.seen.length).toBe(2)
  await page.getByRole('button', { name: 'Log Attendance', exact: true }).click()
  await page.locator('#log-in').fill('09:00')
  await log.getByRole('button', { name: 'Close' }).click()
  await expect(log).toBeVisible()
  await expect(page.locator('#log-in')).toHaveValue('09:00')
  ask.answer = 'accept'
  await page.keyboard.press('Escape')
  await expect(log).toBeHidden()
  expect(ask.seen.length).toBe(4)
})

test('add applicant and the travel request ask before dropping typed details', async ({ page, loginAs }) => {
  const ask = confirms(page)
  await loginAs('admin', '/hiring/vacancies')
  await page.getByTestId('applicant-add').click()
  const add = page.getByTestId('applicant-add-form')
  await add.getByRole('button', { name: 'Close' }).click()
  await expect(add).toBeHidden()
  expect(ask.seen).toEqual([])
  await page.getByTestId('applicant-add').click()
  await page.locator('#add-name').fill('Typed Applicant')
  await add.getByRole('button', { name: 'Close' }).click()
  await expect(add).toBeVisible()
  ask.answer = 'accept'
  await page.keyboard.press('Escape')
  await expect(add).toBeHidden()
  expect(ask.seen.length).toBe(2)

  await loginAs('alice', '/expenses')
  ask.answer = 'dismiss'
  await page.getByTestId('exp-new-trip').click()
  const trip = page.getByTestId('exp-trip-form')
  await trip.getByRole('button', { name: 'Cancel' }).click()
  await expect(trip).toBeHidden()
  expect(ask.seen.length).toBe(2)
  await page.getByTestId('exp-new-trip').click()
  await page.locator('#tr-from').fill('Chennai')
  await page.locator('#tr-to').fill('Pune')
  await trip.getByRole('button', { name: 'Cancel' }).click()
  await expect(trip).toBeVisible()
  await expect(page.locator('#tr-from')).toHaveValue('Chennai')
  await page.getByTestId('exp-new-trip').click()            // the header button closes the form too: it asks as well
  await expect(trip).toBeVisible()
  ask.answer = 'accept'
  await trip.getByRole('button', { name: 'Close the travel form' }).click()
  await expect(trip).toBeHidden()
  expect(ask.seen.length).toBe(5)
})

/* ─────────────────────────────────────────── Title Case */

test('sidebar labels are in Title Case (HR and an employee)', async ({ page, loginAs }) => {
  // the links of every open group, the group headings (without their item count) and the space switch
  const labels = async () => sidebar(page).evaluate((menu) => [...menu.querySelectorAll('nav a')].map((a) => {
    const c = a.cloneNode(true)
    c.querySelectorAll('[data-testid="inbox-badge"]').forEach((x) => x.remove())
    return c.textContent.trim()
  }))
  const headings = async () => sidebar(page).evaluate((menu) => [
    ...[...menu.querySelectorAll('[data-testid^="nav-group-"]')].map((b) => b.textContent.replace(/\s*\d+\s*$/, '').trim()),
    ...[...menu.querySelectorAll('[data-testid^="nav-space-"]')].map((b) => b.textContent.trim()),
  ])
  await loginAs('admin', '/dashboard')
  await openMenu(page, { space: 'manage' })
  await expect(sidebar(page).locator('nav a', { hasText: 'Manpower Plan' })).toBeVisible()      // the HR menu has loaded
  const manage = await labels()
  const groups = await headings()
  await openMenu(page, { space: 'me' })
  await expect(sidebar(page).locator('nav a', { hasText: 'My Documents' })).toBeVisible()
  const hr = [...new Set([...manage, ...await labels()])]
  groups.push(...await headings())
  expect(hr.length).toBeGreaterThan(50)
  expect(hr).toContain('Manpower Plan')
  expect(hr.filter((l) => lowerWords(l).length)).toEqual([])
  expect(groups).toEqual(expect.arrayContaining(['Settings', 'People', 'My Work', 'My Pay & Papers', 'My Space', 'Manage']))
  expect(groups.filter((l) => lowerWords(l).length)).toEqual([])

  await loginAs('alice', '/dashboard')
  await openMenu(page)
  await expect(sidebar(page).locator('nav a', { hasText: 'My Documents' })).toBeVisible()
  await settle(page)
  expect((await labels()).filter((l) => lowerWords(l).length)).toEqual([])
  expect((await headings()).filter((l) => lowerWords(l).length)).toEqual([])
})

test('page titles, tabs and table headers are in Title Case on the main pages', async ({ page, loginAs }) => {
  test.setTimeout(180_000)
  await loginAs('admin', '/employees')
  const bad = []
  const pages = [
    ['/employees', 'Employees'], ['/attendance', 'Attendance'], ['/leaves', 'Leave Management'], ['/shifts', 'Shifts'],
    ['/exits', 'Exits'], ['/organisation', 'Organisation'], ['/expenses', 'Expenses'], ['/manpower', 'Manpower Plan'],
    ['/payroll?tab=payees&view=payees', null], ['/hiring/vacancies', 'Hiring'], ['/hr-policies', null],
  ]
  for (const [path, title] of pages) {
    await page.goto(path)
    if (title) await expect(page.locator('h1.page-title').first()).toContainText(title)
    await settle(page)
    bad.push(...await titleProblems(page, path))
  }
  await page.goto('/leaves')
  await page.getByRole('button', { name: 'My History', exact: true }).click()
  await settle(page)
  bad.push(...await titleProblems(page, '/leaves history'))
  expect(bad).toEqual([])
})

/* ─────────────────────────────────────────── empty states */

test('empty leave history says so and offers "Request Leave", which opens the form', async ({ page, loginAs }) => {
  await page.route((url) => /^\/api\/leaves\/history\/\d+$/.test(new URL(url).pathname), (r) => r.fulfill({ json: [] }))
  await loginAs('alice', '/leaves')
  await page.getByRole('button', { name: 'My History', exact: true }).click()
  const empty = page.locator('td').filter({ hasText: 'No Leave Requests Yet' })
  await expect(empty).toBeVisible()
  await empty.getByRole('button', { name: 'Request Leave' }).click()
  await expect(page.locator('#leave-start')).toBeVisible()
})

test('empty lists: no claims offers New Claim; no payees, no holidays and a search with no match say so', async ({ page, loginAs }) => {
  await page.route((url) => new URL(url).pathname === '/api/expenses/claims', (r) => (r.request().method() === 'GET' ? r.fulfill({ json: [] }) : r.continue()))
  await loginAs('alice', '/expenses')
  const claims = page.getByTestId('exp-mine-list-empty')
  await expect(claims).toContainText('No Claims Yet')
  await claims.getByRole('button', { name: 'New Claim' }).click()
  await expect(page.getByTestId('exp-claim-form')).toBeVisible()
  await expect(page.locator('#ec-title')).toBeFocused()

  await page.route((url) => new URL(url).pathname === '/api/payees', (r) => (r.request().method() === 'GET' ? r.fulfill({ json: [] }) : r.continue()))
  await page.route((url) => new URL(url).pathname === '/api/holidays', (r) => (r.request().method() === 'GET' ? r.fulfill({ json: [] }) : r.continue()))
  await loginAs('admin', '/payroll?tab=payees&view=payees')
  await expect(page.getByTestId('payee-empty')).toContainText('No Payees Yet')

  await page.goto('/attendance')
  await page.getByRole('button', { name: 'Holidays', exact: true }).click()
  await expect(page.getByRole('dialog', { name: 'Holidays' })).toContainText(`No Holidays in ${new Date().getFullYear()} Yet`)
  await page.keyboard.press('Escape')

  await page.goto('/employees')
  await page.getByLabel('Search employees').fill(`zz-nobody-${sfx()}`)
  await expect(page.getByTestId('emp-empty')).toContainText('No Employees Found')
})

/* ─────────────────────────────────────────── phone width */

test('phone (390 px): the main pages do not scroll sideways and their tabs scroll in one row', async ({ page, loginAs }) => {
  test.setTimeout(180_000)
  await page.setViewportSize(PHONE)
  await loginAs('admin', '/employees')
  const bad = []
  for (const path of ['/employees', '/attendance', '/leaves', '/shifts', '/organisation', '/expenses', '/exits',
    '/payroll?tab=payees&view=payees', '/hiring/vacancies', '/hr-policies', '/manpower']) {
    await page.goto(path)
    await expect(page.locator('main')).toBeVisible()
    await settle(page)
    const over = await sideways(page)
    if (over > 1) bad.push(`${path}: scrolls sideways by ${over}px (${(await widest(page)).join(' | ')})`)
    const tabs = await page.evaluate(() => [...document.querySelectorAll('[role="tablist"]')].filter((l) => l.getClientRects().length).map((l) => {
      const rows = new Set([...l.querySelectorAll('[role="tab"]')].map((t) => Math.round(t.getBoundingClientRect().top)))
      const ox = getComputedStyle(l).overflowX
      return { rows: rows.size, scrolls: ['auto', 'scroll'].includes(ox) || l.scrollWidth <= l.clientWidth + 1, name: l.getAttribute('aria-label') || '' }
    }))
    for (const t of tabs) {
      if (t.rows > 1) bad.push(`${path}: tabs "${t.name}" wrap into ${t.rows} rows`)
      if (!t.scrolls) bad.push(`${path}: tabs "${t.name}" are cut off without a scroll`)
    }
  }
  expect(bad).toEqual([])
})

test('phone (390 px): the main dialogs fit and their buttons can be reached', async ({ page, loginAs }) => {
  test.setTimeout(180_000)
  confirms(page).answer = 'accept'
  await page.setViewportSize(PHONE)
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Create User', exact: true }).first().click()
  let dlg = page.getByRole('dialog', { name: 'Create User' })
  await expectFits(page, dlg, dlg.getByRole('button', { name: 'Create User' }))
  await page.keyboard.press('Escape')

  await page.goto('/attendance')
  await page.getByRole('button', { name: 'Log Attendance', exact: true }).click()
  dlg = page.getByRole('dialog', { name: 'Log Attendance' })
  await expectFits(page, dlg, dlg.getByRole('button', { name: 'Log Attendance' }))
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Holidays', exact: true }).click()
  dlg = page.getByRole('dialog', { name: 'Holidays' })
  await expectFits(page, dlg, dlg.getByRole('button', { name: 'Add', exact: true }))
  await page.keyboard.press('Escape')

  await page.goto('/shifts')
  await page.getByRole('button', { name: 'New Shift' }).first().click()
  dlg = page.getByRole('dialog', { name: 'New Shift' })
  await expectFits(page, dlg, dlg.getByRole('button', { name: 'Create Shift' }))
  await page.keyboard.press('Escape')

  await page.goto('/organisation')
  await page.getByRole('button', { name: 'New Entity' }).click()
  dlg = page.getByTestId('entity-modal')
  await expectFits(page, dlg, dlg.getByRole('button', { name: 'Save', exact: true }))
  await dlg.getByRole('button', { name: 'Cancel' }).click()

  await page.goto('/hiring/vacancies')
  await page.getByTestId('applicant-add').click()
  dlg = page.getByTestId('applicant-add-form')
  await expectFits(page, dlg, page.getByTestId('add-save'))
  await page.keyboard.press('Escape')
})

/* ─────────────────────────────────────────── console */

test('no console errors on the main pages (HR and an employee)', async ({ page, loginAs }) => {
  test.setTimeout(240_000)
  const errors = []
  let at = ''
  page.on('console', (m) => { if (m.type() === 'error' && !IGNORE.some((r) => r.test(m.text()))) errors.push(`${at}: ${m.text()}`) })
  page.on('pageerror', (e) => errors.push(`${at}: ${String(e)}`))
  await loginAs('admin', '/dashboard')
  for (const path of ['/dashboard', '/inbox', '/employees', '/attendance', '/leaves', '/shifts', '/organisation', '/payroll',
    '/payroll?tab=payees&view=payees', '/expenses', '/exits', '/hiring/vacancies', '/hr-policies', '/manpower', '/feed']) {
    at = path
    await page.goto(path)
    await expect(page.locator('main')).toBeVisible()
    await settle(page)
  }
  await loginAs('alice', '/dashboard')
  for (const path of ['/dashboard', '/leaves', '/attendance', '/expenses', '/payroll', '/my-documents', '/feed']) {
    at = `alice ${path}`
    await page.goto(path)
    await expect(page.locator('main')).toBeVisible()
    await settle(page)
  }
  expect(errors).toEqual([])
})
