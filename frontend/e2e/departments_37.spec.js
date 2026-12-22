// 37 B3: people join existing departments only, so HR adds them under Organisation → Departments
import { test, expect, apiAs } from './fixtures.js'

const TAG = Date.now().toString(36).slice(-5)
const NAME = `Paint Line ${TAG}`
let admin

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => { admin = await apiAs('admin') })

test.afterAll(async () => {
  const all = (await (await admin.get('/api/departments?include_inactive=true')).json()).departments
  for (const d of all.filter((x) => x.name.toLowerCase().includes(TAG) && x.is_active)) await admin.delete(`/api/departments/${d.id}`)
  await admin.dispose()
})

test('HR adds a department; the form checks the name', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation?tab=departments')
  await expect(page.getByRole('tab', { name: 'Departments' })).toHaveAttribute('aria-selected', 'true')
  await page.getByTestId('dept-add').click()
  const form = page.getByTestId('dept-form')
  const posts = []
  page.on('request', (r) => { if (r.method() === 'POST' && r.url().endsWith('/api/departments')) posts.push(r) })
  await page.getByTestId('dept-save').click()
  await expect(page.locator('#dept-name-error')).toHaveText('Name is required')
  await expect(page.getByTestId('dept-name')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.getByTestId('dept-name')).toBeFocused()
  await page.getByTestId('dept-name').fill('=SUM(A1)')
  await page.getByTestId('dept-save').click()
  await expect(page.locator('#dept-name-error')).toContainText("Can't start with")
  expect(posts).toHaveLength(0)
  await page.getByTestId('dept-name').fill(`  ${NAME}  `)
  await page.getByTestId('dept-code').fill(`P${TAG}`)
  await page.getByTestId('dept-save').click()
  await expect(page.getByText(`Department added: ${NAME}`)).toBeVisible()
  await expect(form).toHaveCount(0)
  await expect(page.getByTestId('dept-table')).toContainText(NAME)
})

test('the same name in another case is refused under the field', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation?tab=departments')
  await page.getByTestId('dept-add').click()
  await page.getByTestId('dept-name').fill(NAME.toUpperCase())
  await page.getByTestId('dept-save').click()
  await expect(page.locator('#dept-name-error')).toContainText('already exists')
  // unsaved changes: closing asks; dismissing keeps the form
  page.once('dialog', (d) => d.dismiss())
  await page.getByTestId('dept-cancel').click()
  await expect(page.getByTestId('dept-form')).toBeVisible()
  page.once('dialog', (d) => d.accept())
  await page.getByTestId('dept-cancel').click()
  await expect(page.getByTestId('dept-form')).toHaveCount(0)
})

test('a new person can join it; it is renamed, then switched off once empty', async ({ page, loginAs }) => {
  const r = await admin.post('/api/employees', { data: { name: `Dept Joiner ${TAG}`, email: `dept.joiner.${TAG}@company.com`,
    password: 'Welcome@123', role: 'employee', designation: 'Painter', department: NAME.toLowerCase() } })
  expect(r.status(), await r.text()).toBe(201)
  const person = await r.json()
  const dept = (await (await admin.get('/api/departments')).json()).departments.find((d) => d.name === NAME)
  await loginAs('admin', '/organisation?tab=departments')
  const row = page.getByTestId(`dept-row-${dept.id}`)
  await expect(row).toContainText('1')
  await page.getByTestId(`dept-edit-${dept.id}`).click()
  await page.getByTestId('dept-name').fill(`${NAME} A`)
  await page.getByTestId('dept-save').click()
  await expect(page.getByText(`Department saved: ${NAME} A`)).toBeVisible()
  // someone is still in it: switching off is refused with the reason
  await page.getByTestId(`dept-off-${dept.id}`).click()
  await expect(page.getByTestId('confirm-dialog')).toContainText(`Switch off ${NAME} A?`)
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText(/still in this department/)).toBeVisible()
  if ((await admin.delete(`/api/employees/${person.id}`)).status() !== 204) await admin.put(`/api/employees/${person.id}`, { data: { is_active: false } })
  await page.reload()
  await page.getByTestId(`dept-off-${dept.id}`).click()
  await page.getByTestId('confirm-dialog-ok').click()
  await expect(page.getByText(`Switched off: ${NAME} A`)).toBeVisible()
  await expect(page.getByTestId(`dept-row-${dept.id}`)).toHaveCount(0)
  await page.getByTestId('dept-show-off').check()
  await expect(page.getByTestId(`dept-row-${dept.id}`)).toContainText('Switched Off')
})

test('at phone width the tab has no sideways scroll', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await loginAs('admin', '/organisation?tab=departments')
  await expect(page.getByTestId('departments-admin')).toBeVisible()
  await page.getByTestId('dept-add').click()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
})
