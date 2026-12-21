// 28 K smoke: full HR builds a role on Roles and access (and copies a built-in one); a person given a view-only
// role reads employees, can't add a holiday or open compliance, and sees only their areas in the menu.
import { test, expect, apiAs, openMenu } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PASSWORD = `Rk-${TAG}-Strong-2026!`
const ROLE = `E2E28K Desk ${TAG}`
let admin, viewer, viewerCreds, viewerId, roleId

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
})

test.afterAll(async () => {
  if (viewerId) {
    await admin.put(`/api/employees/${viewerId}`, { data: { role: 'employee' } })
    await admin.put(`/api/employees/${viewerId}`, { data: { is_active: false } })
  }
  if (roleId) await admin.delete(`/api/hr-access-roles/${roleId}`)
})

test('full HR builds a role and copies a built-in one', async ({ page, loginAs }) => {
  await loginAs('admin', '/settings/roles')
  await expect(page.getByRole('heading', { name: 'Roles and access' })).toBeVisible()
  await page.getByTestId('role-new').click()
  await page.getByTestId('role-name').fill(ROLE)
  await page.getByTestId('lvl-employees-view').click()
  await page.getByTestId('lvl-leave-view').click()
  await expect(page.getByTestId('role-preview')).toContainText('Employees')
  await page.getByTestId('role-save').click()
  const row = page.getByTestId('roles-table').locator('tr', { hasText: ROLE })
  await expect(row).toContainText('Employees (view)')
  const list = await (await admin.get('/api/hr-access-roles')).json()
  roleId = list.find((r) => r.name === ROLE).id

  await page.getByTestId('role-copy').selectOption('t:payroll')
  await expect(page.getByTestId('role-name')).toHaveValue('Payroll officer copy')
  await expect(page.getByTestId('lvl-payroll-change')).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByTestId('lvl-helpdesk-none')).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByTestId('sw-approve')).toBeChecked()
})

test('a view-only person reads, is refused changes, and sees only their areas', async ({ page, loginAs }) => {
  viewerCreds = { email: `rk.viewer.${TAG}@company.com`, password: PASSWORD }
  const r = await admin.post('/api/employees', { data: { name: `Role Viewer ${TAG}`, email: viewerCreds.email, password: PASSWORD, role: 'admin', designation: 'HR desk' } })
  expect(r.ok(), await r.text()).toBeTruthy()
  viewerId = (await r.json()).id
  const g = await admin.put(`/api/employees/${viewerId}`, { data: { hr_role: `custom:${roleId}` } })
  expect(g.ok(), await g.text()).toBeTruthy()
  expect((await g.json()).hr_role_label).toBe(ROLE)

  viewer = await apiAs(viewerCreds)
  expect((await viewer.get('/api/employees')).status()).toBe(200)
  const h = await viewer.post('/api/holidays', { data: { date: '2031-12-25', name: `E2E ${TAG}` } })
  expect(h.status()).toBe(403)
  expect((await h.json()).detail).toContain(ROLE)
  expect((await viewer.get('/api/compliance/challans')).status()).toBe(403)
  const perms = await (await viewer.get('/api/auth/me')).json()
  expect(JSON.stringify(perms)).toContain('area.employees.view')

  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(viewerCreds, '/employees')
  const nav = await openMenu(page, { space: 'manage' })                       // every group open
  await expect(nav.getByRole('link', { name: 'Employees', exact: true })).toBeVisible()
  await expect(nav.getByRole('link', { name: 'Compliance', exact: true })).toHaveCount(0)
  await expect(nav.getByRole('link', { name: 'Income Tax', exact: true })).toHaveCount(0)
  await expect(nav.getByRole('link', { name: 'Roles and Access', exact: true })).toHaveCount(0)
  expect(errors).toEqual([])
})

test("K2: outside the role's areas they are an employee, in the pages and the API", async ({ page, loginAs }) => {
  const other = (await (await admin.get('/api/employees')).json()).find((e) => e.role === 'employee' && e.is_active)
  expect((await viewer.get(`/api/payroll/${other.id}`)).status()).toBe(403)
  const own = await viewer.get(`/api/leaves/history/${viewerId}`)
  expect(own.status()).toBe(200)
  expect((await viewer.put(`/api/employees/${other.id}`, { data: { designation: 'Changed' } })).status()).toBe(403)
  const me = await (await viewer.get('/api/auth/me')).json()
  expect(me.role).toBe('admin')
  expect(me.custom_as).toBe('employee')

  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs(viewerCreds, '/payroll')
  await expect(page.getByRole('heading').first()).toBeVisible()
  await expect(page.locator('#pay-employee')).toHaveCount(0)
  await page.goto('/dashboard')
  await expect(page.getByRole('heading').first()).toBeVisible()
  expect(errors).toEqual([])
})
