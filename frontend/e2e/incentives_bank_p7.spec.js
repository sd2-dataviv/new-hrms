// §66 phase 7 (roadmap §73): an incentive run made by one pay HR person and approved by another reaches the payslip
// with How It Was Worked Out; payslips are sent for finalising by who ran them and finalised by the other person; the
// month is paid by a payment batch: register check, the file kept with its SHA-256, the bank's response. Own company,
// site and people (incentive for April 2025, paid with May 2025).
import crypto from 'node:crypto'
import { request } from '@playwright/test'
import { test, expect, apiAs, apiLogin, API_URL } from './fixtures.js'

const R = Math.random().toString(36).slice(2, 7)
const TAG = `E2E73 ${R}`
const PASS = 'Welcome@123'
const DAYS = ['2025-05-05', '2025-05-06', '2025-05-07']
let admin, checker, checkerLogin, checkerSecret, usedStep = 0, entity, site, plan, runId, batchId
const workers = []

// the authenticator app's code (RFC 6238), for the second pay HR person's batch approval
function base32(s) {
  const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  const bits = [...s.replace(/=+$/, '').toUpperCase()].map((c) => A.indexOf(c).toString(2).padStart(5, '0')).join('')
  return Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)))
}
function totp(secret, step) {
  const c = Buffer.alloc(8)
  c.writeBigUInt64BE(BigInt(step))
  const h = crypto.createHmac('sha1', base32(secret)).update(c).digest()
  const o = h[h.length - 1] & 15
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1_000_000).padStart(6, '0')
}
async function freshCode() {
  let step = Math.floor(Date.now() / 30_000)
  while (step <= usedStep) { await new Promise((r) => setTimeout(r, 1000)); step = Math.floor(Date.now() / 30_000) }
  usedStep = step
  return totp(checkerSecret, step)
}

// the checker's own session in the browser (signed in before the 2-step code was switched on)
async function openAsChecker(page, path) {
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token)
    localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, checkerLogin)
  await page.goto(path)
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  test.setTimeout(120_000)
  admin = await apiAs('admin')
  const email = `e2e73.checker.${Date.now() % 1e8}@company.com`
  const c = await admin.post('/api/employees', { data: { name: `${TAG} Checker`, email, password: PASS, role: 'admin', designation: 'Payroll' } })
  expect(c.status(), await c.text()).toBe(201)
  checkerLogin = await apiLogin({ email, password: PASS })
  checker = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${checkerLogin.token}` } })

  const r = await admin.post('/api/org/entities', { data: { name: `${TAG} Pune Co`, country: 'IN' } })
  expect(r.status(), await r.text()).toBeLessThan(300)
  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `${TAG} Pune Co`)
  expect((await (await admin.get(`/api/payroll/controls?entity_id=${entity.id}`)).json()).finalise_checker).toBe(true)
  site = await (await admin.post('/api/locations', { data: { name: `${TAG} Pune site`, timezone: 'Asia/Kolkata', entity_id: entity.id } })).json()
  for (const [i, name] of ['Asha', 'Ravi'].entries()) {
    const w = await admin.post('/api/employees', { data: { name: `${TAG} ${name}`, email: `e2e73.${name.toLowerCase()}.${Date.now() % 1e8}@company.com`,
      password: PASS, role: 'employee', designation: 'Sales', location_id: site.id, join_date: '2020-01-01',
      employee_code: `P7${R}${i}`.toUpperCase(), monthly_salary: 30000 } })
    expect(w.status(), await w.text()).toBe(201)
    const worker = await w.json()
    workers.push(worker)
    const st = await admin.put(`/api/compliance/employees/${worker.id}/statutory`, { data: {
      bank_account: `5010007300${i}${Date.now() % 1000}`, bank_ifsc: 'SBIN0000300', bank_name: 'State Bank of India', payment_mode: 'bank' } })
    expect(st.ok(), await st.text()).toBeTruthy()
    for (const d of DAYS) {
      expect((await admin.post('/api/attendance/log', { data: { employee_id: worker.id, date: d, login_time: `${d}T09:00:00`, logout_time: `${d}T18:00:00` } })).ok()).toBeTruthy()
    }
  }
  const p = await admin.post('/api/incentives/plans', { data: {
    name: `${TAG} Sales Incentive`, code: `S${R}`.toUpperCase(), entity_id: entity.id, cadence: 'monthly', effective_from: '2025-04-01',
    eligibility: { location_ids: [site.id] }, measures: [{ key: 'sales', name: 'Sales', source: 'sheet', unit: 'INR' }],
    formula: { parts: [{ kind: 'percent', measure: 'sales', percent: 2 }] } } })
  expect(p.status(), await p.text()).toBe(201)
  plan = await p.json()
})

test.afterAll(async () => {
  for (const w of workers) await admin.put(`/api/employees/${w.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
  await checker?.dispose()
})

