// AI-1 (2026-11-24): the AI Assistant page shows a change as an Approve card and the steps it took.
// The answers are scripted (page.route), so the page is tested without waiting on the AI model.
import { test, expect } from './fixtures.js'

const sse = (...events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
const ACTION = { id: 'a1b2c3', tool: 'create_employee', title: 'Create employee', expires_at: new Date(Date.now() + 600e3).toISOString(),
  details: [{ label: 'Name', value: 'Ravi Kumar' }, { label: 'Email', value: 'ravi@company.com' }, { label: 'Password', value: '***' }] }

test('a change waits for Approve, then the assistant goes on', async ({ page, loginAs }) => {
  let approved = 0
  await page.route('**/api/llm/query/stream', (route) => route.fulfill({
    status: 200, contentType: 'text/event-stream',
    body: sse({ type: 'confirm', ...ACTION }, { type: 'done' }),
  }))
  await page.route('**/api/llm/actions/a1b2c3/approve', (route) => {
    approved += 1
    return route.fulfill({ status: 200, contentType: 'text/event-stream',
      body: sse({ type: 'tool', name: 'create_employee', ok: true, ms: 420 }, { type: 'text', text: 'Ravi Kumar ban gaye.' }, { type: 'done' }) })
  })
  await loginAs('admin', '/llm-query')
  await page.getByLabel('Message').fill('Ravi Kumar ko naya employee banao')
  await page.getByLabel('Send').click()
  const card = page.getByTestId('ai-confirm')
  await expect(card).toContainText('The assistant wants to: Create employee')
  await expect(card).toContainText('Ravi Kumar')
  await expect(card).toContainText('***')
  await card.getByTestId('ai-approve').click()
  await expect(card).toContainText('Approved')
  await expect(card.getByTestId('ai-approve')).toHaveCount(0)
  await expect(page.getByText('Ravi Kumar ban gaye.')).toBeVisible()
  await page.getByTestId('ai-thought').last().click()
  await expect(page.getByTestId('ai-steps').last().getByTestId('ai-step').filter({ hasText: 'Did: create employee' })).toContainText('0.4s')
  expect(approved).toBe(1)
})

test('Decline: nothing runs and the card says so', async ({ page, loginAs }) => {
  await page.route('**/api/llm/query/stream', (route) => route.fulfill({
    status: 200, contentType: 'text/event-stream', body: sse({ type: 'confirm', ...ACTION }, { type: 'done' }) }))
  await page.route('**/api/llm/actions/a1b2c3/decline', (route) => route.fulfill({
    status: 200, contentType: 'text/event-stream', body: sse({ type: 'text', text: 'Theek hai, nahi banaya.' }, { type: 'done' }) }))
  await loginAs('admin', '/llm-query')
  await page.getByLabel('Message').fill('Ravi Kumar ko naya employee banao')
  await page.getByLabel('Send').click()
  await page.getByTestId('ai-decline').click()
  await expect(page.getByTestId('ai-confirm')).toContainText('Declined')
  await expect(page.getByText('Theek hai, nahi banaya.')).toBeVisible()
})

test('a read answer shows the tools it used (older events without a label)', async ({ page, loginAs }) => {
  await page.route('**/api/llm/query/stream', (route) => route.fulfill({
    status: 200, contentType: 'text/event-stream',
    body: sse({ type: 'status', text: 'Looking up: get daily punches…' }, { type: 'tool', name: 'get_daily_punches', ok: true, ms: 380 },
      { type: 'text', text: 'Aaj 3 log present hain.' }, { type: 'done' }) }))
  await loginAs('admin', '/llm-query')
  await page.getByLabel('Message').fill('aaj kaun present hai?')
  await page.getByLabel('Send').click()
  await expect(page.getByText('Aaj 3 log present hain.')).toBeVisible()
  await expect(page.getByTestId('ai-thought')).toContainText('1 tool')
  await page.getByTestId('ai-thought').click()
  await expect(page.getByTestId('ai-step').filter({ hasText: 'Looked up: daily punches' })).toContainText('0.4s')
  await expect(page.getByTestId('ai-confirm')).toHaveCount(0)
})

test('the steps of an answer: a summary line that opens a timeline', async ({ page, loginAs }) => {
  await page.route('**/api/llm/query/stream', (route) => route.fulfill({
    status: 200, contentType: 'text/event-stream',
    body: sse({ type: 'trace', id: 't1' },
      { type: 'status', text: 'Looking up: get leave balance…', tool: 'get_leave_balance', label: 'Leave balance' },
      { type: 'tool', name: 'get_leave_balance', ok: true, ms: 420, label: 'Leave balance' },
      { type: 'status', text: 'Looking up: list holidays…', tool: 'list_holidays', label: 'Holidays' },
      { type: 'tool', name: 'list_holidays', ok: false, ms: 50, label: 'Holidays' },
      { type: 'text', text: 'Aapke paas ' }, { type: 'text', text: '8 din ki chhutti bachi hai.' }, { type: 'done' }) }))
  await loginAs('admin', '/llm-query')
  await page.getByLabel('Message').fill('meri kitni chhutti bachi hai?')
  await page.getByLabel('Send').click()
  await expect(page.getByText('Aapke paas 8 din ki chhutti bachi hai.')).toBeVisible()
  await expect(page.getByTestId('ai-live')).toHaveCount(0)
  const thought = page.getByTestId('ai-thought')
  await expect(thought).toContainText('Thought for')
  await expect(thought).toContainText('2 tools')
  await expect(thought).toContainText('✗ 1')
  await expect(thought).toHaveAttribute('aria-expanded', 'false')
  await expect(page.getByTestId('ai-steps')).toBeHidden()
  await thought.click()
  await expect(thought).toHaveAttribute('aria-expanded', 'true')
  const row = page.getByTestId('ai-step').filter({ hasText: 'Leave balance' })
  await expect(row).toContainText('Looked up: Leave balance')
  await expect(row).toContainText('0.4s')
  await expect(row).toContainText('✓')
  await expect(page.getByTestId('ai-step').filter({ hasText: 'Holidays' })).toContainText('✗')
  await expect(page.getByTestId('ai-step').filter({ hasText: 'Wrote the answer' })).toHaveCount(1)
})
