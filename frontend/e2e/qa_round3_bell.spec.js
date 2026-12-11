// Round 3 tester: "Mark all read" in the bell worked only on the second click. One tap on a phone (and one
// click on a computer) marks everything read at once, before the server answers.
import { test, expect, apiAs, dbValue } from './fixtures.js'

let alice, aliceId

test.beforeAll(async () => {
  alice = await apiAs('alice')
  aliceId = (await (await alice.get('/api/auth/me')).json()).id
})

test.afterAll(async () => {
  await alice.post('/api/notifications/me/read-all')
  await alice.dispose()
})

for (const [name, tag] of [['a computer', ''], ['a phone', ' @mobile']]) {
  test(`one ${name === 'a phone' ? 'tap' : 'click'} on Mark All Read, on ${name}${tag}`, async ({ page, loginAs }) => {
    dbValue(`insert into notifications(employee_id, title, message, category, is_read, created_at)
      select ${aliceId}, 'Bell check ' || g, 'Round 3', 'general', false, now() at time zone 'utc' from generate_series(1, 4) g`)
    await loginAs('alice', '/dashboard')
    await page.route('**/api/notifications/me/read-all', async (r) => { await new Promise((ok) => setTimeout(ok, 1500)); await r.continue() })
    const bell = page.getByRole('button', { name: /^Notifications, \d+ unread/ }).locator('visible=true').first()
    await bell.click()
    await expect(page.getByText('Bell check 1').first()).toBeVisible()
    await page.getByTestId('bell-mark-all').click()
    await expect(page.getByRole('button', { name: 'Notifications', exact: true }).locator('visible=true').first()).toBeVisible({ timeout: 1000 })
    await expect(page.getByTestId('bell-mark-all')).toHaveCount(0)
    await page.screenshot({ path: test.info().outputPath('bell.png') })
    await expect.poll(async () => (await (await alice.get('/api/notifications/me/unread-count')).json()).unread_count).toBe(0)
  })
}
