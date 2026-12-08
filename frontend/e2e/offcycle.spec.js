// Roadmap 26 E: HR makes an off-cycle bonus run, adds a worker, computes it, then deletes the draft.
import { test, expect, apiAs, ensureDepartment } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const LABEL = `E2E bonus ${TAG}`
let admin, worker

const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  await ensureDepartment(admin, `Press ${TAG}`)
  const r = await admin.post('/api/employees', { data: {
    name: `Offcycle Worker ${TAG}`, email: `offcycle.worker.${TAG}@company.com`, password: 'Welcome@123', role: 'employee',
    designation: 'Operator', department: `Press ${TAG}`, monthly_salary: 20000,
  } })
  expect(r.ok(), await r.text()).toBeTruthy()
  worker = await r.json()
})

test.afterAll(async () => {
  const runs = await (await admin.get('/api/payroll/off-cycle')).json()
  for (const x of Array.isArray(runs) ? runs.filter((x) => x.label === LABEL && x.status === 'draft') : []) {
    await admin.delete(`/api/payroll/off-cycle/${x.id}`)
  }
  if (worker?.id) await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('HR makes a bonus run, computes it, then deletes the draft', async ({ page, loginAs }) => {
  await loginAs('admin', '/payroll?tab=offcycle')
  const box = page.getByTestId('offcycle')
  await box.getByRole('button', { name: 'New off-cycle run' }).click()
  const form = box.getByTestId('offcycle-form')
  await expect(form.locator('#oc-kind-bonus')).toBeChecked()
  await form.locator('#oc-label').fill(LABEL)
  await form.locator('#oc-pay-date').fill(today())
  await form.getByRole('button', { name: 'Create run' }).click()

  const run = box.getByTestId('offcycle-run')
  await expect(run.getByTestId('offcycle-run-label')).toHaveText(LABEL)
  await expect(run.getByTestId('offcycle-status').first()).toHaveText('Draft')

  const add = run.getByTestId('offcycle-add')
  await add.locator('#oc-search').fill(worker.name)
  await add.getByRole('checkbox', { name: worker.name }).check()
  await add.locator('#oc-value').fill('1000')
  await add.getByTestId('offcycle-add-submit').click()

  const line = run.getByTestId(`offcycle-line-${worker.id}`)
  await expect(line).toContainText(worker.name)
  await expect(line).toContainText('1,000.00')

  await run.getByTestId('offcycle-compute').click()
  await expect(page.getByText('Computed')).toBeVisible()
  await expect(line.getByTestId('offcycle-line-net')).toHaveText(/\d/)
  await expect(run.getByTestId('offcycle-totals')).toBeVisible()

  await run.getByTestId('offcycle-delete').click()
  await run.getByRole('button', { name: 'Yes, delete' }).click()
  await expect(page.getByText(`Deleted ${LABEL}`)).toBeVisible()
  await expect(box.getByTestId('offcycle-run')).toHaveCount(0)
  await expect(box.locator('tr', { hasText: LABEL })).toHaveCount(0)
})
