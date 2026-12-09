// 36 C: the principal employer's monthly wage check of a contractor (Contract Labour → Wages): the sheet from
// attendance with its findings, the ECR match with a missing worker, the contractor's Excel with a bad row, the paid
// proof and the signed certificate, then the bill's red Compliance line and the HR Head's override.
import { test, expect, apiAs, dbValue, ensureDepartment } from './fixtures.js'
import { writeXlsx } from './xlsx.js'

const TAG = Date.now().toString(36).slice(-6)
const AGENCY = `W36 Wages ${TAG}`
const DEPT = `Contract Wages ${TAG}`
const PW = 'Welcome@123'
const BILL_NO = `W36-${TAG}`
const UAN_RAVI = `8${String(Date.now()).slice(-11)}`
const UAN_MOHAN = `9${String(Date.now() + 7).slice(-11)}`
const SHEET = ['Employee code', 'Name', 'Days worked', 'Wages (basic + DA + allowances)', 'Overtime hours', 'Overtime pay',
  'Deductions', 'Net paid', 'Rate', 'Rate per (day / month / hour)']
let admin, site, agency, payeeId, billId
const ws = {}

test.describe.configure({ mode: 'serial' })

const pad = (n) => String(n).padStart(2, '0')
const now = new Date()
const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1)
const MONTH = `${prev.getFullYear()}-${pad(prev.getMonth() + 1)}`
const workDays = (() => {
  const out = []
  for (let d = 2; out.length < 3; d++) {
    const day = new Date(prev.getFullYear(), prev.getMonth(), d)
    if (day.getDay() !== 0) out.push(`${MONTH}-${pad(d)}`)
  }
  return out
})()
const isoToday = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
const paidDay = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(Math.min(now.getDate(), 5))}`
const panelUrl = () => `/contract-labour?tab=wages&month=${MONTH}&agency=${agency.id}&site=${site.id}`

async function noSidewaysScroll(page) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(over, 'page scrolls sideways').toBeLessThanOrEqual(1)
}

async function addWorker(key, first, uan) {
  const res = await admin.post('/api/employees', { data: {
    name: `W36 ${first} ${TAG}`, email: `w36.${key}.${TAG}@company.com`, password: PW, role: 'employee',
    employee_code: `W36-${key}-${TAG}`.toUpperCase(), employment_type: 'contract', agency_id: agency.id, location_id: site.id,
    designation: 'Loader', department: DEPT, pay_basis: 'daily', pay_rate: 400, skill_grade: 'unskilled' } })
  expect(res.status(), await res.text()).toBe(201)
  ws[key] = await res.json()
  const u = await admin.put(`/api/compliance/employees/${ws[key].id}/statutory`, { data: { uan } })
  expect(u.ok(), await u.text()).toBeTruthy()
  workDays.forEach((d, i) => dbValue(`insert into attendance_logs (employee_id, date, login_time, logout_time, worked_minutes, overtime_minutes, is_weekend)
    values (${ws[key].id}, '${d}', '${d} 04:30:00', '${d} 13:30:00', 540, ${key === 'ravi' && i === 0 ? 60 : 0}, false)`))
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  const locs = await (await admin.get('/api/locations')).json()
  site = locs.find((l) => l.is_active !== false && l.name === 'Pune Plant') || locs.find((l) => l.is_active !== false)
  const r = await admin.post('/api/agencies', { data: { name: AGENCY } })
  expect(r.ok(), await r.text()).toBeTruthy()
  agency = await r.json()
  await addWorker('ravi', 'Ravi', UAN_RAVI)
  await addWorker('mohan', 'Mohan', UAN_MOHAN)
})

test.afterAll(async () => {
  if (billId) await admin.post(`/api/payees/bills/${billId}/cancel`, { data: { reason: 'test clean-up' } })
  if (agency) {
    dbValue(`delete from contract_wage_checks where agency_id = ${agency.id}`)
    dbValue(`delete from contract_statutory_files where agency_id = ${agency.id}`)
  }
  const ids = Object.values(ws).map((w) => w.id)
  if (ids.length) dbValue(`delete from attendance_logs where employee_id in (${ids.join(',')})`)
  for (const w of Object.values(ws)) {
    if ((await admin.delete(`/api/employees/${w.id}`)).status() !== 204) await admin.put(`/api/employees/${w.id}`, { data: { is_active: false } })
  }
  if (payeeId) await admin.put(`/api/payees/${payeeId}`, { data: { is_active: false } })
  if (agency) await admin.put(`/api/agencies/${agency.id}`, { data: { is_active: false } })
  await admin.post('/api/contract-labour/alerts/check')
  await admin.dispose()
})

test("a month's wage check from attendance lists each worker's findings", async ({ page, loginAs }) => {
  await loginAs('admin', `/contract-labour?tab=wages&month=${MONTH}`)
  const row = page.getByTestId(`cw-row-${agency.id}-${site.id}`)
  await expect(row).toContainText(AGENCY)
  await expect(row).toContainText('Not Run')
  await expect(row).toContainText('No ECR')
  await page.getByTestId(`cw-open-${agency.id}-${site.id}`).click()
  const panel = page.getByTestId('cw-panel')
  await expect(panel).toContainText(`${AGENCY} at ${site.name}`)
  await expect(page.getByTestId('cw-not-run')).toBeVisible()
  await page.getByTestId('cw-run').click()
  await expect(page.getByTestId('cw-summary')).toContainText('2 worker(s)')
  const ravi = page.getByTestId(`cw-worker-${ws.ravi.id}`)
  await expect(ravi).toContainText('Below the Minimum Wage')                    // 400 a day; Maharashtra unskilled ~544
  await expect(ravi).toContainText('Overtime Below Double Rate')
  await expect(row).toContainText('With Findings')
  await page.getByTestId('cw-filter').selectOption('overtime')
  await expect(page.getByTestId(`cw-worker-${ws.mohan.id}`)).toHaveCount(0)       // only Ravi worked overtime
  await expect(ravi).toBeVisible()
  await page.reload()
  await expect(page.getByTestId('cw-panel')).toBeVisible()                        // the URL keeps the open check
  await page.setViewportSize({ width: 390, height: 844 })
  await noSidewaysScroll(page)
})

test('the ECR and ESI list are matched with who punched: a missing worker and wages below the sheet', async ({ page, loginAs }) => {
  await loginAs('admin', panelUrl())
  await expect(page.getByTestId('cw-summary')).toBeVisible()
  const ecr = [`${UAN_RAVI}#~#RAVI#~#100#~#100#~#100#~#100#~#12#~#8#~#4#~#0#~#0`,
    '12345#~#BAD LINE#~#1#~#1', `7${UAN_RAVI.slice(1)}#~#ELSEWHERE#~#900#~#900#~#900#~#900#~#0#~#0#~#0#~#0#~#0`].join('\n')
  await page.getByTestId('cw-ecr-file').setInputFiles({ name: 'ecr.txt', mimeType: 'text/plain', buffer: Buffer.from(ecr) })
  await expect(page.getByTestId('cw-ecr-missing')).toContainText(`W36 Mohan ${TAG}`)
  await expect(page.getByTestId('cw-ecr-below')).toContainText(`W36 Ravi ${TAG}`)
  await expect(page.getByTestId('cw-ecr-line-errors')).toContainText('UAN: 12 digits')
  await expect(page.getByTestId('cw-ecr-match')).toContainText('1 in the file are not among')
  const esi = writeXlsx([['Sl No', 'IP Number', 'IP Name', 'No. of Days', 'Total Monthly Wages'], [1, 1234567890, 'Somebody', 3, 900]])
  await page.getByTestId('cw-esi-file').setInputFiles({ name: 'esi.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: esi })
  await expect(page.getByTestId('cw-esi-no-number')).toContainText(`W36 Ravi ${TAG}`)       // no IP number on record
  await page.getByTestId('cw-ecr-file').setInputFiles({ name: 'bad.txt', mimeType: 'text/plain', buffer: Buffer.from('no separators here\nstill none') })
  await expect(page.getByTestId('cw-ecr-error')).toContainText('No line could be read')
  await expect(page.getByTestId('cw-ecr-missing')).toBeVisible()                  // the good file is kept
})

