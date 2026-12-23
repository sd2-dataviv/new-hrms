// 58: the Attendance Agent. HR turns it on, picks the hour (each site's own time), runs it now; a day with a check-in
// and no check-out comes as "Add Check-out", and approving it sets the time through an approved correction.
import AxeBuilder from '@axe-core/playwright'
import { test, expect, apiAs } from './fixtures.js'

const KEY = 'attendance_agent'
const ago = (n) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date(Date.now() - n * 86400000))

test('HR sets the hour, runs it, and approves a missing check-out from the Agent Inbox', async ({ page, loginAs }) => {
  test.setTimeout(120_000)
  const admin = await apiAs('admin')
  const bob = (await apiAs('bob')).user
  const day = ago(1)
  expect((await admin.put('/api/attendance/day', { data: { employee_id: bob.id, date: day, login_time: '09:00', logout_time: null } })).ok()).toBeTruthy()
  expect((await admin.put(`/api/agents/${KEY}`, { data: { enabled: true, level: 1, hour: 6 } })).ok()).toBeTruthy()
  try {
    await loginAs('admin', '/agents')
    const card = page.getByTestId(`agent-${KEY}`)
    await expect(card.getByRole('heading', { name: 'Attendance Agent' })).toBeVisible()
    await expect(card.getByTestId(`agent-level-${KEY}`)).toHaveValue('1')
    await expect(card.getByTestId(`agent-hour-${KEY}`)).toHaveValue('6')
    await expect(card).toContainText("Daily 06:00, each site's own time")

    await card.getByLabel('Runs At').selectOption('7')
    await expect(card).toContainText("Daily 07:00, each site's own time")
    await card.getByLabel('Runs At').selectOption('6')
    await expect(card).toContainText("Daily 06:00, each site's own time")

    await card.getByTestId(`agent-run-${KEY}`).click()
    await expect(page.getByText(/Attendance Agent: \d+ item\(s\)/)).toBeVisible({ timeout: 60_000 })   // the AI writes the day in short

    const open = await (await admin.get('/api/agents/items', { params: { state: 'open', agent: KEY, limit: 300 } })).json()
    const it = open.find((i) => i.employee_id === bob.id && i.day === day && i.action === 'add_checkout')
    expect(it, 'an Add Check-out item for Bob').toBeTruthy()
    expect(it.status).toBe('pending_approval')
    const all = await (await admin.get('/api/agents/items', { params: { state: 'all', agent: KEY, limit: 300 } })).json()
    expect(all.some((i) => i.employee_id === null && / present$/.test(i.title)), 'the day in short').toBeTruthy()

    await page.getByTestId('agent-filter').selectOption(KEY)
    const row = page.getByTestId(`agent-item-${it.id}`)
    await expect(row).toContainText(it.title)
    await expect(row).toContainText('Check-out from')
    const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
    expect(r.violations.filter((v) => ['serious', 'critical'].includes(v.impact)).map((v) => v.id)).toEqual([])

    await row.getByTestId(`agent-approve-${it.id}`).click()
    await expect(page.getByText(/check-out set to \d\d:\d\d/).first()).toBeVisible()
    await expect(row).toHaveCount(0)                                  // it leaves the Inbox

    const fixes = await (await admin.get('/api/attendance/corrections', { params: { scope: 'team', status: 'approved', limit: 500 } })).json()
    const c = fixes.find((x) => x.employee_id === bob.id && x.date === day)
    expect(c.reason).toMatch(/^Attendance Agent: no check-out/)
    expect(c.logout_time).toBe(it.title.match(/add check-out (\d\d:\d\d)/)[1])
  } finally {
    await admin.put(`/api/agents/${KEY}`, { data: { enabled: false } })
  }
})

test('@mobile the agent cards and the Inbox fit a phone', async ({ page, loginAs }) => {
  await loginAs('admin', '/agents')
  const card = page.getByTestId(`agent-${KEY}`)
  await expect(card.getByLabel('Runs At')).toBeVisible()
  await expect(card.getByTestId(`agent-run-${KEY}`)).toBeVisible()
  await expect(page.getByTestId('agent-filter')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy()
})
