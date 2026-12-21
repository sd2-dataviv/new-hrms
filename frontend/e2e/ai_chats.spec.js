// 51 (2026-12-21): the AI Assistant keeps chats (?c=<id>), takes files and voice, and links to the pages it names.
// The API is scripted (page.route): no AI model, no saved rows. The backend side has unit tests.
import { test, expect } from './fixtures.js'

const sse = (...events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
const ON = { history: true, files: true, voice: true }
const OFF = { history: false, files: false, voice: false }
const ATTACH = { max_mb: 8, max_files: 3, accept: '.pdf,.docx,.txt,.csv,.xlsx,.jpg,.jpeg,.png,.webp' }
const iso = (d) => d.toISOString().replace(/\.\d+Z$/, 'Z')
const ago = (minutes) => iso(new Date(Date.now() - minutes * 60_000))
const yesterdayNoon = () => { const d = new Date(); d.setDate(d.getDate() - 1); d.setHours(12, 0, 0, 0); return iso(d) }
const chat = (id, title, at = ago(0)) => ({ id, title, created_at: at, updated_at: at })
const PDF = { name: 'payslip.pdf', mimeType: 'application/pdf', buffer: Buffer.from('e2e payslip') }

const plain = (text) => () => sse({ type: 'trace', id: 'e2e-chats' }, { type: 'text', text }, { type: 'done' })

/* The chat API in memory. `answer(body, state)` gives the stream for one question. */
async function mockAi(page, { features = ON, chats = [], details = {}, answer = plain('Theek hai.'), file = 200 } = {}) {
  const state = { chats: [...chats], details, asked: [], uploads: [], renamed: [], deleted: [], searches: [] }
  await page.route('**/api/ai/model', (route) => route.fulfill({
    json: { available: true, model: 'qwen2.5:7b', auto: false, features, attach: ATTACH } }))
  await page.route(/\/api\/llm\/conversations(\/[^/?]+)?(\?.*)?$/, (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const id = url.pathname.split('/conversations/')[1]
    if (!id) {
      const q = (url.searchParams.get('q') || '').toLowerCase()
      if (q) state.searches.push(q)
      const items = state.chats.filter((c) => c.title.toLowerCase().includes(q))
      return route.fulfill({ json: { items, total: items.length } })
    }
    const found = state.chats.find((c) => c.id === id)
    if (!found) return route.fulfill({ status: 404, json: { detail: 'This chat was not found' } })
    if (req.method() === 'PATCH') {
      found.title = req.postDataJSON().title
      state.renamed.push(found.title)
      return route.fulfill({ json: { id, title: found.title } })
    }
    if (req.method() === 'DELETE') {
      state.chats = state.chats.filter((c) => c.id !== id)
      state.deleted.push(id)
      return route.fulfill({ status: 204, body: '' })
    }
    return route.fulfill({ json: { ...found, messages: state.details[id] || [] } })
  })
  await page.route(/\/api\/llm\/attachments(\/.*)?$/, (route) => {
    const req = route.request()
    if (req.method() === 'POST') {
      // the browser may not show a file's body here: the page then keeps the name it chose
      const name = /filename="([^"]+)"/.exec(req.postDataBuffer()?.toString('latin1') || '')?.[1]
      state.uploads.push(name || 'file')
      return route.fulfill({ status: 201, json: { id: `f${state.uploads.length}`, ...(name ? { name } : {}), kind: 'pdf', size: 48211, status: 'ready', note: '' } })
    }
    if (req.method() === 'DELETE') return route.fulfill({ status: 204, body: '' })
    if (file !== 200) return route.fulfill({ status: file, json: { detail: 'Not found' } })
    return route.fulfill({ status: 200, contentType: 'application/pdf', body: 'e2e payslip' })
  })
  await page.route('**/api/llm/query/stream', (route) => {
    const body = route.request().postDataJSON()
    state.asked.push(body)
    return route.fulfill({ status: 200, contentType: 'text/event-stream', body: answer(body, state) })
  })
  return state
}

