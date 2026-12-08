// Roadmap 26 G: Monthly inputs: HR downloads the month's sheet, then adds a bonus for one person on screen.
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, worker

const lastMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return { year: d.getFullYear(), month: d.getMonth() + 1 } }

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, `Press ${TAG}`)
  const r = await admin.post('/api/employees', { data: {
    name: `Inputs Worker ${TAG}`, email: `inputs.worker.${TAG}@company.com`, password: 'Welcome@123', role: 'employee',
    designation: 'Operator', department: `Press ${TAG}`, monthly_salary: 20000,
  } })
  expect(r.ok(), await r.text()).toBeTruthy()
  worker = await r.json()
})

test.afterAll(async () => {
  if (worker?.id) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('HR downloads the sheet and adds a bonus on the One employee tab', async ({ page, loginAs }) => {
  const { year, month } = lastMonth()
  await loginAs('admin', '/payroll?tab=inputs')
  const box = page.getByTestId('monthly-inputs')
  await expect(box.locator('#inp-month')).toHaveValue(String(month))
  await expect(box.locator('#inp-year')).toHaveValue(String(year))

  const download = page.waitForEvent('download')
  await box.getByRole('button', { name: 'Download sheet' }).click()
  expect((await download).suggestedFilename()).toBe(`Monthly_inputs_${year}_${String(month).padStart(2, '0')}.xlsx`)

  await page.getByRole('tab', { name: 'One employee' }).click()
  await page.locator('#pay-employee').selectOption(String(worker.id))
  await page.locator('#pay-month').selectOption(String(month))
  await page.locator('#pay-year').fill(String(year))
  const inputs = page.getByTestId('person-inputs')
  await expect(inputs).toContainText(`Inputs Worker ${TAG}`)
  await inputs.locator('#pi-kind').selectOption('e:bonus')
  await inputs.locator('#pi-amount').fill('500')
  await inputs.getByRole('button', { name: 'Add' }).click()
  const earnings = inputs.getByTestId('person-inputs-earnings')
  await expect(earnings).toContainText('Bonus')
  await expect(earnings).toContainText('500')
  await expect(inputs.getByTestId('person-inputs-again')).toContainText('Compute again to see it on the payslip')
})
