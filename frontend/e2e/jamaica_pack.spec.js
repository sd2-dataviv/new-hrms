// §79 (Phase 13): the Jamaica country pack in the UI. Group HR adds a Jamaican entity with its country rules and
// registrations; HR enters a person's TRN and NIS number (masked, Show logged); the payslip shows NIS, NHT,
// Education Tax, PAYE and the employer's HEART in JMD; the TAJ returns (S01, S02, P24) on Monthly Files; the
// Jamaican holidays load once; a joiner at a Jamaican site gives the TRN and NIS number on a phone.
// Own records (pay for June 2026), retired afterwards.
import { request } from '@playwright/test'
import { test, expect, apiAs, SIGNATURE, candidateCode, signAndSendOffer, useTestMessaging } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const TRN = String(100000000 + Math.floor(Math.random() * 899999999))    // unique: a TRN belongs to one person
const YEAR = 2026
const MONTH = 6
let admin, entity, site, worker, cid, msgBefore

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => { admin = await apiAs('admin') })

test.afterAll(async () => {
  if (cid) await admin.post(`/api/candidates/${cid}/drop`, { data: { reason: 'test clean-up' } })
  if (msgBefore !== undefined) await useTestMessaging(msgBefore || 'test')
  if (worker) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('Group HR adds a Jamaican entity with its rules and registrations', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation')
  await page.getByRole('button', { name: 'New Entity' }).click()
  const modal = page.getByTestId('entity-modal')
  await modal.locator('#en-name').fill(`QA Kingston ${tag}`)
  await modal.locator('#en-country').selectOption('JM')
  const rules = modal.getByTestId('jm-rules')
  await expect(rules.locator('#jm-nis_employee_percent')).toHaveValue('3')
  await expect(rules.locator('#jm-edtax_employee_percent')).toHaveValue('2.25')
  await expect(rules.getByTestId('jm-paye_threshold_schedule-row-2')).toBeVisible()          // three dated thresholds
  await expect(modal.getByTestId('gulf-rules')).toHaveCount(0)

  // the form's own checks, under the fields
  await modal.locator('#jm-reg-trn').fill('12345')
  await rules.locator('#jm-nis_employee_percent').fill('120')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(modal.locator('#jm-reg-trn-error')).toContainText('9 digits')
  await expect(modal.locator('#jm-nis_employee_percent-error')).toContainText('100 or less')

  await modal.locator('#jm-reg-trn').fill('123-456-789')
  await modal.locator('#jm-reg-nis_employer').fill('E123456')
  await rules.locator('#jm-nis_employee_percent').fill('3')
  await rules.locator('#jm-pension_name').fill('QA Superannuation')
  await rules.locator('#jm-pension_employee_percent').fill('5')
  await rules.getByTestId('jm-minimum_wage_schedule-add').click()
  await rules.getByLabel('National Minimum Wage, row 3: from').fill('2027-06-01')
  await rules.getByLabel('National Minimum Wage, row 3: A Week (JMD)').fill('18000')
  await modal.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText(`QA Kingston ${tag} saved`)).toBeVisible()

  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `QA Kingston ${tag}`)
  expect(entity.country).toBe('JM')
  expect(entity.currency).toBe('JMD')
  expect(entity.registration.trn).toBe('123456789')
  expect(entity.registration.nis_employer).toBe('E123456')
  expect(entity.rules.pension_employee_percent).toBe(5)
  expect(entity.rules.minimum_wage_schedule.at(-1)).toEqual({ from: '2027-06-01', weekly: 18000 })
  await admin.put('/api/payroll/controls', { data: { entity_id: entity.id, finalise_checker: false } })

  // the edit form keeps the Jamaican registrations in their own fields
  await page.getByRole('button', { name: `Edit QA Kingston ${tag}` }).click()
  await expect(page.getByTestId('entity-modal').locator('#jm-reg-trn')).toHaveValue('123456789')
  await expect(page.getByTestId('entity-modal').locator('#en-reg')).not.toHaveValue(/trn/i)
  await page.getByTestId('entity-modal').getByRole('button', { name: 'Cancel' }).click()
})

