// 55 D: the System Console's Overview tab: the default tab, issues most serious first with the tab that fixes them
// or "For HR", a card per company, the shared health panel, one Refresh, load errors. The console's API is scripted.
import AxeBuilder from '@axe-core/playwright'
import { test, expect } from './fixtures.js'

const HEALTH = {
  status: 'degraded', db: 'ok', version: 'e2e1234', scheduler: { status: 'ok', last_heartbeat: '2026-12-22T09:59:00Z' },
  disk: { status: 'ok', free_pct: 62, volumes: [{ label: 'Documents', free_gb: 40, total_gb: 64 }] },
  face_model: { configured: true, reachable: true }, alerts: { email: false }, encryption: { status: 'ok' },
  malware_scan: { enabled: false, state: 'off' }, counts: { server_errors_24h: 0 },
  backup: { status: 'stale', last_success: { at: '2026-12-19T01:30:00Z', set: 'hrms-20261219-013000', db_bytes: 2111560, docs_bytes: 329, documents: 3, encrypted: true },
    last_run: { at: '2026-12-19T01:30:00Z', ok: true, seconds: 4 }, restore_check: null, warnings: ['restore_check_due'] },
  jobs: [{ name: 'daily_attendance', running: false, last_ok: true, last_finish: '2026-12-22T00:10:00Z', duration_s: 3, runs: 5, failures: 0 }],
  server_errors: { recent: [] },
}

const issue = (code, level, text, who, tab, company_id = null, company = null) => ({ code, level, text, who, tab, company_id, company })
// Sent out of order: the page shows the most serious first and keeps the server's order within a level
const ISSUES = [
  issue('backup_stale', 'medium', 'No backup in the last 2 days.', 'root', null),
  issue('no_admin', 'high', 'No Admin (HR Head) for this company.', 'root', 'admins', 3, 'Shreeji UAE'),
  issue('checklist_open', 'low', 'HR has 6 first steps left.', 'hr', null, 1, 'Dataviv'),
  issue('setup_unfinished', 'high', 'The company setup is not finished.', 'root', 'companies', 3, 'Shreeji UAE'),
  issue('no_two_step', 'medium', '1 Admin signs in without two-step sign-in.', 'root', 'admins', 1, 'Dataviv'),
]
const ORDER = ['no_admin-3', 'setup_unfinished-3', 'backup_stale-sys', 'no_two_step-1', 'checklist_open-1'].map((k) => `ov-issue-${k}`)

const company = (id, name, extra = {}) => ({
  id, name, country: 'IN', country_name: 'India', is_active: true, is_default: false, kind: 'all', preset: null, status: 'good', setup_done: true,
  checklist: { done: 0, total: 0, hidden: false }, people: 0, sites: 0, punches_24h: 0, last_punch_at: null,
  cameras: { total: 0, working: 0, trouble: 0 }, admins: { total: 1, invite_pending: 0, link_expired: 0, no_two_step: 0 }, issues: [], ...extra,
})

const overview = () => ({
  time: '2026-12-22T10:00:00Z', status: 'attention', health: HEALTH,
  counts: { companies: 3, good: 1, attention: 1, not_set_up: 1, off: 0, issues_high: 2, issues_medium: 2, issues_low: 1 },
  companies: [
    company(1, 'Dataviv', { is_default: true, preset: 'it', status: 'attention', checklist: { done: 4, total: 10, hidden: false }, people: 13, sites: 1,
      punches_24h: 7, last_punch_at: '2026-12-22T04:00:00Z', cameras: { total: 2, working: 1, trouble: 1 },
      admins: { total: 1, invite_pending: 0, link_expired: 0, no_two_step: 1 }, issues: [ISSUES[4], ISSUES[2]] }),
    company(2, 'Nexora IT', { preset: 'it', people: 5, sites: 1 }),
    company(3, 'Shreeji UAE', { country: 'AE', country_name: 'United Arab Emirates', status: 'not_set_up', setup_done: false,
      admins: { total: 0, invite_pending: 0, link_expired: 0, no_two_step: 0 }, issues: [ISSUES[1], ISSUES[3]] }),
  ],
  issues: ISSUES,
})

