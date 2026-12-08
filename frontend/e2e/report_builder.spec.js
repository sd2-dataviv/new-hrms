// Phase 17 D smoke: HR starts from "Headcount by department and site", previews it, saves it, exports Excel
// (the file is checked) and shares it with a manager, who runs it and sees only their team; on a phone the
// builder page doesn't scroll sideways (the preview table scrolls inside its own box).
import { test, expect, apiAs, apiLogin, ensureDepartment } from './fixtures.js'
import { readXlsx } from './xlsx.js'

const TAG = Math.random().toString(36).slice(2, 7)
const DEPT = `RB-${TAG}`
let admin, boss, bossCreds, people = [], reportId

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  bossCreds = { email: `rb.boss.${TAG}@company.com`, password: 'Welcome@123' }
  const b = await admin.post('/api/employees', { data: { name: `RB Boss ${TAG}`, ...bossCreds, role: 'manager', designation: 'Supervisor' } })
  expect(b.ok(), await b.text()).toBeTruthy()
  boss = await b.json()
  // two people in the test department: one reports to the manager, one doesn't
  for (const [n, manager] of [['Team', boss.id], ['Other', null]]) {
    const r = await admin.post('/api/employees', { data: {
      name: `RB ${n} ${TAG}`, email: `rb.${n.toLowerCase()}.${TAG}@company.com`, password: 'Welcome@123', role: 'employee',
      designation: 'Fitter', department: DEPT, reporting_manager_id: manager } })
    expect(r.ok(), await r.text()).toBeTruthy()
    people.push(await r.json())
  }
})

test.afterAll(async () => {
  if (reportId) await admin.delete(`/api/report-builder/reports/${reportId}`)
  for (const p of [...people, boss].filter(Boolean)) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
})

const deptRow = (page) => page.getByTestId('rb-preview-table').getByTestId('rb-row').filter({ hasText: DEPT })

test('HR starts from a template, previews, saves, exports Excel and shares it', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/report-builder')
  await page.getByTestId('rb-lib-template:headcount').getByRole('link').click()
  await expect(page).toHaveURL(/\/report-builder\/new\?lib=template%3Aheadcount/)
  await expect(page.getByTestId('rb-preview-table')).toBeVisible()
  await expect(deptRow(page)).toHaveCount(1)
  await expect(deptRow(page)).toContainText('2')                          // both people of the department
  await expect(page.getByTestId('rb-preview-count')).toContainText('groups')

  await page.getByTestId('rb-name').fill(`Headcount ${TAG}`)
  await page.getByTestId('rb-save-btn').click()
  await expect(page).toHaveURL(/\/report-builder\/\d+$/)
  reportId = Number(page.url().match(/(\d+)$/)[1])
  await expect(page.getByTestId('rb-title')).toHaveText(`Headcount ${TAG}`)

  const download = page.waitForEvent('download')
  await page.getByTestId('rb-export-xlsx').click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(new RegExp(`^Headcount_${TAG}_\\d{4}-\\d{2}-\\d{2}\\.xlsx$`))
  const rows = readXlsx(await file.path())
  expect(rows[2]).toEqual(['Department', 'Site', 'Count'])
  expect(rows.some((r) => r && r[0] === DEPT && Number(r[2]) === 2)).toBeTruthy()

  await page.getByTestId(`rb-share-${boss.id}`).check()
  await page.getByTestId('rb-share-save').click()
  await expect.poll(async () => (await (await admin.get(`/api/report-builder/reports/${reportId}`)).json()).shared_with.map((p) => p.id))
    .toEqual([boss.id])
  const runs = await (await admin.get('/api/report-builder/runs', { params: { report_id: reportId } })).json()
  expect(runs.some((r) => r.format === 'xlsx')).toBeTruthy()                // the export is logged
  expect(errors).toEqual([])
})

test('the manager runs the shared report and sees only their team', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(bossCreds, '/report-builder')
  await expect(page.getByTestId('rb-new')).toHaveCount(0)                  // managers don't build
  await page.getByTestId(`rb-report-${reportId}`).click()
  await expect(page.getByTestId('rb-title')).toHaveText(`Headcount ${TAG}`)
  await expect(page.getByTestId('rb-preview-table')).toBeVisible()
  await expect(page.getByTestId('rb-preview-table').getByTestId('rb-row')).toHaveCount(1)   // their one report
  await expect(deptRow(page)).toContainText('1')
  const mgr = await apiAs(bossCreds)
  expect((await mgr.get('/api/report-builder/catalogue')).status()).toBe(403)
  const p = await (await mgr.post('/api/report-builder/preview', { data: { report_id: reportId } })).json()
  expect(p.rows).toEqual([[DEPT, expect.any(String), 1]])
  expect(errors).toEqual([])
})

test('on a phone the builder does not scroll sideways', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const s = await apiLogin('admin')
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token)
    localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto('/report-builder/new?template=joiners_leavers')
  await expect(page.getByTestId('rb-preview-table')).toBeVisible()
  await expect(page.getByTestId('rb-step-fields')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  expect(wide).toBe(false)
  await page.goto('/report-builder')
  await expect(page.getByTestId('rb-library')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false)
  expect(errors).toEqual([])
  await ctx.close()
})
