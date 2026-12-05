// 34 F: the language picker offers the 7 beta languages; a worker on a 390 px phone switches to Tamil, then Urdu
// (right to left): the dashboard, punch and leaves show translated texts, no raw message keys, and nothing
// wider than the screen. Own worker, retired after.
import { test, expect, apiAs, apiLogin } from './fixtures.js'
import { ALL_LANGS, BETA_READY } from '../src/i18n/langs.js'
import nav from '../src/i18n/messages/nav.js'
import lv from '../src/i18n/messages/leaves.js'
import punch from '../src/i18n/messages/punch.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
const PREFIXES = ['access', 'adv', 'ai', 'app', 'careers', 'common', 'dash', 'doc', 'err', 'field', 'gate', 'help', 'join', 'kiosk',
  'learning', 'lv', 'login', 'nav', 'bell', 'letter', 'offer', 'pay', 'payslip', 'punch', 'ref', 'setpw', 'sign', 'leave', 'msg', 'ot']
const RAW_KEY = new RegExp(`(^|[^\\w@/.-])(${PREFIXES.join('|')})\\.[a-z][a-z_]*(\\.[a-z_]+)*(?![\\w@-])`)
let admin, worker, creds

test.beforeAll(async () => {
  admin = await apiAs('admin')
  creds = { email: `e2e34.lang.${Date.now() % 1e8}@company.com`, password: 'Welcome@123' }
  const w = await admin.post('/api/employees', { data: { name: `${TAG} Polyglot`, ...creds, role: 'employee', designation: 'Operator', monthly_salary: 20000 } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
})

test.afterAll(async () => {
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  await admin.dispose()
})

async function check(page, lang, dir) {
  await expect(page.locator('html')).toHaveAttribute('lang', lang)
  await expect(page.locator('html')).toHaveAttribute('dir', dir)
  await page.waitForLoadState('networkidle')
  const m = await page.evaluate(() => ({ w: document.scrollingElement.scrollWidth, c: document.scrollingElement.clientWidth }))
  expect(m.w, `${lang} ${page.url()}: page wider than the screen`).toBeLessThanOrEqual(m.c + 1)
  const text = await page.locator('body').innerText()
  expect(text.match(RAW_KEY)?.[0] || null, `${lang} ${page.url()}: a raw message key`).toBeNull()
}

test('a worker\'s phone in Tamil, then Urdu (right to left): dashboard, punch and leaves', async ({ browser }) => {
  test.setTimeout(120_000)
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto('/dashboard')
  const picker = page.getByLabel('Language').first()
  await expect(picker).toBeVisible()
  const offered = await picker.locator('option').evaluateAll((os) => os.map((o) => ({ v: o.value, t: o.textContent })))
  expect(BETA_READY).toHaveLength(7)
  for (const code of BETA_READY) {
    const l = ALL_LANGS.find((x) => x.code === code)
    expect(offered, code).toContainEqual({ v: code, t: `${l.name} (beta)` })
  }
  expect(offered.map((o) => o.v)).toEqual(expect.arrayContaining(['en', 'hi', 'ar']))

  for (const [lang, dir] of [['ta', 'ltr'], ['ur', 'rtl']]) {
    await page.getByLabel('Language').first().selectOption(lang)
    await check(page, lang, dir)
    await page.goto('/punch')
    await expect(page.getByTestId('punch-state')).toHaveText(punch[lang]['punch.state.out'] || /.+/)
    await check(page, lang, dir)
    await page.goto('/leaves')
    await expect(page.getByRole('heading', { name: lv[lang]['lv.title'] })).toBeVisible()
    await check(page, lang, dir)
    await page.goto('/dashboard')
    await check(page, lang, dir)
  }
  // the choice was saved for the person
  expect((await (await admin.get(`/api/employees/${worker.id}`)).json()).language).toBe('ur')
  expect(nav.ur['nav.punch']).toBeTruthy()
  expect(errors).toEqual([])
  await ctx.close()
})
