// Roadmap 28 P: my calendar link on My profile; HR's Slack and Teams channels and accounting apps on Integrations.
import { test, expect, apiAs } from './fixtures.js'

test.afterAll(async () => {
  const alice = await apiAs('alice')
  await alice.delete('/api/calendar-feeds/mine')
  await alice.dispose()
})

test('My profile: Get link shows a calendar address once', async ({ page, loginAs }) => {
  await loginAs('alice', '/my-profile')
  const card = page.getByTestId('calendar-feeds')
  await expect(card).toContainText('Anyone with the link can see it')
  await card.getByTestId('cal-make-mine').click()
  await expect(card.getByTestId('cal-url-mine')).toHaveValue(/\.ics$/)
  await expect(card.getByRole('link', { name: 'Add to Google Calendar' })).toBeVisible()
  await expect(card.getByTestId('cal-state-mine')).toContainText('Active')
})

test('Integrations: HR sees the Slack and Teams section', async ({ page, loginAs }) => {
  await loginAs('admin', '/integrations?tab=chat')
  const box = page.getByTestId('chat-channels')
  await expect(box).toContainText('never reasons, pay or personal details')
  await expect(box.getByTestId('chat-form')).toBeVisible()
  await box.locator('#ch-new-kind').selectOption('teams')
  await expect(box.getByTestId('ch-new-help')).toContainText('Workflows app')
})

test('Integrations: HR sees the Accounting apps tab and the Tally fields', async ({ page, loginAs }) => {
  await loginAs('admin', '/integrations?tab=apps')
  await expect(page.getByRole('tab', { name: 'Accounting apps' })).toHaveAttribute('aria-selected', 'true')
  const box = page.getByTestId('accounting-apps')
  const form = box.getByTestId('app-form')
  await expect(form).toBeVisible()
  await expect(form.locator('#app-new-client_id')).toBeVisible()
  await form.locator('#app-new-kind').selectOption('tally')
  await expect(form.locator('#app-new-tally_url')).toBeVisible()
  await expect(form.locator('#app-new-tally_company')).toBeVisible()
  await expect(form.locator('#app-new-client_id')).toHaveCount(0)
  await expect(box.getByTestId('app-new-help')).toContainText('TallyPrime acts as Server')
})
