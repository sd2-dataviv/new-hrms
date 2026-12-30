// Roadmap 35 A smoke: the reports library (search, favourite), a pay check with its table, a report with a
// formula column, totals and a bar chart, pinned to the dashboard; the page never scrolls sideways.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, reportId

test.describe.configure({ mode: 'serial' })
test.beforeAll(async () => {
  admin = await apiAs('admin')
  // start with no favourites (a crawl or a tester may have starred some)
  const lib = await (await admin.get('/api/report-builder/library')).json()
  for (const key of lib.favourites || []) await admin.delete(`/api/report-builder/favourites/${key}`)
})
test.afterAll(async () => {
  if (reportId) await admin.delete(`/api/report-builder/reports/${reportId}`)
  await admin.delete('/api/report-builder/favourites/builtin:salary_variance')
})

test('the library finds reports and keeps favourites', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/report-builder')
  await expect(page.getByTestId('rb-library')).toBeVisible()
  await page.getByTestId('rb-lib-q').fill('salary change')
  const card = page.getByTestId('rb-lib-builtin:salary_variance')
  await expect(card).toBeVisible()
  await page.getByTestId('rb-fav-builtin:salary_variance').click()
  await expect(page.getByTestId('rb-fav-builtin:salary_variance')).toHaveAttribute('aria-pressed', 'true')
  await page.getByTestId('rb-lib-q').fill('')
  await page.getByTestId('rb-lib-fav-only').click()
  await expect(page.getByTestId('rb-library').locator('li')).toHaveCount(1)
  await card.getByRole('link').click()
  await expect(page.getByTestId('rc-title')).toContainText('Salary change')
  await page.getByLabel('Month', { exact: true }).fill('2026-11')         // not the table "Salary change from last month"
  await page.getByTestId('rc-run').click()
  // a fresh company may have no payroll that month: the page then says so instead of rows
  await expect(page.getByTestId('rc-count')).toBeVisible({ timeout: 30_000 })
  if (!/Nothing to check/.test(await page.getByTestId('rc-count').innerText())) {
    await expect(page.getByTestId('rc-table').getByTestId('rb-row').first()).toBeVisible()
  }
  expect(errors).toEqual([])
})

test('a library report opened by its own link, and after a reload, is that report', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', `/report-builder/new?lib=${encodeURIComponent('lib:headcount_by_designation')}`)   // a pasted link
  for (let i = 0; i < 2; i++) {
    await expect(page.getByTestId('rb-name')).toHaveValue('Headcount by designation')
    await expect(page.getByTestId('rb-dataset')).toHaveValue('employees')
    await expect(page.locator('#rb-group-0')).toHaveValue('designation')
    if (i === 0) await page.reload()
  }
  expect(errors).toEqual([])
})

test('a report with a formula, totals and a chart, pinned to the dashboard', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const r = await admin.post('/api/report-builder/reports', { data: { name: `35A ${TAG}`, definition: {
    dataset: 'attendance', filters: [{ field: 'date', op: 'relative', value: 'last_month' }],
    group_by: [{ field: 'department' }], aggregates: [{ fn: 'count' }, { fn: 'sum', field: 'overtime_hours' }] } } })
  expect(r.ok(), await r.text()).toBeTruthy()
  reportId = (await r.json()).id
  await loginAs('admin', `/report-builder/${reportId}`)
  await page.getByTestId('rb-add-calc').click()
  await page.getByLabel('Column name').fill('OT per day')
  await page.getByTestId('rb-calc-0-formula').fill('round(sum__overtime_hours / count, 2)')
  await page.getByTestId('rb-totals').check()
  await page.getByTestId('rb-chart-type').selectOption('bar')
  await expect(page.getByTestId('rb-chart')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('rb-preview-table-totals')).toContainText('Total')
  await expect(page.getByTestId('rb-preview-table').locator('th', { hasText: 'OT per day' })).toBeVisible()
  await page.getByTestId('rb-save-btn').click()
  await expect(page.getByText('Report saved')).toBeVisible()
  await page.getByTestId('rb-pin').click()
  await expect(page.getByTestId('rb-pin')).toHaveAttribute('aria-pressed', 'true')
  await page.goto('/dashboard')
  await expect(page.getByTestId(`pin-${reportId}`)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId(`pin-chart-${reportId}`)).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)
  expect(wide).toBe(false)
  expect(errors).toEqual([])
})
