// 2026-12-21: on the AI Assistant a long chat scrolled the whole page, cut the menu off and left empty space below
// (scrollIntoView moved the window; screen-reader text escaped the list). Now only the message list scrolls.
// The answers are scripted (page.route); no AI model is needed. The last test checks every main page for the same leak.
import { test, expect } from './fixtures.js'

const sse = (...events) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
const LONG = Array.from({ length: 70 }, (_, i) => `Point ${i + 1}: leave is applied for in the app and approved by the manager.`).join('\n\n')

async function scripted(page) {
  await page.route('**/api/llm/query/stream', (route) => route.fulfill({
    status: 200, contentType: 'text/event-stream',
    body: sse({ type: 'trace', id: 'e2e-layout' }, { type: 'text', text: LONG }, { type: 'done' }),
  }))
}

async function ask(page, text) {
  await page.getByLabel('Message').fill(text)
  await page.getByLabel('Send').click()
}

// Where things are, and whether anything stretches the page past the app shell
const measure = (page) => page.evaluate(() => {
  const r = (sel) => document.querySelector(sel)?.getBoundingClientRect()
  const list = document.querySelector('[data-testid=ai-messages]')
  const tabs = r('[data-testid=mobile-tabbar]')
  return {
    scrollY: window.scrollY, vh: window.innerHeight,
    docH: document.documentElement.scrollHeight, shellBottom: r('[data-testid=app-shell]').bottom + window.scrollY,
    asideTop: r('aside').top, inputBottom: r('textarea[aria-label=Message]').bottom, tabsTop: tabs ? tabs.top : null,
    listScrolls: list.scrollHeight > list.clientHeight + 1,
    atBottom: list.scrollHeight - list.scrollTop - list.clientHeight < 2,
  }
})

test('a long chat scrolls inside the list; the page, the menu and the message box stay in place', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await scripted(page)
  await loginAs('admin', '/llm-query')
  const questions = ['What is the leave policy?', 'And for interns?', 'And for contract staff?']
  for (const [i, q] of questions.entries()) {
    await ask(page, q)
    await expect(page.getByTestId('ai-feedback')).toHaveCount(i + 1)      // that answer has finished
  }
  const m = await measure(page)
  expect(m.scrollY, 'the window does not scroll').toBe(0)
  expect(m.docH, 'nothing stretches the page').toBeLessThanOrEqual(m.vh + 1)
  expect(m.asideTop, 'the menu is not cut off').toBe(0)
  expect(m.inputBottom, 'the message box is on screen').toBeLessThanOrEqual(m.vh)
  expect(m.listScrolls).toBe(true)
  expect(m.atBottom, 'the list shows the newest answer').toBe(true)
  await expect(page.getByTestId('ai-latest')).toHaveCount(0)
})

test('scrolled up to read: Jump to Latest shows and brings the newest answer back', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await scripted(page)
  await loginAs('admin', '/llm-query')
  await ask(page, 'What is the leave policy?')
  await expect(page.getByTestId('ai-feedback')).toHaveCount(1)
  const list = page.getByTestId('ai-messages')
  await list.evaluate((el) => el.scrollTo({ top: 0 }))
  const jump = page.getByTestId('ai-latest')
  await expect(jump).toBeVisible()
  await expect(jump).toHaveText('Jump to Latest')
  expect((await measure(page)).scrollY).toBe(0)
  await jump.click()
  await expect.poll(async () => (await measure(page)).atBottom).toBe(true)
  await expect(jump).toHaveCount(0)
})

test('a short window: the window still does not scroll and the message box can be reached', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1280, height: 560 })
  await scripted(page)
  await loginAs('admin', '/llm-query')
  await ask(page, 'What is the leave policy?')
  await expect(page.getByTestId('ai-feedback')).toHaveCount(1)
  const m = await measure(page)
  expect(m.scrollY).toBe(0)
  expect(m.docH).toBeLessThanOrEqual(m.vh + 1)
  const box = page.getByLabel('Message')
  await box.scrollIntoViewIfNeeded()
  await expect(box).toBeInViewport()
  expect((await measure(page)).scrollY, 'only the page area scrolled, not the window').toBe(0)
})

test('on a phone the chat fits above the tab bar and the page does not scroll @mobile', async ({ page, loginAs }) => {
  await scripted(page)
  await loginAs('admin', '/llm-query')
  await ask(page, 'What is the leave policy?')
  await expect(page.getByTestId('ai-feedback')).toHaveCount(1)
  const m = await measure(page)
  expect(m.scrollY).toBe(0)
  expect(m.docH).toBeLessThanOrEqual(m.vh + 1)
  expect(m.listScrolls).toBe(true)
  expect(m.atBottom).toBe(true)
  expect(m.tabsTop, 'the tab bar is there').not.toBeNull()
  expect(m.inputBottom, 'the message box sits above the tab bar').toBeLessThanOrEqual(m.tabsTop)
})

// Nothing may stretch the page below the app shell (an absolute element escaping a scroll box did that here)
const PAGES = ['/dashboard', '/inbox', '/employees', '/attendance', '/leaves', '/payroll', '/organisation', '/documents',
  '/reports', '/analytics', '/hiring', '/performance', '/helpdesk', '/asset-register', '/exits', '/llm-query']

for (const vp of [{ name: 'desktop', width: 1366, height: 768 }, { name: 'phone', width: 390, height: 844 }]) {
  test(`no page is stretched past the app shell (${vp.name})${vp.name === 'phone' ? ' @mobile' : ''}`, async ({ page, loginAs }) => {
    test.setTimeout(180_000)
    await page.setViewportSize({ width: vp.width, height: vp.height })
    await loginAs('admin', '/dashboard')
    const bad = []
    for (const path of PAGES) {
      await page.goto(path)
      await page.waitForLoadState('networkidle').catch(() => {})
      await expect(page.getByTestId('app-shell')).toBeVisible()
      const m = await page.evaluate(() => ({
        docH: document.documentElement.scrollHeight,
        shellBottom: document.querySelector('[data-testid=app-shell]').getBoundingClientRect().bottom + window.scrollY,
        docW: document.documentElement.scrollWidth, vw: window.innerWidth,
      }))
      if (m.docH > m.shellBottom + 1) bad.push(`${path}: ${m.docH - Math.round(m.shellBottom)}px below the shell`)
      if (m.docW > m.vw + 1) bad.push(`${path}: ${m.docW - m.vw}px wider than the screen`)
    }
    expect(bad, bad.join('\n')).toEqual([])
  })
}
