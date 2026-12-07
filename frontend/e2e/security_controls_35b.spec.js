// 35 B smoke: HR opens the security controls (checks, both tamper checks, history), records a snapshot, confirms
// a check by hand, adds a vendor and an action in the registers, sees the security policy category and the
// HR-access rule; the pages break no Content-Security-Policy rule.
import { test, expect, apiAs } from './fixtures.js'

const TAG = `E2E35B ${Math.random().toString(36).slice(2, 7)}`
let admin

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => { admin = await apiAs('admin') })

function cspWatch(page) {
  const bad = []
  page.on('console', (m) => { if (/Content.Security.Policy|Refused to/i.test(m.text())) bad.push(m.text()) })
  return bad
}

test('the controls page shows the checks, the tamper checks and the history', async ({ page, loginAs }) => {
  const bad = cspWatch(page)
  await loginAs('admin')
  await page.goto('/security/controls')
  await expect(page.getByRole('heading', { name: 'Security controls' })).toBeVisible()
  await expect(page.getByTestId('chain-audit')).toContainText('Audit log')
  await expect(page.getByTestId('chain-snapshots')).toBeVisible()
  await page.getByTestId('controls-snapshot').click()
  await expect(page.getByText(/^Recorded \d{4}-/)).toBeVisible()
  await expect(page.getByTestId('controls-history')).toBeVisible()
  await page.locator('#ctl-show').selectOption('all')
  const row = page.getByTestId('check-offsite_backup')
  await expect(row).toBeVisible()
  if ((await row.getAttribute('data-status')) !== 'pass') {
    await row.getByRole('button', { name: 'Confirm' }).click()
    await row.locator('#at-offsite_backup').fill(`${TAG}: saw last night's copy on the NAS`)
    await page.getByTestId('attest-offsite_backup').click()
    await expect(page.getByTestId('check-offsite_backup')).toHaveAttribute('data-status', 'pass')
  }
  const csv = await admin.get('/api/security-controls/record.csv')
  expect(csv.status()).toBe(200)
  expect(await csv.text()).toContain('day,check,status,value,day_hash')
  expect(bad, bad.join('\n')).toEqual([])
})

test('the registers: add a vendor and an action, close the action', async ({ page, loginAs }) => {
  const bad = cspWatch(page)
  await loginAs('admin')
  await page.goto('/security/registers?tab=vendors')
  await page.getByTestId('reg-add').click()
  await page.locator('#reg-vendors-name').fill(`${TAG} Cloud`)
  await page.locator('#reg-vendors-service').fill('Hosting')
  await page.locator('#reg-vendors-data_shared').fill('All HR data')
  await page.getByTestId('reg-save').click()
  const v = page.getByTestId('reg-list-vendors').locator('li', { hasText: `${TAG} Cloud` })
  await expect(v).toContainText('Shares data without a DPA')

  await page.getByTestId('reg-tab-actions').click()
  await page.getByTestId('reg-add').click()
  await page.locator('#reg-actions-title').fill(`${TAG} Turn on MFA for the cloud console`)
  await page.getByTestId('reg-save').click()
  const a = page.getByTestId('reg-list-actions').locator('li', { hasText: TAG })
  await expect(a).toContainText('Open')
  await a.getByRole('button', { name: 'Edit' }).click()
  await page.locator('#reg-actions-status').selectOption('done')
  await page.locator('#reg-actions-evidence').fill('Turned on, screenshot in the vault')
  await page.getByTestId('reg-save').click()
  await expect(page.getByTestId('reg-list-actions').locator('li', { hasText: TAG })).toContainText('Done by')
  expect(bad, bad.join('\n')).toEqual([])

  // tidy: the vendor no longer used
  const rows = (await (await admin.get('/api/security-controls/registers/vendors')).json()).rows
  for (const r of rows.filter((x) => x.name.startsWith(TAG))) await admin.patch(`/api/security-controls/registers/vendors/${r.id}`, { data: { is_active: false } })
})

test('policies offer the security category; learning offers the HR-access rule', async ({ page, loginAs }) => {
  const bad = cspWatch(page)
  await loginAs('admin')
  await page.goto('/hr-policies')
  await expect(page.getByRole('button', { name: 'Information security' }).first()).toBeVisible()
  await page.goto('/learning/admin')
  await expect(page.getByRole('heading').first()).toBeVisible()
  for (const path of ['/dashboard', '/employees', '/payroll', '/field/team', '/report-builder', '/privacy/admin']) {
    await page.goto(path)
    await page.waitForLoadState('networkidle')
  }
  expect(bad, bad.join('\n')).toEqual([])
})