async function mockSystem(page, { fail = false, data = overview() } = {}) {
  const s = { calls: 0, fail, data, delay: 0, health: 0 }
  await page.addInitScript(() => {
    sessionStorage.setItem('sys_token', 'e2e.mock.token')
    sessionStorage.setItem('sys_token_exp', String(Date.now() + 14 * 60_000))
  })
  await page.route('**/api/health/details', (route) => { s.health += 1; return route.fulfill({ json: HEALTH }) })      // HR's call: the console must not make it
  await page.route('**/api/system/**', async (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname.replace(/^.*\/api\/system/, '')
    if (req.method() !== 'GET') return route.fulfill({ status: 404, json: { detail: 'not scripted' } })
    if (path === '/me') return route.fulfill({ json: { name: 'E2E Root', email: 'root@example.com', app: false, email_ready: true, public_url_set: true } })
    if (path === '/overview') {
      s.calls += 1
      if (s.delay) await new Promise((r) => setTimeout(r, s.delay))
      if (s.hold) await s.hold
      return s.fail ? route.fulfill({ status: 500, json: { detail: 'Server error' } }) : route.fulfill({ json: s.data })
    }
    if (path === '/profile-catalog') return route.fulfill({ json: { presets: [{ key: 'it', label: 'IT or Startup', description: '', profile: {} }], questions: [], modules: [], states: [], languages: [] } })
    if (path === '/company-kinds') return route.fulfill({ json: { kinds: [], modules: [], presets: {}, pay_mode: {} } })
    if (['/companies', '/countries', '/factories', '/admins', '/roots', '/audit'].includes(path)) return route.fulfill({ json: [] })
    return route.fulfill({ status: 404, json: { detail: `not scripted: GET ${path}` } })
  })
  return s
}

const rows = (page) => page.getByTestId('ov-issues').locator('li[data-testid^="ov-issue-"]')

test('no tab opens the Overview: status, counts per status and issues per level', async ({ page }) => {
  await mockSystem(page)
  await page.goto('/system')
  await expect(page.getByTestId('sys-overview')).toBeVisible()
  await expect(page.getByTestId('sys-tab-overview')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('sys-tab-companies')).not.toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Overview')
  await expect(page.getByTestId('ov-status')).toHaveText('Needs Attention')
  const sum = page.getByTestId('ov-summary')
  await expect(sum).toContainText('Companies by Status (3)')
  await expect(sum).toContainText('Issues by Level (5)')
  for (const [k, n] of [['good', 1], ['attention', 1], ['not_set_up', 1], ['off', 0], ['high', 2], ['medium', 2], ['low', 1]]) {
    await expect(page.getByTestId(`ov-count-${k}`).locator('dd')).toHaveText(String(n))
  }
  await expect(page.locator('[dir="ltr"][lang="en"]').first()).toBeVisible()
})

test('Needs Attention: most serious first; a console tab link for the root, "For HR" without a link; the link opens that tab', async ({ page }) => {
  await mockSystem(page)
  await page.goto('/system')
  await expect(rows(page)).toHaveCount(5)
  expect(await rows(page).evaluateAll((els) => els.map((e) => e.dataset.testid))).toEqual(ORDER)
  await expect(page.getByTestId('ov-issues')).toContainText('Needs Attention (5)')
  await expect(page.getByTestId('ov-issue-no_admin-3')).toContainText('High')
  await expect(page.getByTestId('ov-issue-no_admin-3')).toContainText('Shreeji UAE')
  await expect(page.getByTestId('ov-issue-backup_stale-sys')).toContainText('System')

  const hr = page.getByTestId('ov-issue-checklist_open-1')
  await expect(hr.getByTestId('ov-forhr-checklist_open-1')).toHaveText('For HR')
  await expect(hr.getByRole('link')).toHaveCount(0)
  await expect(page.getByTestId('ov-open-setup_unfinished-3')).toHaveText('Open Companies')

  await page.getByTestId('ov-see-health-backup_stale-sys').click()                   // the server's own issue: to the health panel
  await expect(page.getByTestId('ov-health')).toBeFocused()

  const open = page.getByTestId('ov-open-no_admin-3')
  await expect(open).toHaveText('Open Admins')
  await expect(open).toHaveAttribute('href', /\?tab=admins$/)
  await open.click()
  await expect(page).toHaveURL(/\/system\?tab=admins$/)
  await expect(page.getByTestId('sys-tab-admins')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('sys-overview')).toHaveCount(0)
})

test('a card per company: status, setup, HR checklist, people, punches, cameras and Admins; Complete Setup opens the setup', async ({ page }) => {
  await mockSystem(page)
  await page.goto('/system')
  const one = page.getByTestId('ov-company-1')
  await expect(one.getByRole('heading', { level: 3 })).toHaveText('Dataviv')
  await expect(one).toContainText('India · Default · IT or Startup')
  await expect(page.getByTestId('ov-company-status-1')).toHaveText('Needs Attention')
  await expect(page.getByTestId('ov-company-checklist-1')).toContainText('4 of 10')
  await expect(page.getByTestId('ov-company-checklist-1').getByRole('progressbar')).toHaveAttribute('aria-valuenow', '40')
  await expect(one).toContainText('13')
  await expect(one).toContainText('1 of 2 working')
  await expect(one).toContainText('1 with trouble')
  await expect(one).toContainText('1 without two-step sign-in')
  await expect(page.getByTestId('ov-company-setup-1')).toHaveCount(0)

  await expect(page.getByTestId('ov-company-status-2')).toHaveText('Good')
  await expect(page.getByTestId('ov-company-2')).toContainText('Nothing to do')
  await expect(page.getByTestId('ov-company-2')).toContainText('Last never')

  const three = page.getByTestId('ov-company-3')
  await expect(page.getByTestId('ov-company-status-3')).toHaveText('Not Set Up')
  await expect(three).toContainText('Not Done')
  await page.getByTestId('ov-company-setup-3').click()
  await expect(page).toHaveURL(/tab=companies&setup=3/)
})