async function ask(page, text) {
  await page.getByLabel('Message').fill(text)
  await page.getByLabel('Send').click()
}

// Only the lists inside the page scroll, never the window
const windowStill = (page) => page.evaluate(() => window.scrollY === 0 && document.documentElement.scrollHeight <= window.innerHeight + 1)

const SAVED = [
  { id: 1, role: 'user', content: 'What does my payslip say?', created_at: ago(9),
    files: [{ id: 'f1', name: 'payslip.pdf', kind: 'pdf', size: 48211, status: 'ready' }] },
  { id: 2, role: 'assistant', content: 'Your net pay is 41,200. See HR Policies for the deductions.', created_at: ago(9), trace_id: 't9',
    steps: [{ kind: 'tool', name: 'get_attached_file', label: 'payslip.pdf', ok: true, ms: 812, at: Date.now() - 540_000 },
      { kind: 'tool', name: 'search_hr_policies', label: 'HR Policies', ok: true, ms: 412, at: Date.now() - 539_000 }],
    total_ms: 5321, links: [{ path: '/hr-policies', label: 'HR Policies', where: 'Manage › Workplace' }], stopped: false },
  { id: 3, role: 'user', content: 'Make an offer letter for Meena and add Ravi', created_at: ago(8), files: [] },
  { id: 4, role: 'document', created_at: ago(8), doc: { type: 'document', filename: 'offer_meena.html', doc_type: 'offer_letter', employee: 'Meena Shah' } },
  { id: 5, role: 'assistant', content: 'The letter is ready. I can add Ravi once you approve.', created_at: ago(8), trace_id: null,
    steps: [{ kind: 'confirm', title: 'Create employee', at: Date.now() - 480_000, ms: 0 }], total_ms: 2100, links: [], stopped: false },
  { id: 6, role: 'confirm', created_at: ago(8), state: 'approved',
    action: { id: 'a1', tool: 'create_employee', title: 'Create employee', details: [{ label: 'Name', value: 'Ravi Kumar' }], expires_at: ago(-2) } },
  { id: 7, role: 'confirm', created_at: ago(7), state: 'expired',
    action: { id: 'a2', tool: 'update_employee', title: 'Update employee', details: [{ label: 'Phone', value: '***' }], expires_at: ago(3) } },
]

test('the first question starts a saved chat: listed, in the address, and asked to be saved', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const state = await mockAi(page, {
    answer: (body, s) => {
      const first = !body.conversation_id
      if (first) s.chats.unshift(chat('c1', 'What is the leave policy?'))
      return sse({ type: 'conversation', id: 'c1', title: 'What is the leave policy?', created: first }, { type: 'trace', id: 't1' },
        { type: 'text', text: first ? 'Leave is applied for in the app.' : 'Interns get one day a month.' }, { type: 'done' })
    },
  })
  await loginAs('admin', '/llm-query')
  const rail = page.getByTestId('ai-history')
  await expect(rail.getByTestId('ai-history-empty')).toContainText('No Chats Yet')
  await ask(page, 'What is the leave policy?')
  await expect(page.getByText('Leave is applied for in the app.')).toBeVisible()
  await expect(page).toHaveURL(/\/llm-query\?c=c1$/)
  const row = rail.getByTestId('ai-history-item')
  await expect(row).toHaveCount(1)
  await expect(row).toContainText('What is the leave policy?')
  await expect(row.getByRole('link')).toHaveAttribute('aria-current', 'page')
  // the address changed under the answer: nothing was loaded again or lost
  await expect(page.getByTestId('ai-messages')).toContainText('What is the leave policy?')
  await expect(page.getByTestId('ai-chat-loading')).toHaveCount(0)
  await ask(page, 'And for interns?')
  await expect(page.getByText('Interns get one day a month.')).toBeVisible()
  await expect(page.getByText('Leave is applied for in the app.')).toBeVisible()
  expect(state.asked).toEqual([
    { question: 'What is the leave policy?', save: true },
    { question: 'And for interns?', save: true, conversation_id: 'c1' },
  ])
  expect(await windowStill(page)).toBe(true)
})

