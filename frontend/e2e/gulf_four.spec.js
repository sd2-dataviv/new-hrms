// Phase 6 D: Qatar, Kuwait, Oman and Bahrain. A Qatar entity with its own rules
// (end-of-service tiers, social insurance table, WPS payer), a Kuwaiti payslip in
// dinars to the fils, and the Qatar WPS file. Own records (April 2025), retired after.
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const DAYS = ['2025-04-01', '2025-04-02', '2025-04-03']
let admin, qatar, kuwait
const sites = [], workers = []

// an IBAN with the right check digits (a batch refuses a wrong one)
function iban(cc, bban) {
  const n = BigInt([...`${bban}${cc}00`].map((ch) => (/\d/.test(ch) ? ch : String(ch.charCodeAt(0) - 55))).join(''))
  return `${cc}${String(98n - (n % 97n)).padStart(2, '0')}${bban}`
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => { admin = await apiAs('admin') })

test.afterAll(async () => {
  for (const w of workers) await admin.put(`/api/employees/${w.id}`, { data: { is_active: false } })
  for (const s of sites) await admin.put(`/api/locations/${s.id}`, { data: { is_active: false } })
  for (const e of [qatar, kuwait]) if (e) await admin.put(`/api/org/entities/${e.id}`, { data: { is_active: false } })
  await admin.dispose()
})

async function staff(entity, name, body) {
  const s = await (await admin.post('/api/locations', { data: { name: `QA ${name} site ${tag}`, timezone: entity.timezone, entity_id: entity.id } })).json()
  sites.push(s)
  const w = await admin.post('/api/employees', { data: { name: `${name} ${tag}`, email: `${name.toLowerCase()}.${tag}@company.com`,
    password: 'Welcome@123', role: 'employee', designation: 'Operator', location_id: s.id, join_date: '2019-04-01', ...body } })
  expect(w.status(), await w.text()).toBe(201)
  const worker = await w.json()
  workers.push(worker)
  for (const d of DAYS) {
    const r = await admin.post('/api/attendance/log', { data: { employee_id: worker.id, date: d, login_time: `${d}T10:00:00`, logout_time: `${d}T19:00:00` } })
    expect(r.status()).toBe(200)
  }
  return worker
}

test('Group HR adds a Qatar entity with its own country rules', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation')
  await page.getByRole('button', { name: 'New entity' }).click()
  const modal = page.getByTestId('entity-modal')
  await modal.locator('#en-name').fill(`QA Doha ${tag}`)
  await modal.locator('#en-country').selectOption('QA')
  const rules = modal.getByTestId('gulf-rules')
  await expect(rules).toContainText('Country Rules (Qatar)')
  await expect(rules.locator('#gr-ban-start')).toHaveValue('10:00')
  await expect(rules.locator('#gr-ot_night_start')).toHaveValue('21:00')
  await expect(rules.locator('#gr-tier-0-days')).toHaveValue('21')
  await expect(rules.locator('#gr-annual_leave_days_after_5y')).toHaveValue('28')
  const si = rules.getByTestId('si-rules')
  await expect(si.getByLabel('Insurance 1 name')).toHaveValue('GRSIA pension')
  await expect(si.getByLabel('Insurance 1 employer %')).toHaveValue('14')
  await rules.locator('#gr-wps_payer_id').fill('12345')
  await rules.locator('#gr-wps_payer_bank').fill('QNB')
  await rules.locator('#gr-wps_payer_iban').fill('QA58DOHB00001234567890ABCDEFG')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`QA Doha ${tag} saved`)).toBeVisible()
  qatar = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `QA Doha ${tag}`)
  await admin.put('/api/payroll/controls', { data: { entity_id: qatar.id, finalise_checker: false } })   // one HR finalises here (Phase 7's rule: its own spec)
  expect(qatar.payroll_pack).toBe('qatar')
  expect(qatar.rules.wps_payer_id).toBe('12345')
  expect(qatar.rules.si_items[0]).toMatchObject({ label: 'GRSIA pension', applies: 'nationals', employee_percent: 7, employer_percent: 14 })
  expect(qatar.rules.eosb_tiers).toEqual([{ years: null, days: 21 }])
})

