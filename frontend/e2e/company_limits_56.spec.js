// 56 C: a company's own limits. The root sets them in System Console → Companies → Edit (today's use beside each,
// a note when below today's count, one Save that also sends PUT .../limits); the Overview card shows the use; HR sees
// a banner on the Dashboard and Employees from /api/plan; a refusal past a limit shows the server's words.
// The console's API is scripted; the HR pages run on the stack with /api/plan's company_limits scripted.
import AxeBuilder from '@axe-core/playwright'
import { test, expect } from './fixtures.js'

const LIMITS = {
  employees: { used: 45, limit: 50, state: 'near' },
  sites: { used: 2, limit: null, state: 'none' },
  hr: { used: 1, limit: 1, state: 'full' },
}
const NO_LIMITS = { employees: { used: 5, limit: null, state: 'none' }, sites: { used: 1, limit: null, state: 'none' }, hr: { used: 1, limit: null, state: 'none' } }

const company = (extra = {}) => ({
  id: 1, name: 'Dataviv', legal_name: 'Dataviv Pvt Ltd', country: 'IN', country_name: 'India', currency: 'INR', address: '',
  weekend_days: [6], registration: {}, is_active: true, is_default: true, factories: 2, admins: 1, kind: 'it', modules_off: [],
  setup_done: '2026-12-20T10:00:00Z', profile_preset: 'it', pay_mode: 'fixed', go_live: null, needs_check_pay: 'paid', limits: LIMITS, ...extra,
})

const card = (id, name, extra = {}) => ({
  id, name, country: 'IN', country_name: 'India', is_active: true, is_default: false, kind: 'all', preset: null, status: 'good', setup_done: true,
  checklist: { done: 0, total: 0, hidden: false }, people: 0, sites: 0, punches_24h: 0, last_punch_at: null,
  cameras: { total: 0, working: 0, trouble: 0 }, admins: { total: 1, invite_pending: 0, link_expired: 0, no_two_step: 0 }, issues: [], ...extra,
})
const issue = (code, level, text, company_id, name) => ({ code, level, text, who: 'root', tab: 'companies', company_id, company: name })
const overview = () => ({
  time: '2026-12-22T10:00:00Z', status: 'attention', health: null,
  counts: { companies: 3, good: 1, attention: 2, not_set_up: 0, off: 0, issues_high: 0, issues_medium: 1, issues_low: 1 },
  companies: [
    card(1, 'Dataviv', { status: 'attention', people: 45, sites: 2, limits: LIMITS }),
    card(2, 'Nexora IT', { people: 5, sites: 1, limits: NO_LIMITS }),
    card(3, 'Shreeji UAE', { status: 'attention', people: 12, limits: { ...NO_LIMITS, employees: { used: 12, limit: 10, state: 'over' } } }),
  ],
  issues: [
    issue('limit_near', 'low', '45 of 50 employees used.', 1, 'Dataviv'),
    issue('limit_full', 'medium', 'The limit of 1 HR account is reached.', 1, 'Dataviv'),
  ],
})

const problem = (status, code, detail, errors) => ({
  status, contentType: 'application/problem+json',
  body: JSON.stringify({ type: `/errors/${code}`, title: 'Error', status, code, detail, ...(errors ? { errors } : {}) }),
})

async function mockConsole(page) {
  const s = { puts: [], limitsFail: null, companies: [company()] }
  await page.addInitScript(() => {
    sessionStorage.setItem('sys_token', 'e2e.mock.token')
    sessionStorage.setItem('sys_token_exp', String(Date.now() + 14 * 60_000))
  })
  await page.route('**/api/system/**', async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.replace(/^.*\/api\/system/, '')
    if (req.method() === 'PUT') {
      s.puts.push({ path, body: req.postDataJSON() })
      if (path === '/companies/1/limits') {
        if (s.limitsFail) return route.fulfill(s.limitsFail)
        const b = req.postDataJSON()
        return route.fulfill({ json: company({ limits: Object.fromEntries(Object.entries(LIMITS).map(([k, u]) => [k, { ...u, limit: b[k] }])) }) })
      }
      if (path === '/companies/1') return route.fulfill({ json: s.companies[0] })
      return route.fulfill({ status: 404, json: { detail: `not scripted: PUT ${path}` } })
    }
    if (req.method() !== 'GET') return route.fulfill({ status: 404, json: { detail: 'not scripted' } })
    if (path === '/me') return route.fulfill({ json: { name: 'E2E Root', email: 'root@example.com', app: false, email_ready: true, public_url_set: true } })
    if (path === '/overview') return route.fulfill({ json: overview() })
    if (path === '/companies') return route.fulfill({ json: s.companies })
    if (path === '/countries') return route.fulfill({ json: [{ code: 'IN', name: 'India', currency: 'INR', weekend: [6] }] })
    if (path === '/profile-catalog') return route.fulfill({ json: { presets: [{ key: 'it', label: 'IT or Startup', description: '', profile: {} }], questions: [], modules: [], states: [], languages: [] } })
    if (path === '/company-kinds') return route.fulfill({ json: { kinds: [], modules: [], presets: {}, pay_mode: {} } })
    if (['/factories', '/admins', '/roots', '/audit'].includes(path)) return route.fulfill({ json: [] })
    return route.fulfill({ status: 404, json: { detail: `not scripted: GET ${path}` } })
  })
  return s
}

