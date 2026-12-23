// 61 (47 E): the assistant's cards on the employee's Home ("For You"): a drafted check-out correction sent to the
// approver, links, "Explain It" that opens the AI panel with the question asked, and Not Now.
// /api/my-cards, the correction POST and the AI are scripted; the Home page is the stack's own.
import AxeBuilder from '@axe-core/playwright'
import { test, expect } from './fixtures.js'

const CHECKOUT = { key: 'checkout:2026-12-22', kind: 'checkout', tone: 'warning', title: 'No Check-out on Mon 22 Dec',
  text: 'You checked in at 09:02 and the camera last saw you at 18:31.',
  action: { type: 'correction', date: '2026-12-22', logout_time: '18:31', reason: 'Forgot to check out; the camera saw me leave at 18:31' } }
const LEAVE = { key: 'leave:EL:2026', kind: 'leave', tone: 'info', title: '3 Earned Leave Day(s) Lapse on 31 Dec',
  text: 'Use them before the year ends.', action: { type: 'link', to: '/leaves', label: 'Apply for Leave' } }
const PAYSLIP = { key: 'payslip:2026-11', kind: 'payslip', tone: 'info', title: 'Your November 2026 Payslip Is Ready', text: 'Net pay is credited.',
  action: { type: 'ask', question: 'Explain my payslip for November 2026: what each line is and why my net pay is what it is.',
    label: 'Explain It', link: '/payroll', link_label: 'Open Payslip' } }

async function mockCards(page, cards) {
  const s = { cards: [...cards], dismissed: [], sent: [], fail: null }
  await page.route('**/api/my-cards', (route) => route.fulfill({ json: { cards: s.cards } }))
  await page.route('**/api/my-cards/dismiss', (route) => {
    const { key } = route.request().postDataJSON()
    s.dismissed.push(key)
    s.cards = s.cards.filter((c) => c.key !== key)
    return route.fulfill({ json: { ok: true } })
  })
  await page.route('**/api/attendance/corrections', (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    if (s.fail) return route.fulfill(s.fail)
    s.sent.push(route.request().postDataJSON())
    s.cards = s.cards.filter((c) => c.kind !== 'checkout')
    return route.fulfill({ status: 201, json: { id: 1, status: 'pending' } })
  })
  return s
}

async function mockAi(page) {
  const asked = []
  await page.route('**/api/ai/model', (route) => route.fulfill({
    json: { allowed: true, available: true, model: 'qwen2.5:7b', auto: false, features: { everyone: true, history: false, files: false, voice: false } } }))
  await page.route('**/api/llm/query/stream', (route) => {
    asked.push(route.request().postDataJSON())
    return route.fulfill({ status: 200, contentType: 'text/event-stream', body: 'data: {"type":"text","text":"Here is your payslip."}\n\ndata: {"type":"done"}\n\n' })
  })
  return asked
}

