// Plan G (2026-12-21): AI help on pages. A page shows one sparkle icon in the top bar; the panel it opens holds
// the same chat as the AI Assistant page and stays while the person moves between pages.
// The AI's API is scripted (page.route): no model, no saved rows. The pages themselves are the stack's own.
import AxeBuilder from '@axe-core/playwright'
import { test, expect, ACCOUNTS, apiAs, openMenu, sidebar } from './fixtures.js'

const sse = (...events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
const ON = { everyone: true, history: true, files: true, voice: true }
const ATTACH = { max_mb: 8, max_files: 3, accept: '.pdf,.docx,.txt,.csv,.xlsx,.jpg,.jpeg,.png,.webp' }
const now = () => new Date().toISOString().replace(/\.\d+Z$/, 'Z')
const REFUSED = 'The AI Assistant is not switched on for you. Ask HR to switch it on.'

const HR_LEAVE = ['Who is on leave today?', 'Which leave requests are pending longest?', 'What is our leave carry-forward policy?']
const MY_LEAVE = ['How many leaves do I have left?', 'Can I take leave next week?', 'What is the sandwich rule?']
const TEAM_LEAVE = ['Who in my team is on leave this week?', 'Which leave requests wait for me?']

// Every answer is kept in a chat (c1, c2 …) and reads "Reply <n>."
const saving = (body, s) => {
  const first = !body.conversation_id
  const id = first ? `c${s.chats.length + 1}` : body.conversation_id
  if (first) s.chats.unshift({ id, title: body.question, created_at: now(), updated_at: now() })
  return sse({ type: 'conversation', id, title: body.question, created: first }, { type: 'trace', id: `t${s.asked.length}` },
    { type: 'text', text: `Reply ${s.asked.length}.` }, { type: 'done' })
}
// An answer the server did not keep (no `conversation` event): the app asks what is switched on again
const unsaved = (body, s) => sse({ type: 'trace', id: `t${s.asked.length}` }, { type: 'text', text: `Reply ${s.asked.length}.` }, { type: 'done' })

/* The AI's API in memory. state.model is what GET /api/ai/model says now; `hold` keeps an answer back until it
 * resolves; state.refuse answers a question with 403. */
async function mockAi(page, { allowed = true, available = true, answer = saving, hold = null } = {}) {
  const state = { model: { allowed, available }, chats: [], asked: [], refuse: false }
  await page.route('**/api/ai/model', (route) => route.fulfill({
    json: { ...state.model, features: ON, attach: ATTACH, ...(state.model.allowed ? { model: 'qwen2.5:7b', auto: false } : {}) } }))
  await page.route(/\/api\/llm\/conversations(\/[^/?]+)?(\?.*)?$/, (route) => {
    const id = new URL(route.request().url()).pathname.split('/conversations/')[1]
    if (!id) return route.fulfill({ json: { items: state.chats, total: state.chats.length } })
    const found = state.chats.find((c) => c.id === id)
    if (!found) return route.fulfill({ status: 404, json: { detail: 'This chat was not found' } })
    return route.fulfill({ json: { ...found, messages: [] } })     // a chat opened from the server would come up empty
  })
  await page.route('**/api/llm/query/stream', async (route) => {
    const body = route.request().postDataJSON()
    state.asked.push(body)
    if (state.refuse) return route.fulfill({ status: 403, json: { detail: REFUSED } })
    if (hold) await hold
    return route.fulfill({ status: 200, contentType: 'text/event-stream', body: answer(body, state) })
  })
  return state
}

const box = (panel) => panel.getByLabel('Message', { exact: true })
async function ask(panel, text) {
  await box(panel).fill(text)
  await panel.getByLabel('Send', { exact: true }).click()
}

async function serious(page) {
  const r = await new AxeBuilder({ page }).include('[data-testid="ai-panel"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  return r.violations.filter((v) => ['serious', 'critical'].includes(v.impact)).map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)
}

const WIDE = { width: 1440, height: 900 }       // the panel is a column beside the page
const MID = { width: 1100, height: 800 }        // the panel is a drawer over the page

test('a page has one sparkle icon before the bell, with no text; only pages with AI help have it', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  await mockAi(page)
  await loginAs('admin', '/leaves')
  const icon = page.getByTestId('ai-ask')
  await expect(icon).toBeVisible()
  await expect(icon).toHaveAccessibleName('Ask AI')
  await expect(icon).toHaveText('')
  await expect(icon).toHaveAttribute('title', 'Ask AI (Alt+A)')
  await expect(icon).toHaveAttribute('aria-expanded', 'false')
  await expect(page.getByText('Ask AI', { exact: true })).toHaveCount(0)       // no label, no chip, no other AI button
  const m = await icon.evaluate((el) => {
    const bell = el.nextElementSibling?.querySelector('button')
    const a = el.getBoundingClientRect()
    const b = bell?.getBoundingClientRect()
    return { bell: bell?.getAttribute('aria-label') || '', w: a.width, h: a.height, bw: b?.width, bh: b?.height, svg: el.querySelectorAll('svg').length }
  })
  expect(m.bell, 'the bell is the next thing in the top bar').toMatch(/^Notifications/)
  expect(m.svg).toBe(1)
  expect(Math.abs(m.w - m.bw), 'as wide as the bell').toBeLessThanOrEqual(1)
  expect(Math.abs(m.h - m.bh), 'as high as the bell').toBeLessThanOrEqual(1)

  // a page that is not in the list, and the AI Assistant page itself: no icon
  await page.goto('/directory')
  await expect(sidebar(page).locator('a[href="/llm-query"]')).toBeVisible()      // allowed, and known by now
  await expect(icon).toHaveCount(0)
  await page.goto('/llm-query')
  await expect(page.getByTestId('ai-page')).toBeVisible()
  await expect(page.getByLabel('Message', { exact: true })).toBeVisible()
  await expect(icon).toHaveCount(0)
})

test('Alt+A and the icon open the panel; the page\'s questions are offered and one tap asks, with the page in the request', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  const state = await mockAi(page)
  await loginAs('admin', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  const palette = page.getByTestId('command-palette')
  await expect(icon).toBeVisible()

  // not while another dialog is open
  await page.keyboard.press('Control+k')
  await expect(palette).toBeVisible()
  await page.keyboard.press('Alt+KeyA')
  await page.waitForTimeout(200)
  await expect(panel).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(palette).toHaveCount(0)

  await page.keyboard.press('Alt+KeyA')
  await expect(panel).toBeVisible()
  await expect(panel).toHaveAttribute('data-mode', 'docked')
  await expect(panel).toHaveRole('complementary')
  await expect(icon).toHaveAttribute('aria-expanded', 'true')
  await expect(icon).toHaveAttribute('aria-controls', 'ai-panel')
  await page.keyboard.press('Alt+KeyA')
  await expect(panel).toHaveCount(0)

  await icon.click()
  await expect(panel.getByRole('heading', { name: 'AI Assistant' })).toBeVisible()
  await expect(panel.getByTestId('ai-panel-new')).toHaveAccessibleName('New Chat')
  await expect(panel.getByTestId('ai-panel-full')).toHaveAccessibleName('Open Full Chat')
  await expect(panel.getByTestId('ai-panel-close')).toHaveAccessibleName('Close')
  await expect(panel.getByTestId('ai-panel-context')).toHaveText('On: Leaves')
  await expect(panel.getByTestId('ai-panel-drop')).toHaveAccessibleName("Don't Use This Page")
  await expect(panel.getByTestId('ai-panel-foot')).toContainText('Answers use only what you are allowed to see. HR can review questions and answers.')
  await expect(box(panel)).toBeFocused()
  await expect(box(panel)).toHaveAttribute('placeholder', 'Ask about this page…')

  // beside the page: a column of its own, the top bar is not covered, no sideways scroll
  const m = await page.evaluate(() => {
    const p = document.querySelector('[data-testid=ai-panel]').getBoundingClientRect()
    const bar = document.querySelector('[data-testid=app-shell] > div > header').getBoundingClientRect()
    const root = document.documentElement
    return { left: p.left, right: p.right, top: p.top, w: p.width, h: p.height, bar: bar.right, cw: root.clientWidth, vh: window.innerHeight, docW: root.scrollWidth }
  })
  expect(m.bar, 'the top bar ends where the panel begins').toBeLessThanOrEqual(m.left + 1)
  expect(m.right).toBeLessThanOrEqual(m.cw + 1)
  expect(m.top).toBe(0)
  expect(Math.abs(m.h - m.vh)).toBeLessThanOrEqual(1)
  expect(m.w).toBeGreaterThanOrEqual(320)
  expect(m.w).toBeLessThanOrEqual(384)
  expect(m.docW, 'the window does not scroll sideways').toBeLessThanOrEqual(m.cw)

  // HR in Manage: HR's questions for Leaves; one tap asks
  const asks = panel.getByTestId('ai-panel-ask')
  await expect(asks).toHaveText(HR_LEAVE)
  await expect(panel.getByTestId('ai-panel-asks')).toContainText('Suggested For This Page')
  await asks.first().click()
  await expect(panel.getByTestId('ai-messages')).toContainText(HR_LEAVE[0])
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  await expect(asks).toHaveCount(0)
  expect(state.asked).toEqual([{ question: HR_LEAVE[0], save: true, page: { path: '/leaves', space: 'manage' } }])
})

test('× on the context line: the next question carries no page; Use This Page and a new chat bring it back', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  const state = await mockAi(page)
  await loginAs('admin', '/leaves')
  await page.getByTestId('ai-ask').click()
  const panel = page.getByTestId('ai-panel')
  const context = panel.getByTestId('ai-panel-context')
  await expect(panel.getByTestId('ai-panel-ask')).toHaveText(HR_LEAVE)
  await panel.getByTestId('ai-panel-drop').click()
  await expect(context).toContainText('Not using this page.')
  await expect(panel.getByTestId('ai-panel-asks')).toHaveCount(0)       // no page: no heading without questions
  await ask(panel, 'What is the notice period?')
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  expect(state.asked).toEqual([{ question: 'What is the notice period?', save: true }])

  await panel.getByTestId('ai-panel-use').click()
  await expect(context).toHaveText('On: Leaves')
  await ask(panel, 'And the sandwich rule?')
  await expect(panel.getByText('Reply 2.')).toBeVisible()
  expect(state.asked[1]).toEqual({ question: 'And the sandwich rule?', save: true, conversation_id: 'c1', page: { path: '/leaves', space: 'manage' } })

  // left out for this chat only
  await panel.getByTestId('ai-panel-drop').click()
  await expect(context).toContainText('Not using this page.')
  await panel.getByTestId('ai-panel-new').click()
  await expect(context).toHaveText('On: Leaves')
  await expect(panel.getByTestId('ai-panel-ask')).toHaveText(HR_LEAVE)
})

