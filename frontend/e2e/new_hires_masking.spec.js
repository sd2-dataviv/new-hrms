// Payroll → New Hires shows PAN, UAN and the bank account masked, as every other screen does; Show gives a pay HR
// person the full number for a minute and writes an audit row (fix/new-hires-masking). Puts the setting back.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PASSWORD = `NH-${TAG}-Mask!9`
const digits = (n) => Array.from({ length: n }, () => Math.floor(Math.random() * 10)).join('')
const letters = (n) => Array.from({ length: n }, () => String.fromCharCode(65 + Math.floor(Math.random() * 26))).join('')
const PAN = `ABC${letters(2)}${digits(4)}F`, UAN = `1${digits(11)}`, ACCOUNT = `9${digits(11)}`  // unique per person
const last4 = (v) => `••••${v.slice(-4)}`
let admin, entityId, checkBefore, checker, hire, chk
const made = []

async function person(role, extra = {}) {
  const email = `nh.${role}.${TAG}.${made.length}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `NH ${role} ${TAG} ${made.length}`, email, password: PASSWORD,
    role, designation: 'QA', monthly_salary: 30000, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const p = await r.json()
  made.push(p.id)
  return { ...p, creds: { email, password: PASSWORD } }
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  entityId = (await (await admin.get('/api/org/entities')).json())[0].id
  checker = await person('admin')                                        // a second pay HR person, not the maker
  checkBefore = ((await (await admin.get('/api/payroll/new-hires/settings')).json()).entities || []).filter((e) => e.on).map((e) => e.id)
  if (!checkBefore.includes(entityId)) {
    const on = await admin.put('/api/payroll/new-hires/settings', { data: { entity_ids: [...checkBefore, entityId] } })
    expect(on.ok(), await on.text()).toBeTruthy()
  }
  hire = await person('employee')                                        // Add Employee: a check opens
  const st = await admin.put(`/api/compliance/employees/${hire.id}/statutory`, { data: { pan: PAN, uan: UAN,
    bank_account: ACCOUNT, bank_ifsc: 'HDFC0000001', payment_mode: 'bank' } })
  expect(st.ok(), await st.text()).toBeTruthy()
  const rows = await (await admin.get(`/api/payroll/new-hires?employee_id=${hire.id}`)).json()
  chk = (rows.rows || rows)[0]
  expect(chk?.status).toBe('pending')
  expect(chk.bank.account).toBe(last4(ACCOUNT))                          // the API never sends it in full
  expect(chk.ids).toEqual({ pan: last4(PAN), uan: last4(UAN) })
})

test.afterAll(async () => {
  const back = await admin.put('/api/payroll/new-hires/settings', { data: { entity_ids: checkBefore } })
  expect(back.ok(), await back.text()).toBeTruthy()
  const now = ((await (await admin.get('/api/payroll/new-hires/settings')).json()).entities || []).filter((e) => e.on).map((e) => e.id)
  expect(now.sort()).toEqual([...checkBefore].sort())
})

test('New Hires shows the numbers masked; Show gives one in full and is logged', async ({ page, loginAs }) => {
  await loginAs(checker.creds, '/payroll?tab=new-hires')
  const row = page.getByTestId(`nh-row-${chk.id}`)
  await expect(row).toContainText(hire.name)
  await expect(page.getByTestId(`nh-bank-${chk.id}`)).toHaveText(last4(ACCOUNT))
  await expect(page.getByTestId(`nh-pan-${chk.id}`)).toHaveText(last4(PAN))
  await expect(page.getByTestId(`nh-uan-${chk.id}`)).toHaveText(last4(UAN))
  await expect(row).toContainText('IFSC HDFC0000001')
  await expect(row).not.toContainText(ACCOUNT)
  await expect(row).not.toContainText(PAN)

  const shown = page.waitForResponse((r) => r.url().endsWith(`/api/payroll/new-hires/${chk.id}/reveal`))
  await page.getByTestId(`nh-bank-${chk.id}-show`).click()
  expect((await shown).status()).toBe(200)
  await expect(page.getByTestId(`nh-bank-${chk.id}`)).toHaveText(ACCOUNT)
  await expect(page.getByTestId(`nh-pan-${chk.id}`)).toHaveText(last4(PAN))         // only the one asked for
  await page.getByTestId(`nh-bank-${chk.id}-show`).click()                          // Hide
  await expect(page.getByTestId(`nh-bank-${chk.id}`)).toHaveText(last4(ACCOUNT))

  const logs = (await (await admin.get(`/api/audit/logs?action=sensitive_field_viewed&employee_id=${checker.id}&limit=20`)).json()).logs
  const mine = logs.filter((l) => l.details?.screen === 'new_hires' && l.details?.employee_id === hire.id)
  expect(mine.map((l) => l.details.fields)).toEqual([['bank_account']])
  await expect(page.getByTestId(`nh-approve-${chk.id}`)).toBeVisible()             // the checker can still approve
})
