// QA round 3: an employee's own pages on a phone: nothing wider than the screen, no page errors. @mobile
import { test, expect } from './fixtures.js'

const PAGES = ['/dashboard', '/leaves', '/leaves?tab=request', '/attendance', '/gate', '/expenses', '/my-documents',
  '/my-exit', '/payroll', '/my-profile', '/help', '/inbox']

test('@mobile Alice\'s pages fit a phone screen', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('alice', '/dashboard')
  const wide = []
  for (const path of PAGES) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    await page.waitForTimeout(800)
    const over = await page.evaluate(() => {
      const w = document.documentElement.clientWidth
      if (document.documentElement.scrollWidth <= w + 1) return null
      const el = [...document.querySelectorAll('main *')].find((e) => e.getBoundingClientRect().right > w + 1)
      return el ? `${el.tagName}.${String(el.className).slice(0, 80)}` : 'page'
    })
    if (over) wide.push(`${path}: ${over}`)
    if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/${path.replace(/[/?=]/g, '_')}.png`, fullPage: true })
  }
  expect(wide).toEqual([])
  expect(errors).toEqual([])
})