test('the chat stays while the person moves between pages, and the context line follows the page', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  const state = await mockAi(page)
  await loginAs('admin', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  const context = panel.getByTestId('ai-panel-context')
  await icon.click()
  await expect(panel.getByTestId('ai-panel-ask')).toHaveText(HR_LEAVE)
  await panel.getByTestId('ai-panel-ask').first().click()
  await expect(panel.getByText('Reply 1.')).toBeVisible()

  await sidebar(page).locator('a[href="/attendance"]').click()
  await expect(page).toHaveURL(/\/attendance$/)
  await expect(panel).toBeVisible()
  await expect(context).toHaveText('On: Attendance')
  await expect(panel.getByTestId('ai-messages')).toContainText(HR_LEAVE[0])
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  await ask(panel, 'Who was late?')
  await expect(panel.getByText('Reply 2.')).toBeVisible()
  expect(state.asked[1]).toEqual({ question: 'Who was late?', save: true, conversation_id: 'c1', page: { path: '/attendance', space: 'manage' } })

  // a page without AI help: the open panel stays, with no context line; the icon is not there
  const menu = await openMenu(page)
  await menu.locator('a[href="/directory"]').click()
  await expect(page).toHaveURL(/\/directory$/)
  await expect(panel).toBeVisible()
  await expect(context).toHaveCount(0)
  await expect(icon).toHaveCount(0)
  await expect(panel.getByText('Reply 2.')).toBeVisible()
  await ask(panel, 'And today?')
  await expect(panel.getByText('Reply 3.')).toBeVisible()
  expect(state.asked[2]).toEqual({ question: 'And today?', save: true, conversation_id: 'c1' })
  await panel.getByTestId('ai-panel-close').click()
  await expect(panel).toHaveCount(0)
  await page.keyboard.press('Alt+KeyA')            // only where the icon shows
  await page.waitForTimeout(200)
  await expect(panel).toHaveCount(0)
})

