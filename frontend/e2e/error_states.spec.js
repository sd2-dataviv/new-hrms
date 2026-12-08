// What people see when something goes wrong: a load that fails shows the reason
// (with the reference) and "Try again" works without a reload; a refused action
// keeps the item with its reason; being offline is said in plain words.
import { test, expect, apiAs } from './fixtures.js'

const problem = (status, detail) => ({
  status, contentType: 'application/problem+json',
  body: JSON.stringify({ type: '/errors/x', title: 'Error', status, code: 'internal_error', detail, request_id: 'qa-ref-1234' }),
})

test('a list that fails to load can be retried', async ({ page, loginAs }) => {
  let fail = true
  await page.route('**/api/workflow/automations', (route) =>
    (fail && route.request().method() === 'GET' ? route.fulfill(problem(500, 'Something went wrong on our side.')) : route.continue()))
  await loginAs('admin', '/workflow?tab=automations')
  const err = page.getByTestId('automations-load-error')
  await expect(err).toBeVisible({ timeout: 20000 })                         // after the client's own retries
  await expect(err).toContainText('qa-ref-1234')                            // the reference to quote to support
  fail = false
  await err.getByRole('button', { name: 'Try again' }).click()
  await expect(err).toBeHidden()
  await expect(page.getByTestId('au-new')).toBeVisible()
})

test('custom fields: a failed load is not shown as "no fields"', async ({ page, loginAs }) => {
  await page.route('**/api/custom-fields*', (route) => route.fulfill(problem(403, 'Not allowed')))
  await loginAs('admin', '/organisation?tab=custom-fields')
  await expect(page.getByTestId('custom-fields-load-error')).toContainText('Not allowed')
  await expect(page.getByText('No custom fields yet')).toBeHidden()
})

test('an approval refused by the server keeps the item, with the reason', async ({ page, loginAs }) => {
  const a = await apiAs('alice')
  // a free weekday within the booking limit (end of next year)
  let lv = {}
  for (let i = 0; i < 8 && !lv.id; i++) {
    const d = new Date(Date.UTC(2027, 1 + Math.floor(Math.random() * 10), 1 + Math.floor(Math.random() * 25)))
    while ([0, 6].includes(d.getUTCDay())) d.setUTCDate(d.getUTCDate() + 1)
    const iso = d.toISOString().slice(0, 10)
    lv = await (await a.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: iso, end_date: iso,
      reason: 'Error test' } })).json()
  }
  expect(lv.id, JSON.stringify(lv)).toBeTruthy()
  await a.dispose()
  await page.route(`**/api/leaves/${lv.id}/approve`, (route) => route.fulfill(problem(409, 'This leave was already decided by HR')))
  await loginAs('carol', '/inbox')
  const row = page.getByTestId(`inbox-leave-${lv.id}`)
  await row.getByRole('button', { name: /^Approve/ }).click()
  await expect(page.getByTestId(`inbox-error-leave-${lv.id}`)).toContainText('already decided by HR')
  await expect(row).toBeVisible()
  await page.unroute(`**/api/leaves/${lv.id}/approve`)
  const admin = await apiAs('admin')
  await admin.put(`/api/leaves/${lv.id}/reject`, { data: { note: 'test clean-up' } })
  await admin.dispose()
})

test('saving while offline says so in plain words', async ({ page, loginAs, context }) => {
  await loginAs('admin', '/workflow?tab=reminders')
  await expect(page.getByTestId('sla-form')).toBeVisible()
  await context.setOffline(true)
  await expect(page.getByTestId('app-offline-banner')).toBeVisible()             // said before anyone presses Save
  await page.locator('#sla-leave-remind').fill('20')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(/You're offline|Can't reach the server/).first()).toBeVisible({ timeout: 20000 })
  await expect(page.getByRole('button', { name: 'Save' })).toBeEnabled()    // not stuck spinning
  await context.setOffline(false)
  await expect(page.getByTestId('app-offline-banner')).toBeHidden()
})
