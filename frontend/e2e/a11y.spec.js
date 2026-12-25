// Phase 17 E: WCAG 2.1 AA, checked with axe-core on the main pages (HR, a worker on a phone, the sign-in page).
// "serious" and "critical" issues fail the test; the rest are listed in the report.
import fs from 'node:fs'
import AxeBuilder from '@axe-core/playwright'
import { test, expect } from './fixtures.js'

const HR_PAGES = ['/dashboard', '/inbox', '/employees', '/attendance', '/leaves', '/payroll', '/expenses', '/help', '/helpdesk',
  '/asset-register', '/my-documents', '/performance', '/okrs', '/feedback', '/feed', '/surveys', '/surveys/admin', '/awards',
  '/job-changes', '/pay-revisions', '/report-builder', '/reports', '/security', '/privacy', '/privacy/admin', '/my-profile',
  '/directory', '/org-chart', '/timesheets', '/shifts', '/organisation', '/compliance', '/tax/admin',
  '/payroll?tab=incentives', '/payroll?tab=incentives&view=plans', '/payroll?tab=payouts']   // roadmap 73
const WORKER_PAGES = ['/dashboard', '/punch', '/attendance', '/leaves', '/payroll', '/expenses', '/help', '/my-documents',
  '/my-profile', '/feed', '/surveys', '/performance', '/tax', '/security', '/privacy']
const OUT = process.env.A11Y_REPORT || ''

async function scan(page, path) {
  await page.goto(path)
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.waitForTimeout(600)
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  if (OUT) {
    for (const v of r.violations) {
      fs.appendFileSync(OUT, `${JSON.stringify({ path, id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.slice(0, 5).map((n) => `${n.target.join(' ')} :: ${n.html.slice(0, 140)} :: ${(n.any[0]?.message || '').slice(0, 90)}`) })}
`)
    }
  }
  return r.violations.filter((v) => ['serious', 'critical'].includes(v.impact))
}



test('sign-in page', async ({ page }) => {
  const bad = await scan(page, '/login')
  expect(bad.map((v) => v.id)).toEqual([])
})

test('HR pages (desktop)', async ({ page, loginAs }) => {
  test.setTimeout(600_000)
  await loginAs('admin', '/dashboard')
  const bad = []
  for (const p of HR_PAGES) for (const v of await scan(page, p)) bad.push(`${p}: ${v.id}`)
  expect(bad).toEqual([])
})

test('worker pages (phone)', async ({ browser }) => {
  test.setTimeout(600_000)
  const { apiLogin } = await import('./fixtures.js')
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const s = await apiLogin('alice')
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  const bad = []
  for (const p of WORKER_PAGES) for (const v of await scan(page, p)) bad.push(`${p}: ${v.id}`)
  await ctx.close()
  expect(bad).toEqual([])
})