test('For You: the drafted correction is checked and sent to the approver; the card goes', async ({ page, loginAs }) => {
  const s = await mockCards(page, [CHECKOUT, LEAVE])
  await loginAs('alice', '/dashboard')
  const box = page.getByTestId('my-cards')
  await expect(box).toContainText('For You')
  const card = page.getByTestId('my-card-checkout')
  await expect(card).toContainText('No Check-out on Mon 22 Dec')
  await expect(card.getByLabel('Check-Out Time')).toHaveValue('18:31')
  await expect(card.getByLabel('Reason')).toHaveValue(CHECKOUT.action.reason)

  await card.getByLabel('Reason').fill('abc')
  await card.getByTestId('my-card-send').click()
  await expect(card.getByText('Write at least 5 characters')).toBeVisible()
  await expect(card.getByLabel('Reason')).toBeFocused()
  expect(s.sent).toEqual([])

  await card.getByLabel('Check-Out Time').fill('18:45')
  await card.getByLabel('Reason').fill('Left by the side gate at 18:45')
  await card.getByTestId('my-card-send').click()
  await expect(page.getByText('Sent to your approver')).toBeVisible()
  expect(s.sent).toEqual([{ date: '2026-12-22', logout_time: '18:45', reason: 'Left by the side gate at 18:45' }])
  await expect(page.getByTestId('my-card-checkout')).toHaveCount(0)
  await expect(page.getByTestId('my-card-leave')).toBeVisible()

  const r = await new AxeBuilder({ page }).include('[data-testid="my-cards"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  expect(r.violations.filter((v) => ['serious', 'critical'].includes(v.impact)).map((v) => v.id)).toEqual([])
})

test('a refused correction shows the server\'s words in the card', async ({ page, loginAs }) => {
  const s = await mockCards(page, [CHECKOUT])
  s.fail = { status: 409, json: { detail: 'A correction for this day is already waiting' } }
  await loginAs('alice', '/dashboard')
  await page.getByTestId('my-card-send').click()
  await expect(page.getByTestId('my-card-error')).toHaveText('A correction for this day is already waiting')
})

test('Not Now hides a card; the last one gone hides the section; a link card opens its page', async ({ page, loginAs }) => {
  const s = await mockCards(page, [LEAVE, CHECKOUT])
  await loginAs('alice', '/dashboard')
  await page.getByTestId('my-card-checkout').getByTestId('my-card-not-now').click()
  await expect(page.getByTestId('my-card-checkout')).toHaveCount(0)
  expect(s.dismissed).toEqual(['checkout:2026-12-22'])
  const leave = page.getByTestId('my-card-leave')
  await expect(leave.getByTestId('my-card-link')).toHaveAttribute('href', '/leaves')
  await leave.getByTestId('my-card-not-now').click()
  await expect(page.getByTestId('my-cards')).toHaveCount(0)

  s.cards = [LEAVE]
  await page.reload()
  await page.getByTestId('my-card-leave').getByTestId('my-card-link').click()
  await expect(page).toHaveURL(/\/leaves$/)
})

test('Explain It opens the AI panel with the question asked; Open Payslip links to the payslip', async ({ page, loginAs }) => {
  await mockCards(page, [PAYSLIP])
  const asked = await mockAi(page)
  await loginAs('alice', '/dashboard')
  const card = page.getByTestId('my-card-payslip')
  await expect(card.getByTestId('my-card-link')).toHaveAttribute('href', '/payroll')
  await card.getByTestId('my-card-ask').click()
  const panel = page.getByTestId('ai-panel')
  await expect(panel).toBeVisible()
  await expect(panel).toContainText(PAYSLIP.action.question)
  await expect(panel).toContainText('Here is your payslip.')
  expect(asked.map((b) => b.question)).toEqual([PAYSLIP.action.question])
})

test('no cards: no section at all; an error is a small line with Try Again', async ({ page, loginAs }) => {
  await mockCards(page, [])
  await loginAs('alice', '/dashboard')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByTestId('my-cards')).toHaveCount(0)

  await page.unroute('**/api/my-cards')
  let fail = true
  await page.route('**/api/my-cards', (route) => (fail ? route.fulfill({ status: 500, json: { detail: 'boom' } }) : route.fulfill({ json: { cards: [LEAVE] } })))
  await page.reload()
  const err = page.getByTestId('my-cards-error')
  await expect(err).toContainText('Could not load your suggestions.')
  fail = false
  await err.getByRole('button', { name: 'Try Again' }).click()
  await expect(page.getByTestId('my-card-leave')).toBeVisible()
})

test('the cards fit a phone: no sideways scroll, 44 px buttons @mobile', async ({ page, loginAs }) => {
  await mockCards(page, [CHECKOUT, PAYSLIP])
  await loginAs('alice', '/dashboard')
  await expect(page.getByTestId('my-cards')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true)
  for (const id of ['my-card-send', 'my-card-not-now']) {
    const h = await page.getByTestId(id).first().evaluate((el) => el.getBoundingClientRect().height)
    expect(h).toBeGreaterThanOrEqual(44)
  }
})
