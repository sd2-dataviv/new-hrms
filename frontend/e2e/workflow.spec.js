// Phase 10 C: approvals keep moving. A manager going away sets a stand-in who then
// approves from their Inbox; HR sets reminder times and builds an automation that
// fires when a new employee joins.
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, boss, cover, worker, made = [], rules = [], slaBefore

test.describe.configure({ mode: 'serial' })

async function person(role, extra = {}) {
  const email = `wf.${role}.${TAG}.${made.length}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Wf ${role} ${TAG}${made.length}`, email,
    password: 'Welcome@123', role, designation: 'QA', ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.push(p.id)
  return { ...p, creds: { email, password: 'Welcome@123' } }
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  slaBefore = await (await admin.get('/api/workflow/sla')).json()
  boss = await person('manager')
  cover = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
})

test.afterAll(async () => {
  await admin.put('/api/workflow/sla', { data: slaBefore })
  for (const id of rules) await admin.delete(`/api/workflow/automations/${id}`)
  for (const id of made.reverse()) {
    const r = await admin.delete(`/api/employees/${id}`)
    if (r.status() !== 204) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('a manager sets a stand-in, who then approves from their Inbox', async ({ page, loginAs, browser }) => {
  await loginAs(boss.creds, '/workflow?tab=stand-in')
  const form = page.getByTestId('delegation-form')
  await expect(form).toBeVisible()
  // the end before the start is caught before anything is sent
  await page.locator('#dl-delegate').selectOption(String(cover.id))
  const start = await page.locator('#dl-start').inputValue()
  await page.locator('#dl-end').fill('2020-01-01')
  await form.getByRole('button', { name: 'Set stand-in' }).click()
  await expect(page.locator('#dl-end-error')).toBeVisible()
  const end = new Date(start); end.setDate(end.getDate() + 3)
  await page.locator('#dl-end').fill(end.toISOString().slice(0, 10))
  await page.locator('#dl-note').fill('Plant visit')
  await form.getByRole('button', { name: 'Set stand-in' }).click()
  await expect(page.getByText('Stand-in set')).toBeVisible()
  const list = page.getByTestId('delegations')
  await expect(list).toContainText(cover.name)
  await expect(list).toContainText('Active')

  // the worker asks for a day off; the stand-in sees and approves it
  const w = await apiAs(worker.creds)
  const day = new Date(Date.UTC(new Date().getUTCFullYear() + 1, 8 + Math.floor(Math.random() * 3), 1 + Math.floor(Math.random() * 20)))   // within the booking limit
  while ([0, 6].includes(day.getUTCDay())) day.setUTCDate(day.getUTCDate() + 1)
  const iso = day.toISOString().slice(0, 10)
  const lv = await (await w.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: iso, end_date: iso,
    reason: 'Wedding' } })).json()
  await w.dispose()

  const ctx = await browser.newContext()
  const p2 = await ctx.newPage()
  const s = await (await import('./fixtures.js')).apiLogin(cover.creds)
  await p2.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await p2.goto('/inbox')
  const row = p2.getByTestId(`inbox-leave-${lv.id}`)
  await expect(row).toContainText(worker.name)
  await row.getByRole('button', { name: /^Approve/ }).click()
  await expect(p2.getByText(/^Approved:/)).toBeVisible()
  await ctx.close()
  const hist = await (await admin.get(`/api/leaves/history/${worker.id}`)).json()
  expect(hist.find((x) => x.id === lv.id).status).toBe('approved')

  // back from the trip: end it
  await page.reload()
  await page.getByRole('button', { name: `End stand-in ${cover.name}` }).click()
  await expect(page.getByText('Stand-in ended')).toBeVisible()
})

test('HR sets reminder times, with a clear check', async ({ page, loginAs }) => {
  await loginAs('admin', '/workflow?tab=reminders')
  await page.locator('#sla-overtime-remind').fill('30')
  await page.locator('#sla-overtime-escalate').fill('20')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.locator('#sla-overtime-escalate-error')).toBeVisible()        // escalate must be later
  await page.locator('#sla-overtime-remind').fill('8')
  await page.locator('#sla-overtime-escalate').fill('20')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Reminder times saved')).toBeVisible()
  expect((await (await admin.get('/api/workflow/sla')).json()).overtime).toEqual({ remind_hours: 8, escalate_hours: 20 })
  await page.getByRole('button', { name: 'Run now' }).click()
  await expect(page.getByTestId('sla-run-result')).toContainText(/reminder\(s\)/)
})

test('HR builds an automation and it runs when a new employee joins', async ({ page, loginAs }) => {
  await loginAs('admin', '/workflow?tab=automations')
  await page.getByTestId('au-template-new-joiner').click()
  const form = page.getByTestId('automation-form')
  await expect(form).toBeVisible()
  const name = `Joiner kit ${TAG}`
  await page.locator('#au-name').fill(name)
  await expect(page.getByTestId('au-preview')).toContainText(/When a new employee is added/)
  await form.getByRole('button', { name: 'Save automation' }).click()
  await expect(page.getByText('Automation saved')).toBeVisible()
  const rule = (await (await admin.get('/api/workflow/automations')).json()).find((r) => r.name === name)
  rules.push(rule.id)
  await expect(page.getByTestId(`automation-${rule.id}`)).toBeVisible()

  await ensureDepartment(admin, `Dept ${TAG}`)
  await person('employee', { department: `Dept ${TAG}` })                            // the event
  await page.reload()
  await expect(page.getByTestId(`automation-count-${rule.id}`)).toContainText(/[1-9][0-9]* runs?/)
  await page.getByRole('button', { name: `Runs ${name}` }).click()
  await expect(page.getByTestId(`automation-runs-${rule.id}`)).toContainText('OK')

  await page.getByRole('button', { name: `Delete ${name}` }).click()
  await page.getByRole('button', { name: `Yes, delete ${name}` }).click()
  await expect(page.getByText('Automation deleted')).toBeVisible()
  rules = rules.filter((x) => x !== rule.id)
})
