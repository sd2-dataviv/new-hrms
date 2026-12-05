// AI-4 (2026-11-26): 👍 / 👎 on an answer, and HR's AI Insights page. The API answers are scripted (page.route),
// so the pages are tested without waiting on the AI model; the backend side has unit tests.
import { test, expect } from './fixtures.js'

const sse = (...events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')

test('a 👎 with a reason goes to HR', async ({ page, loginAs }) => {
  let sent = null
  await page.route('**/api/llm/query/stream', (route) => route.fulfill({ status: 200, contentType: 'text/event-stream',
    body: sse({ type: 'trace', id: 't123' }, { type: 'tool', name: 'get_daily_punches', ok: true, ms: 300 },
      { type: 'text', text: 'Aaj Sahil 09:40 par aaya.' }, { type: 'done' }) }))
  await page.route('**/api/llm/traces/t123/feedback', (route) => { sent = route.request().postDataJSON(); return route.fulfill({ json: { ok: true } }) })
  await loginAs('admin', '/llm-query')
  await page.getByLabel('Message').fill('aaj kaun aaya?')
  await page.getByLabel('Send').click()
  await expect(page.getByText('Aaj Sahil 09:40 par aaya.')).toBeVisible()
  await page.getByTestId('ai-thumbs-down').click()
  await page.getByTestId('ai-feedback-note').fill('Ansh bhi aaya tha')
  await page.getByTestId('ai-feedback-send').click()
  await expect(page.getByTestId('ai-feedback-sent')).toBeVisible()
  expect(sent).toEqual({ rating: -1, note: 'Ansh bhi aaya tha' })
})

const INSIGHTS = { days: 7, questions: 12, people: 3, p50_ms: 14200, p95_ms: 41000, outcomes: { answered: 9, approval: 1, error: 1, timeout: 1 },
  error_rate: 0.167, tokens: { input: 52000, output: 1800 }, per_day: [{ day: '2026-11-25', questions: 5, answered: 4, timeout: 1 }, { day: '2026-11-26', questions: 7, answered: 5, approval: 1, error: 1 }],
  tools: [{ name: 'get_camera_log', calls: 4, failed: 0, p50_ms: 900 }], approvals: { approved: 1, declined: 2 }, feedback: { up: 2, down: 1 },
  apps: [{ client_id: 'c1', name: 'Claude', calls: 30, refused: 2, people: 1 }] }
const TRACE = { id: 'tr1', kind: 'ask', employee: { id: 1, name: 'HR Head' }, question: 'aaj camera par kaun dikha?', outcome: 'answered', ms: 15000,
  tools: ['get_camera_log'], rating: -1, rating_note: 'Ansh missing', started_at: '2026-11-26T05:00:00', answer: 'Sahil dikha.', model: 'qwen2.5:7b',
  offered: ['get_camera_log'], routing: { get_camera_log: 0.61 }, error: null, input_tokens: 3100, output_tokens: 40, eval_case: null,
  steps: [{ kind: 'model', at: 0, ms: 9000, ok: true, calls: ['get_camera_log'], 'gen_ai.usage.input_tokens': 1500, 'gen_ai.usage.output_tokens': 20 },
    { kind: 'tool', name: 'get_camera_log', at: 9000, ms: 900, ok: true, args: { date: '2026-11-26' } },
    { kind: 'model', at: 9900, ms: 5100, ok: true, calls: [] }] }

test('HR sees how the assistant does, opens a question and makes it a check', async ({ page, loginAs }) => {
  let check = null
  await page.route('**/api/ai/insights?*', (route) => route.fulfill({ json: INSIGHTS }))
  await page.route('**/api/ai/traces?*', (route) => route.fulfill({ json: [TRACE] }))
  await page.route('**/api/ai/traces/tr1', (route) => route.fulfill({ json: TRACE }))
  await page.route('**/api/ai/traces/tr1/eval-case', (route) => { check = route.request().postDataJSON(); return route.fulfill({ status: 201, json: { id: 7 } }) })
  await page.route('**/api/ai/eval-cases', (route) => route.fulfill({ json: [] }))
  await loginAs('admin', '/ai-insights')
  await expect(page.getByTestId('ai-stat-questions')).toContainText('12')
  await expect(page.getByTestId('ai-stat-time')).toContainText('14.2 s')
  await expect(page.getByTestId('ai-stat-errors')).toContainText('17%')
  await expect(page.getByTestId('ai-apps-table')).toContainText('Claude')
  await page.getByTestId('ai-trace-tr1').click()
  const view = page.getByTestId('ai-trace')
  await expect(view.getByTestId('ai-trace-question')).toHaveText('aaj camera par kaun dikha?')
  await expect(view.getByTestId('ai-trace-steps').locator('li')).toHaveCount(3)
  await expect(view).toContainText('Ansh missing')
  await view.getByTestId('ai-trace-words').fill('Sahil, Ansh')
  await view.getByTestId('ai-trace-make-check').click()
  await expect.poll(() => check).toEqual({ must_include: ['Sahil', 'Ansh'] })
})

test('AI Insights is for HR only', async ({ page, loginAs }) => {
  await loginAs('alice', '/ai-insights')
  await expect(page).toHaveURL(/\/dashboard/)
})