test('New Chat empties the panel; Open Full Chat lands on the AI Assistant page with the chat', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  const state = await mockAi(page)
  await loginAs('admin', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  // no saved chat yet: the plain address
  await icon.click()
  await expect(panel.getByTestId('ai-panel-ask')).toHaveCount(3)
  await panel.getByTestId('ai-panel-full').click()
  await expect(page).toHaveURL(/\/llm-query$/)
  await expect(page.getByTestId('ai-suggestions')).toBeVisible()
  await expect(panel).toHaveCount(0)
  await page.goBack()
  await expect(page).toHaveURL(/\/leaves$/)

  await icon.click()
  await ask(panel, 'First question')
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  await panel.getByTestId('ai-panel-new').click()
  await expect(panel.getByText('Reply 1.')).toHaveCount(0)
  await expect(panel.getByTestId('ai-panel-ask')).toHaveCount(3)
  await expect(box(panel)).toBeFocused()
  await ask(panel, 'Second question')
  await expect(panel.getByText('Reply 2.')).toBeVisible()
  expect(state.asked.map((b) => b.conversation_id || null), 'each began a chat of its own').toEqual([null, null])

  await panel.getByTestId('ai-panel-full').click()
  await expect(page).toHaveURL(/\/llm-query\?c=c2$/)
  await expect(panel).toHaveCount(0)
  const full = page.getByTestId('ai-page')
  await expect(full.getByTestId('ai-messages')).toContainText('Second question')
  await expect(full.getByText('Reply 2.')).toBeVisible()
  await expect(full.getByText('Reply 1.')).toHaveCount(0)
  await expect(page.locator('[data-testid="ai-history-item"][data-id="c2"]').getByRole('link')).toHaveAttribute('aria-current', 'page')
  await expect(icon).toHaveCount(0)
  expect(await page.evaluate(() => window.scrollY === 0 && document.documentElement.scrollHeight <= window.innerHeight + 1)).toBe(true)
})

