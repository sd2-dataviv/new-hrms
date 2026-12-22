// 53 S1: the company setup checklist in the System Console, and its SC fixes (confirm before Turn Off, dialogs,
// load errors, left to right). The console's API is scripted (page.route): no root, nothing saved.
import { test, expect } from './fixtures.js'

const MODULES = [['factory', 'Factory Floor'], ['contract', 'Contract Labour'], ['gate', 'Gate & Visitors'],
  ['hiring', 'Hiring'], ['timesheets', 'Project Timesheets'], ['payroll', 'Payroll'], ['ai', 'AI']].map(([key, label]) => ({ key, label }))
const opt = (value, label, help = '') => ({ value, label, help })
const QUESTIONS = [
  { key: 'kind', label: 'Kind of Work', help: 'Decides which work pages the company starts with.', type: 'one',
    options: [opt('factory', 'Factory'), opt('office', 'Office'), opt('it', 'IT & Software'), opt('all', 'All Features')] },
  { key: 'size', label: 'How Many People', help: 'Small companies get a simpler menu.', type: 'one',
    options: [opt('xs', '1 to 10'), opt('s', '11 to 50'), opt('m', '51 to 200'), opt('l', 'More than 200')] },
  { key: 'sites', label: 'Offices or Sites', help: '', type: 'one', options: [opt('one', 'One Office Only'), opt('many', 'Several Sites')] },
  { key: 'states', label: 'States in India', help: 'Sets professional tax, LWF, minimum wage and state holidays.', type: 'many',
    options: [['GJ', 'Gujarat'], ['KA', 'Karnataka'], ['MH', 'Maharashtra'], ['TN', 'Tamil Nadu']].map(([c, n]) => opt(c, n)) },
  { key: 'workforce', label: 'Who Works Here', help: '', type: 'many', options: [opt('permanent', 'Permanent Staff'), opt('contract', 'Contract Labour')] },
  { key: 'attendance', label: 'How Attendance Is Taken', help: '', type: 'many',
    options: [opt('cctv', 'CCTV and Face'), opt('mobile', 'Mobile App'), opt('web', 'Web Punch')] },
  { key: 'overtime', label: 'Overtime', help: 'Paid overtime with approval.', type: 'bool', options: [] },
  { key: 'pay', label: 'Payroll', help: '', type: 'one', options: [opt('fixed', 'Fixed Monthly Salary'), opt('attendance', 'By Attendance'), opt('none', 'Payroll Outside This App')] },
  { key: 'people', label: 'People Features', help: '', type: 'many', options: [opt('hiring', 'Hiring'), opt('gate', 'Gate and Visitors')] },
  { key: 'languages', label: 'Languages', help: 'Offered in the language menu; English always stays.', type: 'many',
    options: [opt('en', 'English'), opt('hi', 'हिन्दी'), opt('mr', 'मराठी'), opt('ar', 'العربية')] },
  { key: 'language', label: 'Language for New People', help: '', type: 'one', options: [opt('en', 'English'), opt('hi', 'हिन्दी'), opt('mr', 'मराठी'), opt('ar', 'العربية')] },
  { key: 'signin', label: 'Sign-in Ways', help: '', type: 'many', options: [opt('password', 'Password'), opt('otp', 'Code by SMS or WhatsApp')] },
  { key: 'ai', label: 'AI Assistant', help: '', type: 'one', options: [opt('off', 'Off'), opt('hr', 'HR Only'), opt('everyone', 'Everyone')] },
]
const BASE = { kind: 'all', size: 'm', sites: 'many', states: [], workforce: ['permanent'], attendance: ['mobile', 'web'], overtime: true,
  pay: 'fixed', people: ['hiring', 'gate'], languages: ['en', 'hi', 'mr', 'ar'], language: 'en', signin: ['password'], ai: 'everyone' }
