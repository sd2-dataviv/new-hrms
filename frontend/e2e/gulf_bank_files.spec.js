// 34 G / §66 phase 7: a Saudi company's salaries in Al Rajhi's WPS layout, paid only through an approved payment
// batch. A new company finalises with two people (one sends, another finalises). HR picks the layout on Compliance,
// fills the IBAN paid from and the IDs, opens "Pay by Payment Batch", prepares the batch; another pay HR person
// approves it with their 2-step code; the file (header + one row) is kept with its SHA-256; the bank's response
// marks the line paid; a worker with no IBAN is listed as left out. Own company, site and workers (May 2025).
import crypto from 'node:crypto'
import { request } from '@playwright/test'
import { test, expect, apiAs, apiLogin, API_URL } from './fixtures.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
const DAYS = ['2025-05-04', '2025-05-05', '2025-05-06']
let admin, checker, checkerSecret, usedStep = 0, entity, site, batchId
const workers = []

// a Saudi IBAN with the right check digits (bank 80 = Al Rajhi)
function saIban(account) {
  const bban = `80${account.padStart(18, '0')}`
  const n = BigInt([...`${bban}SA00`].map((ch) => (/\d/.test(ch) ? ch : String(ch.charCodeAt(0) - 55))).join(''))
  return `SA${String(98n - (n % 97n)).padStart(2, '0')}${bban}`
}
const DEBIT = saIban('608010167519')
const PAY_TO = saIban('504321000777')

// the authenticator app's code (RFC 6238: SHA-1, 6 digits, 30 s), for the second pay HR person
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
async function freshCode() {                 // a code is used once: wait for the next 30-second step
  let step = Math.floor(Date.now() / 30_000)
  while (step <= usedStep) { await new Promise((r) => setTimeout(r, 1000)); step = Math.floor(Date.now() / 30_000) }
  usedStep = step
  return totp(checkerSecret, step)
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  test.setTimeout(120_000)
  admin = await apiAs('admin')
  const email = `e2e34.checker.${Date.now() % 1e8}@company.com`
  const c = await admin.post('/api/employees', { data: { name: `${TAG} Checker`, email, password: 'Welcome@123', role: 'admin', designation: 'Payroll' } })
  expect(c.status(), await c.text()).toBe(201)
  const s = await apiLogin({ email, password: 'Welcome@123' })
  checker = await request.newContext({ baseURL: API_URL, extraHTTPHeaders: { Authorization: `Bearer ${s.token}` } })
  checkerSecret = (await (await checker.post('/api/security/mfa/setup/start')).json()).secret
  const on = await checker.post('/api/security/mfa/setup/confirm', { data: { code: await freshCode() } })
  expect(on.ok(), await on.text()).toBeTruthy()

  const r = await admin.post('/api/org/entities', { data: { name: `${TAG} Riyadh`, country: 'SA' } })
  expect(r.status(), await r.text()).toBeLessThan(300)
  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `${TAG} Riyadh`)
  expect(entity.payroll_pack).toBe('ksa')
  expect((await (await admin.get(`/api/payroll/controls?entity_id=${entity.id}`)).json()).finalise_checker).toBe(true)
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
    const rec = await (await admin.post(`/api/payroll/compute/${worker.id}/5/2025`, { data: {} })).json()
    const ids = { data: { record_ids: [rec.id] } }
    const mine = await admin.post('/api/payroll/finalise', ids)                // a new company: two people
    expect(mine.status(), await mine.text()).toBe(409)
    expect((await mine.json()).code).toBe('not_sent')
    expect((await admin.post('/api/payroll/send-for-finalising', ids)).ok()).toBeTruthy()
    expect((await admin.post('/api/payroll/finalise', ids)).status()).toBe(403)
    const fin = await checker.post('/api/payroll/finalise', ids)
    expect(fin.ok(), await fin.text()).toBeTruthy()
  }
})