test('an employee gets the icon on Leaves with their own questions, and the AI Assistant in their menu', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  const state = await mockAi(page)
  await loginAs('alice', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  await expect(icon).toBeVisible()
  await expect(icon).toHaveAccessibleName('Ask AI')
  await icon.click()
  const asks = panel.getByTestId('ai-panel-ask')
  await expect(asks).toHaveText(MY_LEAVE)
  await asks.first().click()
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  // one space: the page is named, no space
  expect(state.asked).toEqual([{ question: MY_LEAVE[0], save: true, page: { path: '/leaves' } }])

  // the menu item opens the full page with the chat in hand
  const link = sidebar(page).locator('a[href="/llm-query"]')
  await expect(link).toContainText('AI Assistant')
  await link.click()
  await expect(page).toHaveURL(/\/llm-query\?c=c1$/)
  const full = page.getByTestId('ai-page')
  await expect(full.getByTestId('ai-messages')).toContainText(MY_LEAVE[0])
  await expect(full.getByText('Reply 1.')).toBeVisible()
  await expect(page.getByTestId('ai-model')).toHaveCount(0)             // the model's name is HR's to see
  // a new chat there: an employee's own four
  await page.getByTestId('ai-new-chat').click()
  await expect(page).toHaveURL(/\/llm-query$/)
  const own = page.getByTestId('ai-suggestions')
  await expect(own).toHaveAttribute('data-who', 'me')
  await expect(own.getByRole('button')).toHaveCount(4)
  await expect(own).toContainText('Leave Balance')
  await expect(own).toContainText('How many leaves do I have left?')
  await expect(own).toContainText('Explain my last payslip')
})

test('a manager gets the team\'s questions in Manage, and the request says which space', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  const state = await mockAi(page)
  await loginAs('carol', '/leaves')
  await page.getByTestId('ai-ask').click()
  const panel = page.getByTestId('ai-panel')
  const asks = panel.getByTestId('ai-panel-ask')
  await expect(page.getByTestId('nav-space-me')).toHaveAttribute('aria-pressed', 'true')
  await expect(asks).toHaveText(MY_LEAVE)
  await page.getByTestId('nav-space-manage').click()
  await expect(asks).toHaveText(TEAM_LEAVE)
  await asks.first().click()
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  expect(state.asked).toEqual([{ question: TEAM_LEAVE[0], save: true, page: { path: '/leaves', space: 'manage' } }])
})

