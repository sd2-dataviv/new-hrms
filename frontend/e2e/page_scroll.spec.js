// 2026-12-21: the window's scroll on every page (components/PageScroll.jsx, Layout's fill mode).
// A new page opens at its top, the page behind an open dialog stays still, the chat pages fill the screen.
import { test, expect } from './fixtures.js'

const scrollY = (page) => page.evaluate(() => window.scrollY)

test('a page opened from the menu starts at its top, not where the last page was scrolled to', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1280, height: 600 })
  await loginAs('admin', '/dashboard')
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  expect(await scrollY(page), 'the dashboard is long enough to scroll').toBeGreaterThan(100)
  await page.locator('aside a[href="/inbox"]').first().click()
  await expect(page).toHaveURL(/\/inbox$/)
  expect(await scrollY(page)).toBe(0)
})

test('while a dialog is open the page behind it does not scroll, and it scrolls again after', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 1280, height: 600 })
  await loginAs('admin', '/dashboard')
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.evaluate(() => window.scrollTo(0, 200))
  const before = await scrollY(page)
  expect(before).toBeGreaterThan(0)
  await page.keyboard.press('Control+k')
  await expect(page.getByTestId('command-palette')).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-dialog-open', '')
  await page.mouse.move(1200, 500)        // over the dim backdrop (then the page), not the dialog or the menu
  await page.mouse.wheel(0, 600)
  await page.waitForTimeout(300)
  expect(await scrollY(page), 'the page behind stayed still').toBe(before)
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('command-palette')).toHaveCount(0)
  await expect(page.locator('html')).not.toHaveAttribute('data-dialog-open', '')
  expect(await page.evaluate(() => document.documentElement.style.overflow)).toBe('')
  await page.mouse.wheel(0, 300)
  await expect.poll(() => scrollY(page)).toBeGreaterThan(before)
})

for (const vp of [{ name: 'desktop', width: 1366, height: 768 }, { name: 'phone', width: 390, height: 844 }]) {
  test(`Hiring Conversations fills the screen; the window does not scroll (${vp.name})${vp.name === 'phone' ? ' @mobile' : ''}`, async ({ page, loginAs }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height })
    await loginAs('admin', '/hiring/conversations')
    await expect(page.getByTestId('conversations-page')).toBeVisible()
    await page.waitForLoadState('networkidle').catch(() => {})
    const m = await page.evaluate(() => ({
      y: window.scrollY, vh: window.innerHeight, docH: document.documentElement.scrollHeight,
      card: document.querySelector('[data-testid=conversations-page] .card').getBoundingClientRect(),
      tabs: ((r) => (r && r.height ? r.top : null))(document.querySelector('[data-testid=mobile-tabbar]')?.getBoundingClientRect()),
    }))
    expect(m.y).toBe(0)
    expect(m.docH, 'nothing below the screen').toBeLessThanOrEqual(m.vh + 1)
    expect(m.card.height, 'the chat box keeps a usable height').toBeGreaterThanOrEqual(20 * 16 - 1)
    expect(m.card.bottom, 'the chat box ends on screen').toBeLessThanOrEqual(m.tabs ?? m.vh)
    if (vp.name === 'phone') expect(m.tabs, 'the tab bar is there').not.toBeNull()
  })
}
