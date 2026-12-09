// 36 D: a site's contract labour registers and returns (Contract Labour → Registers): the pack with its advisor note,
// every register downloaded in Excel and read back, a PDF and the wage slips, the pack switch changing the headings,
// and the contractor's half-yearly return.
import { readFileSync } from 'node:fs'
import { test, expect, apiAs, dbValue, ensureDepartment } from './fixtures.js'
import { readXlsx } from './xlsx.js'

const TAG = Date.now().toString(36).slice(-6)
const AGENCY = `R36 Registers ${TAG}`
const DEPT = `Contract Registers ${TAG}`
const PW = 'Welcome@123'
const ADVISOR = 'Confirm with an advisor: this format was not checked against the Gazette.'
let admin, site, agency, before
const ws = {}

test.describe.configure({ mode: 'serial' })

const pad = (n) => String(n).padStart(2, '0')
const now = new Date()
const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1)
const MONTH = `${prev.getFullYear()}-${pad(prev.getMonth() + 1)}`
const YEAR = prev.getFullYear()
const HALF = prev.getMonth() < 6 ? 1 : 2
const LAST_DAY = new Date(prev.getFullYear(), prev.getMonth() + 1, 0).getDate()
const workDays = (() => {
  const out = []
  for (let d = 2; out.length < 3; d++) {
    const day = new Date(prev.getFullYear(), prev.getMonth(), d)
    if (day.getDay() !== 0) out.push(`${MONTH}-${pad(d)}`)
  }
  return out
})()
const tabUrl = () => `/contract-labour?tab=registers&site=${site.id}&month=${MONTH}`

async function noSidewaysScroll(page) {
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(over, 'page scrolls sideways').toBeLessThanOrEqual(1)
}

async function grab(page, testid) {
  const dl = page.waitForEvent('download')
  await page.getByTestId(testid).click()
  const d = await dl
  return { name: d.suggestedFilename(), path: await d.path() }
}

async function preview() {
  const r = await admin.get('/api/contract-labour/registers', { params: { location_id: site.id, year: YEAR, month: prev.getMonth() + 1 } })
  expect(r.ok(), await r.text()).toBeTruthy()
  return r.json()
}

async function setPack(key) {
  const p = await preview()
  const r = await admin.put(`/api/contract-labour/registers/sites/${site.id}`, { data: { pack: key }, headers: { 'If-Match': `"${p.pack.version}"` } })
  expect(r.ok(), await r.text()).toBeTruthy()
}

async function addWorker(key, first) {
  const res = await admin.post('/api/employees', { data: {
    name: `R36 ${first} ${TAG}`, email: `r36.${key}.${TAG}@company.com`, password: PW, role: 'employee',
    employee_code: `R36-${key}-${TAG}`.toUpperCase(), employment_type: 'contract', agency_id: agency.id, location_id: site.id,
    designation: 'Loader', department: DEPT, pay_basis: 'daily', pay_rate: 600, skill_grade: 'unskilled' } })
  expect(res.status(), await res.text()).toBe(201)
  ws[key] = await res.json()
  workDays.forEach((d, i) => dbValue(`insert into attendance_logs (employee_id, date, login_time, logout_time, worked_minutes, overtime_minutes, is_weekend)
    values (${ws[key].id}, '${d}', '${d} 04:30:00', '${d} 13:30:00', 540, ${i === 0 ? 60 : 0}, false)`))
}

const headRow = (rows, first) => rows.findIndex((r) => r && r[0] === first)

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, DEPT)
  const locs = await (await admin.get('/api/locations')).json()
  site = locs.find((l) => l.is_active !== false && l.name === 'Pune Plant') || locs.find((l) => l.is_active !== false)
  const r = await admin.post('/api/agencies', { data: { name: AGENCY } })
  expect(r.ok(), await r.text()).toBeTruthy()
  agency = await r.json()
  await addWorker('ravi', 'Ravi')
  await addWorker('mohan', 'Mohan')
  before = (await preview()).pack
  await setPack('central_clra')
})

