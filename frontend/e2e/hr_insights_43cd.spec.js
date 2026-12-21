// 43 C+D smoke: starter leaderboards, a closed month's ranks with their parts, KPI updates (an update with a
// comment, the manager's feed), My Rank on the dashboard, Team Efficiency (table, a team's detail, Excel,
// a manager's own teams only); phone layout.
import { test, expect, apiAs } from './fixtures.js'

let admin, bob, carol, goal, boards
const now = new Date()
const last = new Date(now.getFullYear(), now.getMonth() - 1, 1)
const LAST = `${last.getFullYear()}-${String(last.getMonth() + 1).padStart(2, '0')}`
const TITLE = 'Cut rework on line 2'

test.beforeAll(async () => {
  admin = await apiAs('admin')
  bob = await apiAs('bob')
  carol = await apiAs('carol')
  await admin.post('/api/leaderboards/starters')
  boards = await (await admin.get('/api/leaderboards')).json()
  const me = await (await bob.get('/api/auth/me')).json()
  // an earlier run's goal would pull Bob's score down
  const old = (await (await admin.get(`/api/goals?employee_id=${me.id}&status=active`)).json()).goals
  for (const g of old.filter((g) => g.title === TITLE)) await admin.put(`/api/goals/${g.id}`, { data: { status: 'cancelled' } })
  const r = await admin.post('/api/goals', { data: { employee_id: me.id, title: TITLE, category: 'kpi', target_value: 100, unit: '%' } })
  expect(r.status()).toBe(201)
  goal = await r.json()
})

test.afterAll(async () => {
  if (goal) await admin.put(`/api/goals/${goal.id}`, { data: { status: 'cancelled' } })
  await admin.dispose()
  await bob.dispose()
  await carol.dispose()
})

const byStarter = (k) => boards.find((b) => b.starter === k)

test('HR sees last month ranked, with the parts of each score', async ({ page, loginAs }) => {
  const board = byStarter('always_on_time')
  const data = await (await admin.get(`/api/leaderboards/${board.id}?period=${LAST}`)).json()
  expect(data.total).toBeGreaterThan(0)
  await loginAs('admin', `/performance?tab=boards&board=${board.id}`)
  const view = page.getByTestId('lb-board')
  await expect(view).toContainText('Always On Time')
  await view.getByTestId('lb-period').selectOption(LAST)
  await expect(view.getByTestId('lb-count')).toContainText(`${data.total} ranked`)
  await expect(view.getByTestId('lb-count')).toContainText('final')
  const first = view.getByTestId('lb-rows').locator('li').first()
  await expect(first).toContainText(data.rows[0].name)
  await expect(first).toContainText('On Time')
  await first.getByRole('button', { name: 'Give Award' }).click()
  await expect(page.getByTestId('lb-citation')).toBeVisible()
  await page.keyboard.press('Escape')
})

test('an update with a comment reaches the manager; My Rank shows the goal board', async ({ page, loginAs }) => {
  await loginAs('bob', '/performance?tab=kpi')
  const mine = page.getByTestId(`kpi-mine-${goal.id}`)
  await expect(mine).toContainText(goal.title)
  await page.getByTestId(`kpi-update-${goal.id}`).click()
  const form = page.getByTestId(`kpi-form-${goal.id}`)
  await form.getByTestId('kpi-value').fill('35')
  await form.getByTestId('kpi-comment').fill('New fixture on station 3')
  await form.getByTestId('kpi-save').click()
  await expect(form).toBeHidden()
  await expect(page.getByTestId('kpi-feed')).toContainText('New fixture on station 3')
  await expect(mine).toContainText('35% done')

  await page.goto('/')
  const board = byStarter('goal_achievers')
  const rank = page.getByTestId(`my-rank-${board.id}`)
  await expect(rank).toContainText('Goal Achievers')
  // the place the server gives Bob (other people's goals on this database decide if it is the first)
  const said = (await (await bob.get('/api/leaderboards/me')).json()).find((b) => b.id === board.id)
  expect(said.me.rank).toBeGreaterThanOrEqual(1)
  await expect(rank).toContainText(`Rank ${said.me.rank} of ${said.me.of}`)

  const feed = await (await carol.get('/api/kpi-updates')).json()
  expect(feed.items.some((u) => u.comment === 'New fixture on station 3')).toBeTruthy()
  await loginAs('carol', '/performance?tab=kpi')
  await expect(page.getByTestId('kpi-summary')).toContainText('at risk')
  await expect(page.getByTestId('kpi-feed')).toContainText('New fixture on station 3')
})

test('Team Efficiency: HR compares departments, opens one, downloads; a manager sees only their teams', async ({ page, loginAs }) => {
  const all = await (await admin.get('/api/team-efficiency?kind=department')).json()
  expect(all.teams.length).toBeGreaterThan(1)
  await loginAs('admin', '/team-efficiency')
  const pageEl = page.getByTestId('team-efficiency')
  await expect(pageEl.getByTestId('te-table')).toBeVisible()
  for (const t of all.teams.slice(0, 3)) await expect(pageEl.getByTestId(`te-row-${t.key}`)).toContainText(t.name)
  const download = page.waitForEvent('download')
  await pageEl.getByTestId('te-download').click()
  expect((await download).suggestedFilename()).toMatch(/^team_efficiency_department_.*\.xlsx$/)
  await pageEl.getByTestId(`te-open-${all.teams[0].key}`).click()
  const detail = page.getByTestId('te-detail')
  await expect(detail.getByTestId('te-trend')).toBeVisible()
  await expect(detail.getByTestId('te-people')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(detail).toBeHidden()

  const mgr = await (await carol.get('/api/team-efficiency?kind=department')).json()
  expect(mgr.kind).toBe('manager')
  await loginAs('carol', '/team-efficiency')
  await expect(page.getByTestId('te-kind')).toHaveCount(0)
  await expect(page.getByTestId('te-targets-open')).toHaveCount(0)
  for (const t of mgr.teams) await expect(page.getByTestId(`te-row-${t.key}`)).toBeVisible()
  expect((await bob.get('/api/team-efficiency')).status()).toBe(403)
})

test('boards and Team Efficiency fit a phone @mobile', async ({ page, loginAs }) => {
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  await loginAs('admin', `/performance?tab=boards&board=${byStarter('always_on_time').id}`)
  await expect(page.getByTestId('perf-tab-boards')).toBeInViewport()
  await page.getByTestId('lb-period').selectOption(LAST)
  await expect(page.getByTestId('lb-rows')).toBeVisible()
  expect(await overflow()).toBeLessThanOrEqual(1)
  const all = await (await admin.get('/api/team-efficiency?kind=department')).json()
  await loginAs('admin', '/team-efficiency')
  const card = page.getByTestId(`te-card-${all.teams[0].key}`)
  await expect(card).toContainText(all.teams[0].name)
  await expect(page.getByTestId('te-card-company')).toBeVisible()
  await expect(page.getByTestId('te-table')).toBeHidden()
  expect(await overflow()).toBeLessThanOrEqual(1)
  await card.getByRole('button', { name: all.teams[0].name }).click()
  await expect(page.getByTestId('te-people-cards')).toBeVisible()
  expect(await overflow()).toBeLessThanOrEqual(1)
})
