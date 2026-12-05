// Phase 7 B: WhatsApp / SMS in test mode (nothing leaves the server). An
// employee says yes on their dashboard; HR sends a test message and sees it in
// the log, in the employee's language.
import { test, expect, apiAs } from './fixtures.js'

let admin, alice, me

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await admin.put('/api/messaging/settings', { data: { provider: 'test', channel: 'whatsapp' } })   // never a real provider here
  alice = await apiAs('alice')
  me = await (await alice.get('/api/auth/me')).json()
  await admin.put(`/api/employees/${me.id}`, { data: { phone: '+919811111111' } })
})

test.afterAll(async () => {
  await alice.put(`/api/employees/${me.id}`, { data: { whatsapp_opt_in: false } })
  await admin.dispose()
  await alice.dispose()
})

test('an employee says yes to WhatsApp messages on their dashboard', async ({ page, loginAs }) => {
  await loginAs('alice', '/dashboard')
  const card = page.getByTestId('message-consent')
  await expect(card).toContainText('+919811111111')
  await card.getByRole('checkbox').check()
  await expect(page.getByText('You will get messages on WhatsApp / SMS')).toBeVisible()
  expect((await (await alice.get('/api/auth/me')).json()).whatsapp_opt_in).toBe(true)
})

test('HR sends a test message and sees it in the log', async ({ page, loginAs }) => {
  await loginAs('admin', '/messaging')
  await expect(page.locator('#msg-provider')).toHaveValue('test')
  await expect(page.getByText(/Test mode: messages are written to the log/)).toBeVisible()
  await page.locator('#msg-test').selectOption(String(me.id))
  await page.getByRole('button', { name: 'Send test' }).click()
  await expect(page.getByText('Test message: test')).toBeVisible()
  await expect(page.getByTestId('messaging-log')).toContainText('this is a test message from HR')
})
