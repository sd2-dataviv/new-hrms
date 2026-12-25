// 34 B: HR makes this year's headcount plan for a company (2 lines), sends it; a second HR person approves it
// and it is locked; plan vs actual shows; a requisition beyond the plan is flagged "Over plan by 1".
// Own company, site and second HR account, retired after.
import { test, expect, apiAs, apiLogin } from './fixtures.js'
import { writeXlsx } from './xlsx.js'

const TAG = `E2E34 ${Math.random().toString(36).slice(2, 7)}`
const HR2 = { email: `e2e34.hr2.${Date.now() % 1e8}@company.com`, password: 'Welcome@123' }
let admin, entity, site, hr2, planId
const reqs = []

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const r = await admin.post('/api/org/entities', { data: { name: `${TAG} Plan Co`, country: 'IN' } })
  expect(r.status(), await r.text()).toBeLessThan(300)
  entity = (await (await admin.get('/api/org/entities')).json()).find((e) => e.name === `${TAG} Plan Co`)
  site = await (await admin.post('/api/locations', { data: { name: `${TAG} Plan site`, timezone: 'Asia/Kolkata', entity_id: entity.id } })).json()
  const h = await admin.post('/api/employees', { data: { name: `${TAG} HR Two`, ...HR2, role: 'admin', designation: 'HR Manager' } })
  expect(h.status(), await h.text()).toBe(201)
  hr2 = await h.json()
})

test.afterAll(async () => {
  for (const id of reqs) await admin.post(`/api/recruit/requisitions/${id}/cancel`, { data: { note: 'E2E34 tidy' } })
  if (hr2) await admin.put(`/api/employees/${hr2.id}`, { data: { is_active: false } })
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (entity) await admin.put(`/api/org/entities/${entity.id}`, { data: { is_active: false } })
  await admin.dispose()
})

async function fillLine(page, i, dept, desig, heads, ctc) {
  const row = page.getByTestId('mp-line').nth(i)
  await row.getByLabel(`Department, line ${i + 1}`).selectOption({ label: dept })
  await row.getByLabel(`Site, line ${i + 1}`).selectOption({ label: site.name })
  await row.getByLabel(`Designation, line ${i + 1}`).fill(desig)
  const nums = row.locator('input[type=number]')
  const periods = (await nums.count()) - 1                       // the last one is the cost per head
  for (let p = 0; p < periods; p++) await nums.nth(p).fill(String(heads))
  await row.getByLabel(`Monthly cost per head, line ${i + 1}`).fill(String(ctc))
}

test('HR makes the plan, a second HR person approves it and it is locked', async ({ page, loginAs, browser }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/manpower')
  await page.getByTestId('mp-entity').selectOption(String(entity.id))
  await expect(page.getByTestId('mp-empty')).toContainText(`No plan for ${entity.name}`)
  await page.getByTestId('mp-create').click()
  await expect(page.getByText('Draft plan made')).toBeVisible()
  await expect(page.getByTestId('mp-status')).toHaveText('Draft')
  await expect(page.getByTestId('mp-submit')).toBeDisabled()                 // no lines yet
  await page.getByTestId('mp-add-line').click()
  await page.getByTestId('mp-add-line').click()
  await expect(page.getByTestId('mp-line')).toHaveCount(2)
  await fillLine(page, 0, 'Production', 'Welder', 2, 25000)
  await fillLine(page, 1, 'Quality', 'Inspector', 1, 30000)
  await expect(page.getByTestId('mp-grid')).toContainText(/budget ₹\s?9,60,000(\.00)? a year/)   // (2×25,000 + 30,000) × 12
  await page.getByTestId('mp-save').click()
  await expect(page.getByText('Plan saved')).toBeVisible()
  planId = (await (await admin.get(`/api/manpower/plans?entity_id=${entity.id}`)).json())[0].id
  await page.getByTestId('mp-submit').click()
  await expect(page.getByTestId('mp-status')).toHaveText('Waiting for approval')
  await expect(page.getByTestId('mp-approve')).toHaveCount(0)               // not your own plan, someone else can
  await expect(page.getByTestId('mp-recall')).toBeVisible()

  const ctx = await browser.newContext()
  const p2 = await ctx.newPage()
  const s = await apiLogin(HR2)
  await p2.addInitScript((s) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh); localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await p2.goto(`/manpower?plan=${planId}`)
  await expect(p2.getByTestId('mp-status')).toHaveText('Waiting for approval')
  await p2.getByTestId('mp-approve').click()
  await p2.getByTestId('mp-note').fill('E2E34: fits the budget')
  await p2.getByTestId('mp-decide-ok').click()
  await expect(p2.getByText('Approved and locked')).toBeVisible()
  await expect(p2.getByTestId('mp-status')).toHaveText('Approved · locked')
  await ctx.close()

  await page.reload()
  await page.getByTestId('mp-entity').selectOption(String(entity.id))
  await expect(page.getByTestId('mp-status')).toHaveText('Approved · locked')
  await expect(page.getByTestId('mp-save')).toHaveCount(0)
  await expect(page.getByTestId('mp-add-line')).toHaveCount(0)
  await expect(page.getByTestId('mp-line').first().locator('input')).toHaveCount(0)
  await expect(page.getByTestId('mp-revise')).toBeVisible()
  await expect(page.getByText(new RegExp(`approved .+ by ${TAG} HR Two`))).toBeVisible()
  const put = await admin.put(`/api/manpower/plans/${planId}`, { data: { lines: [] } })   // locked on the server too
  expect(put.status()).toBeGreaterThanOrEqual(400)
  expect(errors).toEqual([])
})

