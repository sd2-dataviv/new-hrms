// 43 A smoke: HR's leave register (filters, flags, Excel, a person's leave), a manager sees only their team,
// an employee has no register; the analytics leave card and the manager's team leave card; phone cards.
import { test, expect, apiAs } from './fixtures.js'

let admin, carol
const YEAR = new Date().getFullYear()

test.beforeAll(async () => {
  admin = await apiAs('admin')
  carol = await apiAs('carol')
})

test.afterAll(async () => {
  await admin.dispose()
  await carol.dispose()
})

const register = async (api, params = '') => (await api.get(`/api/leaves/register?size=1${params}`)).json()

test('HR filters the register, downloads it and opens a person', async ({ page, loginAs }) => {
  const all = await register(admin)
  await loginAs('admin', '/leaves?tab=register')
  const reg = page.getByTestId('leave-register')
  await expect(reg.getByTestId('leave-reg-count')).toHaveText(`People: ${all.total}`)
  await expect(reg.getByTestId('leave-reg-totals')).toBeVisible()
  for (const c of all.columns) await expect(reg.getByTestId('leave-reg-table').locator('thead')).toContainText(c.label)

  await reg.getByTestId('leave-reg-show-encash').click()
  await expect(reg.getByTestId('leave-reg-count')).toHaveText(`People: ${all.flag_counts.encash}`)
  await reg.getByTestId('leave-reg-show-all').click()

  await reg.getByTestId('leave-reg-search').fill('Alice')
  await expect(reg.getByTestId('leave-reg-count')).toHaveText('People: 1')
  const alice = (await register(admin, '&q=Alice')).rows[0]
  await expect(reg.getByTestId(`leave-reg-row-${alice.employee_id}`)).toContainText('Alice Johnson')

  const download = page.waitForEvent('download')
  await reg.getByTestId('leave-reg-download').click()
  expect((await download).suggestedFilename()).toBe(`leave_register_${YEAR}.xlsx`)

  await reg.getByTestId(`leave-reg-open-${alice.employee_id}`).click()
  const m = page.getByTestId('leave-reg-detail')
  await expect(m).toContainText('Alice Johnson')
  await expect(m).toContainText('Casual Leave')
  await page.keyboard.press('Escape')
  await expect(m).toBeHidden()
})

test('a manager sees only their team; an employee has no register', async ({ page, loginAs }) => {
  const team = await register(carol)
  expect(team.total).toBeGreaterThan(0)
  expect(team.total).toBeLessThan((await register(admin)).total)
  await loginAs('carol', '/leaves?tab=register')
  await expect(page.getByTestId('leave-reg-count')).toHaveText(`People: ${team.total}`)

  await page.goto('/')
  const card = page.getByTestId('mgr-team-leave')
  await expect(card).toBeVisible()
  await expect(card).toContainText('Casual Leave')

  const bob = await apiAs('bob')
  expect((await bob.get('/api/leaves/register')).status()).toBe(403)
  await bob.dispose()
  await loginAs('bob', '/leaves')
  await expect(page.getByTestId('leave-tab-request')).toBeVisible()
  await expect(page.getByTestId('leave-tab-register')).toHaveCount(0)
})

test('analytics shows leave used of entitled by type', async ({ page, loginAs }) => {
  await loginAs('admin', '/analytics')
  const card = page.getByTestId('analytics-leave')
  await card.scrollIntoViewIfNeeded()
  await expect(card.getByTestId('analytics-leave-type-casual')).toContainText('Casual Leave')
  await card.getByTestId('analytics-leave-register').click()
  await expect(page.getByTestId('leave-register')).toBeVisible()
})

test('the register is one card a person on a phone @mobile', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves?tab=register')
  await expect(page.getByTestId('leave-reg-cards')).toBeVisible()
  await expect(page.getByTestId('leave-reg-table')).toBeHidden()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
})
