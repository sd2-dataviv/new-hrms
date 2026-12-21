// Phase 7 C: the workers' screens in Hindi and Arabic (right to left). Every
// message has all three languages with the same {placeholders}; the sign-in page
// switches language; an employee's saved language follows them; their own
// payslips show in it.
import { test, expect, apiAs, openMenu } from './fixtures.js'
import common from '../src/i18n/messages/common.js'
import nav from '../src/i18n/messages/nav.js'
import punch from '../src/i18n/messages/punch.js'
import kiosk from '../src/i18n/messages/kiosk.js'
import login from '../src/i18n/messages/login.js'
import worker from '../src/i18n/messages/worker.js'
import payslip from '../src/i18n/messages/payslip.js'
import ai from '../src/i18n/messages/ai.js'
import sign from '../src/i18n/messages/sign.js'
import advance from '../src/i18n/messages/advance.js'

const AREAS = { common, nav, punch, kiosk, login, worker, payslip, ai, sign, advance }
const holes = (s) => (String(s).match(/\{[a-z_]+\}/gi) || []).sort().join(',')

test('every message is in English, Hindi and Arabic, with the same placeholders', () => {
  const problems = []
  for (const [area, m] of Object.entries(AREAS)) {
    for (const key of Object.keys(m.en)) {
      for (const lang of ['hi', 'ar']) {
        if (!(key in (m[lang] || {}))) problems.push(`${area}: ${key} missing in ${lang}`)
        else if (holes(m[lang][key]) !== holes(m.en[key])) problems.push(`${area}: ${key} placeholders differ in ${lang}`)
      }
    }
    for (const lang of ['hi', 'ar']) for (const key of Object.keys(m[lang] || {})) if (!(key in m.en)) problems.push(`${area}: ${key} only in ${lang}`)
  }
  expect(problems).toEqual([])
  expect(Object.keys(punch.en).length).toBeGreaterThan(10)
  expect(Object.keys(kiosk.en).length).toBeGreaterThan(10)
  expect(Object.keys(login.en).length).toBeGreaterThan(10)
})

test('the sign-in page switches to Hindi and to Arabic (right to left)', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Language').selectOption('hi')
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi')
  await expect(page.getByRole('button', { name: login.hi['login.signIn'] || /साइन इन/ }).last()).toBeVisible()
  await page.getByLabel('Language').selectOption('ar')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await page.getByLabel('Language').selectOption('en')
  await expect(page.locator('html')).toHaveAttribute('dir', 'ltr')
})

test("an employee's saved language follows them, and their payslips show in it", async ({ page, loginAs }) => {
  const alice = await apiAs('alice')
  const me = await (await alice.get('/api/auth/me')).json()
  await alice.put(`/api/employees/${me.id}`, { data: { language: 'ar' } })
  try {
    await loginAs('alice', '/payroll')
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
    await expect(page.getByRole('heading', { name: payslip.ar['payslip.title'] })).toBeVisible()
    const menu = await openMenu(page)
    await expect(menu.getByTestId('nav-group-Work')).toContainText(nav.ar['nav.group.Work'])
    await expect(menu.getByRole('link', { name: nav.ar['nav.punch'] }).first()).toBeVisible()
    await page.goto('/punch')
    await expect(page.locator('html')).toHaveAttribute('lang', 'ar')
  } finally {
    await alice.put(`/api/employees/${me.id}`, { data: { language: 'en' } })
    await alice.dispose()
  }
})