test('a saved chat opens as it was: the file, the steps, the page link, the cards', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await mockAi(page, { chats: [chat('c2', 'Payslip and offer letter')], details: { c2: SAVED } })
  await loginAs('admin', '/llm-query?c=c2')
  const list = page.getByTestId('ai-messages')
  await expect(list).toContainText('What does my payslip say?')
  await expect(page.getByTestId('ai-history-item').getByRole('link')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('ai-sent-file')).toContainText('payslip.pdf')
  await expect(page.getByText('Your net pay is 41,200.')).toBeVisible()

  const thought = page.getByTestId('ai-thought').first()
  await expect(thought).toContainText('Thought for 5s')
  await expect(thought).toContainText('2 tools')
  await thought.click()
  const steps = page.getByTestId('ai-steps').first().getByTestId('ai-step')
  await expect(steps.filter({ hasText: 'Read: payslip.pdf' })).toContainText('0.8s')
  await expect(steps.filter({ hasText: 'Looked up: HR Policies' })).toContainText('✓')

  const link = page.getByTestId('ai-links').getByTestId('ai-link')
  await expect(link).toHaveText(/Open HR Policies/)
  await expect(link).toHaveAttribute('href', '/hr-policies')
  await expect(link).toHaveAttribute('title', 'Manage › Workplace')

  await expect(list).toContainText('Offer Letter')
  await expect(list).toContainText('Meena Shah')
  const cards = page.getByTestId('ai-confirm')
  await expect(cards).toHaveCount(2)
  await expect(cards.first()).toContainText('Approved')
  await expect(cards.last()).toContainText('Expired')
  await expect(page.getByTestId('ai-approve')).toHaveCount(0)
  await expect(page.getByTestId('ai-decline')).toHaveCount(0)

  // the person's own file opens in the viewer
  await page.getByTestId('ai-sent-file').click()
  await expect(page.getByTestId('receipt-viewer')).toContainText('payslip.pdf')
  await page.getByTestId('receipt-close').click()
  await expect(page.getByTestId('receipt-viewer')).toHaveCount(0)
  expect(await windowStill(page)).toBe(true)
})

test('a file that is no longer kept says so', async ({ page, loginAs }) => {
  await mockAi(page, { chats: [chat('c2', 'Payslip and offer letter')], details: { c2: SAVED }, file: 404 })
  await loginAs('admin', '/llm-query?c=c2')
  await page.getByTestId('ai-sent-file').click()
  await expect(page.getByText('This file is no longer kept.')).toBeVisible()
  await expect(page.getByTestId('receipt-viewer')).toHaveCount(0)
})

test('a chat is renamed in its row: Enter saves, Esc leaves it', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const state = await mockAi(page, { chats: [chat('c1', 'Leave policy'), chat('c2', 'Payslip question', yesterdayNoon())] })
  await loginAs('admin', '/llm-query')
  const row = page.getByTestId('ai-history-item').filter({ hasText: 'Leave policy' })
  await row.hover()
  await row.getByTestId('ai-history-more').click()
  await page.getByTestId('ai-history-rename').click()
  const box = page.getByTestId('ai-history-title')
  await expect(box).toBeFocused()
  await box.fill('Leave rules for interns')
  await box.press('Enter')
  await expect(page.getByTestId('ai-history-item').filter({ hasText: 'Leave rules for interns' })).toHaveCount(1)
  // the row changes at once; the server hears a moment later
  await expect.poll(() => state.renamed).toEqual(['Leave rules for interns'])

  const other = page.getByTestId('ai-history-item').filter({ hasText: 'Payslip question' })
  await other.hover()
  await other.getByTestId('ai-history-more').click()
  await page.getByTestId('ai-history-rename').click()
  await page.getByTestId('ai-history-title').fill('Something else')
  await page.getByTestId('ai-history-title').press('Escape')
  await expect(page.getByTestId('ai-history-title')).toHaveCount(0)
  await expect(other).toContainText('Payslip question')
  expect(state.renamed).toHaveLength(1)
})

