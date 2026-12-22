// Phase 10 B: one Inbox for everything waiting on you, Ctrl K search, and HR's
// own employee fields.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, boss, worker, made = [], fieldIds = []

test.describe.configure({ mode: 'serial' })

async function person(role, extra = {}) {
  const email = `inbox.${role}.${TAG}.${made.length}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `Inbox ${role} ${TAG}${made.length}`, email,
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
  for (const id of fieldIds) await admin.put(`/api/custom-fields/${id}`, { data: { is_active: false } })
  for (const id of made.reverse()) {
    const r = await admin.delete(`/api/employees/${id}`)
    if (r.status() !== 204) await admin.put(`/api/employees/${id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('a manager approves from the Inbox and the badge goes down', async ({ page, loginAs }) => {
  const w = await apiAs(worker.creds)
  const day = new Date(Date.UTC(new Date().getUTCFullYear() + 1, 2 + Math.floor(Math.random() * 6), 1 + Math.floor(Math.random() * 20)))   // leave is booked up to 31 Dec next year
  while ([0, 6].includes(day.getUTCDay())) day.setUTCDate(day.getUTCDate() + 1)
  const iso = day.toISOString().slice(0, 10)
  const lv = await (await w.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: iso, end_date: iso,
    reason: 'Family function' } })).json()
  await w.dispose()

  await loginAs(boss.creds, '/inbox')
  await expect(page.getByRole('heading', { name: 'Inbox' })).toBeVisible()
  await expect(page.getByTestId('inbox-badge')).toHaveText('1')
  const row = page.getByTestId(`inbox-leave-${lv.id}`)
  await expect(row).toContainText(worker.name)
  await row.getByRole('button', { name: /^Approve/ }).click()
  await expect(page.getByText(/^Approved:/)).toBeVisible()
  await expect(page.getByTestId('inbox-empty')).toBeVisible()
  await expect(page.getByTestId('inbox-badge')).toBeHidden()
  const now = await (await admin.get(`/api/leaves/history/${worker.id}`)).json()
  expect(now.find((x) => x.id === lv.id).status).toBe('approved')
})

test('Ctrl K finds a person and opens their page', async ({ page, loginAs }) => {
  await loginAs('admin', '/dashboard')
  await page.keyboard.press('Control+k')
  const dlg = page.getByTestId('command-palette')
  await expect(dlg).toBeVisible()
  await dlg.getByLabel('Search people and pages').fill(worker.name)
  const hit = dlg.getByTestId('cp-item').filter({ hasText: worker.name })
  await expect(hit).toBeVisible()
  await hit.click()
  await expect(page).toHaveURL(new RegExp(`/employees/${worker.id}`))
  await page.keyboard.press('Control+k')
  await page.getByLabel('Search people and pages').fill('zzqqxx')
  await expect(page.getByTestId('cp-empty')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('command-palette')).toBeHidden()
})

test('HR adds a custom field and it shows on the employee form', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation?tab=custom-fields')
  const label = `Shoe size ${TAG}`
  await page.locator('#cf-label').fill(label)
  await page.locator('#cf-type').selectOption('number')
  await page.getByRole('button', { name: 'Add field' }).click()
  await expect(page.getByText(`Field ${label} added`)).toBeVisible()
  const field = (await (await admin.get('/api/custom-fields')).json()).find((f) => f.label === label)
  fieldIds.push(field.id)
  await expect(page.getByTestId(`custom-field-${field.key}`)).toBeVisible()

  await page.goto('/employees')
  await page.getByRole('button', { name: /Add Employee/i }).click()
  await expect(page.getByTestId('more-details')).toBeVisible()
  await expect(page.locator(`#cf-input-${field.key}`)).toBeVisible()
})