test('an open profile goes with the question: the context line names the employee', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  const hr = await apiAs('admin')
  const alice = (await (await hr.get('/api/employees')).json()).find((e) => e.email === ACCOUNTS.alice.email)
  await hr.dispose()
  expect(alice, 'the demo employee is in the list').toBeTruthy()
  const state = await mockAi(page)
  await loginAs('admin', `/employees/${alice.id}`)
  await page.getByTestId('ai-ask').click()
  const panel = page.getByTestId('ai-panel')
  const context = panel.getByTestId('ai-panel-context')
  await expect(context).toHaveText(`On: Employees · ${alice.name}`)
  const asks = panel.getByTestId('ai-panel-ask')
  await expect(asks).toHaveText(['Summarise this employee', 'How was their attendance this month?', 'How many leaves do they have left?'])
  await asks.first().click()
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  expect(state.asked[0]).toEqual({ question: 'Summarise this employee', save: true,
    page: { path: `/employees/${alice.id}`, space: 'manage', record: { kind: 'employee', id: String(alice.id), label: alice.name } } })

  // back on the list nobody is open
  await sidebar(page).locator('a[href="/employees"]').click()
  await expect(page).toHaveURL(/\/employees$/)
  await expect(context).toHaveText('On: Employees')
  await ask(panel, 'Who joined this month?')
  await expect(panel.getByText('Reply 2.')).toBeVisible()
  expect(state.asked[1].page).toEqual({ path: '/employees', space: 'manage' })
})

test('not switched on for this person: no icon, no menu item, and the AI Assistant page says so', async ({ page, loginAs }) => {
  const state = await mockAi(page, { allowed: false })
  await loginAs('alice', '/leaves')
  const menu = await openMenu(page)
  await expect(menu.locator('a[href="/leaves"]')).toBeVisible()
  await expect(menu.locator('a[href="/llm-query"]')).toHaveCount(0)
  await expect(page.getByTestId('ai-ask')).toHaveCount(0)
  await page.keyboard.press('Alt+KeyA')
  await page.waitForTimeout(200)
  await expect(page.getByTestId('ai-panel')).toHaveCount(0)

  await page.goto('/llm-query')
  const off = page.getByTestId('ai-off')
  await expect(off).toContainText('The AI Assistant Is Not Switched On For You')
  await expect(off).toContainText('Ask HR to switch it on.')
  await expect(page.getByLabel('Message', { exact: true })).toHaveCount(0)
  await expect(page.getByTestId('ai-suggestions')).toHaveCount(0)
  await expect(page.getByTestId('ai-history')).toHaveCount(0)
  expect(state.asked).toEqual([])
})

test('the AI is not available: no icon; switched off or down while the panel is open, the panel says so', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  const state = await mockAi(page, { available: false, answer: unsaved })
  await loginAs('admin', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  const link = sidebar(page).locator('a[href="/llm-query"]')
  await expect(link).toBeVisible()                  // allowed: the menu item is there
  await expect(icon).toHaveCount(0)

  state.model.available = true
  await page.reload()
  await icon.click()
  await expect(box(panel)).toBeFocused()
  // it goes down while the panel is open
  state.model.available = false
  await ask(panel, 'Hello')
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  const down = panel.getByTestId('ai-panel-unavailable')
  await expect(down).toContainText('The AI is not available right now.')
  await expect(icon).toHaveCount(0)
  state.model.available = true
  await down.getByRole('button', { name: 'Try again' }).click()
  await expect(down).toHaveCount(0)
  await expect(icon).toBeVisible()

  // refused: the server's own sentence; then switched off for this person
  state.refuse = true
  await ask(panel, 'Hello again')
  await expect(panel.getByRole('alert')).toContainText(REFUSED)
  state.model.allowed = false
  await ask(panel, 'Once more')
  await expect(panel.getByTestId('ai-off')).toContainText('The AI Assistant Is Not Switched On For You')
  await expect(icon).toHaveCount(0)
  await expect(link).toHaveCount(0)
})

