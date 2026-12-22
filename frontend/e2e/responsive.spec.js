// Every page at phone, tablet and desktop width: nothing wider than the screen, no
// console errors, and a screenshot per size for a person to look at
// (test-results/responsive/<page>-<size>.png). New phases add their pages to PAGES.
import { test, expect } from './fixtures.js'

const SIZES = { phone: { width: 390, height: 844 }, tablet: { width: 768, height: 1024 }, desktop: { width: 1280, height: 800 } }
const PAGES = [
  // [name, who, path, a selector that shows the page has loaded]
  ['inbox', 'carol', '/inbox', 'role=heading[name="Inbox"]'],
  ['workflow-standin', 'carol', '/workflow?tab=stand-in', '[data-testid="delegation-form"]'],
  ['workflow-reminders', 'admin', '/workflow?tab=reminders', '[data-testid="sla-form"]'],
  ['workflow-automations', 'admin', '/workflow?tab=automations', '[data-testid="au-new"]'],
  ['custom-fields', 'admin', '/organisation?tab=custom-fields', '[data-testid="custom-field-form"]'],
  ['employees', 'admin', '/employees', 'text=Add Employee'],
  ['dashboard-employee', 'alice', '/dashboard', 'main'],
  ['journeys-people', 'admin', '/journeys?tab=people', '[data-testid="start-journey-form"]'],
  ['journeys-templates', 'admin', '/journeys?tab=templates', '[data-testid="tpl-new"]'],
  ['journeys-owners', 'admin', '/journeys?tab=owners', '[data-testid="owners-form"]'],
  ['journeys-tasks', 'alice', '/journeys?tab=tasks', 'main'],
  ['joiners', 'admin', '/joiners', '[data-testid="jn-add"]'],
  ['joiners-add', 'admin', '/joiners?add=1', '[data-testid="joiner-form"]'],
  ['exits', 'admin', '/exits', '[data-testid="exits-page"]'],
  ['my-exit', 'bob', '/my-exit', '[data-testid="my-exit-page"]'],
  ['expenses', 'alice', '/expenses', '[data-testid="expenses-page"]'],
  ['expenses-trips', 'alice', '/expenses?tab=trips', '[data-testid="expenses-page"]'],
  ['expenses-new-trip', 'alice', '/expenses?new=trip', '[data-testid="exp-trip-form"]'],
  ['expenses-team', 'carol', '/expenses?tab=team', '[data-testid="expenses-page"]'],
  ['expenses-all', 'admin', '/expenses?tab=all', '[data-testid="expenses-page"]'],
  ['expenses-reports', 'admin', '/expenses?tab=reports', '[data-testid="expenses-page"]'],
  ['expenses-policy', 'admin', '/expenses?tab=policy', '[data-testid="exp-policy-save"]'],
  ['tax', 'alice', '/tax', '[data-testid="tax-page"]'],
  ['tax-admin', 'admin', '/tax/admin', '[data-testid="taxadmin-page"]'],
  ['tax-admin-rules', 'admin', '/tax/admin?tab=rules', '[data-testid="taxadmin-rules"]'],
  ['my-documents', 'alice', '/my-documents', '[data-testid="mydocs-page"]'],
  ['my-documents-policies', 'alice', '/my-documents?tab=policies', '[data-testid="mydocs-page"]'],
  ['documents-check', 'admin', '/documents/check', '[data-testid="docscheck-page"]'],
  ['help', 'alice', '/help', '[data-testid="help-page"]'],
  ['helpdesk', 'admin', '/helpdesk', '[data-testid="helpdesk-page"]'],
  ['helpdesk-articles', 'admin', '/helpdesk?tab=articles', '[data-testid="ar-new"]'],
  ['my-assets', 'alice', '/my-assets', '[data-testid="myassets-page"]'],
  ['assets', 'admin', '/asset-register', '[data-testid="assets-page"]'],
  ['assets-reports', 'admin', '/asset-register?tab=reports', '[data-testid="assets-page"]'],
]
const IGNORE = [/Download the React DevTools/, /favicon/, /\[vite\]/, /service worker/i, /net::ERR_ABORTED/]

for (const [name, who, path, ready] of PAGES) {
  for (const [size, viewport] of Object.entries(SIZES)) {
    test(`${name} fits a ${size} (${viewport.width}px)`, async ({ page, loginAs }) => {
      const errors = []
      page.on('console', (m) => { if (m.type() === 'error' && !IGNORE.some((r) => r.test(m.text()))) errors.push(m.text()) })
      page.on('pageerror', (e) => errors.push(String(e)))
      await page.setViewportSize(viewport)
      await loginAs(who, path)
      await expect(page.locator(ready).first()).toBeVisible()
      await page.waitForLoadState('networkidle')
      const over = await page.evaluate(() => {
        const w = document.documentElement.clientWidth
        const wide = [...document.querySelectorAll('body *')].filter((el) => {
          const r = el.getBoundingClientRect()
          const s = getComputedStyle(el)
          if (!r.width || s.position === 'fixed' || el.closest('[data-allow-scroll], .overflow-x-auto, .overflow-auto')) return false
          return r.right > w + 1
        }).slice(0, 5).map((el) => `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''}.${String(el.className).split(' ').slice(0, 3).join('.')} right=${Math.round(el.getBoundingClientRect().right)}`)
        return { page: document.documentElement.scrollWidth - w, wide }
      })
      await page.screenshot({ path: `test-results/responsive/${name}-${size}.png`, fullPage: true })
      expect(over.page, `page scrolls sideways by ${over.page}px; widest: ${over.wide.join(' | ')}`).toBeLessThanOrEqual(1)
      expect(errors, errors.join('\n')).toEqual([])
    })
  }
}
