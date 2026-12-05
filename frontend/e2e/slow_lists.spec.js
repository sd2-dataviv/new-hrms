// 34 S: long lists come from the server a page at a time. Employees pages by 50 and searches on the server; the
// Attendance day has a site picker (remembered) and, in a big company, starts on HR's own site with 100 rows a
// page; a people dropdown (EmployeePick) lists people with nothing typed and searches past the first ones.
// Own site and worker, retired after.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
let admin, site, worker

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const s = await admin.post('/api/locations', { data: { name: `${TAG} Pager site`, timezone: 'Asia/Kolkata', latitude: 18.52, longitude: 73.85, radius_m: 300 } })
  expect(s.status(), await s.text()).toBe(201)
  site = await s.json()
  const w = await admin.post('/api/employees', { data: { name: `${TAG} Pagewise`, email: `e2e34.pager.${Date.now() % 1e8}@company.com`,
    password: 'Welcome@123', role: 'employee', designation: 'Operator', location_id: site.id, monthly_salary: 20000 } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
})

test.afterAll(async () => {
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

const today = () => new Date().toLocaleDateString('en-CA')
const empPage = async (page, q = '') => (await admin.get(`/api/employees?page=${page}&size=50${q ? `&q=${encodeURIComponent(q)}` : ''}`)).json()

async function hr(browser) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } })
  const page = await ctx.newPage()
  const s = await apiLogin('admin')
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  return { ctx, page }
}

test('Employees: 50 a page from the server, Next / Previous, and search on the server', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const first = await empPage(1)
  test.skip(first.total <= 50, `only ${first.total} people on this stack: one page`)
  const total = first.total
  await loginAs('admin', '/employees')
  const rows = page.locator('table tbody tr')
  const pager = page.getByTestId('emp-pages')
  await expect(pager).toContainText(`1–50 of ${total.toLocaleString()}`)
  await expect(rows).toHaveCount(50)
  await expect(rows.first()).toContainText(first.items[0].name)
  await expect(pager.getByRole('button', { name: 'Previous' })).toBeDisabled()
  const second = await empPage(2)
  await pager.getByRole('button', { name: 'Next' }).click()
  await expect(pager).toContainText(`51–${Math.min(100, total).toLocaleString()} of ${total.toLocaleString()}`)
  await expect(rows).toHaveCount(second.items.length)
  await expect(rows.first()).toContainText(second.items[0].name)
  await expect(pager.getByRole('button', { name: 'Previous' })).toBeEnabled()

  // a search from page 2 goes to the server and starts again at page 1
  const search = page.getByPlaceholder('Search by name, email, code or department...')
  await search.fill(TAG.split(' ')[1])
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toContainText(`${TAG} Pagewise`)
  await expect(pager).toHaveCount(0)
  await search.fill(worker.email)
  await expect(rows.first()).toContainText(`${TAG} Pagewise`)
  await expect(rows).toHaveCount(1)
  await search.fill('zz-nobody-e2e34')
  await expect(page.getByText('No employees found')).toBeVisible()
  await search.fill('')
  await expect(pager).toContainText(`1–50 of ${total.toLocaleString()}`)
  expect(errors).toEqual([])
})

test('Attendance: the site picker shows one site and is remembered', async ({ browser }) => {
  const { ctx, page } = await hr(browser)
  await page.goto(`/attendance?date=${today()}`)
  const picker = page.getByTestId('att-site')
  await expect(picker).toBeVisible()
  await expect(picker).toHaveValue('')                                         // a small company starts on all sites
  const rows = page.locator('table tbody tr').filter({ has: page.locator('td:nth-child(9)') })
  const asked = page.waitForRequest((r) => r.url().includes('/api/attendance/daily-punches') && r.url().includes(`location_id=${site.id}`))
  await picker.selectOption(String(site.id))
  await asked
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toContainText(`${TAG} Pagewise`)
  await page.getByTestId('att-search').fill('zz-nobody-e2e34')
  await expect(page.getByText('No attendance for this day')).toBeVisible()
  await page.reload()
  await expect(picker).toHaveValue(String(site.id))                            // the last site chosen
  await expect(rows).toHaveCount(1)
  await picker.selectOption('')
  await expect.poll(() => rows.count()).toBeGreaterThan(1)
  await ctx.close()
})