test('HR enters the April figures by sheet, makes the run and sends it', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  // incentives are no longer typed as monthly inputs
  const typed = await admin.post(`/api/payroll/inputs/employee/${workers[0].id}`, { data: { year: 2025, month: 5, kind: 'incentive', amount: 500 } })
  expect(typed.status()).toBe(422)
  expect(await typed.text()).toContain('approved incentive run')

  const [asha, ravi] = workers
  await loginAs('admin', `/payroll?tab=incentives&plan=${plan.id}&view=measures`)
  await page.getByTestId('inc-measures-period').selectOption('2025-04-01')
  await page.getByTestId('inc-measures-file').setInputFiles({
    name: 'sales_april.csv', mimeType: 'text/csv',
    buffer: Buffer.from(`Employee code,Name,Sales\n${asha.employee_code},${asha.name},250000\n${ravi.employee_code},${ravi.name},100000\n`),
  })
  await page.getByTestId('inc-measures-upload').click()
  await page.getByTestId('inc-measures-apply').click()
  await expect(page.getByTestId('inc-measures-table')).toContainText(asha.employee_code)

  await page.goto('/payroll?tab=incentives')
  await page.getByTestId('inc-run-new').click()
  const form = page.getByTestId('inc-run-form')
  await form.locator('#ir-new-plan').selectOption({ label: `${TAG} Sales Incentive (${plan.code})` })
  await form.locator('#ir-new-period').selectOption('2025-04-01')
  await expect(form.locator('#ir-new-month')).toHaveValue('5')                        // paid with May
  await form.getByTestId('inc-run-create').click()
  await expect(page.getByTestId('inc-run-title')).toContainText('Apr 2025')
  runId = Number(new URL(page.url()).searchParams.get('run'))
  expect(runId).toBeGreaterThan(0)
  await expect(page.getByTestId(`inc-line-${asha.id}`)).toContainText('5,000')        // 2% of 2,50,000
  await expect(page.getByTestId(`inc-line-${ravi.id}`)).toContainText('2,000')
  await page.getByTestId('inc-submit').click()
  await expect(page.getByTestId('inc-run-status')).toHaveText('Waiting for Approval')
  // whoever made the run cannot approve it
  await expect(page.getByTestId('inc-approve')).toHaveCount(0)
  const own = await admin.post(`/api/incentives/runs/${runId}/approve`)
  expect(own.status()).toBe(403)
  expect((await own.json()).code).toBe('maker_cannot_approve')
  expect(errors).toEqual([])
})

test('another pay HR person approves; the incentive is a May pay input', async ({ page }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await openAsChecker(page, `/payroll?tab=incentives&run=${runId}`)
  await page.getByTestId('inc-approve').click()
  await page.getByTestId('inc-approve-yes').click()
  await expect(page.getByTestId('inc-run-status')).toHaveText('Approved')
  const inputs = await (await admin.get(`/api/payroll/inputs/employee/${workers[0].id}?year=2025&month=5`)).json()
  expect(inputs.earnings.filter((x) => x.kind === 'incentive').map((x) => [x.source, Number(x.amount)])).toEqual([['incentive', 5000]])
  expect(errors).toEqual([])
})

test('payslips are sent by who ran them and finalised by the other person', async ({ page, loginAs }) => {
  test.setTimeout(90_000)
  await loginAs('admin', '/payroll?tab=run')
  const box = page.getByTestId('payroll-run')
  await box.locator('#run-month').selectOption('5')
  await box.locator('#run-year').fill('2025')
  await box.locator('#run-scope').selectOption(`s:${site.id}`)
  await box.getByRole('button', { name: 'Run Payroll' }).click()
  const result = page.getByTestId('run-result')
  await expect(result.getByTestId('run-progress')).toHaveText('2 / 2', { timeout: 30_000 })
  await expect(result.getByTestId('run-finalise-ok')).toHaveCount(0)               // not sent yet: nobody finalises
  await result.getByTestId('run-send-ok').click()
  await expect(page.getByTestId(`run-sent-${workers[0].id}`)).toContainText('Sent by')
  await expect(page.getByTestId('run-maker-note')).toBeVisible()
  await expect(result.getByTestId('run-finalise-ok')).toHaveCount(0)               // the maker does not finalise
  const run = (await (await admin.get('/api/payroll/runs')).json()).find((x) => x.year === 2025 && x.month === 5 && x.location_id === site.id)

  await openAsChecker(page, '/payroll?tab=run')                                      // the other pay HR person
  await page.getByTestId('run-history').getByRole('button', { name: new RegExp(`#${run.id} · May 2025`) }).click()
  await page.getByTestId('run-result').getByTestId('run-finalise-ok').click()
  await expect(page.getByText('2 payslips final')).toBeVisible()
})