test('the open chat is deleted after a question, and a new chat takes its place', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const state = await mockAi(page, { chats: [chat('c2', 'Payslip and offer letter'), chat('c3', 'Holiday list', yesterdayNoon())], details: { c2: SAVED } })
  await loginAs('admin', '/llm-query?c=c2')
  await expect(page.getByTestId('ai-messages')).toContainText('What does my payslip say?')
  const row = page.getByTestId('ai-history-item').filter({ hasText: 'Payslip and offer letter' })
  await row.getByTestId('ai-history-more').click()
  await page.getByTestId('ai-history-delete').click()
  const sure = page.getByTestId('ai-delete')
  await expect(sure).toContainText('Payslip and offer letter')
  expect(state.deleted).toEqual([])
  await page.getByTestId('ai-delete-ok').click()
  await expect(row).toHaveCount(0)
  await expect(page.getByTestId('ai-history-item')).toHaveCount(1)
  await expect(page).toHaveURL(/\/llm-query$/)
  await expect(page.getByRole('heading', { name: 'How can I help today?' })).toBeVisible()
  expect(state.deleted).toEqual(['c2'])
})

test('search asks the server and shows what fits, or says nothing was found', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const state = await mockAi(page, { chats: [chat('c1', 'Leave policy'), chat('c2', 'Payslip question', yesterdayNoon()), chat('c3', 'Holiday list', ago(60 * 24 * 12))] })
  await loginAs('admin', '/llm-query')
  const rail = page.getByTestId('ai-history')
  await expect(rail.getByTestId('ai-history-item')).toHaveCount(3)
  await expect(rail).toContainText('Today')
  await expect(rail).toContainText('Yesterday')
  await expect(rail).toContainText('Earlier')
  await rail.getByTestId('ai-history-search').fill('payslip')
  await expect(rail.getByTestId('ai-history-item')).toHaveCount(1)
  await expect(rail.getByTestId('ai-history-item')).toContainText('Payslip question')
  expect(state.searches).toContain('payslip')
  await rail.getByTestId('ai-history-search').fill('zzz')
  await expect(rail.getByTestId('ai-history-empty')).toContainText('No Chat Found')
  await rail.getByTestId('ai-history-search').fill('')
  await expect(rail.getByTestId('ai-history-item')).toHaveCount(3)
})