test('Esc closes the panel and the focus is back on the icon; axe finds no serious issue in the open panel', async ({ page, loginAs }) => {
  await page.setViewportSize(WIDE)
  await mockAi(page)
  await loginAs('admin', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  const palette = page.getByTestId('command-palette')
  await icon.click()
  await expect(box(panel)).toBeFocused()
  await expect(panel.getByTestId('ai-panel-ask')).toHaveText(HR_LEAVE)
  expect(await serious(page), 'the empty panel').toEqual([])
  await panel.getByTestId('ai-panel-ask').first().click()
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  await expect(panel.getByTestId('ai-feedback')).toBeVisible()
  expect(await serious(page), 'the panel with an answer').toEqual([])

  // a dialog on top has Esc first
  await box(panel).focus()
  await page.keyboard.press('Control+k')
  await expect(palette).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(palette).toHaveCount(0)
  await expect(panel).toBeVisible()

  await box(panel).focus()
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  await expect(icon).toBeFocused()
  await expect(icon).toHaveAttribute('aria-expanded', 'false')
  // the chat is kept: the icon opens it again
  await page.keyboard.press('Enter')
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  await panel.getByTestId('ai-panel-close').click()
  await expect(panel).toHaveCount(0)
  await expect(icon).toBeFocused()
})

test('below 1280 px the panel is a drawer over the page: a dialog that keeps Tab inside and closes on its backdrop', async ({ page, loginAs }) => {
  await page.setViewportSize(MID)
  await mockAi(page)
  await loginAs('admin', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  await icon.click()
  await expect(panel).toHaveAttribute('data-mode', 'drawer')
  await expect(panel).toHaveRole('dialog')
  await expect(panel).toHaveAttribute('aria-modal', 'true')
  await expect(panel).toHaveAccessibleName('AI Assistant')
  await expect(page.locator('html')).toHaveAttribute('data-dialog-open', '')    // the page behind is held still
  await expect(box(panel)).toBeFocused()
  await panel.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished)).then(() => null))
  expect(await serious(page), 'the drawer').toEqual([])

  const seen = new Set()
  for (const key of ['Tab', 'Shift+Tab']) {
    for (let i = 0; i < 14; i += 1) {
      await page.keyboard.press(key)
      await expect(panel.locator(':focus'), `${key} ${i + 1} stays in the panel`).toHaveCount(1)
      seen.add(await panel.locator(':focus').evaluate((el) => el.getAttribute('data-testid') || el.getAttribute('aria-label') || el.tagName))
    }
  }
  expect(seen.has('ai-panel-new')).toBe(true)
  expect(seen.has('ai-panel-close')).toBe(true)
  expect(seen.size).toBeGreaterThan(4)

  await page.getByTestId('ai-panel-backdrop').click({ position: { x: 20, y: 300 } })
  await expect(panel).toHaveCount(0)
  await expect(icon).toBeFocused()
  await expect(page).toHaveURL(/\/leaves$/)
  await expect(page.locator('html')).not.toHaveAttribute('data-dialog-open', '')
})