test('the shared System Health panel shows the overview\'s health, with one Refresh on the page and no HR health call', async ({ page }) => {
  const s = await mockSystem(page)
  await page.goto('/system')
  const panel = page.getByTestId('ov-health').getByTestId('system-health')
  await expect(panel).toContainText('System Health')
  await expect(panel).toContainText('Needs attention')
  await expect(page.getByTestId('health-backup')).toContainText('No recent backup')
  await expect(page.getByTestId('health-job-daily_attendance')).toBeVisible()
  await expect(page.getByTestId('ov-health').getByRole('button', { name: 'Refresh' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Refresh' })).toHaveCount(1)
  expect(s.health).toBe(0)
})

test('Refresh asks again and shows the new answer; it says so while it waits', async ({ page }) => {
  const s = await mockSystem(page)
  await page.goto('/system')
  await expect(page.getByTestId('ov-company-status-2')).toHaveText('Good')
  const before = s.calls
  s.data = overview()
  s.data.companies[1].status = 'attention'
  let release
  s.hold = new Promise((r) => { release = r })   // the answer waits until the waiting state is checked
  await page.getByTestId('ov-refresh').click()
  await expect(page.getByTestId('ov-refresh')).toHaveText('Refreshing…')
  await expect(page.getByTestId('ov-refresh')).toBeDisabled()
  s.hold = null
  release()
  await expect(page.getByTestId('ov-company-status-2')).toHaveText('Needs Attention')
  await expect(page.getByTestId('ov-refresh')).toHaveText('Refresh')
  expect(s.calls).toBe(before + 1)
})

test('a failed load says so with Try Again; trying again shows the overview', async ({ page }) => {
  const s = await mockSystem(page, { fail: true })
  await page.goto('/system')
  const err = page.getByTestId('ov-error')
  await expect(err).toBeVisible()
  await expect(page.getByTestId('ov-summary')).toHaveCount(0)
  await expect(page.getByTestId('ov-companies-empty')).toHaveCount(0)
  s.fail = false
  await err.getByRole('button').click()
  await expect(page.getByTestId('ov-summary')).toBeVisible()
  await expect(page.getByTestId('ov-error')).toHaveCount(0)
})

test('no companies and no issues: empty states with the next step; many issues: the first 10 and Show All', async ({ page }) => {
  const s = await mockSystem(page, { data: { ...overview(), status: 'good', companies: [], issues: [],
    counts: { companies: 0, good: 0, attention: 0, not_set_up: 0, off: 0, issues_high: 0, issues_medium: 0, issues_low: 0 } } })
  await page.goto('/system')
  await expect(page.getByTestId('ov-issues-empty')).toContainText('Nothing Needs Attention')
  await expect(page.getByTestId('ov-companies-empty')).toContainText('No Companies Yet')

  s.data = { ...overview(), issues: Array.from({ length: 12 }, (_, n) => issue('no_people', 'low', `No people yet in company ${n + 1}.`, 'hr', null, n + 1, `Co ${n + 1}`)) }
  await page.getByTestId('ov-refresh').click()
  await expect(rows(page)).toHaveCount(10)
  const more = page.getByTestId('ov-issues-more')
  await expect(more).toHaveText('Show All 12 Issues')
  await more.click()
  await expect(rows(page)).toHaveCount(12)
  await expect(more).toHaveAttribute('aria-expanded', 'true')
  await expect(more).toHaveText('Show Fewer')
})

test('no serious or critical axe findings on the Overview', async ({ page }) => {
  await mockSystem(page)
  await page.goto('/system')
  await expect(page.getByTestId('ov-health')).toBeVisible()
  const r = await new AxeBuilder({ page }).include('[data-testid="sys-overview"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  expect(r.violations.filter((v) => ['serious', 'critical'].includes(v.impact)).map((v) => v.id)).toEqual([])
})

test('on a phone the Overview is one column, its actions are 44 px and nothing is wider than the screen @mobile', async ({ page }) => {
  await mockSystem(page)
  await page.goto('/system')
  const a = await page.getByTestId('ov-company-1').boundingBox()
  const b = await page.getByTestId('ov-company-2').boundingBox()
  expect(Math.abs(a.x - b.x)).toBeLessThanOrEqual(1)
  expect(b.y).toBeGreaterThan(a.y + a.height - 1)
  for (const id of ['ov-refresh', 'ov-open-no_admin-3', 'ov-see-health-backup_stale-sys', 'ov-company-setup-3', 'sys-tab-overview']) {
    const box = await page.getByTestId(id).boundingBox()
    expect(box.height, id).toBeGreaterThanOrEqual(44)
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
})