test.afterAll(async () => {
  if (site && before) await setPack(before.override ? before.key : null)
  const ids = Object.values(ws).map((w) => w.id)
  if (ids.length) dbValue(`delete from attendance_logs where employee_id in (${ids.join(',')})`)
  for (const w of Object.values(ws)) {
    if ((await admin.delete(`/api/employees/${w.id}`)).status() !== 204) await admin.put(`/api/employees/${w.id}`, { data: { is_active: false } })
  }
  if (agency) await admin.put(`/api/agencies/${agency.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('the Registers tab shows the pack, the advisor note and where the wages come from', async ({ page, loginAs }) => {
  await loginAs('admin', tabUrl())
  await expect(page.getByTestId('cr-pack-label')).toHaveText('CLRA 1971 Central')
  await expect(page.getByTestId('cr-pack-law')).toContainText('Contract Labour (Regulation and Abolition)')
  await expect(page.getByTestId('cr-advisor')).toContainText(ADVISOR)
  await expect(page.getByTestId(`cr-source-${agency.id}`)).toContainText('From Attendance, Not Certified')
  await expect(page.getByTestId(`cr-source-${agency.id}`)).toContainText('2 Workers')
  await expect(page.getByTestId('cr-title-wages')).toHaveText('Register of Wages')
  await expect(page.getByTestId('cr-register-muster')).toContainText('Form XVI')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.getByTestId('cr-wages-xlsx')).toBeVisible()
  await noSidewaysScroll(page)
})

test('every register downloads in Excel and reads back with its headings and the workers', async ({ page, loginAs }) => {
  const p = await preview()
  await loginAs('admin', tabUrl())
  await expect(page.getByTestId('cr-pack-label')).toHaveText('CLRA 1971 Central')
  for (const r of p.pack.registers) {
    const f = await grab(page, `cr-${r.key}-xlsx`)
    expect(f.name).toMatch(new RegExp(`^${r.key}_.+_${MONTH}\\.xlsx$`))
    const rows = readXlsx(f.path)
    expect(rows[0][0]).toBe(`${r.title}${r.form ? ` (${r.form})` : ''}`)
    expect(rows.some((row) => row && row[0] === ADVISOR), `${r.key}: the advisor note`).toBeTruthy()
    const h = headRow(rows, 'Sl. No.')
    expect(h, `${r.key}: the headings row`).toBeGreaterThan(0)
    const text = rows.slice(h + 1).map((row) => (row || []).join(' | ')).join('\n')
    if (['workers', 'muster', 'wages'].includes(r.key)) {
      expect(text).toContain(`R36 Ravi ${TAG}`)
      expect(text).toContain(`R36 Mohan ${TAG}`)
    }
    if (r.key === 'muster') {
      const day = Number(workDays[0].slice(-2))
      const col = rows[h].indexOf(String(day))
      const ravi = rows.slice(h + 1).find((row) => row && row.includes(`R36 Ravi ${TAG}`))
      expect(ravi[col]).toBe('P')
    }
    if (r.key === 'wages') {
      expect(rows.some((row) => row && String(row[0]).startsWith('Wages: ') && String(row[0]).includes('from attendance'))).toBeTruthy()
      expect(rows[h]).toContain('Basic Wages and Dearness Allowance')
      expect(text).toContain('Total')
    }
    if (r.key === 'overtime') expect(text).toContain(`R36 Ravi ${TAG}`)            // an hour on the first day
    if (r.key === 'fines') expect(text).toContain('Nil: no fine recorded for the month')
  }
})

test('a register PDF and the wage slips download', async ({ page, loginAs }) => {
  await loginAs('admin', tabUrl())
  const pdf = await grab(page, 'cr-wages-pdf')
  expect(pdf.name).toMatch(/\.pdf$/)
  expect(readFileSync(pdf.path).subarray(0, 5).toString()).toBe('%PDF-')
  await page.getByTestId('cr-slip-lang').selectOption('hi')
  const all = await grab(page, 'cr-slips-all')
  expect(all.name).toMatch(/^wage_slips_.+\.pdf$/)
  expect(readFileSync(all.path).subarray(0, 5).toString()).toBe('%PDF-')
  await page.getByTestId('cr-slip-worker').selectOption(String(ws.mohan.id))
  const one = await grab(page, 'cr-slip-one')
  expect(one.name).toContain(`_${ws.mohan.id}.pdf`)
})

test('switching the pack changes the headings on screen and in the file', async ({ page, loginAs }) => {
  await loginAs('admin', tabUrl())
  await expect(page.getByTestId('cr-title-wages')).toHaveText('Register of Wages')
  await page.getByTestId('cr-pack-pick').selectOption('central_osh')
  await page.getByTestId('cr-pack-save').click()
  await expect(page.getByTestId('cr-pack-label')).toHaveText('Central OSH 2026')
  await expect(page.getByTestId('cr-title-wages')).toHaveText('Register of Wages-cum-Muster Roll')
  await expect(page.getByTestId('cr-pack-law')).toContainText('Occupational Safety, Health and Working Conditions Code')
  const rows = readXlsx((await grab(page, 'cr-wages-xlsx')).path)
  expect(rows[0][0]).toBe('Register of Wages-cum-Muster Roll')
  const h = headRow(rows, 'Sl. No.')
  expect(rows[h]).toContain('Basic + DA + Allowances')
  expect(rows[h]).toEqual(expect.arrayContaining(['1', String(LAST_DAY)]))       // one column per day
  expect(rows[h]).not.toContain('Basic Wages and Dearness Allowance')
  await page.getByTestId('cr-pack-pick').selectOption('mh_clra')
  await page.getByTestId('cr-pack-save').click()
  await expect(page.getByTestId('cr-pack-label')).toHaveText('Maharashtra CLRA')
  await expect(page.getByTestId('cr-pack-law')).toContainText('Maharashtra Contract Labour')
  await expect(page.getByTestId('cr-advisor')).toContainText(ADVISOR)
  await setPack('central_clra')
})

test("the contractor's half-yearly return is prefilled", async ({ page, loginAs }) => {
  await loginAs('admin', tabUrl())
  await expect(page.getByTestId('cr-hy-title')).toHaveText('Half-Yearly Return of the Contractor (Form XXIV)')
  await expect(page.getByTestId('cr-hy-xlsx')).toBeDisabled()
  await expect(page.getByTestId('cr-hy-need')).toBeVisible()
  await page.getByTestId('cr-hy-agency').selectOption(String(agency.id))
  await page.getByTestId('cr-hy-year').selectOption(String(YEAR))
  await page.getByTestId('cr-hy-half').selectOption(String(HALF))
  const f = await grab(page, 'cr-hy-xlsx')
  const rows = readXlsx(f.path)
  expect(rows[0][0]).toBe('Half-Yearly Return of the Contractor (Form XXIV)')
  expect(rows.some((row) => row && row[0] === ADVISOR)).toBeTruthy()
  const item = (label) => (rows.find((row) => row && row[1] === label) || [])[2]
  expect(item('Name and Address of the Contractor')).toContain(AGENCY)
  expect(Number(item('Man-Days Worked'))).toBe(6)
  expect(Number(item("Days the Contractor's Establishment Worked in the Half-Year"))).toBe(3)
  expect(Number(item('Maximum Contract Labour Employed on Any Day'))).toBe(2)
  expect(item('Canteen Provided')).toBe('Fill by hand')
  const pdf = await grab(page, 'cr-an-pdf')
  expect(readFileSync(pdf.path).subarray(0, 5).toString()).toBe('%PDF-')
})
