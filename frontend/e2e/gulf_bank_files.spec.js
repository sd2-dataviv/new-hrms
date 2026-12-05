// 34 G: a Saudi company's salaries in Al Rajhi's WPS layout. HR picks the layout on Compliance, fills the
// IBAN paid from and the IDs, downloads the file (header + one row); a worker with no IBAN is listed as left out.
// Own company, site and workers (May 2025), retired after.
import { test, expect, apiAs } from './fixtures.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
const DAYS = ['2025-05-04', '2025-05-05', '2025-05-06']
let admin, entity, site
const workers = []

// a Saudi IBAN with the right check digits (bank 80 = Al Rajhi)
function saIban(account) {
  const bban = `80${account.padStart(18, '0')}`
  const n = BigInt([...`${bban}SA00`].map((ch) => (/\d/.test(ch) ? ch : String(ch.charCodeAt(0) - 55))).join(''))
  return `SA${String(98n - (n % 97n)).padStart(2, '0')}${bban}`
}
const DEBIT = saIban('608010167519')
const PAY_TO = saIban('504321000777')

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const r = await admin.post('/api/org/entities', { data: { name: `${TAG} Riyadh`, country: 'SA' } })
  expect(r.status(), await r.text()).toBeLessThan(300)
  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `${TAG} Riyadh`)
  expect(entity.payroll_pack).toBe('ksa')
  site = await (await admin.post('/api/locations', { data: { name: `${TAG} Riyadh site`, timezone: entity.timezone, entity_id: entity.id } })).json()
  for (const [name, stat] of [['Saud', { wps_person_id: '1012345678', iban: PAY_TO }], ['Ali', { wps_person_id: '2398765432' }]]) {
    const w = await admin.post('/api/employees', { data: { name: `${TAG} ${name}`, email: `e2e34.${name.toLowerCase()}.${Date.now() % 1e8}@company.com`,
      password: 'Welcome@123', role: 'employee', designation: 'Operator', location_id: site.id, join_date: '2020-01-01',
      nationality: name === 'Saud' ? 'SA' : 'IN', monthly_salary: 6000 } })
    expect(w.status(), await w.text()).toBe(201)
    const worker = await w.json()
    workers.push(worker)
    const st = await admin.put(`/api/compliance/employees/${worker.id}/statutory`, { data: stat })
    expect(st.ok(), await st.text()).toBeTruthy()
    for (const d of DAYS) {
      expect((await admin.post('/api/attendance/log', { data: { employee_id: worker.id, date: d, login_time: `${d}T08:00:00`, logout_time: `${d}T17:00:00` } })).ok()).toBeTruthy()
    }
    const rec = await admin.post(`/api/payroll/compute/${worker.id}/5/2025`, { data: {} })
    expect(rec.ok(), await rec.text()).toBeTruthy()
    expect((await admin.post('/api/payroll/finalise', { data: { record_ids: [(await rec.json()).id] } })).ok()).toBeTruthy()
  }
})

test.afterAll(async () => {
  for (const w of workers) await admin.put(`/api/employees/${w.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('HR picks Al Rajhi for a Saudi company and downloads the bank salary file', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/compliance?tab=files')
  await page.getByLabel('Month').first().selectOption('5')
  await page.getByLabel('Year').first().fill('2025')
  const card = page.getByTestId(`gulf-bank-file-${entity.id}`)
  await expect(page.getByTestId(`gulf-entity-${entity.id}`)).toContainText('2 payroll record(s)')
  await expect(card).toContainText('Pick the bank\'s layout under Settings first')
  await expect(card.getByRole('button', { name: /Download the bank salary file/ })).toBeDisabled()
  // Ali has no IBAN: left out with the reason
  await expect(card).toContainText('1 not in the bank file')
  await expect(card).toContainText(`${TAG} Ali (No IBAN)`)

  await card.getByRole('button', { name: 'Settings' }).click()
  const p = `#gbf-${entity.id}`
  const layout = page.locator(`${p}-layout`)
  await expect(layout.locator('option', { hasText: 'Al Rajhi' })).toHaveCount(1)
  await expect(layout.locator('option', { hasText: 'Emirates NBD' })).toHaveCount(0)    // only Saudi layouts here
  await layout.selectOption({ label: 'Al Rajhi Bank (Saudi WPS payroll file)' })
  await expect(card).toContainText(/check with your bank/i)
  await page.locator(`${p}-iban`).fill('SA00 1234')                                     // a bad IBAN is refused
  await card.getByRole('button', { name: 'Save' }).click()
  await expect(card.getByRole('alert')).toContainText(/IBAN/)
  await page.locator(`${p}-iban`).fill(DEBIT)
  await page.locator(`${p}-cust`).fill('RJ778899')
  await page.locator(`${p}-mol`).fill('7-1234567')
  await card.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Bank file settings saved')).toBeVisible()

  const btn = card.getByRole('button', { name: /Download the bank salary file/ })
  await expect(btn).toBeEnabled()
  const download = page.waitForEvent('download')
  await btn.click()
  const d = await download
  expect(d.suggestedFilename()).toBe('Salaries_alrajhi_SA_2025_05.txt')
  const text = (await (await import('node:fs')).promises.readFile(await d.path(), 'utf8')).replace(/\r/g, '')
  const lines = text.split('\n').filter(Boolean)
  expect(lines).toHaveLength(2)                                       // the file header + Saud's row
  const head = lines[0].split('\t')
  expect(head[0]).toBe('RJHI')
  expect(head).toEqual(expect.arrayContaining(['RJ778899', DEBIT, 'SAR', '7-1234567']))
  const row = lines[1].split('\t')
  expect(row).toEqual(expect.arrayContaining([PAY_TO, `${TAG} Saud`, '1012345678', 'Salary May 2025']))
  expect(Number(head[5])).toBeCloseTo(Number(row[0]), 2)              // the header's total is the row's amount
  expect(text).not.toContain('Ali')
  expect(errors).toEqual([])
})
