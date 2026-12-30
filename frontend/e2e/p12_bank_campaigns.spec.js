// §78 (phase 12) B and K: Payroll → Payouts → Bank Statements (a statement read, the same file refused, another
// account refused, an unknown export read through the company's column map, an entry set aside as not payroll, the
// match-by-hand dialog) and Hiring → Campaigns (made with a budget per channel and a vacancy, an application counted,
// a later end date needing a reason and kept in the history, the vacancy's chip, By Campaign in the reports).
// Own company for the statements; the demo company's site for the campaign's vacancy.
import { test, expect, apiAs } from './fixtures.js'
import { closeVacancy, dayAfter, hrApplicant, newPhone, openVacancy, tag } from './recruit.js'

const R = tag()
const TAG = `E2E78 ${R}`
const ACC = `3000078${Math.floor(1000 + Math.random() * 8999)}`
let admin, entity, vacancy, campaignId

const statement = (account, rows) => Buffer.from([
  'Bank of Test,,,,,,', `Account Number : ${account},,,,,,`, 'Statement From : 01/11/2026 To : 30/11/2026,,,,,,', ',,,,,,',
  'Txn Date,Value Date,Description,Ref No./Cheque No.,Debit,Credit,Balance', ...rows].join('\n'))
const ROWS = [
  '05/11/2026,05/11/2026,BANK CHARGES GST,C1,17.70,,99982.30',
  `06/11/2026,06/11/2026,TRF TO VENDOR ${R},V1,5000.00,,94982.30`,
  '07/11/2026,07/11/2026,INTEREST,I1,,12.00,94994.30',
]
const fileInput = (page) => page.locator('[data-testid="bank-upload"] input[type=file]')

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const r = await admin.post('/api/org/entities', { data: { name: `${TAG} Bank Co`, country: 'IN' } })
  expect(r.status(), await r.text()).toBeLessThan(300)
  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `${TAG} Bank Co`)
  const acc = await admin.put('/api/payouts/accounts', { data: { entity_id: entity.id, account_number: ACC, ifsc: 'SBIN0000300' } })
  expect(acc.ok(), await acc.text()).toBeTruthy()
  vacancy = await openVacancy(admin, R)
})

