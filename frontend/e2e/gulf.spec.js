// Phase 6 C: Gulf payroll. A UAE entity with its country rules, a worker with
// allowances paid in AED (no income tax), the WPS file and the nationals card.
// Own records (pay for March 2025), retired afterwards.
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
let admin, entity, site, worker

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => { admin = await apiAs('admin') })

test.afterAll(async () => {
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('Group HR adds a UAE entity with its country rules', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation')
  await page.getByRole('button', { name: 'New entity' }).click()
  const modal = page.getByTestId('entity-modal')
  await modal.locator('#en-name').fill(`QA Dubai ${tag}`)
  await modal.locator('#en-country').selectOption('AE')
  const rules = modal.getByTestId('gulf-rules')
  await expect(rules.locator('#gr-ot_multiplier')).toHaveValue('1.25')
  await expect(rules.locator('#gr-ban-start')).toHaveValue('12:30')
  await rules.locator('#gr-wps_employer_id').fill('1234567890123')
  await rules.locator('#gr-wps_bank_routing_code').fill('123456789')
  await rules.getByRole('button', { name: 'Ramadan dates' }).click()
  await rules.getByLabel('Ramadan 1 from').fill('2027-02-08')
  await rules.getByLabel('Ramadan 1 to').fill('2027-03-09')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`QA Dubai ${tag} saved`)).toBeVisible()
  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `QA Dubai ${tag}`)
  await admin.put('/api/payroll/controls', { data: { entity_id: entity.id, finalise_checker: false } })   // one HR finalises here (Phase 7's rule: its own spec)
  expect(entity.rules.wps_employer_id).toBe('1234567890123')
  expect(entity.rules.ramadan_periods).toEqual([{ start: '2027-02-08', end: '2027-03-09' }])

  site = await (await admin.post('/api/locations', { data: { name: `QA Jafza ${tag}`, timezone: 'Asia/Dubai', entity_id: entity.id } })).json()
  const w = await admin.post('/api/employees', { data: { name: `Rashid ${tag}`, email: `rashid.${tag}@company.com`, password: 'Welcome@123',
    role: 'employee', designation: 'Technician', monthly_salary: 9000, location_id: site.id, nationality: 'AE',
    skill_grade: 'skilled', join_date: '2021-01-10' } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()

  await page.getByRole('tab', { name: 'Nationals' }).click()
  const card = page.getByTestId(`nationals-${entity.id}`)
  await expect(card).toContainText('100%')
  await expect(card).toContainText('On target')
})

test('HR adds allowances; the payslip is in AED with no income tax', async ({ page, loginAs }) => {
  await loginAs('admin', `/employees/${worker.id}`)
  const box = page.getByTestId('allowances')
  await box.locator('#al-kind').selectOption('housing')
  await box.locator('#al-amount').fill('3000')
  await box.locator('#al-from').fill('2025-01-01')
  await box.getByRole('button', { name: 'Add' }).click()
  await expect(page.getByText('Housing saved')).toBeVisible()
  await expect(box).toContainText('AED 3,000.00 a month')

  for (const d of ['2025-03-03', '2025-03-04', '2025-03-05']) {
    const r = await admin.post('/api/attendance/log', { data: { employee_id: worker.id, date: d, login_time: `${d}T10:00:00`, logout_time: `${d}T19:00:00` } })
    expect(r.status()).toBe(200)
  }
  await page.goto('/payroll?tab=one')
  await page.locator('form select').first().selectOption(String(worker.id))
  await page.locator('form select').nth(1).selectOption('3')
  await page.locator('form input[type=number]').first().fill('2025')
  await page.getByRole('button', { name: 'Compute Payroll' }).click()
  await expect(page.getByText('Payroll computed!')).toBeVisible()
  await expect(page.getByText('Housing', { exact: true })).toBeVisible()
  await expect(page.getByText('HRA (40% of Basic)', { exact: true })).toHaveCount(0)
  await expect(page.getByText('GPSSA pension (employee)')).toBeVisible()
  await expect(page.getByText(/No income tax/)).toBeVisible()
  await expect(page.getByText(/AED/).first()).toBeVisible()
})

test('Monthly files: the UAE salaries are paid by a payment batch in the WPS SIF', async ({ page, loginAs }) => {
  const recs = await (await admin.get(`/api/payroll/${worker.id}`)).json()
  await admin.post('/api/payroll/finalise', { data: { record_ids: recs.map((r) => r.id) } })    // the files use final payroll
  await admin.put(`/api/compliance/employees/${worker.id}/statutory`, { data: {
    wps_person_id: '10020030040050', iban: 'AE070331234567890123456', bank_routing_code: '987654321' } })
  // Phase 7: no direct salary file; the SIF comes from an approved batch (gulf_bank_files.spec.js approves one)
  expect((await admin.get(`/api/gulf/wps-sif?entity_id=${entity.id}&year=2025&month=3`)).status()).toBe(410)
  await loginAs('admin', '/compliance?tab=files')
  await page.getByLabel('Month').first().selectOption('3')
  await page.getByLabel('Year').first().fill('2025')
  const box = page.getByTestId(`gulf-entity-${entity.id}`)
  await expect(box).toContainText('1 payroll record')
  await page.getByTestId(`gulf-pay-batch-${entity.id}`).click()
  await page.getByTestId('payout-prepare').click()
  const batch = page.getByTestId('payout-batch')
  await expect(batch.getByTestId('payout-batch-status')).toHaveText('Waiting for approval')
  await expect(batch).toContainText('AED')
  await expect(batch).toContainText('WPS salary file (SIF)')
})