async function openEdit(page) {
  await page.goto('/system?tab=companies')
  await page.getByRole('button', { name: 'Edit Dataviv', exact: true }).click()
  await expect(page.getByTestId('sys-co-dialog')).toBeVisible()
  return page.getByTestId('sys-co-limits')
}

// HR's /api/plan from the stack, with the limits scripted
async function planLimits(page, limits) {
  await page.route('**/api/plan', async (route) => {
    const r = await route.fetch().catch(() => null)
    const real = r && r.ok() ? await r.json() : { cloud: false }
    return route.fulfill({ json: { ...real, company_limits: limits } })
  })
}
const NEAR = { company_id: 1, company: 'Dataviv', key: 'employees', used: 45, limit: 50, state: 'near' }
const FULL_HR = { company_id: 1, company: 'Dataviv', key: 'hr', used: 1, limit: 1, state: 'full' }
const OVER_SITES = { company_id: 1, company: 'Dataviv', key: 'sites', used: 4, limit: 3, state: 'over' }

test('Edit Company: three limit fields with today\'s use; blank is No Limit; tone words for near and full', async ({ page }) => {
  await mockConsole(page)
  const box = await openEdit(page)
  await expect(box).toContainText('Limits')
  await expect(page.getByTestId('limit-employees')).toHaveValue('50')
  await expect(page.getByTestId('limit-sites')).toHaveValue('')
  await expect(page.getByTestId('limit-sites')).toHaveAttribute('placeholder', 'No Limit')
  await expect(page.getByTestId('limit-hr')).toHaveValue('1')
  await expect(page.getByLabel('Active Employees')).toHaveAttribute('data-testid', 'limit-employees')
  await expect(page.getByLabel('HR Accounts')).toHaveAttribute('data-testid', 'limit-hr')
  await expect(page.getByTestId('limit-use-employees')).toHaveText('45 / 50 used · Near Limit')
  await expect(page.getByTestId('limit-use-employees')).toHaveClass(/text-amber-800/)
  await expect(page.getByTestId('limit-use-sites')).toHaveText('2 used')
  await expect(page.getByTestId('limit-use-hr')).toHaveText('1 / 1 used · Full')
  await expect(page.getByTestId('limit-use-hr')).toHaveClass(/text-red-700/)
  await expect(page.getByTestId('limit-employees')).toHaveAttribute('aria-describedby', 'co-limit-employees-use')

  // below today's count: a note, tied to the field
  await page.getByTestId('limit-employees').fill('40')
  await expect(page.getByTestId('limit-use-employees')).toHaveText('45 / 40 used · Over Limit')
  await expect(page.getByTestId('limit-below-employees')).toHaveText("Below today's count: nobody is removed, but new ones are refused until it is raised.")
  await expect(page.getByTestId('limit-employees')).toHaveAttribute('aria-describedby', /co-limit-employees-below/)
  await page.getByTestId('limit-employees').fill('100')
  await expect(page.getByTestId('limit-below-employees')).toHaveCount(0)
  await expect(page.getByTestId('limit-use-employees')).toHaveText('45 / 100 used')

  const r = await new AxeBuilder({ page }).include('[data-testid="sys-co-dialog"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  expect(r.violations.filter((v) => ['serious', 'critical'].includes(v.impact)).map((v) => v.id)).toEqual([])
})

test('Save sends the company, then PUT .../limits with blank as null; the dialog closes', async ({ page }) => {
  const s = await mockConsole(page)
  await openEdit(page)
  await page.getByTestId('limit-employees').fill('60')
  await page.getByTestId('limit-hr').fill('2')
  const sent = page.waitForRequest((q) => q.method() === 'PUT' && new URL(q.url()).pathname === '/api/system/companies/1/limits')
  await page.getByTestId('sys-co-save').click()
  expect((await sent).postDataJSON()).toEqual({ employees: 60, sites: null, hr: 2 })
  await expect(page.getByTestId('sys-co-dialog')).toHaveCount(0)
  expect(s.puts.map((p) => p.path)).toEqual(['/companies/1', '/companies/1/limits'])
  expect(s.puts[0].body).not.toHaveProperty('limits')
  expect(s.puts[0].body).not.toHaveProperty('employees')
})

test('Save with the limits unchanged sends no limits; clearing one sends null', async ({ page }) => {
  const s = await mockConsole(page)
  await openEdit(page)
  await page.getByTestId('sys-co-save').click()
  await expect(page.getByTestId('sys-co-dialog')).toHaveCount(0)
  expect(s.puts.map((p) => p.path)).toEqual(['/companies/1'])

  await page.getByRole('button', { name: 'Edit Dataviv', exact: true }).click()
  await page.getByTestId('limit-hr').fill('')
  await expect(page.getByTestId('limit-use-hr')).toHaveText('1 used')
  await page.getByTestId('sys-co-save').click()
  await expect(page.getByTestId('sys-co-dialog')).toHaveCount(0)
  expect(s.puts.at(-1)).toEqual({ path: '/companies/1/limits', body: { employees: 50, sites: null, hr: null } })
})

test('a wrong number is caught under its field and nothing is sent; a server refusal lands on the field', async ({ page }) => {
  const s = await mockConsole(page)
  await openEdit(page)
  await page.getByTestId('limit-employees').fill('4.5')
  await page.getByTestId('limit-sites').fill('0')
  await page.getByTestId('sys-co-save').click()
  await expect(page.locator('#co-limit-employees-error')).toHaveText('A whole number, or blank for no limit')
  await expect(page.locator('#co-limit-sites-error')).toContainText('From 1 to 10,000')
  await expect(page.getByTestId('limit-employees')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.getByTestId('limit-employees')).toBeFocused()
  expect(s.puts).toEqual([])
  await page.getByTestId('limit-employees').fill('55')
  await expect(page.locator('#co-limit-employees-error')).toHaveCount(0)
  await page.getByTestId('limit-sites').fill('')

  s.limitsFail = problem(422, 'validation_error', 'Check the highlighted fields', [{ field: 'hr', message: 'Input should be less than or equal to 10000' }])
  await page.getByTestId('limit-hr').fill('3')
  await page.getByTestId('sys-co-save').click()
  await expect(page.locator('#co-limit-hr-error')).toContainText('less than or equal to 10000')
  await expect(page.getByTestId('sys-co-error')).toContainText('The other details are saved, but not the limits.')
  await expect(page.getByTestId('sys-co-dialog')).toBeVisible()
  await expect(page.getByTestId('limit-hr')).toBeFocused()
})

test('Overview: a row per limit that is set ("Employees 45 / 50"), none for no limit; the limit issues open Companies', async ({ page }) => {
  await mockConsole(page)
  await page.goto('/system')
  const emp = page.getByTestId('ov-limit-1-employees')
  await expect(emp).toContainText('Employees')
  await expect(emp).toContainText('45 / 50')
  await expect(emp).toContainText('Near Limit')
  await expect(page.getByTestId('ov-limit-1-hr')).toContainText('HR Accounts')
  await expect(page.getByTestId('ov-limit-1-hr')).toContainText('1 / 1')
  await expect(page.getByTestId('ov-limit-1-hr')).toContainText('Full')
  await expect(page.getByTestId('ov-limit-1-sites')).toHaveCount(0)
  await expect(page.getByTestId('ov-limits-2')).toHaveCount(0)
  await expect(page.getByTestId('ov-limit-3-employees')).toContainText('12 / 10')
  await expect(page.getByTestId('ov-limit-3-employees')).toContainText('Over Limit')
  await expect(page.getByTestId('ov-open-limit_full-1')).toHaveText('Open Companies')
  await expect(page.getByTestId('ov-issue-limit_near-1')).toContainText('45 of 50 employees used.')
})

test('HR Dashboard: a banner line per limit near or at its end; the Employees page shows only the employees one', async ({ page, loginAs }) => {
  await planLimits(page, [NEAR, FULL_HR, OVER_SITES])
  await loginAs('admin', '/dashboard')
  const banner = page.getByTestId('company-limit-banner')
  await expect(banner).toBeVisible()
  await expect(banner).toHaveAttribute('role', 'status')
  await expect(page.getByTestId('company-limit-employees')).toHaveText('45 of 50 employees used (Dataviv). Ask your system admin to raise the limit before it is reached.')
  await expect(page.getByTestId('company-limit-employees')).toHaveAttribute('data-state', 'near')
  await expect(page.getByTestId('company-limit-hr')).toHaveText("Dataviv has reached its limit of 1 HR account. New HR accounts can't be added. Ask your system admin to raise it.")
  await expect(page.getByTestId('company-limit-sites')).toHaveText("Dataviv has reached its limit of 3 sites. New sites can't be added. Ask your system admin to raise it.")
  await expect(page.getByTestId('company-limit-sites')).toHaveAttribute('data-state', 'over')

  await page.goto('/employees')
  await expect(page.getByTestId('company-limit-employees')).toBeVisible()
  await expect(page.getByTestId('company-limit-hr')).toHaveCount(0)
  await expect(page.getByTestId('company-limit-sites')).toHaveCount(0)
})

test('HR: no banner when /api/plan has no company limits', async ({ page, loginAs }) => {
  await planLimits(page, [])
  const plan = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/plan')
  await loginAs('admin', '/dashboard')
  await plan
  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible()
  await expect(page.getByTestId('company-limit-banner')).toHaveCount(0)
  await page.goto('/employees')
  await expect(page.getByRole('heading', { level: 1, name: 'Employees' })).toBeVisible()
  await expect(page.getByTestId('company-limit-banner')).toHaveCount(0)
})

test('Add Employee past the limit shows the server\'s words, not a generic message', async ({ page, loginAs }) => {
  const detail = "Your company's limit is 50 employees. Ask your system admin to raise it."
  await page.route((u) => u.pathname === '/api/employees', (route) => (route.request().method() === 'POST'
    ? route.fulfill(problem(403, 'company_limit', detail)) : route.continue()))
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Add Employee', exact: true }).first().click()
  const dlg = page.getByRole('dialog', { name: 'Add Employee' })
  await page.locator('#emp-name').fill('Limit Check')
  await page.locator('#emp-email').fill('limit.check.56@company.com')
  const site = page.locator('#emp-location')
  if (await site.count() && !(await site.inputValue())) await site.selectOption({ index: 1 })
  await dlg.getByRole('button', { name: 'Add Employee' }).click()
  await expect(page.getByTestId('emp-form-error')).toContainText(detail)
})

test('Bulk import past the limit shows the server\'s words', async ({ page, loginAs }) => {
  const detail = "Your company's limit is 50 employees. Ask your system admin to raise it."
  await page.route((u) => u.pathname === '/api/imports/employees/check', (route) => route.fulfill({
    json: { rows: 1, ok_rows: 1, error_rows: 0, creates: 1, updates: 0, errors: [], warnings: [], preview: [] } }))
  await page.route((u) => u.pathname === '/api/imports/employees', (route) => route.fulfill(problem(403, 'company_limit', detail)))
  await loginAs('admin', '/employees/import')
  await page.locator('#import-file-employees').setInputFiles({ name: 'people.csv', mimeType: 'text/csv', buffer: Buffer.from('Name,Email\nLimit Check,limit.check.56@company.com\n') })
  await page.getByRole('button', { name: 'Check File' }).click()
  await page.getByTestId('import-run').click()
  await expect(page.getByText(detail)).toBeVisible()
})

test('on a phone the limit fields are 44 px, the rows and the banner fit the screen @mobile', async ({ page, loginAs }) => {
  await mockConsole(page)
  await openEdit(page)
  for (const k of ['employees', 'sites', 'hr']) {
    const box = await page.getByTestId(`limit-${k}`).boundingBox()
    expect(box.height, k).toBeGreaterThanOrEqual(44)
    expect(box.x + box.width, k).toBeLessThanOrEqual(page.viewportSize().width)
  }
  await page.getByTestId('limit-employees').fill('40')
  const note = await page.getByTestId('limit-below-employees').boundingBox()
  expect(note.x + note.width).toBeLessThanOrEqual(page.viewportSize().width)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)

  await page.goto('/system')
  const row = await page.getByTestId('ov-limit-1-employees').boundingBox()
  expect(row.x + row.width).toBeLessThanOrEqual(page.viewportSize().width)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)

  await planLimits(page, [NEAR, FULL_HR])
  await loginAs('admin', '/dashboard')
  const line = await page.getByTestId('company-limit-hr').boundingBox()
  expect(line.x + line.width).toBeLessThanOrEqual(page.viewportSize().width)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
})