test.afterAll(async () => {
  for (const w of workers) await admin.put(`/api/employees/${w.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
  await checker?.dispose()
})

test('HR sets up Al Rajhi for a Saudi company and prepares the payment batch', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  for (const path of ['bank-file', 'wps-sif']) {
    expect((await admin.get(`/api/gulf/${path}?entity_id=${entity.id}&year=2025&month=5`)).status()).toBe(410)
  }
  await loginAs('admin', '/compliance?tab=files')
  await page.getByLabel('Month').first().selectOption('5')
  await page.getByLabel('Year').first().fill('2025')
  const card = page.getByTestId(`gulf-bank-file-${entity.id}`)
  await expect(page.getByTestId(`gulf-entity-${entity.id}`)).toContainText('2 payroll records')
  await expect(card).toContainText('Pick the bank\'s layout under Settings first')
  // Ali has no IBAN: left out with the reason
  await expect(card).toContainText('1 not in a payment batch')
  await expect(card).toContainText(`${TAG} Ali (No IBAN)`)

  await card.getByRole('button', { name: 'Settings' }).click()
  const p = `#gbf-${entity.id}`
  await expect(page.locator(`${p}-format`)).toHaveValue('layout')                    // Saudi Arabia: the bank's layout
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
  await expect(page.locator(`${p}-person`)).toHaveValue('50000')                      // the Gulf limits in SAR
  await card.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Bank file settings saved')).toBeVisible()
  // §66 phase 6, as India's account: the IBAN comes back masked; Show IBAN fills it in (logged)
  await expect(page.locator(`${p}-iban`)).toHaveValue(`••••${DEBIT.slice(-4)}`)
  await expect(page.getByTestId(`gbf-${entity.id}-iban-masked`)).toContainText('The IBAN is masked')
  await page.getByTestId(`gbf-${entity.id}-iban-show`).click()
  await expect(page.locator(`${p}-iban`)).toHaveValue(DEBIT)

  await page.getByTestId(`gulf-pay-batch-${entity.id}`).click()
  const form = page.getByTestId('payout-form')
  await expect(form.locator('#pb-month')).toHaveValue('5')
  await expect(form.locator('#pb-scope')).toHaveValue(`e:${entity.id}`)
  await expect(form.locator('#pb-mode-payout')).toHaveCount(0)                        // no RazorpayX in the Gulf
  await page.getByTestId('payout-prepare').click()
  const batch = page.getByTestId('payout-batch')
  await expect(batch.getByTestId('payout-batch-status')).toHaveText('Waiting for approval')
  await expect(batch).toContainText('SAR')
  await expect(batch.getByTestId('payout-register-ok')).toBeVisible()
  await expect(batch.getByTestId('payout-left-out')).toContainText(`${TAG} Ali`)
  await expect(batch.getByTestId('payout-approve-note')).toContainText('another pay HR person approves it')
  batchId = Number(new URL(page.url()).searchParams.get('batch'))
  expect(batchId).toBeGreaterThan(0)
  expect(errors).toEqual([])
})

test('another pay HR person approves; the file is made once and the bank answers', async ({ page, loginAs }) => {
  test.setTimeout(90_000)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  const ok = await checker.post(`/api/payouts/batches/${batchId}/approve`, { data: { code: await freshCode(), method: 'app' } })
  expect(ok.ok(), await ok.text()).toBeTruthy()

  await loginAs('admin', `/payroll?tab=payouts&batch=${batchId}`)
  const steps = page.getByTestId('payout-file-steps')
  const download = page.waitForEvent('download')
  await steps.getByTestId('payout-download').click()
  const d = await download
  expect(d.suggestedFilename()).toBe('Salaries_alrajhi_SA_2025_05.txt')
  const raw = await (await import('node:fs')).promises.readFile(await d.path())
  const text = raw.toString('utf8').replace(/\r/g, '')
  const lines = text.split('\n').filter(Boolean)
  expect(lines).toHaveLength(2)                                       // the file header + Saud's row
  const head = lines[0].split('\t')
  expect(head[0]).toBe('RJHI')
  expect(head).toEqual(expect.arrayContaining(['RJ778899', DEBIT, 'SAR', '7-1234567']))
  const row = lines[1].split('\t')
  expect(row).toEqual(expect.arrayContaining([PAY_TO, `${TAG} Saud`, '1012345678', 'Salary May 2025']))
  expect(Number(head[5])).toBeCloseTo(Number(row[0]), 2)              // the header's total is the row's amount
  expect(text).not.toContain('Ali')
  const sha = crypto.createHash('sha256').update(raw).digest('hex')
  await expect(steps.getByTestId('payout-file-evidence')).toContainText(sha.slice(0, 12))
  const again = await admin.get(`/api/payouts/batches/${batchId}/file`)
  expect(again.headers()['x-file-sha256']).toBe(sha)                  // every download: the same file

  await steps.getByTestId('payout-mark-sent').click()
  await expect(page.getByTestId('payout-batch-status')).toHaveText('Sent to bank')
  await steps.locator('[data-testid="payout-response-upload"] input[type=file]').setInputFiles({
    name: 'rajhi_response.csv', mimeType: 'text/csv',
    buffer: Buffer.from('Reference,Status,UTR,Reason,Amount\n1012345678,Paid,RJ99001,,\n9999999999,Paid,X1,,\n'),
  })
  await expect(page.getByTestId('payout-response-result')).toContainText('1 paid · 0 failed · 0 already settled · 1 not matched')
  await expect(page.getByTestId('payout-batch-status')).toHaveText('Paid')
  await expect(page.getByTestId('payout-responses')).toContainText('rajhi_response.csv')
  expect(errors).toEqual([])
})
