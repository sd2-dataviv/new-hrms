// Phase 11 A: journeys. HR builds a template (with the editor's checks), starts a
// joiner's onboarding; the manager ticks their task from the Inbox, the joiner
// accepts the rules from My tasks, and the journey completes.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, boss, worker, made = [], tplIds = []

test.describe.configure({ mode: 'serial' })

async function person(role, extra = {}) {
  const email = `jr.${role}.${TAG}.${made.length}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Jr ${role} ${TAG}${made.length}`, email,
    password: 'Welcome@123', role, designation: 'QA', ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.push(p.id)
  return { ...p, creds: { email, password: 'Welcome@123' } }
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
})

test.afterAll(async () => {
  for (const id of made.reverse()) {
    const r = await admin.delete(`/api/employees/${id}`)
    if (r.status() !== 204) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  }
  for (const id of tplIds) {
    const r = await admin.delete(`/api/journeys/templates/${id}`)
    if (r.status() !== 204) await admin.put(`/api/journeys/templates/${id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('HR builds a template; the editor catches a PPE step with no items', async ({ page, loginAs }) => {
  await loginAs('admin', '/journeys?tab=templates')
  await page.getByTestId('tpl-new').click()
  const form = page.getByTestId('template-form')
  await page.locator('#tpl-name').fill(`Line joiner ${TAG}`)
  await page.locator('#st-title-0').fill('Choose a buddy')
  await page.locator('#st-owner-0').selectOption('manager')
  await page.locator('#st-offset-0').fill('-2')
  await expect(page.getByTestId('st-offset-text-0')).toContainText(/2 days before/)
  await page.getByTestId('tpl-add-step').click()
  await page.locator('#st-title-1').fill('Safety rules')
  await page.locator('#st-owner-1').selectOption('employee')
  await page.locator('#st-type-1').selectOption('acknowledge')
  await page.locator('#st-text-1').fill('I will wear my PPE')
  await page.getByTestId('tpl-add-step').click()
  await page.locator('#st-title-2').fill('PPE kit')
  await page.locator('#st-type-2').selectOption('issue_ppe')
  await page.getByTestId('tpl-save').click()
  await expect(page.getByTestId('st-config-error-2')).toBeVisible()          // no item named
  await page.getByRole('button', { name: 'Remove step 3' }).click()
  await expect(page.getByTestId('tpl-timeline')).toBeVisible()
  await page.getByTestId('tpl-save').click()
  await expect(page.getByText('Template saved')).toBeVisible()
  const t = (await (await admin.get('/api/journeys/templates')).json()).find((x) => x.name === `Line joiner ${TAG}`)
  tplIds.push(t.id)
  expect(t.steps.map((s) => [s.title, s.owner, s.offset_days, s.type])).toEqual([
    ['Choose a buddy', 'manager', -2, 'checklist'], ['Safety rules', 'employee', 0, 'acknowledge']])
})

test('HR starts the onboarding; a second one is refused clearly', async ({ page, loginAs }) => {
  const tpl = tplIds[0]
  await loginAs('admin', `/journeys?tab=people&start=${worker.id}`)
  const form = page.getByTestId('start-journey-form')
  await expect(form).toBeVisible()
  await expect(page.locator('#sj-employee')).toHaveValue(String(worker.id))   // from ?start=
  await page.locator('#sj-template').selectOption(String(tpl))
  const d = new Date(); d.setDate(d.getDate() + 2)
  await page.locator('#sj-date').fill(d.toISOString().slice(0, 10))
  await page.getByTestId('sj-submit').click()
  await expect(page.getByText('Journey started')).toBeVisible()
  await expect(page.getByTestId('start-journey-done')).toBeVisible()           // with a link to it
  await page.locator('#sj-employee').selectOption(String(worker.id))         // the form was cleared: again
  await page.getByTestId('sj-submit').click()
  await expect(page.getByTestId('start-journey-error')).toContainText(/already has an active/)
})

test('the manager ticks their task in the Inbox; the joiner accepts; it completes', async ({ page, loginAs, browser }) => {
  await loginAs(boss.creds, '/inbox')
  const task = page.getByRole('button', { name: new RegExp(`^Mark Done Choose a buddy: ${worker.name}`, "i") })
  await expect(task).toBeVisible()
  await task.click()
  await expect(page.getByText(/^Done: Choose a buddy/)).toBeVisible()

  const ctx = await browser.newContext()
  const p2 = await ctx.newPage()
  const s = await (await import('./fixtures.js')).apiLogin(worker.creds)
  await p2.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await p2.goto('/journeys?tab=tasks')
  const mine = p2.locator('[data-testid^="jtask-"]').filter({ hasText: 'Safety rules' })
  await expect(mine).toBeVisible()
  await expect(mine).toContainText('I will wear my PPE')
  await mine.getByRole('button', { name: /^I Accept/ }).click()
  await expect(p2.getByTestId('jtasks-empty')).toBeVisible()
  await ctx.close()

  const list = await (await admin.get(`/api/journeys?employee_id=${worker.id}&status=all`)).json()
  expect(list[0].status).toBe('completed')
  expect(list[0].progress).toBe(100)
  await page.goto(`/journeys/${list[0].id}`)
  await expect(page.getByTestId('jd-status')).toContainText(/Completed/i)
})