test('a file is attached as a chip and goes with the next question', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const state = await mockAi(page, {
    answer: (body) => sse({ type: 'conversation', id: 'c9', title: 'What is my net pay?', created: !body.conversation_id }, { type: 'trace', id: 't2' },
      { type: 'status', text: 'Looking up: payslip.pdf…', tool: 'get_attached_file', label: 'payslip.pdf' },
      { type: 'tool', name: 'get_attached_file', ok: true, ms: 812, label: 'payslip.pdf' },
      { type: 'text', text: 'Net pay is 41,200.' }, { type: 'done' }),
  })
  await loginAs('admin', '/llm-query')
  await expect(page.getByTestId('ai-attach')).toBeVisible()
  await page.getByTestId('ai-file-input').setInputFiles(PDF)
  const chip = page.getByTestId('ai-file-chip')
  await expect(chip).toContainText('payslip.pdf')
  await expect(chip).toHaveAttribute('data-status', 'ready')
  await expect(chip).toContainText('Ready')
  await expect(page.getByTestId('ai-quick')).toContainText('Summarise This File')
  expect(await windowStill(page), 'chips do not stretch the page').toBe(true)

  await ask(page, 'What is my net pay?')
  await expect(page.getByText('Net pay is 41,200.')).toBeVisible()
  expect(state.uploads).toHaveLength(1)
  expect(state.asked[0]).toEqual({ question: 'What is my net pay?', save: true, attachment_ids: ['f1'] })
  await expect(chip).toHaveCount(0)
  await expect(page.getByTestId('ai-sent-file')).toContainText('payslip.pdf')
  await expect(page).toHaveURL(/\?c=c9$/)
  await page.getByTestId('ai-thought').click()
  await expect(page.getByTestId('ai-step').filter({ hasText: 'Read: payslip.pdf' })).toContainText('0.8s')

  // one tap asks about a new file; a removed file is not sent
  await page.getByTestId('ai-file-input').setInputFiles(PDF)
  await expect(chip).toHaveAttribute('data-status', 'ready')
  await page.getByTestId('ai-file-remove').click()
  await expect(chip).toHaveCount(0)
  await page.getByTestId('ai-file-input').setInputFiles(PDF)
  await expect(chip).toHaveAttribute('data-status', 'ready')
  await page.getByTestId('ai-quick').getByRole('button', { name: 'Summarise This File' }).click()
  await expect.poll(() => state.asked.length).toBe(2)
  expect(state.asked[1]).toEqual({ question: 'Summarise this file.', save: true, conversation_id: 'c9', attachment_ids: ['f3'] })
})