const PRESETS = [
  ['factory_in', 'Factory in India', 'Plant with shifts, CCTV attendance, contract labour and the gate',
    { kind: 'factory', states: ['MH'], workforce: ['permanent', 'contract'], attendance: ['cctv'], pay: 'attendance', languages: ['en', 'hi', 'mr'], language: 'hi' }],
  ['it', 'IT or Startup', 'Projects, timesheets, goals and work from home', { kind: 'it', size: 's', sites: 'one', overtime: false, people: ['hiring'] }],
  ['gulf', 'Gulf Company', 'UAE, Saudi Arabia or another Gulf country', { kind: 'office', pay: 'fixed', languages: ['en', 'ar'] }],
  ['all', 'All Features', 'Everything switched on, as before', {}],
].map(([key, label, description, p]) => ({ key, label, description, profile: { ...BASE, ...p, preset: key } }))
const CATALOG = { presets: PRESETS, questions: QUESTIONS, modules: MODULES, states: [], languages: [] }
const KINDS = { kinds: [{ key: 'factory', label: 'Factory' }, { key: 'office', label: 'Office' }, { key: 'it', label: 'IT & Software' }, { key: 'all', label: 'All Features' }],
  modules: MODULES, presets: { factory: [], office: ['factory'], it: ['factory', 'contract', 'gate'], all: [] }, pay_mode: {} }

const company = (id, name, country, extra = {}) => ({ id, name, legal_name: null, country, country_name: { IN: 'India', AE: 'United Arab Emirates' }[country],
  currency: country === 'IN' ? 'INR' : 'AED', weekend_days: [6], registration: {}, address: null, is_default: false, is_active: true,
  pay_mode: 'attendance', go_live: null, needs_check_pay: 'paid', kind: 'all', modules_off: [], factories: 1, admins: 1,
  setup_done: null, profile_preset: null, ...extra })

// What a profile switches off, much as the server does
const derived = (p) => [...(p.kind === 'it' ? ['factory', 'contract', 'gate'] : []), ...(p.people?.includes('hiring') ? [] : ['hiring']),
  ...(p.pay === 'none' ? ['payroll'] : []), ...(p.ai === 'off' ? ['ai'] : [])]

