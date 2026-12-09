// People and organisation sweep: a failed list shows an error with Try again (never "nothing yet"),
// revoking a document asks why, the F&F and exit rules on the screens, Title Case, the code clash on its field.
import { test, expect, apiAs } from './fixtures.js'

const sfx = () => Date.now().toString(36).slice(-5) + Math.random().toString(36).slice(2, 4)
const problem = (status, detail) => ({
  status, contentType: 'application/problem+json',
  body: JSON.stringify({ type: '/errors/x', title: 'Error', status, code: 'internal_error', detail, request_id: 'sweep-ref-1' }),
})
const isoDays = (n) => {
  const d = new Date()
  d.setDate(d.getDate() + n)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
// GET of a path fails while `state.fail`; anything else goes to the server
async function failGets(page, path, state, status = 500) {
  await page.route((url) => path.test(new URL(url).pathname), (route) =>
    (state.fail && route.request().method() === 'GET' ? route.fulfill(problem(status, 'Something went wrong on our side.')) : route.continue()))
}
// The error is shown, with the reference; Try again loads the list
async function expectRetry(page, testId, state) {
  const err = page.getByTestId(testId)
  await expect(err).toBeVisible({ timeout: 15000 })
  await expect(err).toContainText('sweep-ref-1')
  state.fail = false
  await err.getByRole('button', { name: 'Try again' }).click()
  await expect(err).toBeHidden()
}

/* ─────────────────────────────────────────── Organisation */

test('entities: a failed load is an error with Try again, not "No Entities Yet"', async ({ page, loginAs }) => {
  const state = { fail: true }
  await failGets(page, /^\/api\/org\/entities$/, state)
  await loginAs('admin', '/organisation?tab=entities')
  await expect(page.getByText('No Entities Yet')).toBeHidden()
  await expectRetry(page, 'entities-load-error', state)
  await expect(page.locator('[data-testid^="entity-"]').first()).toBeVisible()
})

test('HR access, nationals and expiring documents: a failed load is an error', async ({ page, loginAs }) => {
  const state = { fail: true }
  await failGets(page, /^\/api\/org\/(hr-access|nationals|expiring)$/, state)
  await loginAs('admin', '/organisation?tab=access')
  await expect(page.getByTestId('hr-access-load-error')).toBeVisible({ timeout: 15000 })
  await expect(page.getByText('No HR Heads Yet')).toBeHidden()
  await page.getByRole('tab', { name: /Nationals/ }).click()
  await expect(page.getByTestId('nationals-load-error')).toBeVisible()
  await page.getByRole('tab', { name: /Expiring Documents/ }).click()
  await expect(page.getByTestId('expiring-load-error')).toBeVisible()
  await expect(page.getByText('Nothing Expiring')).toBeHidden()
  await expectRetry(page, 'expiring-load-error', state)
})

test('an inactive division is marked, with Switch On', async ({ page, loginAs }) => {
  await page.route((url) => new URL(url).pathname === '/api/org/entities', async (route) => {
    if (route.request().method() !== 'GET') return route.continue()
    const res = await route.fetch()
    const rows = await res.json()
    if (rows[0]) rows[0].divisions = [...(rows[0].divisions || []), { id: 990001, name: 'Old Line', code: null, is_active: false }]
    return route.fulfill({ response: res, json: rows })
  })
  await loginAs('admin', '/organisation?tab=entities')
  const chip = page.getByTestId('division-990001')
  await expect(chip).toContainText('Old Line')
  await expect(chip).toContainText('(Inactive)')
  await expect(page.getByTestId('division-switch-990001')).toHaveText('Switch On')
})

test('departments: a failed load has Try again; a code in use is shown under Code', async ({ page, loginAs }) => {
  const api = await apiAs('admin')
  const code = `SW${sfx()}`.toUpperCase()
  const made = await api.post('/api/departments', { data: { name: `Sweep A ${sfx()}`, code } })
  expect(made.status()).toBe(201)

  const state = { fail: true }
  await failGets(page, /^\/api\/departments$/, state)
  await loginAs('admin', '/organisation?tab=departments')
  await expect(page.getByText('No Departments Yet')).toBeHidden()
  await expectRetry(page, 'dept-load-error', state)
  await expect(page.getByTestId('dept-table')).toBeVisible()
  await expect(page.getByTestId('dept-table').locator('th', { hasText: 'Part Of' })).toBeVisible()

  await page.getByRole('button', { name: 'Add Department' }).first().click()
  await page.getByTestId('dept-name').fill(`Sweep B ${sfx()}`)
  await page.getByTestId('dept-code').fill(code)
  await page.getByTestId('dept-save').click()
  await expect(page.locator('#dept-code-error')).toContainText('Another department has this code')
  await expect(page.locator('#dept-code')).toHaveAttribute('aria-invalid', 'true')
})

/* ─────────────────────────────────────────── Employees and imports */

test('employees: a failed list is an error with Try again, not "No Employees Found"', async ({ page, loginAs }) => {
  const state = { fail: true }
  await page.route((url) => { const u = new URL(url); return u.pathname === '/api/employees' && u.searchParams.has('page') }, (route) =>
    (state.fail && route.request().method() === 'GET' ? route.fulfill(problem(500, 'Something went wrong on our side.')) : route.continue()))
  await loginAs('admin', '/employees')
  await expect(page.getByTestId('emp-empty')).toBeHidden()
  await expectRetry(page, 'emp-load-error', state)
  await expect(page.locator('tbody tr').first()).toBeVisible()
})

test('bulk import: a failed history is an error, not "No Imports Yet"', async ({ page, loginAs }) => {
  const state = { fail: true }
  await failGets(page, /^\/api\/imports\/batches$/, state)
  await loginAs('admin', '/employees/import')
  await expect(page.getByText('No Imports Yet')).toBeHidden()
  await expectRetry(page, 'import-batches-load-error', state)
  await expect(page.getByTestId('import-batches')).toBeVisible()
})

/* ─────────────────────────────────────────── Documents */

const DOC = { id: 990002, document_type: 'offer_letter', status: 'published', version: 1, filename: 'sweep.pdf',
  is_signed: false, download_count: 0, employee_name: 'Alice', created_at: new Date().toISOString() }

test('documents: revoking asks why and sends the reason', async ({ page, loginAs }) => {
  const alice = (await apiAs('alice')).user
  await page.route((url) => new URL(url).pathname.startsWith('/api/documents/list/'), (route) =>
    route.fulfill({ json: [DOC] }))
  const sent = []
  await page.route((url) => new URL(url).pathname === `/api/documents/${DOC.id}/revoke`, (route) => {
    sent.push(route.request().postDataJSON())
    return route.fulfill({ json: { ...DOC, status: 'revoked' } })
  })
  await loginAs('admin', `/documents?employee=${alice.id}`)
  await page.getByTestId(`doc-revoke-${DOC.id}`).click()
  const form = page.getByTestId(`doc-revoke-form-${DOC.id}`)
  await expect(form).toBeVisible()
  await page.getByTestId(`doc-revoke-confirm-${DOC.id}`).click()
  await expect(form).toContainText('Say why it is withdrawn')
  expect(sent).toHaveLength(0)
  await page.locator(`#doc-revoke-reason-${DOC.id}`).fill('Issued in error')
  await page.getByTestId(`doc-revoke-confirm-${DOC.id}`).click()
  await expect(form).toBeHidden()
  expect(sent).toEqual([{ reason: 'Issued in error' }])
})

test('documents: a failed list is an error with Try again, not "No Documents Yet"', async ({ page, loginAs }) => {
  const alice = (await apiAs('alice')).user
  const state = { fail: true }
  await failGets(page, /^\/api\/documents\/list\/\d+$/, state)
  await loginAs('admin', `/documents?employee=${alice.id}`)
  await expect(page.getByText('No Documents Yet')).toBeHidden()
  await expectRetry(page, 'documents-load-error', state)
})

/* ─────────────────────────────────────────── Exits */

test('resignation: a last day more than 180 days after the notice is refused on the form', async ({ page, loginAs }) => {
  await page.route((url) => new URL(url).pathname === '/api/exits/me', (route) =>
    route.fulfill({ json: { notice_days: 30, earliest_last_day: isoDays(30), today: isoDays(0), exit: null } }))
  const posts = []
  page.on('request', (r) => { if (r.method() === 'POST' && new URL(r.url()).pathname === '/api/exits/resign') posts.push(r.url()) })
  await loginAs('alice', '/my-exit')
  await expect(page.getByTestId('rs-form')).toBeVisible()
  await expect(page.locator('label[for="rs-reason-code"]')).toContainText('Main Reason')
  await expect(page.locator('label[for="rs-reason"]')).toContainText('In Your Words')
  await expect(page.locator('label[for="rs-last-day"]')).toContainText('Last Day You Would Like')
  await expect(page.locator('#rs-last-day')).toHaveAttribute('max', isoDays(210))
  await page.locator('#rs-last-day').fill(isoDays(240))
  await page.getByTestId('rs-continue').click()
  await expect(page.locator('#rs-last-day-error')).toContainText('At most 180 days')
  expect(posts).toHaveLength(0)
})

test('directory: the department filter reads All Departments', async ({ page, loginAs }) => {
  await loginAs('alice', '/directory')
  await expect(page.locator('option', { hasText: 'All Departments' })).toHaveCount(1)
})