test('HR enters the TRN and NIS number; they show masked with Show', async ({ page, loginAs }) => {
  site = await (await admin.post('/api/locations', { data: { name: `QA New Kingston ${tag}`, timezone: 'America/Jamaica', entity_id: entity.id } })).json()
  const w = await admin.post('/api/employees', { data: { name: `Marcia ${tag}`, email: `marcia.${tag}@company.com`, password: 'Welcome@123',
    role: 'employee', designation: 'Cashier', monthly_salary: 300000, location_id: site.id, nationality: 'JM', join_date: '2020-01-06' } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()

  await loginAs('admin', `/employees/${worker.id}`)
  const card = page.getByTestId('statutory-details')
  await card.getByTestId('statutory-edit').click()
  await card.locator('#st-trn').fill('987-654-32')
  await card.getByRole('button', { name: 'Save' }).click()
  await expect(card.locator('#st-trn-error')).toContainText('9 digits')
  await card.locator('#st-trn').fill(`${TRN.slice(0, 3)}-${TRN.slice(3, 6)}-${TRN.slice(6)}`)
  await card.locator('#st-nis_number').fill('b765432')
  await card.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Statutory details saved')).toBeVisible()
  await expect(card.getByTestId('st-view-trn')).toContainText('•')
  await card.getByTestId('st-view-trn-show').click()
  await expect(card.getByTestId('st-view-trn')).toHaveText(TRN)
  await expect(card.getByTestId('st-view-nis_number')).toContainText('•')
})

test('the payslip has the Jamaican lines and the employer contributions in JMD', async ({ page, loginAs }) => {
  for (const d of ['2026-06-02', '2026-06-03', '2026-06-04']) {
    const r = await admin.post('/api/attendance/log', { data: { employee_id: worker.id, date: d, login_time: `${d}T09:00:00`, logout_time: `${d}T17:30:00` } })
    expect(r.status()).toBe(200)
  }
  await loginAs('admin', '/payroll?tab=one')
  await page.locator('form select').first().selectOption(String(worker.id))
  await page.locator('form select').nth(1).selectOption(String(MONTH))
  await page.locator('form input[type=number]').first().fill(String(YEAR))
  await page.getByRole('button', { name: 'Compute Payroll' }).click()
  await expect(page.getByText('Payroll computed!')).toBeVisible()
  const ded = page.getByTestId('payroll-deduction')
  await expect(ded.filter({ hasText: /^NIS/ })).toHaveCount(1)
  await expect(ded.filter({ hasText: 'NHT' })).toHaveCount(1)
  await expect(ded.filter({ hasText: 'Education Tax' })).toHaveCount(1)
  await expect(ded.filter({ hasText: 'PAYE' })).toHaveCount(1)
  await expect(ded.filter({ hasText: '(employee)' })).toHaveCount(0)
  await expect(page.getByText('HRA (40% of Basic)', { exact: true })).toHaveCount(0)
  await expect(page.getByText(/No income tax/)).toHaveCount(0)
  const employer = page.getByTestId('payroll-employer')
  await expect(employer).toContainText('HEART')
  await expect(employer).toContainText(/JMD|J\$/)
})

test('Monthly Files: the S01 for June, the S02 and the P24s for the year', async ({ page, loginAs }) => {
  const recs = await (await admin.get(`/api/payroll/${worker.id}`)).json()
  await admin.post('/api/payroll/finalise', { data: { record_ids: recs.map((r) => r.id) } })
  await loginAs('admin', '/compliance?tab=files&view=jamaica')
  await expect(page.getByTestId('jm-returns-tab')).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('jm-returns')).toBeVisible()                    // the lazy part, before the picker
  const company = page.getByTestId('jm-company')
  if (await company.count()) await company.selectOption(String(entity.id))
  await page.locator('#jm-month').selectOption(String(MONTH))
  await page.locator('#jm-year').fill(String(YEAR))
  const s01 = page.getByTestId('jm-s01')
  await expect(s01.getByTestId(`jm-s01-table-row-${worker.id}`)).toBeVisible()
  await expect(s01.getByTestId(`jm-s01-table-row-${worker.id}`)).toContainText('•')            // IDs masked
  await expect(s01.getByTestId('jm-s01-due')).toContainText('14')
  await expect(s01.getByTestId('jm-s01-tiles')).toContainText('Total to Pay')
  const [file] = await Promise.all([page.waitForEvent('download'), s01.getByTestId('jm-s01-xlsx').click()])
  expect(file.suggestedFilename()).toMatch(/\.xlsx$/)

  const year = page.getByTestId('jm-s02')
  await year.getByTestId('jm-s02-year').fill(String(YEAR))
  await expect(year.getByTestId('jm-s02-tiles')).toBeVisible()
  await year.getByTestId('jm-p24-make').click()
  await page.getByTestId('jm-p24-confirm-ok').click()
  await expect(year.getByTestId('jm-p24-result')).toContainText('made for 2026')
})

test('HR loads the Jamaican holidays for a site once', async ({ page, loginAs }) => {
  await loginAs('admin', '/attendance?holidays')
  const modal = page.getByTestId('holidays-modal')
  await modal.getByRole('button', { name: 'Next year' }).click()
  const box = modal.getByTestId('jm-holidays')
  const pick = box.getByTestId('jm-holidays-site')
  if (await pick.count()) await pick.selectOption(String(site.id))
  await box.getByTestId('jm-holidays-load').click()
  await expect(page.getByText(/^Added \d+, skipped \d+$/).first()).toBeVisible()
  await expect(modal.getByText('Emancipation Day').first()).toBeVisible()
  await box.getByTestId('jm-holidays-load').click()
  await expect(page.getByText(/^Added 0, skipped \d+$/).first()).toBeVisible()
})

test('a joiner at a Jamaican site gives the TRN and NIS number on a phone @mobile', async ({ browser }) => {
  if (!site) {                                       // the phone project runs this test on its own
    const e = await admin.post('/api/org/entities', { data: { name: `QA Montego Bay ${tag}`, country: 'JM', rules: { finalise_checker: false } } })
    expect(e.status(), await e.text()).toBe(201)
    entity = await e.json()
    site = await (await admin.post('/api/locations', { data: { name: `QA MoBay Site ${tag}`, timezone: 'America/Jamaica', entity_id: entity.id } })).json()
  }
  msgBefore = await useTestMessaging()
  const d = new Date(); d.setDate(d.getDate() + 12)
  const c = await (await admin.post('/api/candidates', { data: { name: `Andre ${tag} Brown`, phone: `+1876${Math.floor(2_000_000 + Math.random() * 7_999_999)}`,
    location_id: site.id, designation: 'Cashier', pay_basis: 'monthly', monthly_salary: 250000, joining_date: d.toISOString().slice(0, 10) } })).json()
  cid = c.id
  const o = await (await admin.post(`/api/candidates/${cid}/offer`, { data: {} })).json()
  const token = (await signAndSendOffer(admin, cid, o.id)).link.split('/').pop()
  const pub = await request.newContext({ baseURL: process.env.E2E_API_URL || 'http://127.0.0.1:8051' })
  await pub.post(`/api/public/offer/${token}/otp`)
  const session = (await (await pub.post(`/api/public/offer/${token}/verify`, { data: { code: candidateCode(cid) } })).json()).session
  const acc = await pub.post(`/api/public/offer/${token}/accept`, { headers: { 'X-Link-Session': session }, data: { full_name: `Andre ${tag} Brown`, drawing: SIGNATURE } })
  expect(acc.ok(), await acc.text()).toBeTruthy()
  await pub.dispose()
  const log = await (await admin.get(`/api/messaging/log?candidate_id=${cid}&event=preboarding_link`)).json()
  const joinPath = new URL(log[0].body.split(' ').pop()).pathname

  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(joinPath)
  await page.getByTestId('join-send-code').click()
  await page.locator('#join-code').fill(candidateCode(cid))
  await page.getByTestId('join-verify').click()
  await page.getByTestId('join-step-bank').click()
  await expect(page.locator('#jb-ifsc')).toHaveCount(0)
  await expect(page.locator('#jb-iban')).toHaveCount(0)
  await page.locator('#jb-holder').fill(`Andre ${tag} Brown`)
  await page.locator('#jb-account_number').fill('354012345')
  await page.locator('#jb-account_number_again').fill('354012345')
  await page.locator('#jb-bank_name').fill('NCB')
  await page.locator('#jb-branch_code').fill('077035')
  await page.getByTestId('join-save-bank').click()
  await expect(page.getByTestId('join-section-ids')).toBeVisible()
  await expect(page.locator('#ji-pan')).toHaveCount(0)
  await page.locator('#ji-trn').fill('123-45')
  await page.getByTestId('join-save-ids').click()
  await expect(page.locator('#ji-trn-error')).toContainText('9 digits')
  await page.locator('#ji-trn').fill('123-456-780')
  await page.getByTestId('join-save-ids').click()
  await expect(page.getByTestId('join-section-nominees')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  expect(errors).toEqual([])
  await ctx.close()
})