test.afterAll(async () => {
  if (campaignId) await admin.post(`/api/recruit/campaigns/${campaignId}/cancel`).catch(() => {})
  await closeVacancy(admin, vacancy?.id)
  if (entity) {
    await admin.put('/api/payouts/statements/columns', { data: { entity_id: entity.id, columns: {} } }).catch(() => {})
    await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

async function openStatements(page, loginAs) {
  await loginAs('admin', '/payroll?tab=payouts&view=statements')
  await expect(page.getByTestId('bank-statements')).toBeVisible()
  const pick = page.locator('#bs-entity')                     // the demo company and this one: always shown
  await expect(pick).toBeVisible()
  await pick.selectOption(String(entity.id))
}

test('a statement is read once, for the paying account only, and an entry is set aside as not payroll', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await openStatements(page, loginAs)
  await expect(page.getByTestId('payouts-view-statements')).toHaveAttribute('aria-selected', 'true')
  await fileInput(page).setInputFiles({ name: 'nov.csv', mimeType: 'text/csv', buffer: statement(ACC, ROWS) })
  await expect(page.getByTestId('bank-upload-result')).toContainText('3 new entries')
  await expect(page.getByTestId('bank-statement-list')).toContainText('nov.csv')
  const entries = page.getByTestId('bank-entries')
  await expect(entries).toContainText('BANK CHARGES GST')
  await entries.locator('tr', { hasText: 'BANK CHARGES GST' }).getByTestId('bank-entry-ignore').click()
  const dialog = page.getByTestId('bank-note-dialog')
  await dialog.getByTestId('bank-note-save').click()
  await expect(dialog).toContainText('at least 3 characters')                     // a note is needed
  await dialog.getByTestId('bank-note').fill('Bank charges')
  await dialog.getByTestId('bank-note-save').click()
  await expect(dialog).toHaveCount(0)
  await expect(entries).not.toContainText('BANK CHARGES GST')
  await page.getByTestId('bank-state').selectOption('ignored')
  await expect(page.getByTestId('bank-entries')).toContainText('Note: Bank charges')

  await fileInput(page).setInputFiles({ name: 'nov.csv', mimeType: 'text/csv', buffer: statement(ACC, ROWS) })
  await expect(page.getByTestId('bank-error')).toContainText('read once')
  await fileInput(page).setInputFiles({ name: 'other.csv', mimeType: 'text/csv', buffer: statement('99999999999', ROWS.slice(0, 1)) })
  await expect(page.getByTestId('bank-error')).toContainText("not the company's paying account")
  const list = await (await admin.get(`/api/payouts/statements?entity_id=${entity.id}`)).json()
  expect(list.map((s) => [s.file_name, s.added])).toEqual([['nov.csv', 3]])
  expect(errors).toEqual([])
})

test("an export with unknown headers is read through the company's column map; matching by hand lists what is open", async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await openStatements(page, loginAs)
  const odd = Buffer.from(`Posted|Info|Out|In\n10/11/2026|PAYMENT ${R}|250.00|\n`)
  await fileInput(page).setInputFiles({ name: 'odd.csv', mimeType: 'text/csv', buffer: odd })
  const form = page.getByTestId('bank-columns')
  await expect(form).toBeVisible()
  await form.getByTestId('bank-columns-save').click()
  await expect(form).toContainText('Pick its column')
  await form.getByTestId('bank-col-date').fill('Posted')
  await form.getByTestId('bank-col-narration').fill('Info')
  await form.getByTestId('bank-col-debit').fill('Out')
  await form.getByTestId('bank-col-credit').fill('In')
  await form.getByTestId('bank-columns-save').click()
  await expect(page.getByTestId('bank-upload-result')).toContainText('1 new entry')
  const row = page.getByTestId('bank-entries').locator('tr', { hasText: `PAYMENT ${R}` })
  await row.getByTestId('bank-entry-match').click()
  const dialog = page.getByTestId('bank-match-dialog')
  await expect(dialog.getByTestId('bank-match-none')).toBeVisible()               // no batch of this company yet
  await dialog.getByTestId('bank-match-save').click()
  await expect(dialog.getByTestId('bank-match-error')).toContainText('Pick a payment line or a batch')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  const cols = await (await admin.get(`/api/payouts/statements/columns?entity_id=${entity.id}`)).json()
  expect(cols.columns).toEqual({ date: 'Posted', narration: 'Info', debit: 'Out', credit: 'In' })
  expect(errors).toEqual([])
})

test('HR makes a campaign with a budget per channel; an application counts; a later end needs a reason', async ({ page, loginAs }) => {
  test.setTimeout(90_000)
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/hiring/campaigns')
  await expect(page.getByTestId('hiring-tab-campaigns')).toHaveAttribute('aria-current', 'page')
  await page.getByTestId('campaign-new').click()
  const dialog = page.getByTestId('campaign-dialog')
  await dialog.getByTestId('campaign-name').fill(`${TAG} Drive`)
  await dialog.getByTestId('campaign-purpose').fill('Welders before the season')
  await dialog.getByTestId('campaign-starts').fill(dayAfter(-1))                  // running whatever the server's day
  await dialog.getByTestId('campaign-ends').fill(dayAfter(30))
  await dialog.getByTestId('campaign-budget').fill('50000')
  await dialog.getByTestId('campaign-channel-add').click()
  await dialog.getByTestId('campaign-channel').selectOption('naukri')
  await dialog.getByTestId('campaign-channel-amount').fill('20000')
  await dialog.getByTestId('campaign-vacancies').locator('label', { hasText: vacancy.code }).locator('input').check()
  await dialog.getByTestId('campaign-save').click()
  await expect(page.getByTestId('campaign-page')).toBeVisible()
  campaignId = Number(new URL(page.url()).pathname.split('/').pop())
  expect(campaignId).toBeGreaterThan(0)
  await expect(page.getByTestId('campaign-status')).toHaveText('Running')
  await expect(page.getByTestId('campaign-budget-total')).toContainText('50,000')
  await expect(page.getByTestId('campaign-channel-naukri')).toContainText('20,000')

  await hrApplicant(admin, { name: `${TAG} Applicant`, phone: `+91${newPhone()}`, vacancy_id: vacancy.id })
  await page.reload()
  await expect(page.getByTestId('campaign-applications')).toContainText('1')

  await page.getByTestId('campaign-page-edit').click()
  const edit = page.getByTestId('campaign-dialog')
  await edit.getByTestId('campaign-ends').fill(dayAfter(45))
  await edit.getByTestId('campaign-save').click()
  await expect(edit).toContainText('Say why the end date moves')
  await edit.getByTestId('campaign-date-reason').fill('Few welders so far')
  await edit.getByTestId('campaign-save').click()
  await expect(edit).toHaveCount(0)
  await expect(page.getByTestId('campaign-history')).toContainText('Few welders so far')

  await page.goto(`/hiring/vacancies/${vacancy.id}`)
  await expect(page.getByTestId('vacancy-campaign-chip')).toContainText(`${TAG} Drive`)
  await page.goto('/hiring/reports')
  await expect(page.getByTestId('report-campaigns')).toContainText(`${TAG} Drive`)
  const got = await (await admin.get(`/api/recruit/campaigns/${campaignId}`)).json()
  expect([got.numbers.applications, got.date_changes.length, got.channel_budget]).toEqual([1, 1, { naukri: 20000 }])
  expect(errors).toEqual([])
})

test('the campaigns and the bank statements fit a phone @mobile', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/campaigns')
  await expect(page.getByTestId('campaigns-page')).toBeVisible()
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)
  expect(await fits()).toBeTruthy()
  await page.goto('/payroll?tab=payouts&view=statements')
  await expect(page.getByTestId('bank-statements')).toBeVisible()
  expect(await fits()).toBeTruthy()
})
