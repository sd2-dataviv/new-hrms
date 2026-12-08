// 26 D smoke: salary structures (the 3 starters), the CTC calculator, and the employee page's salary card.
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, worker, staffId

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, `Fitting ${TAG}`)
  const s = await admin.get('/api/salary/structures?include_inactive=true')
  expect(s.ok(), await s.text()).toBeTruthy()
  staffId = (await s.json()).find((x) => /^Staff/.test(x.name))?.id
  const r = await admin.post('/api/employees', { data: {
    name: `Salary Worker ${TAG}`, email: `sal.worker.${TAG}@company.com`, password: 'Welcome@123', role: 'employee',
    designation: 'Fitter', department: `Fitting ${TAG}`, monthly_salary: 20000,
  } })
  expect(r.ok(), await r.text()).toBeTruthy()
  worker = await r.json()
})

test.afterAll(async () => {
  if (worker?.id) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
})

test('the starters are listed and the calculator works out a CTC', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/salary-structures')
  await expect(page.getByTestId('salary-structures-page')).toBeVisible()
  const list = page.getByTestId('ss-list')
  await expect(list).toContainText('Factory worker (Basic + DA)')
  await expect(list).toContainText('Staff (Basic 50 %, HRA, Special)')
  await expect(list).toContainText("Today's rule (Basic + 40 % HRA)")

  expect(staffId).toBeTruthy()
  await page.getByTestId('ss-tab-calculator').click()
  await page.locator('#calc-structure').selectOption(String(staffId))
  await page.getByTestId('calc-amount').fill('600000')
  await page.getByTestId('calc-run').click()
  await expect(page.getByTestId('breakup-ctc')).toContainText('₹6,00,000')
  await expect(page.getByTestId('takehome-month')).toBeVisible()
  expect(errors).toEqual([])
})

test('the employee page shows the salary structure card', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', `/employees/${worker.id}`)
  const card = page.getByTestId('salary-card')
  await expect(card).toBeVisible()
  await expect(card.getByRole('heading', { name: 'Salary structure' })).toBeVisible()
  await expect(card.getByTestId('sc-error')).toHaveCount(0)
  expect(errors).toEqual([])
})