test('Attendance in a big company: HR\'s own site first, then all sites 100 a page', async ({ browser }) => {
  const { ctx, page } = await hr(browser)
  // the stack has under 500 people: the site list says more, so the page acts as in a big company
  await page.route('**/api/locations', async (route) => {
    const res = await route.fetch()
    const sites = (await res.json()).map((s) => (s.is_active ? { ...s, employee_count: (s.employee_count || 0) + 200 } : s))
    await route.fulfill({ response: res, json: sites })
  })
  // HR's own site (else the default one); a retired one: the first site
  const meId = (await (await admin.get('/api/auth/me')).json()).id
  const [me] = await (await admin.get(`/api/employees/pick?ids=${meId}`)).json()
  const active = (await (await admin.get('/api/locations')).json()).filter((s) => s.is_active)
  const mine = me.location_id || active.find((s) => s.is_default)?.id
  const own = String(active.some((s) => s.id === mine) ? mine : active[0].id)
  const first = page.waitForRequest((r) => r.url().includes('/api/attendance/daily-punches'))
  await page.goto(`/attendance?date=${today()}`)
  const url = new URL((await first).url())
  expect(url.searchParams.get('location_id')).toBe(own)
  expect(url.searchParams.get('size')).toBe('100')
  await expect(page.getByTestId('att-site')).toHaveValue(own)

  const rows = page.locator('table tbody tr').filter({ has: page.locator('td:nth-child(9)') })
  const everyone = await (await admin.get(`/api/attendance/daily-punches?date=${today()}&page=1&size=100`)).json()
  await page.getByTestId('att-site').selectOption('')
  const pager = page.getByTestId('att-pages')
  if (everyone.total <= 100) {
    test.info().annotations.push({ type: 'note', description: `${everyone.total} people today: one page, no pager to check` })
    await expect(rows).toHaveCount(everyone.total)
    await expect(pager).toHaveCount(0)
  } else {
    await expect(pager).toContainText(`1–100 of ${everyone.total.toLocaleString()}`)
    await expect(rows).toHaveCount(100)
    const p2 = await (await admin.get(`/api/attendance/daily-punches?date=${today()}&page=2&size=100`)).json()
    await pager.getByRole('button', { name: 'Next' }).click()
    await expect(pager).toContainText(`101–${Math.min(200, everyone.total).toLocaleString()} of`)
    await expect(rows).toHaveCount(p2.punches.length)
    await expect(rows.first()).toContainText(p2.punches[0].name)
    await expect(pager.getByRole('button', { name: 'Previous' })).toBeEnabled()
  }
  await page.evaluate(() => localStorage.removeItem('attendance-site'))
  await ctx.close()
})

test('a people dropdown lists people with nothing typed and searches on the server', async ({ page, loginAs }) => {
  await loginAs('admin', '/field/team?tab=staff')
  const who = page.locator('#fs-who')
  await expect(who).toBeVisible()
  const listed = await (await admin.get('/api/employees/pick')).json()
  expect(listed.length).toBeGreaterThan(1)
  await expect(who.locator('option')).toHaveCount(listed.length + 1)           // and the "Choose…" line
  await expect(who.locator('option', { hasText: `${TAG} Pagewise` })).toHaveCount(1)
  const search = page.getByLabel('Search people')
  const asked = page.waitForRequest((r) => r.url().includes('/api/employees/pick') && r.url().includes(`q=${TAG.split(' ')[1]}`))
  await search.fill(TAG.split(' ')[1])
  await asked
  await expect(who.locator('option')).toHaveCount(2)
  await expect(who.locator('option').nth(1)).toContainText(`${TAG} Pagewise`)
  await who.selectOption(String(worker.id))
  await search.fill('')
  await expect(who).toHaveValue(String(worker.id))                             // the choice stays as the list changes
  await search.fill('zz-nobody-e2e34')
  await expect(who.locator('option')).toHaveCount(2)                           // "Choose…" and the chosen person only
  await expect(who).toHaveValue(String(worker.id))
})
