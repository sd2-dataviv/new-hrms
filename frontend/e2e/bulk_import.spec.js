// Phase 8 A: bulk registration. HR checks a file (errors by row), imports the good
// rows, downloads the one-time login sheet; a new worker signs in with their
// employee code and must set their own password first.
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'
import { readXlsx } from './xlsx.js'

const TAG = Math.random().toString(36).slice(2, 6).toUpperCase()
const CODE1 = `P${TAG}1`, CODE2 = `P${TAG}2`
let admin
let logins = {}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, 'Fabrication')                 // a fresh company may not have it
})

test.afterAll(async () => {
  const all = await (await admin.get('/api/employees')).json()
  for (const e of all.filter((x) => (x.employee_code || '').startsWith(`P${TAG}`))) {
    await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
  }
  await admin.dispose()
})

const csv = [
  'employee_code,name,email,designation,department,monthly_salary',
  `${CODE1},Ramesh ${TAG},,Welder,Fabrication,17000`,
  `${CODE2},Meena ${TAG},meena.${TAG.toLowerCase()}@factory.com,Supervisor,Fabrication,28000`,
  `P${TAG}3,Wrong ${TAG},not-an-email,,,abc`,
].join('\n')

test('HR checks a file, imports the good rows and takes the login sheet once', async ({ page, loginAs }) => {
  await loginAs('admin', '/employees')
  await page.getByRole('button', { name: 'Bulk import' }).click()
  await expect(page).toHaveURL(/\/employees\/import/)
  await expect(page.getByRole('heading', { name: 'Bulk import' }).first()).toBeVisible()

  const tpl = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download template for Employees' }).click()
  expect((await tpl).suggestedFilename()).toBe('Import_employees.xlsx')

  await page.locator('#import-file-employees').setInputFiles({ name: 'people.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) })
  await page.getByRole('button', { name: 'Check file' }).click()
  await expect(page.getByTestId('import-summary')).toBeVisible()
  const errors = page.getByTestId('import-errors')
  await expect(errors).toContainText('Email')
  await expect(errors).toContainText('Monthly salary')
  await expect(page.getByTestId('import-preview')).toContainText(`Ramesh ${TAG}`)

  await page.getByTestId('import-run').click()
  const result = page.getByTestId('import-result')
  await expect(result).toBeVisible()
  await expect(page.getByTestId('import-created')).toContainText('2')
  await expect(page.getByTestId('import-skipped')).toContainText('1')

  const card = page.getByTestId('credentials-card')
  await expect(card).toContainText('only once')
  const sheet = page.waitForEvent('download')
  await card.getByRole('button', { name: 'Download login sheet' }).click()
  const file = await sheet
  const rows = readXlsx(await file.path())
  for (const r of rows.slice(3)) if (r && r[0]) logins[r[0]] = { login: r[2], password: r[3] }
  expect(logins[CODE1].login).toBe(CODE1)
  expect(logins[CODE2].login).toBe(`meena.${TAG.toLowerCase()}@factory.com`)
  await expect(card.getByRole('button', { name: 'Download login sheet' })).toHaveCount(0)

  // The list shows the code and never the internal id
  await page.goto('/employees')
  await page.getByPlaceholder('Search by name, email, code or department...').fill(CODE1)
  const all = await (await admin.get('/api/employees')).json()
  const ramesh = all.find((e) => e.employee_code === CODE1)
  await expect(page.getByTestId(`emp-code-${ramesh.id}`)).toContainText(CODE1)
  await expect(page.getByTestId(`emp-no-email-${ramesh.id}`)).toBeVisible()
  await expect(page.getByText('no-email.hrms.internal')).toHaveCount(0)
})

test('a worker signs in with the employee code and sets their own password first', async ({ page }) => {
  await page.goto('/login')
  await page.locator('#email').fill(CODE1.toLowerCase())
  await page.locator('#password').fill(logins[CODE1].password)
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  const panel = page.getByTestId('force-password-change')
  await expect(panel).toBeVisible()
  await expect(panel).toContainText('Set Your Own Password')
  await panel.locator('#cp-current').fill(logins[CODE1].password)
  await panel.locator('#cp-new').fill(`Own!${TAG}pass99`)
  await panel.locator('#cp-confirm').fill(`Own!${TAG}pass99`)
  await panel.getByRole('button', { name: 'Set password' }).click()
  await expect(page.getByText('Password changed. You can continue.')).toBeVisible()
  await expect(panel).toHaveCount(0)
  const s = await apiAs({ email: CODE1, password: `Own!${TAG}pass99` })
  expect((await (await s.get('/api/auth/me')).json()).must_change_password).toBe(false)
  await s.dispose()
})

test('an employee cannot open bulk import', async ({ page, loginAs }) => {
  await loginAs('alice', '/employees/import')
  await expect(page).not.toHaveURL(/\/employees\/import/)
})