test('Group HR saves a Kuwait entity from the form (resignation share 0.6667)', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation')
  await page.getByRole('button', { name: 'New entity' }).click()
  const modal = page.getByTestId('entity-modal')
  await modal.locator('#en-name').fill(`QA Kuwait ${tag}`)
  await modal.locator('#en-country').selectOption('KW')
  await expect(modal.getByLabel('Share paid 3')).toHaveValue('0.6667')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`QA Kuwait ${tag} saved`)).toBeVisible()
  kuwait = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `QA Kuwait ${tag}`)
  await admin.put('/api/payroll/controls', { data: { entity_id: kuwait.id, finalise_checker: false } })   // one HR finalises here (Phase 7's rule: its own spec)
  expect(kuwait.rules.eosb_resignation).toEqual([{ under_years: 3, share: 0 }, { under_years: 5, share: 0.5 }, { under_years: 10, share: 0.6667 }])
  expect(kuwait.rules.eosb_cap_months).toBe(18)
})

test('Oman and Bahrain entities save from the form with their defaults', async ({ page, loginAs }) => {
  for (const [code, name] of [['OM', 'Oman'], ['BH', 'Bahrain']]) {
    await loginAs('admin', '/organisation')
    await page.getByRole('button', { name: 'New entity' }).click()
    const modal = page.getByTestId('entity-modal')
    await modal.locator('#en-name').fill(`QA ${name} ${tag}`)
    await modal.locator('#en-country').selectOption(code)
    await expect(modal.getByTestId('gulf-rules')).toContainText(`Country Rules (${name})`)
    await modal.getByRole('button', { name: 'Save' }).click()
    await expect(page.getByText(`QA ${name} ${tag} saved`)).toBeVisible()
    const e = (await (await admin.get('/api/org/entities')).json()).find((x) => x.name === `QA ${name} ${tag}`)
    expect(e.payroll_pack).toBe(name.toLowerCase())
    expect(e.rules.si_items.length).toBe(5)               // Oman (RD 52/2023) and Bahrain: 5 lines each
    await admin.put(`/api/org/entities/${e.id}`, { data: { is_active: false } })
  }
})

test('a Kuwaiti payslip is in dinars to the fils, with PIFSS', async ({ page, loginAs }) => {
  const fahad = await staff(kuwait, 'Fahad', { nationality: 'KW', monthly_salary: 650.125 })
  await loginAs('admin', '/payroll?tab=one')
  await page.locator('form select').first().selectOption(String(fahad.id))
  await page.locator('form select').nth(1).selectOption('4')
  await page.locator('form input[type=number]').first().fill('2025')
  await page.getByRole('button', { name: 'Compute Payroll' }).click()
  await expect(page.getByText('Payroll computed!')).toBeVisible()
  await expect(page.getByText('PIFSS social insurance (employee)')).toBeVisible()
  await expect(page.getByText(/KWD\s?68\.263/).first()).toBeVisible()           // PIFSS 10.5 % of 650.125, to the fils
  await expect(page.getByText(/not built yet/)).toHaveCount(0)
})

test('Monthly files: the Qatar salaries are paid by a payment batch in the WPS SIF', async ({ page, loginAs }) => {
  const hamad = await staff(qatar, 'Hamad', { nationality: 'QA', monthly_salary: 20000 })
  await admin.put(`/api/compliance/employees/${hamad.id}/statutory`, { data: {
    wps_person_id: '28463400001', iban: iban('QA', 'QNBA000000000123456789012'), bank_routing_code: 'QNB' } })
  const rec = await (await admin.post(`/api/payroll/compute/${hamad.id}/4/2025`, { data: {} })).json()
  await admin.post('/api/payroll/finalise', { data: { record_ids: [rec.id] } })
  expect((await admin.get(`/api/gulf/qatar-sif?entity_id=${qatar.id}&year=2025&month=4`)).status()).toBe(410)   // Phase 7
  await loginAs('admin', '/compliance?tab=files')
  await page.getByLabel('Month').first().selectOption('4')
  await page.getByLabel('Year').first().fill('2025')
  const box = page.getByTestId(`gulf-entity-${qatar.id}`)
  await expect(box).toContainText('1 payroll record')
  await expect(box.getByRole('button', { name: /GRSIA contributions/ })).toBeVisible()
  await page.getByTestId(`gulf-pay-batch-${qatar.id}`).click()
  await page.getByTestId('payout-prepare').click()
  const batch = page.getByTestId('payout-batch')
  await expect(batch.getByTestId('payout-batch-status')).toHaveText('Waiting for approval')
  await expect(batch).toContainText('QAR')
  await expect(batch).toContainText('WPS salary file (SIF)')
})