test('plan vs actual shows the plan against the company', async ({ page, loginAs }) => {
  await loginAs('admin', `/manpower?plan=${planId}`)
  await page.getByTestId('mp-tab-vs').click()
  const vs = page.getByTestId('mp-vs')
  await expect(page.getByTestId('mp-tile-planned')).toHaveText('3')
  await expect(page.getByTestId('mp-tile-active')).toHaveText('0')
  await expect(vs.getByTestId('mp-vs-row').last()).toContainText('Total')
  await expect(vs).toContainText('Production')
  await expect(vs).toContainText('Quality')
  await page.getByTestId('mp-by').selectOption('line')
  await expect(vs).toContainText('Welder')
  await expect(vs).toContainText('Inspector')
})

test('a requisition beyond the plan is flagged "Over plan by 1"', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/requisitions')
  await page.getByTestId('req-new').click()
  const form = page.getByTestId('req-form')
  await form.locator('#rq-location_id').selectOption({ label: site.name })
  await form.locator('#rq-department_id').selectOption({ label: 'Production' })
  await form.locator('#rq-designation').fill('Welder')
  await form.locator('#rq-headcount').fill('2')
  await expect(form.getByTestId('req-plan-hint')).toContainText('Inside the headcount plan')
  await form.locator('#rq-headcount').fill('3')
  await expect(form.getByTestId('req-plan-hint')).toContainText('Over plan by 1')
  await form.locator('#rq-justification').fill(`${TAG} extra welders for a new order`)
  await form.getByTestId('req-jd').fill(`${TAG} MIG welding on the chassis line.`)                      // §70: a new position
  await form.getByTestId('req-save-submit').click()
  await expect(form).toHaveCount(0)
  const mine = (await (await admin.get('/api/recruit/requisitions')).json())
  const list = Array.isArray(mine) ? mine : mine.items || mine.rows || []
  const req = list.find((r) => r.location_id === site.id && r.designation === 'Welder')
  expect(req, 'the requisition was saved').toBeTruthy()
  reqs.push(req.id)
  expect(req.over_plan_by).toBe(1)
  const row = page.getByTestId('req-row').filter({ hasText: req.number })
  await expect(row.getByTestId('req-over-plan')).toHaveText('Over plan by 1')
  await row.getByRole('button', { name: `Show details of ${req.number}` }).click()
  await expect(page.getByTestId('req-plan-check')).toContainText('2 planned')
})


test('Import Excel: a bad cell names its row and column, a good sheet fills the lines (round 3 tester)', async ({ page, loginAs }) => {
  const fy = new Date().getFullYear() + 1
  const r = await admin.post('/api/manpower/plans', { data: { entity_id: entity.id, fy_start: fy } })
  expect(r.status(), await r.text()).toBe(200)
  const months = ['Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec', 'Jan', 'Feb', 'Mar']
  const head = ['Department', 'Site', 'Designation', ...months, 'CTC a month per head', 'Note']
  const xlsx = (rows) => ({ name: 'plan.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: writeXlsx([head, ...rows]) })
  await loginAs('admin', '/manpower')
  await page.getByTestId('mp-entity').selectOption(String(entity.id))
  await page.getByTestId('mp-fy').selectOption(String(fy))
  await expect(page.getByTestId('mp-status')).toHaveText('Draft')
  const input = page.locator('input[type=file][accept=".xlsx"]')
  await input.setInputFiles(xlsx([['', '', 'Welder', 'inf', ...Array(11).fill(2), 30000, '']]))
  await expect(page.getByRole('alert').filter({ hasText: 'Row 2, Apr: "inf" is not a number' }).first()).toBeVisible()
  await expect(page.getByText(/file: Row/)).toHaveCount(0)
  await input.setInputFiles(xlsx([['', '', 'Welder', ...Array(12).fill(2), '30,000', ''], ['', '', 'Helper', ...Array(12).fill(1), 18000, '']]))
  await expect(page.getByText('2 lines read from the sheet')).toBeVisible()
  await expect(page.getByTestId('mp-line')).toHaveCount(2)
})