test('an answer goes on while the person changes the page: the drawer closes, the chat does not', async ({ page, loginAs }) => {
  await page.setViewportSize(MID)
  let release
  const hold = new Promise((done) => { release = done })
  const state = await mockAi(page, { hold })
  await loginAs('admin', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  await icon.click()
  await expect(panel.getByTestId('ai-panel-ask')).toHaveText(HR_LEAVE)
  await panel.getByTestId('ai-panel-ask').first().click()
  await expect(panel.getByTestId('ai-live')).toBeVisible()
  await expect(box(panel)).toBeEnabled()
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  await sidebar(page).locator('a[href="/attendance"]').click()
  await expect(page).toHaveURL(/\/attendance$/)
  release()
  await icon.click()
  await expect(panel.getByTestId('ai-panel-context')).toHaveText('On: Attendance')
  await expect(panel.getByTestId('ai-messages')).toContainText(HR_LEAVE[0])
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  expect(state.asked).toEqual([{ question: HR_LEAVE[0], save: true, page: { path: '/leaves', space: 'manage' } }])

  // closed and opened again: the chat is kept
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  await icon.click()
  await expect(panel.getByText('Reply 1.')).toBeVisible()
})

test('on a phone the panel is a sheet above the tab bar: nothing is wider than the screen and the window does not scroll @mobile', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  await mockAi(page)
  await loginAs('alice', '/leaves')
  const icon = page.getByTestId('ai-ask')
  const panel = page.getByTestId('ai-panel')
  const tabs = page.getByTestId('mobile-tabbar')
  await expect(icon).toBeVisible()
  // the top bar still fits at 360 px with the icon in it
  const bar = await page.evaluate(() => {
    const h = document.querySelector('[data-testid=app-shell] > div > header')
    const kids = [...h.children].map((c) => c.getBoundingClientRect()).filter((r) => r.width > 0)
    return { scroll: h.scrollWidth, client: h.clientWidth, right: Math.max(...kids.map((r) => r.right)), left: Math.min(...kids.map((r) => r.left)),
      vw: window.innerWidth, docW: document.documentElement.scrollWidth }
  })
  expect(bar.scroll, 'the top bar does not overflow').toBeLessThanOrEqual(bar.client)
  expect(bar.right).toBeLessThanOrEqual(bar.vw)
  expect(bar.left).toBeGreaterThanOrEqual(0)
  expect(bar.docW).toBeLessThanOrEqual(bar.vw)

  await icon.click()
  await expect(panel).toHaveAttribute('data-mode', 'sheet')
  await expect(panel).toHaveRole('dialog')
  await expect(panel.getByRole('heading', { name: 'AI Assistant' })).toBeFocused()     // not the message box: its keyboard would cover the questions
  await expect(panel.getByTestId('ai-panel-ask')).toHaveText(MY_LEAVE)
  await expect(page.locator('html')).toHaveAttribute('data-dialog-open', '')
  await panel.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished)).then(() => null))
  const measure = () => page.evaluate(() => {
    const el = document.querySelector('[data-testid=ai-panel]')
    const p = el.getBoundingClientRect()
    const vw = window.innerWidth
    const wide = [...el.querySelectorAll('*')].filter((n) => { const r = n.getBoundingClientRect(); return r.width > 0 && (r.right > vw + 1 || r.left < -2) })
      .map((n) => n.getAttribute('data-testid') || n.className || n.tagName)
    const small = [...el.querySelectorAll('header button, [data-testid=ai-panel-ask], [data-testid=ai-panel-drop]')]
      .filter((n) => n.getBoundingClientRect().height < 44).map((n) => n.getAttribute('data-testid'))
    return { top: p.top, left: p.left, right: p.right, bottom: p.bottom, vw, wide, small, y: window.scrollY,
      tabs: document.querySelector('[data-testid=mobile-tabbar]').getBoundingClientRect().top, docW: document.documentElement.scrollWidth }
  })
  const check = (m, when) => {
    expect([m.top, m.left], when).toEqual([0, 0])
    expect(m.right, when).toBe(m.vw)
    expect(Math.abs(m.bottom - m.tabs), `${when}: the sheet ends at the tab bar`).toBeLessThanOrEqual(1)
    expect(m.wide, `${when}: nothing is wider than the screen`).toEqual([])
    expect(m.docW, when).toBeLessThanOrEqual(m.vw)
    expect(m.y, `${when}: the window did not scroll`).toBe(0)
  }
  const empty = await measure()
  check(empty, 'the empty sheet')
  expect(empty.small, '44 px touch targets').toEqual([])

  await panel.getByTestId('ai-panel-ask').first().click()
  await expect(panel.getByText('Reply 1.')).toBeVisible()
  await expect(panel.getByTestId('ai-feedback')).toBeVisible()
  check(await measure(), 'with an answer')

  // the tab bar stays in reach: a tab puts the sheet away, and the chat is still there on that page
  await tabs.locator('a[href="/attendance"]').click()
  await expect(page).toHaveURL(/\/attendance$/)
  await expect(panel).toHaveCount(0)
  await expect(page.locator('html')).not.toHaveAttribute('data-dialog-open', '')
  await icon.click()
  await expect(panel.getByTestId('ai-panel-context')).toHaveText('On: Attendance')
  await expect(panel.getByText('Reply 1.')).toBeVisible()
})
