// Phase 6 B: India factory compliance. A factory entity (rules), overtime asked
// by Alice and approved by Carol, a minimum wage, a deduction, the month's
// files, and a full & final for a worker. Own records, retired afterwards.
import { test, expect, apiAs, dbValue } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
let admin, entity, site, worker, otDay

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => { admin = await apiAs('admin') })

test.afterAll(async () => {
  const mine = await (await admin.get('/api/overtime?scope=team&status=all&start=2031-01-01')).json()
  for (const r of mine.filter((x) => x.date === otDay && ['pending', 'approved'].includes(x.status))) {
    await admin.post(`/api/overtime/${r.id}/cancel`)
  }
  const wages = (await (await admin.get('/api/compliance/minimum-wages')).json()).rows
  for (const m of wages.filter((x) => x.state === `QA ${tag}`)) await admin.delete(`/api/compliance/minimum-wages/${m.id}`)
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('Group HR makes an India entity a factory', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation')
  await page.getByRole('button', { name: 'New entity' }).click()
  const modal = page.getByTestId('entity-modal')
  await modal.locator('#en-name').fill(`QA Works ${tag}`)
  await modal.locator('#en-country').selectOption('IN')
  await modal.locator('#en-factory').check()
  await expect(modal.locator('#en-ot-approval')).toBeChecked()
  await expect(modal.locator('#en-ot_multiplier_min')).toHaveValue('2')
  await modal.locator('#en-max_daily_hours').fill('9')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`QA Works ${tag} saved`)).toBeVisible()
  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `QA Works ${tag}`)
  await expect(page.getByTestId(`factory-${entity.id}`)).toContainText('overtime ≥ 2× · 9 h a day, 60 h a week · overtime approved first')

  const s = await admin.post('/api/locations', { data: { name: `QA Plant ${tag}`, timezone: 'Asia/Kolkata', entity_id: entity.id, state: `QA ${tag}` } })
  site = await s.json()
  const w = await admin.post('/api/employees', { data: { name: `Suresh ${tag}`, email: `suresh.${tag}@company.com`, password: 'Welcome@123',
    role: 'employee', designation: 'Fitter', monthly_salary: 18000, location_id: site.id, skill_grade: 'semi_skilled', join_date: '2018-04-01' } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
})

test('Alice asks for overtime; Carol approves it', async ({ page, loginAs }) => {
  // 39: overtime is asked at most 31 days ahead. Her card lists the 10 latest by date, so the cancelled
  // far-future ones older runs left (no longer possible to make) are removed, and a free day is picked
  const alice = await apiAs('alice')
  dbValue(`delete from overtime_approvals where employee_id=${alice.user.id} and status='cancelled' and date > current_date + 31`)
  const taken = new Set((await (await alice.get('/api/overtime?scope=mine')).json()).map((r) => r.date))
  await alice.dispose()
  do {
    otDay = new Date(Date.now() + (2 + Math.floor(Math.random() * 28)) * 86400000).toISOString().slice(0, 10)
  } while (taken.has(otDay))
  await loginAs('alice', '/attendance')
  const box = page.getByTestId('my-overtime')
  await box.getByRole('button', { name: 'Request overtime' }).click()
  await box.locator('#myot-date').fill(otDay)
  await box.locator('#myot-hours').fill('3')
  await box.locator('#myot-reason').fill('Order due')
  await box.getByRole('button', { name: 'Send' }).click()
  await expect(page.getByText('Overtime request sent')).toBeVisible()
  await expect(box).toContainText(otDay)
  await expect(box).toContainText(/pending/i)

  await loginAs('carol', '/compliance')
  await expect(page.getByRole('tab', { name: 'Monthly files' })).toHaveCount(0)      // a manager: the overtime tab only
  await page.getByRole('button', { name: `Approve overtime of Alice Johnson on ${otDay}` }).click()
  await expect(page.getByText('Overtime approved: Alice Johnson')).toBeVisible()

  await loginAs('alice', '/attendance')
  await expect(page.getByTestId('my-overtime')).toContainText(/approved/i)
  const me = await apiAs('alice')                  // leave her days free: a full-day leave is refused on an overtime day
  const ot = (await (await me.get('/api/overtime?scope=mine')).json()).find((r) => r.date === otDay && r.status === 'approved')
  expect(ot).toBeTruthy()
  expect((await me.post(`/api/overtime/${ot.id}/cancel`)).status()).toBe(200)
  await me.dispose()
})

test('HR sets a minimum wage, a deduction, and sees the month files', async ({ page, loginAs }) => {
  await loginAs('admin', '/compliance?tab=wages')
  const f = page.getByTestId('mw-form')
  await f.locator('#mw-state').fill(`QA ${tag}`)
  await f.locator('#mw-grade').selectOption('semi_skilled')
  await f.locator('#mw-monthly').fill('19500')
  await f.locator('#mw-from').fill('2024-04-01')
  await f.getByRole('button', { name: 'Add' }).click()
  await expect(page.getByText(`Minimum wage saved: QA ${tag}, semi_skilled`)).toBeVisible()
  await expect(page.getByTestId('mw-table')).toContainText(`QA ${tag}`)

  await page.getByRole('tab', { name: 'Loans & deductions' }).click()
  const d = page.getByTestId('ded-form')
  await d.locator('#dd-emp').selectOption(String(worker.id))
  await d.locator('#dd-kind').selectOption('fine')
  await d.locator('#dd-amount').fill('100')
  await d.getByRole('button', { name: 'Add' }).click()
  await expect(page.getByText(/what the fine or damage is for/)).toBeVisible()          // a fine needs its reason
  await d.locator('#dd-note').fill('Safety shoes not worn')
  await d.getByRole('button', { name: 'Add' }).click()
  await expect(page.getByText(`Deduction added for Suresh ${tag}`)).toBeVisible()
  await expect(page.getByTestId('ded-list')).toContainText('Fine: Safety shoes not worn')

  await page.getByRole('tab', { name: 'Monthly files' }).click()
  await expect(page.getByTestId('files-totals')).toBeVisible()
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: /Download Registers/ }).click()
  expect((await download).suggestedFilename()).toMatch(/^Registers_\d{4}_\d{2}(_\d+)?\.xlsx$/)   // _<company id> when there are several
})

test('HR works out a full & final with gratuity', async ({ page, loginAs }) => {
  await loginAs('admin', '/compliance?tab=fnf')
  const f = page.getByTestId('fnf-form')
  await f.locator('#fnf-emp').selectOption(String(worker.id))
  await f.locator('#fnf-lwd').fill('2025-03-31')
  await f.getByRole('button', { name: 'Work it out' }).click()
  const p = page.getByTestId('fnf-preview')
  await expect(p).toContainText(`Suresh ${tag}`)
  await expect(p).toContainText('Gratuity')
  await expect(p).toContainText('15/26 × 18,000.00 × 7 year(s)')        // 1 Apr 2018 .. 31 Mar 2025: 7 years
  await expect(page.getByTestId('fnf-total')).toContainText('98,672.54')   // March 23,211.00 + gratuity 72,692.31 + 4 earned days (48 A4) 2,769.23
})