test("the contractor's Excel sheet: good rows saved, a bad row listed with its column", async ({ page, loginAs }) => {
  await loginAs('admin', panelUrl())
  await expect(page.getByTestId('cw-summary')).toContainText('2 worker(s)')
  const book = writeXlsx([SHEET,
    [ws.ravi.employee_code, 'Ravi', 3, 1800, 0, 0, 0, 1800, 600, 'day'],
    ['NOPE-ZZZ', 'Nobody', 3, 1800, 0, 0, 0, 1800, null, null],
    [ws.mohan.employee_code, 'Mohan', 40, 1800, 0, 0, 0, 1800, null, null]])
  await page.getByTestId('cw-upload-file').setInputFiles({ name: 'contractor.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: book })
  const errors = page.getByTestId('cw-upload-errors')
  await expect(errors).toContainText('Rows Not Read (2)')
  await expect(errors).toContainText('Row 3 (Employee code): No worker of')
  await expect(errors).toContainText('Row 4 (Days worked): Days worked: 0 to 31')
  await expect(page.getByTestId('cw-summary')).toContainText('1 worker(s), 0 with findings')
  await expect(page.getByTestId(`cw-worker-${ws.ravi.id}`)).toContainText('OK')
  await expect(page.getByTestId('cw-panel')).toContainText('From contractor.xlsx')
  await page.getByTestId('cw-upload-file').setInputFiles({ name: 'notes.xlsx', mimeType: 'application/octet-stream', buffer: Buffer.from('not a workbook') })
  await expect(page.locator('[role="status"], [role="alert"]').filter({ hasText: 'Upload the wage sheet as .xlsx' }).first()).toBeVisible()
})

test('paid proof and the signed certificate lock the check', async ({ page, loginAs }) => {
  await loginAs('admin', panelUrl())
  await expect(page.getByTestId('cw-summary')).toBeVisible()
  await expect(page.getByTestId('cw-certify')).toBeDisabled()
  await expect(page.getByTestId('cw-cert-needs')).toBeVisible()
  await page.getByTestId('cw-paid-on').fill(paidDay)
  await page.getByTestId('cw-paid-save').click()
  await expect(page.getByTestId('cw-paid-save')).toBeDisabled()
  await page.getByTestId('cw-proof-kind').selectOption('wage_register')
  await page.getByTestId('cw-proof-file').setInputFiles({ name: 'register.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 signed register') })
  await expect(page.getByTestId('cw-proof-name')).toContainText('Signed Wage Register: register.pdf')
  await expect(page.getByTestId('cw-certify')).toBeEnabled()
  await page.getByTestId('cw-certify').click()
  await expect(page.locator('#cw-cert-name')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#cw-cert-name-error')).toContainText("representative's name")
  await expect(page.locator('#cw-cert-confirm-error')).toContainText('Tick to certify')
  await expect(page.locator('#cw-cert-signature-error')).toContainText('Sign in the box')
  await page.getByTestId('cw-cert-name').fill('Asha Kulkarni')
  await page.locator('#cw-cert-role').fill('HR Manager')
  await page.getByTestId('cw-cert-confirm').check()
  const box = await page.locator('#cw-cert-signature').boundingBox()
  await page.mouse.move(box.x + 20, box.y + box.height / 2)
  await page.mouse.down()
  for (let i = 1; i <= 12; i++) await page.mouse.move(box.x + 20 + i * ((box.width - 40) / 12), box.y + box.height / 2 + (i % 2 ? 18 : -18))
  await page.mouse.up()
  await page.getByTestId('cw-certify').click()
  const done = page.getByTestId('cw-certified')
  await expect(done).toContainText('Wages certified as paid')
  await expect(done).toContainText('Asha Kulkarni, HR Manager')
  await expect(page.getByTestId('cw-run')).toHaveCount(0)
  await expect(page.getByTestId(`cw-row-${agency.id}-${site.id}`)).toContainText('Certified')
  const c = await (await admin.get('/api/contract-labour/wages/check', { params: { agency_id: agency.id, location_id: site.id,
    year: prev.getFullYear(), month: prev.getMonth() + 1 } })).json()
  const again = await admin.post('/api/contract-labour/wages/run', { data: { agency_id: agency.id, location_id: site.id,
    year: prev.getFullYear(), month: prev.getMonth() + 1 } })
  expect(again.status()).toBe(409)                                                // certified: locked
  expect(c.check.certified.name).toBe('Asha Kulkarni')
})

test("the contractor's bill shows a red Compliance line; the HR Head approves it anyway with a reason", async ({ page, loginAs }) => {
  const p = await admin.post(`/api/payees/from-agency/${agency.id}`)
  expect(p.ok(), await p.text()).toBeTruthy()
  payeeId = (await p.json()).id
  const maker = dbValue("select id from employees where lower(email) = 'carol@company.com'")   // another person entered it
  billId = Number(dbValue(`insert into payee_bills (payee_id, number, bill_date, category, amount, gst, tds_rate, tds, net, status, created_by, created_at)
    values (${payeeId}, '${BILL_NO}', '${isoToday}', 'contractor', 20000, 0, 0, 0, 20000, 'draft', ${maker}, now()) returning id`).split('\n')[0])
  await loginAs('admin', '/payroll?tab=payees')
  const line = page.getByTestId(`payee-bill-compliance-${billId}`)
  await expect(line).toContainText('missing PF challan, ESI challan')
  await expect(line).toHaveClass(/text-red-700/)
  await page.getByTestId(`payee-bill-approve-${billId}`).click()
  await page.getByTestId(`payee-bill-approve-anyway-${billId}`).click()
  await expect(page.locator(`#pb-why-${billId}-error`)).toContainText('Say why')
  await page.getByTestId(`payee-bill-why-${billId}`).fill('Challans paid, copies coming Monday')
  await page.getByTestId(`payee-bill-approve-anyway-${billId}`).click()
  await expect(page.getByTestId(`payee-bill-status-${billId}`)).toContainText('Approved')
  await expect(page.getByTestId(`payee-bill-override-${billId}`)).toContainText('Challans paid, copies coming Monday')
  const log = dbValue(`select count(*) from audit_logs where action = 'payee_bill_compliance_override' and resource_id = '${billId}'`)
  expect(Number(log)).toBe(1)
})
