// Roadmap 28 Q: HR uploads a small market sheet, maps a survey job to a seed designation, sees the market P50
// By role, and the CTC calculator warns about a pay below the market P25. The source is deleted at the end.
import { test, expect, apiAs } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const CODE = `E2E-${TAG}`
const TITLE = `Software engineer survey ${TAG}`
const SOURCE = `E2E survey ${TAG}`
const ROLE = 'Software Engineer'
let admin, person, sourceId, jobKey = CODE.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  person = (await (await admin.get('/api/employees')).json()).find((e) => e.designation === ROLE)?.name   // whoever holds the role now
  expect(person, `someone with the designation ${ROLE}`).toBeTruthy()
})

test.afterAll(async () => {
  if (jobKey) await admin.put('/api/benchmarks/maps', { data: [{ job_key: jobKey, designation: null, grade_id: null }] })
  if (sourceId) await admin.delete(`/api/benchmarks/sources/${sourceId}`)
  await admin.dispose()
})

test('HR uploads a market sheet and maps a survey job', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/salary-benchmarks?tab=market')
  await expect(page.getByRole('tab', { name: 'Market data' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('bm-market-note')).toContainText('never fetched from the web')
  // row 3 is out of order (P25 above the median): skipped
  const csv = `Job code,Job title,P25,Median,P75\n${CODE},${TITLE},10000,12000,14000\n${CODE}-X,Broken ${TAG},15000,12000,14000\n`
  await page.getByTestId('bm-up-file').setInputFiles({ name: `survey-${TAG}.csv`, mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await page.getByTestId('bm-up-name').fill(SOURCE)
  const [up] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/benchmarks/sources') && r.request().method() === 'POST'),
    page.getByTestId('bm-up-save').click(),
  ])
  expect(up.status(), await up.text()).toBe(200)
  const got = await up.json()
  sourceId = got.source_id
  jobKey = got.suggested.find((s) => s.job_title === TITLE)?.job_key || jobKey
  expect(got.rows).toBe(1)
  expect(got.skipped_rows).toEqual([3])
  await expect(page.getByTestId('bm-upload-result')).toContainText('1 row read')
  await expect(page.getByTestId('bm-upload-skipped')).toContainText('3')
  await expect(page.getByTestId(`bm-source-${sourceId}`)).toContainText(SOURCE)

  await page.getByLabel(`Our designation 1 for ${TITLE}`, { exact: true }).selectOption(ROLE)
  const [saved] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/benchmarks/maps') && r.request().method() === 'PUT'),
    page.getByTestId('bm-maps-save').click(),
  ])
  expect(saved.ok(), await saved.text()).toBeTruthy()
  const maps = await (await admin.get('/api/benchmarks/maps')).json()
  expect(maps.jobs.find((j) => j.job_key === jobKey)?.designation).toBe(ROLE)
  expect(errors).toEqual([])
})

test('By role shows the market P50 and the people of a role', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/salary-benchmarks')
  const table = page.getByTestId('bm-roles')
  const name = new RegExp(`^${ROLE} at .*: see the people$`)
  const row = table.locator('tbody tr').filter({ has: page.getByRole('button', { name }) }).first()
  const open = row.getByRole('button', { name })
  await expect(row).toContainText('12,000')
  await expect(row).toContainText(SOURCE)
  await expect(row).toContainText('of the market P50')
  await open.click()
  const panel = page.getByTestId('bm-panel')
  await expect(panel).toBeVisible()
  await expect(panel.getByTestId('bm-people')).toContainText(person)
  await expect(panel.getByRole('heading', { name: 'Sites side by side' })).toBeVisible()
  await expect(panel.getByTestId('bm-sites')).toContainText('12,000')
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  expect(errors).toEqual([])
})

test('the offer check warns about a pay below the market P25', async ({ page, loginAs }) => {
  const r = await admin.post('/api/benchmarks/offer-check', { data: { designation: ROLE, monthly: 5000 } })
  expect(r.ok(), await r.text()).toBeTruthy()
  expect((await r.json()).warning).toContain('Below the market P25')

  await loginAs('admin', '/salary-structures?tab=calculator')
  const form = page.getByTestId('calc-form')
  await form.locator('label', { hasText: 'Monthly gross' }).click()
  await page.getByTestId('calc-amount').fill('5000')
  await page.getByTestId('calc-designation').fill(ROLE)
  await expect(page.getByTestId('calc-market-warning')).toContainText('Below the market P25')
  await expect(page.getByTestId('calc-market-range')).toContainText('10,000')
  await expect(page.getByTestId('calc-market-range')).toContainText('14,000')
})

test('HR deletes the source after an in-page confirm', async ({ page, loginAs }) => {
  await loginAs('admin', '/salary-benchmarks?tab=market')
  await page.getByTestId(`bm-source-delete-${sourceId}`).click()
  await expect(page.getByTestId(`bm-source-confirm-${sourceId}`)).toContainText(`Delete ${SOURCE}`)
  const [del] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith(`/api/benchmarks/sources/${sourceId}`) && r.request().method() === 'DELETE'),
    page.getByTestId(`bm-source-delete-yes-${sourceId}`).click(),
  ])
  expect(del.ok()).toBeTruthy()
  await expect(page.getByTestId(`bm-source-${sourceId}`)).toHaveCount(0)
  sourceId = null
})
