// Roadmap 28 L: HR tries WhatsApp self-service as Alice in the test chat (nothing leaves the server): the menu,
// the leave balance, and a leave request step by step. The request is rejected through the API at the end.
import { test, expect, apiAs } from './fixtures.js'

let admin, alice, aliceId, before, features
const day = new Date()
day.setDate(day.getDate() + 10)
while ([0, 6].includes(day.getDay())) day.setDate(day.getDate() + 1)
const ISO = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`
const TYPED = `${day.getDate()} ${day.toLocaleString('en-US', { month: 'short' })}`

// Alice's open leave on that day (a run before may have left one)
async function rejectOnDay() {
  const rows = await (await admin.get(`/api/leaves/history/${aliceId}`)).json()
  for (const r of rows.filter((x) => ['pending', 'pending_hr'].includes(x.status) && x.start_date <= ISO && x.end_date >= ISO)) {
    await admin.put(`/api/leaves/${r.id}/reject`, { data: { note: 'test clean-up' } })
  }
  // an approved one left by another spec blocks the day too (37: HR can cancel it)
  for (const r of rows.filter((x) => x.status === 'approved' && x.start_date <= ISO && x.end_date >= ISO)) {
    await admin.put(`/api/leaves/${r.id}/cancel`, { data: { reason: 'test clean-up' } })
  }
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  alice = await apiAs('alice')
  aliceId = alice.user.id
  before = await (await alice.get('/api/auth/me')).json()
  await alice.put(`/api/employees/${aliceId}`, { data: { whatsapp_opt_in: true, language: 'en' } })
  features = (await (await admin.get('/api/messaging/self-service')).json()).features
  await admin.put('/api/messaging/self-service', { data: { features: { balance: true, apply: true } } })
  await rejectOnDay()
})

test.afterAll(async () => {
  await rejectOnDay()
  if (features) await admin.put('/api/messaging/self-service', { data: { features } })
  await alice.put(`/api/employees/${aliceId}`, { data: { whatsapp_opt_in: !!before?.whatsapp_opt_in, language: before?.language || 'en' } })
  await admin.dispose()
  await alice.dispose()
})

test('HR chats as Alice: the menu, the leave balance and a leave request that is never sent', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/messaging')
  await page.getByTestId('msg-tab-selfservice').click()
  await expect(page.getByTestId('msg-tab-selfservice')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('wa-settings')).toBeVisible()
  await expect(page.getByTestId('wa-link-state')).toContainText('Meta:')   // §57: the webhook is set by the root

  await page.getByTestId('wa-test-employee').selectOption(String(aliceId))
  await expect(page.getByTestId('wa-test-employee').locator('option:checked')).toContainText('Alice Johnson')
  const log = page.getByTestId('wa-chat-log')
  await expect(log).toHaveAttribute('role', 'log')
  const opt = (name) => log.getByRole('button', { name, exact: true }).last()
  const reply = async (click) => {
    const [r] = await Promise.all([
      page.waitForResponse((x) => x.url().endsWith('/api/messaging/self-service/test') && x.request().method() === 'POST'),
      click(),
    ])
    expect(r.ok(), await r.text()).toBeTruthy()
  }

  await page.getByTestId('wa-test-text').fill('hi')
  await reply(() => page.getByTestId('wa-test-send').click())
  await expect(log.getByTestId('wa-bubble-me').last()).toHaveText('hi')
  await expect(opt('Leave balance')).toBeVisible()
  await expect(opt('Apply for leave')).toBeVisible()

  await reply(() => opt('Leave balance').click())
  await expect(log.getByTestId('wa-bubble-me').last()).toHaveText('Leave balance')
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('Your leave balance')

  await reply(() => opt('Apply for leave').click())
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('Which leave?')
  await reply(() => opt('Casual').click())
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('Which dates?')
  await page.getByTestId('wa-test-text').fill(TYPED)
  await reply(() => page.getByTestId('wa-test-send').click())
  await reply(() => opt('Full day').click())
  await reply(() => opt('Skip').click())
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('Send the request?')
  await reply(() => opt('Confirm').click())
  // HR's test chat never acts as the employee (2026-12-08 sweep)
  await expect(log.getByTestId('wa-bubble-bot').last()).toContainText('The test chat shows replies only')

  await page.getByTestId('wa-conv-refresh').click()
  await expect(page.getByTestId(`wa-conv-test-${aliceId}`)).toContainText('Alice Johnson')
  await page.getByTestId('wa-test-clear').click()
  await expect(log.getByTestId('wa-bubble-bot')).toHaveCount(0)
  expect(errors).toEqual([])
})