async function mockSystem(page, { failCompanies = false } = {}) {
  const s = {
    companies: [company(1, 'Shreeji India', 'IN', { is_default: true }), company(2, 'Nexora IT', 'IN', { setup_done: '2026-12-20T10:00:00', profile_preset: 'it', kind: 'it', pay_mode: 'fixed' }),
      company(3, 'Shreeji UAE', 'AE', { factories: 0, admins: 0 })],
    profiles: { 2: { profile: PRESETS[1].profile, on: [], off: ['timesheets'] } },
    previews: [], saved: [], puts: [], posts: [], failCompanies,
  }
  await page.addInitScript(() => {
    sessionStorage.setItem('sys_token', 'e2e.mock.token')
    sessionStorage.setItem('sys_token_exp', String(Date.now() + 14 * 60_000))
  })
  await page.route('**/api/system/**', async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.replace(/^.*\/api\/system/, '')
    const m = req.method()
    const body = m === 'GET' ? null : req.postDataJSON()
    let r
    if (m === 'GET' && path === '/me') return route.fulfill({ json: { name: 'E2E Root', email: 'root@example.com', app: false, email_ready: true, public_url_set: true } })
    if (m === 'GET' && path === '/companies') return s.failCompanies ? route.fulfill({ status: 500, json: { detail: 'Server error' } }) : route.fulfill({ json: s.companies })
    if (m === 'GET' && path === '/countries') return route.fulfill({ json: [{ code: 'IN', name: 'India', currency: 'INR', weekend: [6] }, { code: 'AE', name: 'United Arab Emirates', currency: 'AED', weekend: [5, 6] }] })
    if (m === 'GET' && path === '/company-kinds') return route.fulfill({ json: KINDS })
    if (m === 'GET' && path === '/profile-catalog') return route.fulfill({ json: CATALOG })
    if (m === 'POST' && path === '/companies') {
      const c = company(4, body.name, body.country)
      s.posts.push(body); s.companies.push(c)
      return route.fulfill({ status: 201, json: c })
    }
    if ((r = path.match(/^\/companies\/(\d+)\/profile\/preview$/))) {
      s.previews.push(body)
      const off = [...new Set([...derived(body.profile).filter((k) => !body.on.includes(k)), ...body.off])]
      const n = 20 - off.length
      return route.fulfill({ json: { modules_off: off, pages: { hr: n + 20, manager: n, employee: n - 6 },
        menu: { hr: [['People', ['Employees', 'Org Chart']], ['Pay', off.includes('payroll') ? [] : ['Payroll']]], manager: [['Team', ['My Team']]], employee: [['Me', ['My Leaves', 'Payslips']]] },
        hidden: off.map((k) => MODULES.find((x) => x.key === k)) } })
    }
    if ((r = path.match(/^\/companies\/(\d+)\/profile$/))) {
      const id = Number(r[1])
      if (m === 'GET') {
        const p = s.profiles[id]
        return route.fulfill({ json: { profile: p?.profile || null, on: p?.on || [], off: p?.off || [], setup_done: p ? '2026-12-20T10:00:00' : null, modules_off: [], kind: 'all' } })
      }
      s.saved.push({ id, ...body })
      s.profiles[id] = body
      const c = s.companies.find((x) => x.id === id)
      Object.assign(c, { setup_done: '2026-12-21T12:00:00', profile_preset: body.profile.preset, kind: body.profile.kind })
      return route.fulfill({ json: { profile: body.profile, on: body.on, off: body.off, setup_done: c.setup_done, modules_off: [], kind: c.kind } })
    }
    if ((r = path.match(/^\/companies\/(\d+)$/)) && m === 'PUT') {
      const c = s.companies.find((x) => x.id === Number(r[1]))
      s.puts.push({ id: c.id, ...body }); Object.assign(c, body)
      return route.fulfill({ json: c })
    }
    if (m === 'GET' && ['/factories', '/roots', '/audit'].includes(path)) return route.fulfill({ json: [] })
    if (m === 'GET' && path === '/admins') {
      return route.fulfill({ json: [{ id: 9, name: 'Sahil Gupta', email: 'sahil@example.com', group: false, companies: ['Shreeji India'], company_ids: [1],
        hr_role: 'full', hr_role_label: 'Full HR', status: 'active', is_active: true, two_step: false, last_login_at: '2026-12-21T09:30:00Z' }] })
    }
    if ((r = path.match(/^\/admins\/(\d+)\/(deactivate|reactivate)$/))) {
      s.posts.push({ admin: Number(r[1]), what: r[2] })
      return route.fulfill({ json: {} })
    }
    return route.fulfill({ status: 404, json: { detail: `not scripted: ${m} ${path}` } })
  })
  return s
}

const next = (page) => page.getByTestId('sys-setup-next').click()
const title = (page) => page.getByTestId('sys-setup-title')

test('Companies: "Complete Setup" on a company not set up, the preset on one that is; a banner counts the rest', async ({ page }) => {
  await mockSystem(page)
  await page.goto('/system?tab=companies')
  await expect(page.getByTestId('sys-co-setup-1')).toHaveText(/Complete Setup/)
  await expect(page.getByTestId('sys-co-setup-3')).toBeVisible()
  await expect(page.getByTestId('sys-co-setup-2')).toHaveCount(0)
  await expect(page.getByTestId('sys-co-preset-2')).toHaveText('IT or Startup')
  await expect(page.getByTestId('sys-co-edit-setup-2')).toHaveAccessibleName('Edit Setup of Nexora IT')
  await expect(page.getByTestId('sys-setup-waiting')).toContainText('2 companies still show every page.')
  await expect(page.locator('[dir="ltr"][lang="en"]').first()).toBeVisible()          // SC-09: the console is always left to right
})