test('the employee sees how the incentive was worked out', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const [asha] = workers
  await loginAs({ email: asha.email, password: PASS }, '/payroll')
  const slip = page.getByTestId('payslip-2025-5')
  await slip.getByRole('button').first().click()
  await expect(slip).toContainText(`${TAG} Sales Incentive`)
  const may = async (w) => (await (await admin.get(`/api/payroll/${w.id}`)).json()).find((x) => x.year === 2025 && x.month === 5).id
  const id = await may(asha)
  await slip.getByTestId(`payslip-incentive-how-${id}`).click()
  const how = slip.getByTestId(`payslip-incentive-${id}`)
  await expect(how).toContainText(/Sales: 2,?50,000/)                                 // Indian or Western grouping
  await expect(how).toContainText('2%')
  // another person's explanation is not theirs to read
  const token = await page.evaluate(() => localStorage.getItem('token'))              // the same session, no second sign-in
  const other = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${token}` } })
  expect([403, 404]).toContain((await other.get(`/api/payroll/record/${await may(workers[1])}/incentives`)).status())
  await other.dispose()
  expect(errors).toEqual([])
})

test('the month is paid by a payment batch: register check, file hash and the bank response', async ({ page, loginAs }) => {
  test.setTimeout(120_000)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  checkerSecret = (await (await checker.post('/api/security/mfa/setup/start')).json()).secret
  const on = await checker.post('/api/security/mfa/setup/confirm', { data: { code: await freshCode() } })
  expect(on.ok(), await on.text()).toBeTruthy()
  const sbi = (await (await admin.get('/api/payouts/layouts')).json()).layouts.find((l) => l.preset === 'sbi')
  const acc = await admin.put('/api/payouts/accounts', { data: { entity_id: entity.id, account_number: '30000073001', ifsc: 'SBIN0000300', layout_id: sbi.id } })
  expect(acc.ok(), await acc.text()).toBeTruthy()
  expect((await admin.get(`/api/compliance/bank-file.csv?year=2025&month=5&entity_id=${entity.id}`)).status()).toBe(410)

  await loginAs('admin', `/payroll?tab=payouts&new=month&year=2025&month=5&entity=${entity.id}`)
  const form = page.getByTestId('payout-form')
  await expect(form.locator('#pb-month')).toHaveValue('5')
  await expect(form.locator('#pb-scope')).toHaveValue(`e:${entity.id}`)
  await form.getByTestId('pb-pay-date').fill('2020-01-01')                          // a past pay date is refused
  await page.getByTestId('payout-prepare').click()
  await expect(form).toContainText('Today or later')
  await form.getByTestId('pb-pay-date').fill('')
  await page.getByTestId('payout-prepare').click()
  const batch = page.getByTestId('payout-batch')
  await expect(batch.getByTestId('payout-batch-status')).toHaveText('Waiting for approval')
  await expect(batch.getByTestId('payout-register-ok')).toBeVisible()
  await expect(batch.getByTestId('payout-pay-date')).toBeVisible()
  batchId = Number(new URL(page.url()).searchParams.get('batch'))
  // the same payslips cannot go into a second live batch
  const dup = await admin.post('/api/payouts/batches', { data: { source: 'month', year: 2025, month: 5, entity_id: entity.id } })
  expect(dup.status()).toBe(409)
  expect(await dup.text()).toContain(String(batchId))

  const ok = await checker.post(`/api/payouts/batches/${batchId}/approve`, { data: { code: await freshCode(), method: 'app' } })
  expect(ok.ok(), await ok.text()).toBeTruthy()
  await page.reload()
  const steps = page.getByTestId('payout-file-steps')
  const download = page.waitForEvent('download')
  await steps.getByTestId('payout-download').click()
  const raw = await (await import('node:fs')).promises.readFile(await (await download).path())
  const sha = crypto.createHash('sha256').update(raw).digest('hex')
  await expect(steps.getByTestId('payout-file-evidence')).toContainText(sha.slice(0, 12))
  expect((await admin.get(`/api/payouts/batches/${batchId}/file`)).headers()['x-file-sha256']).toBe(sha)

  await steps.getByTestId('payout-mark-sent').click()
  await expect(page.getByTestId('payout-batch-status')).toHaveText('Sent to bank')
  const lines = (await (await admin.get(`/api/payouts/batches/${batchId}`)).json()).lines
  const [asha, ravi] = workers
  const amt = (w) => lines.find((l) => l.employee_id === w.id).amount
  await steps.locator('[data-testid="payout-response-upload"] input[type=file]').setInputFiles({
    name: 'sbi_response.csv', mimeType: 'text/csv',
    buffer: Buffer.from(`Reference,Status,UTR,Reason,Amount\n${asha.employee_code},Success,SBI7301,,${amt(asha)}\n`
      + `${ravi.employee_code},Rejected,,Account closed,${amt(ravi)}\n`),
  })
  await expect(page.getByTestId('payout-response-result')).toContainText('1 paid · 1 failed')
  await expect(page.getByTestId('payout-responses')).toContainText('sbi_response.csv')
  expect(errors).toEqual([])
})