test('a file over the limit is refused in plain words, with no upload', async ({ page, loginAs }) => {
  const state = await mockAi(page)
  await loginAs('admin', '/llm-query')
  await page.getByTestId('ai-file-input').setInputFiles({ name: 'scan.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc(8 * 1024 * 1024 + 1) })
  await expect(page.getByTestId('ai-file-problem')).toHaveText('scan.pdf is over 8 MB. Choose a smaller file.')
  await expect(page.getByTestId('ai-file-chip')).toHaveCount(0)
  await page.getByTestId('ai-file-input').setInputFiles({ name: 'setup.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('MZ') })
  await expect(page.getByTestId('ai-file-problem')).toContainText('setup.exe cannot be read here')
  expect(state.uploads).toEqual([])
})

test('a page the answer names is one tap away', async ({ page, loginAs }) => {
  await mockAi(page, {
    features: { ...ON, history: false },
    answer: () => sse({ type: 'trace', id: 't3' }, { type: 'text', text: 'The leave rules are on the HR Policies page.' },
      { type: 'links', pages: [{ path: '/hr-policies', label: 'HR Policies', where: 'Manage › Workplace' }] }, { type: 'done' }),
  })
  await loginAs('admin', '/llm-query')
  await ask(page, 'Where are the leave rules?')
  const link = page.getByTestId('ai-links').getByTestId('ai-link')
  await expect(link).toHaveText(/Open HR Policies/)
  await expect(link).toHaveAttribute('title', 'Manage › Workplace')
  await link.click()
  await expect(page).toHaveURL(/\/hr-policies$/)
})

test('voice typing: a notice first, then the words land in the box and nothing is sent', async ({ page, loginAs }) => {
  // The browser's speech service, scripted: window.__speech.say(text, final)
  await page.addInitScript(() => {
    class FakeSpeech {
      constructor() { this.results = []; window.__speech = this }
      start() { this.on = true }
      stop() { this.on = false; this.onend?.() }
      abort() { this.on = false; this.onend?.() }
      say(text, final) {
        const one = Object.assign([{ transcript: text }], { isFinal: final })
        const last = this.results.length - 1
        if (last >= 0 && !this.results[last].isFinal) this.results[last] = one
        else this.results.push(one)
        this.onresult?.({ resultIndex: this.results.length - 1, results: this.results })
      }
    }
    delete window.SpeechRecognition
    window.webkitSpeechRecognition = FakeSpeech
  })
  const state = await mockAi(page)
  await loginAs('admin', '/llm-query')
  const box = page.getByLabel('Message')
  const mic = page.getByTestId('ai-mic')
  await box.fill('Hello')
  await expect(mic).toHaveAttribute('aria-pressed', 'false')
  await mic.click()
  const notice = page.getByTestId('ai-voice-notice')
  await expect(notice).toContainText('leaves the company server')
  await expect(mic).toHaveAttribute('aria-pressed', 'false')
  await notice.getByTestId('ai-voice-start').click()
  await expect(notice).toHaveCount(0)
  await expect(mic).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByTestId('ai-voice-line')).toContainText('Listening')

  await page.evaluate(() => window.__speech.say('what is my', false))
  await expect(box).toHaveValue('Hello what is my')
  await page.evaluate(() => window.__speech.say('what is my leave balance', true))
  await expect(box).toHaveValue('Hello what is my leave balance')
  await box.press('End')
  await box.pressSequentially('?')
  await page.evaluate(() => window.__speech.say(' and sick leave', true))
  await expect(box).toHaveValue('Hello what is my leave balance? and sick leave')

  await page.getByTestId('ai-voice-lang').selectOption('hi-IN')
  await expect.poll(() => page.evaluate(() => window.__speech.lang)).toBe('hi-IN')
  await expect(mic).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('Escape')
  await expect(mic).toHaveAttribute('aria-pressed', 'false')
  await expect(box).toHaveValue('Hello what is my leave balance? and sick leave')
  expect(state.asked).toEqual([])

  // agreed once: the next tap listens at once
  await mic.click()
  await expect(page.getByTestId('ai-voice-notice')).toHaveCount(0)
  await expect(mic).toHaveAttribute('aria-pressed', 'true')
  await mic.click()
  await expect(mic).toHaveAttribute('aria-pressed', 'false')
})

test('with the features off the page is the plain chat and sends the history itself', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  let n = 0
  const state = await mockAi(page, { features: OFF, answer: () => { n += 1; return plain(`Answer ${n}.`)() } })
  await loginAs('admin', '/llm-query')
  await expect(page.getByTestId('ai-model')).toContainText('Model:')
  await ask(page, 'First question')
  await expect(page.getByText('Answer 1.')).toBeVisible()
  await ask(page, 'Second question')
  await expect(page.getByText('Answer 2.')).toBeVisible()
  for (const id of ['ai-history', 'ai-history-open', 'ai-attach', 'ai-file-input', 'ai-mic']) {
    await expect(page.getByTestId(id), id).toHaveCount(0)
  }
  await expect(page).toHaveURL(/\/llm-query$/)
  expect(state.asked).toEqual([
    { question: 'First question', history: [] },
    { question: 'Second question', history: [{ role: 'user', content: 'First question' }, { role: 'assistant', content: 'Answer 1.' }] },
  ])
  // New Chat is in the page header when there is no chat list
  await page.getByTestId('ai-new-chat-top').click()
  await expect(page.getByRole('heading', { name: 'How can I help today?' })).toBeVisible()
})

test('a chat that is gone opens a new chat with a short notice', async ({ page, loginAs }) => {
  await mockAi(page, { chats: [chat('c1', 'Leave policy')] })
  await loginAs('admin', '/llm-query?c=gone')
  await expect(page.getByTestId('ai-notice')).toContainText('That chat is no longer here')
  await expect(page).toHaveURL(/\/llm-query$/)
  await expect(page.getByRole('heading', { name: 'How can I help today?' })).toBeVisible()
  await ask(page, 'Hello')
  await expect(page.getByTestId('ai-notice')).toHaveCount(0)
})

test('Back and Forward move between chats', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await mockAi(page, {
    chats: [chat('c1', 'Leave policy'), chat('c2', 'Payslip question', yesterdayNoon())],
    details: {
      c1: [{ id: 1, role: 'user', content: 'What is the leave policy?', created_at: ago(5), files: [] },
        { id: 2, role: 'assistant', content: 'Leave is applied for in the app.', created_at: ago(5), trace_id: null, steps: [], total_ms: 900, links: [], stopped: false }],
      c2: [{ id: 3, role: 'user', content: 'When is salary paid?', created_at: ago(30), files: [] },
        { id: 4, role: 'assistant', content: 'On the last working day.', created_at: ago(30), trace_id: null, steps: [], total_ms: 700, links: [], stopped: true }],
    },
  })
  await loginAs('admin', '/llm-query')
  const rail = page.getByTestId('ai-history')
  await rail.getByRole('link', { name: 'Leave policy' }).click()
  await expect(page.getByText('Leave is applied for in the app.')).toBeVisible()
  await rail.getByRole('link', { name: 'Payslip question' }).click()
  await expect(page.getByText('On the last working day.')).toBeVisible()
  await expect(page.getByText('Response stopped.')).toBeVisible()
  await expect(page.getByText('Leave is applied for in the app.')).toHaveCount(0)
  await page.goBack()
  await expect(page).toHaveURL(/\?c=c1$/)
  await expect(page.getByText('Leave is applied for in the app.')).toBeVisible()
  await page.goForward()
  await expect(page.getByText('On the last working day.')).toBeVisible()
  await rail.getByTestId('ai-new-chat').click()
  await expect(page).toHaveURL(/\/llm-query$/)
  await expect(page.getByRole('heading', { name: 'How can I help today?' })).toBeVisible()
  // the list can be put away and comes back from the header
  await rail.getByTestId('ai-history-close').click()
  await expect(rail).toHaveCount(0)
  await page.getByTestId('ai-history-open').click()
  await expect(rail).toBeVisible()
})

test('on a phone the chats open in a drawer and the page does not scroll @mobile', async ({ page, loginAs }) => {
  await mockAi(page, { chats: [chat('c2', 'Payslip and offer letter'), chat('c3', 'Holiday list', yesterdayNoon())], details: { c2: SAVED } })
  await loginAs('admin', '/llm-query')
  const open = page.getByTestId('ai-history-open')
  await expect(open).toBeVisible()
  await expect(page.getByTestId('ai-history')).toHaveCount(0)
  expect(await windowStill(page)).toBe(true)

  await open.click()
  const drawer = page.getByRole('dialog', { name: 'Chats' })
  await expect(drawer).toHaveAttribute('aria-modal', 'true')
  await expect(drawer.getByTestId('ai-history-item')).toHaveCount(2)
  // no hover on a touch screen: More is always shown
  if (await page.evaluate(() => matchMedia('(hover: none)').matches)) await expect(drawer.getByTestId('ai-history-more').last()).toHaveCSS('opacity', '1')
  expect(await windowStill(page), 'the drawer does not stretch the page').toBe(true)
  await page.keyboard.press('Escape')
  await expect(drawer).toHaveCount(0)
  await expect(open).toBeFocused()

  await open.click()
  await page.getByTestId('ai-history-backdrop').click({ position: { x: 400, y: 300 } })
  await expect(drawer).toHaveCount(0)

  await open.click()
  await drawer.getByRole('link', { name: 'Payslip and offer letter' }).click()
  await expect(drawer).toHaveCount(0)
  await expect(page).toHaveURL(/\?c=c2$/)
  await expect(page.getByTestId('ai-messages')).toContainText('What does my payslip say?')
  await page.getByTestId('ai-file-input').setInputFiles(PDF)
  await expect(page.getByTestId('ai-file-chip')).toHaveAttribute('data-status', 'ready')
  expect(await windowStill(page), 'a long chat with a file chip').toBe(true)
  const m = await page.evaluate(() => ({
    box: document.querySelector('textarea[aria-label=Message]').getBoundingClientRect().bottom,
    tabs: document.querySelector('[data-testid=mobile-tabbar]').getBoundingClientRect().top,
  }))
  expect(m.box, 'the message box sits above the tab bar').toBeLessThanOrEqual(m.tabs)
})