test('India: a preset fills every answer, one step per screen, Review shows the counts, the three menus and a module switch; Save sends it', async ({ page }) => {
  const s = await mockSystem(page)
  await page.goto('/system?tab=companies')
  await page.getByTestId('sys-co-setup-1').click()
  await expect(page).toHaveURL(/setup=1/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Set Up: Shreeji India')
  await expect(title(page)).toHaveText('Start')
  await expect(title(page)).toBeFocused()
  await expect(page.getByTestId('sys-setup-stepno')).toHaveText('Step 1 of 9 · Start')

  await next(page)                                                                    // nothing chosen yet
  await expect(page.locator('#sys-preset-error')).toHaveText('Choose a starting point')
  await page.getByTestId('sys-preset-factory_in').check({ force: true })
  await next(page)

  await expect(title(page)).toHaveText('Company')
  await expect(page.getByTestId('sys-q-kind-factory')).toBeChecked()
  await expect(page.getByTestId('sys-q-kind')).toContainText('Decides which work pages the company starts with.')
  await next(page)
  await expect(title(page)).toHaveText('Country & Rules')
  await expect(page.getByTestId('sys-q-states-MH')).toBeChecked()
  await page.getByTestId('sys-q-states-MH').uncheck({ force: true })
  await next(page)
  await expect(page.locator('#q-states-error')).toHaveText('Choose the state of at least one site')
  await page.getByTestId('sys-q-states-GJ').check({ force: true })
  await next(page)
  await expect(title(page)).toHaveText('Work & Attendance')
  await page.getByTestId('sys-q-attendance-mobile').check({ force: true })
  await expect(page.getByTestId('sys-q-overtime-yes')).toBeChecked()
  await next(page)
  await expect(title(page)).toHaveText('Pay')
  await page.getByTestId('sys-setup-prev').click()                                    // Back keeps the answers
  await expect(page.getByTestId('sys-q-attendance-mobile')).toBeChecked()
  await next(page)
  await next(page)
  await expect(title(page)).toHaveText('People')
  await next(page)
  await expect(title(page)).toHaveText('Languages & Sign-in')
  await expect(page.getByTestId('sys-q-languages-en')).toBeDisabled()                 // English always stays
  await page.getByTestId('sys-q-languages-hi').uncheck({ force: true })               // the default (Hindi) goes back to English
  await expect(page.getByTestId('sys-q-language-en')).toBeChecked()
  await expect(page.getByTestId('sys-q-language-hi')).toHaveCount(0)
  await next(page)
  await expect(title(page)).toHaveText('AI')
  await expect(page.getByTestId('sys-setup-next')).toHaveText(/Review/)
  await next(page)

  await expect(title(page)).toHaveText('Review')
  await expect(page.getByTestId('sys-setup-counts')).toHaveText('HR 40 pages · Manager 20 · Employee 14')
  for (const role of ['hr', 'manager', 'employee']) await expect(page.getByTestId(`sys-setup-menu-${role}`)).toBeVisible()
  await page.getByTestId('sys-setup-menu-hr').locator('summary').click()
  await expect(page.getByTestId('sys-setup-menu-hr')).toContainText('Org Chart')
  await expect(page.getByTestId('sys-setup-hidden')).toContainText('Nothing is hidden')
  await expect(page.getByTestId('sys-setup-answers')).toContainText('States in India: Gujarat')

  await page.getByTestId('sys-setup-modules').locator('summary').click()
  const hiring = page.getByTestId('sys-setup-mod-hiring')
  await expect(hiring).toHaveAttribute('aria-checked', 'true')
  await hiring.click()
  await expect(page.getByTestId('sys-setup-mod-changed-hiring')).toBeVisible()
  await expect(page.getByTestId('sys-setup-counts')).toHaveText('HR 39 pages · Manager 19 · Employee 13')
  await expect(page.getByTestId('sys-setup-hidden')).toContainText('Hiring')
  expect(s.previews.at(-1).off).toEqual(['hiring'])

  await page.getByTestId('sys-setup-save').click()
  await expect(page.getByTestId('sys-setup')).toHaveCount(0)
  await expect(page).not.toHaveURL(/setup=/)
  const sent = s.saved.at(-1)
  expect(sent.id).toBe(1)
  expect(sent.profile).toMatchObject({ preset: 'factory_in', kind: 'factory', states: ['GJ'], attendance: ['cctv', 'mobile'], languages: ['en', 'mr'], language: 'en' })
  expect(sent.on).toEqual([])
  expect(sent.off).toEqual(['hiring'])
  expect(s.puts).toEqual([])                                                          // the server sets the salary mode
  await expect(page.getByTestId('sys-co-preset-1')).toHaveText('Factory in India')
})

test('Gulf: no Indian states step, the Gulf preset is suggested; the server sets the salary mode', async ({ page }) => {
  const s = await mockSystem(page)
  await page.goto('/system?tab=companies&setup=3')
  await expect(page.getByTestId('sys-preset-gulf').locator('xpath=..')).toContainText('Suggested')
  await page.getByTestId('sys-preset-gulf').check({ force: true })
  await expect(page.getByTestId('sys-setup-step-country')).toHaveCount(0)
  await expect(page.getByTestId('sys-setup-stepno')).toHaveText('Step 1 of 8 · Start')
  await page.getByTestId('sys-setup-step-review').click()                             // jump: every answer is filled
  await expect(title(page)).toHaveText('Review')
  await page.getByTestId('sys-setup-save').click()
  await expect(page.getByTestId('sys-setup')).toHaveCount(0)
  expect(s.saved.at(-1).profile.states).toEqual([])
  expect(s.puts).toEqual([])
  expect(s.saved.at(-1).profile.pay).toBe('fixed')
})

test('Edit Setup opens on Review with the saved overrides; Change goes to that step', async ({ page }) => {
  const s = await mockSystem(page)
  await page.goto('/system?tab=companies')
  await page.getByTestId('sys-co-edit-setup-2').click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Edit Setup: Nexora IT')
  await expect(title(page)).toHaveText('Review')
  await expect(page.getByTestId('sys-setup-modules')).toHaveAttribute('open', '')
  await expect(page.getByTestId('sys-setup-mod-timesheets')).toHaveAttribute('aria-checked', 'false')
  await expect(page.getByTestId('sys-setup-mod-changed-timesheets')).toBeVisible()
  await expect.poll(() => s.previews.at(-1)?.off).toEqual(['timesheets'])
  await page.getByTestId('sys-setup-change-pay').click()
  await expect(title(page)).toHaveText('Pay')
  await page.getByTestId('sys-q-pay-none').check({ force: true })
  await page.getByTestId('sys-setup-step-review').click()
  await expect(page.getByTestId('sys-setup-hidden')).toContainText('Payroll')
  page.once('dialog', (d) => d.accept())                                              // "Close without saving?"
  await page.getByTestId('sys-setup-later').click()
  await expect(page.getByTestId('sys-companies')).toBeVisible()
  expect(s.saved).toEqual([])
})

test('Add Company goes straight into the setup of the new company', async ({ page }) => {
  const s = await mockSystem(page)
  await page.goto('/system?tab=companies')
  await page.getByTestId('sys-add-company').click()
  const dlg = page.getByRole('dialog', { name: 'Add Company' })
  await expect(dlg.getByTestId('sys-co-name')).toBeFocused()
  await dlg.getByTestId('sys-co-name').fill('Pune Tools')
  await dlg.getByTestId('sys-co-save').click()
  await expect(dlg).toBeHidden()
  expect(s.posts.at(-1)).toMatchObject({ name: 'Pune Tools', country: 'IN' })
  expect(s.posts.at(-1).kind).toBeUndefined()
  await expect(page).toHaveURL(/setup=4/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Set Up: Pune Tools')
})

test('Turn Off asks first and names the company; Esc closes the question and focus goes back', async ({ page }) => {
  const s = await mockSystem(page)
  await page.goto('/system?tab=companies')
  const power = page.getByTestId('sys-co-power-3')
  await expect(power).toHaveAccessibleName('Turn off Shreeji UAE')
  const box = await power.boundingBox()
  expect(box.height).toBeGreaterThanOrEqual(44)
  await power.click()
  const ask = page.getByRole('dialog', { name: 'Turn Off Shreeji UAE?' })
  await expect(ask).toContainText('Nothing is deleted')
  await page.keyboard.press('Escape')
  await expect(ask).toBeHidden()
  await expect(power).toBeFocused()
  expect(s.puts).toEqual([])
  await power.click()
  await page.getByTestId('sys-off-confirm-ok').click()
  await expect(ask).toBeHidden()
  expect(s.puts).toEqual([{ id: 3, is_active: false }])
})

test('Turning off an Admin says their sessions end', async ({ page }) => {
  const s = await mockSystem(page)
  await page.goto('/system?tab=admins')
  await page.getByTestId('sys-ad-power-9').click()
  const ask = page.getByRole('dialog', { name: 'Turn Off Sahil Gupta?' })
  await expect(ask).toContainText('their sessions end now')
  await ask.getByRole('button', { name: 'Cancel' }).click()
  expect(s.posts).toEqual([])
  await page.getByTestId('sys-ad-power-9').click()
  await page.getByTestId('sys-off-confirm-ok').click()
  await expect.poll(() => s.posts).toEqual([{ admin: 9, what: 'deactivate' }])
})

test('the console dialog keeps Tab inside and closes on Esc', async ({ page }) => {
  await mockSystem(page)
  await page.goto('/system?tab=companies')
  await page.getByTestId('sys-add-company').click()
  const dlg = page.getByRole('dialog', { name: 'Add Company' })
  await expect(dlg.getByTestId('sys-co-name')).toBeFocused()
  for (let i = 0; i < 25; i++) {
    await page.keyboard.press('Tab')
    expect(await dlg.evaluate((el) => el.contains(document.activeElement))).toBe(true)
  }
  await page.keyboard.press('Shift+Tab')
  expect(await dlg.evaluate((el) => el.contains(document.activeElement))).toBe(true)
  await page.keyboard.press('Escape')
  await expect(dlg).toBeHidden()
  await expect(page.getByTestId('sys-add-company')).toBeFocused()
})

test('a list that fails to load says so with Try Again, not "nothing set up"', async ({ page }) => {
  const s = await mockSystem(page, { failCompanies: true })
  await page.goto('/system?tab=companies')
  const err = page.getByTestId('sys-companies-error')
  await expect(err).toBeVisible()
  await expect(page.getByTestId('sys-companies-empty')).toHaveCount(0)
  s.failCompanies = false
  await err.getByRole('button').click()
  await expect(page.getByTestId('sys-co-row-1')).toBeVisible()
})

test('on a phone the setup is one column: Next is 44 px and nothing is wider than the screen @mobile', async ({ page }) => {
  await mockSystem(page)
  await page.goto('/system?tab=companies&setup=1')
  await page.getByTestId('sys-preset-factory_in').check({ force: true })
  await next(page)
  await expect(title(page)).toHaveText('Company')
  await expect(page.getByTestId('sys-setup-step-start')).toBeHidden()                 // the step list is for wider screens
  const btn = await page.getByTestId('sys-setup-next').boundingBox()
  expect(btn.height).toBeGreaterThanOrEqual(44)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(wide).toBeLessThanOrEqual(0)
  for (let i = 0; i < 7; i++) await next(page)
  await expect(title(page)).toHaveText('Review')
  await expect(page.getByTestId('sys-setup-counts')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
})
