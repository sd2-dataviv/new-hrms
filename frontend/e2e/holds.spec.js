// Roadmap 26 F: HR holds a worker's salary from next month, sees it on hold, then removes it.
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, worker

const nextMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() + 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, `Press ${TAG}`)
  const r = await admin.post('/api/employees', { data: {
    name: `Hold Worker ${TAG}`, email: `hold.worker.${TAG}@company.com`, password: 'Welcome@123', role: 'employee',
    designation: 'Operator', department: `Press ${TAG}`, monthly_salary: 20000,
  } })
  expect(r.ok(), await r.text()).toBeTruthy()
  worker = await r.json()
})

test.afterAll(async () => {
  if (worker?.id) {
    const list = await (await admin.get('/api/payroll/holds?active=false')).json()
    for (const h of Array.isArray(list) ? list.filter((x) => x.employee_id === worker.id && !x.released_at) : []) {
      await admin.delete(`/api/payroll/holds/${h.id}`)
    }
    await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

test('HR holds a salary from next month, then removes it', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=holds')
  const box = page.getByTestId('salary-holds')
  const form = box.getByTestId('hold-form')
  await expect(form.getByLabel('Hold payment')).toBeChecked()
  await form.locator('#hold-employee').selectOption(String(worker.id))
  await form.locator('#hold-from').fill(nextMonth())
  await form.locator('#hold-reason').fill(`Bank details being checked ${TAG}`)
  await form.getByRole('button', { name: 'Hold payment' }).click()

  const row = box.getByTestId('holds-table').locator('tr', { hasText: worker.name })
  await expect(row).toBeVisible()
  await expect(row).toContainText('Hold')
  await expect(row).toContainText(`Bank details being checked ${TAG}`)
  await expect(row).toContainText('from ')

  await row.getByRole('button', { name: `Remove the hold for ${worker.name}` }).click()
  await box.getByRole('button', { name: 'Yes, remove' }).click()
  await expect(page.getByText(`Removed the hold for ${worker.name}`)).toBeVisible()
  await expect(box.locator('tr', { hasText: worker.name })).toHaveCount(0)
})
