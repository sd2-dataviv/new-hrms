// Phase 10 A: errors people can understand. An edit made on an old copy is refused
// (someone saved in between); a dropped network is retried safely (the same
// Idempotency-Key) and then explained in plain words.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, emp

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  emp = await (await admin.post('/api/employees', { data: { name: `Conflict ${TAG}`, email: `conflict.${TAG}@company.com`,
    password: 'Welcome@123', role: 'employee', designation: 'Operator' } })).json()
})

test.afterAll(async () => {
  await admin.put(`/api/employees/${emp.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('saving over someone else\'s change is refused, with a clear message', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  await page.getByPlaceholder(/^Search by name, email/).fill(`Conflict ${TAG}`)
  await page.getByRole('button', { name: `Edit Conflict ${TAG}` }).click()
  // Meanwhile another HR person changes the same employee
  expect((await admin.put(`/api/employees/${emp.id}`, { data: { designation: 'Fitter' } })).status()).toBe(200)
  await page.locator('input[value="Operator"]').first().fill('Welder')
  await page.getByRole('button', { name: /Save/ }).click()
  await expect(page.getByText(/was changed by someone else after you opened them/)).toBeVisible()
  const now = await (await admin.get(`/api/employees/${emp.id}`)).json()
  expect(now.designation).toBe('Fitter')                              // their change was not overwritten
})

test('a dropped network is retried with the same key, then explained', async ({ page, loginAs }) => {
  await loginAs('admin', '/shop-floor?tab=skills')
  const keys = []
  await page.route('**/api/shopfloor/skills', (route) => {
    if (route.request().method() !== 'POST') return route.continue()
    keys.push(route.request().headers()['idempotency-key'])
    return route.abort('internetdisconnected')
  })
  await page.locator('#sk-name').fill(`Net skill ${TAG}`)
  await page.getByRole('button', { name: 'Add skill' }).click()
  await expect(page.getByText(/Can't reach the server|You're offline/).first()).toBeVisible({ timeout: 15000 })   // the toast, and the bar
  expect(keys.length).toBe(3)                                         // the first try and two retries
  expect(new Set(keys).size).toBe(1)                                  // ... all with one Idempotency-Key
  expect(keys[0]).toMatch(/^[0-9a-f-]{20,}$/)
})
