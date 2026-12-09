// Roadmap 41 migration batch: a save from an older copy (another tab saved first) is refused with 412 and the
// screen says so and reloads; two tabs asking at the same moment get one row and a friendly 409, never a 500.
import { test, expect, apiAs } from './fixtures.js'

const sfx = () => Date.now().toString(36).slice(-5) + Math.random().toString(36).slice(2, 4)
const OLD = '"2020-01-01T00:00:00"'
let admin

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
})

async function expectVersioned(path, row, change) {
  expect(row.version, `${path} returns its version`).toBeTruthy()
  const stale = await admin.put(path, { data: change, headers: { 'If-Match': OLD } })
  expect(stale.status(), await stale.text()).toBe(412)
  const body = await stale.json()
  expect(body.code).toBe('edit_conflict')
  expect(body.detail).toMatch(/changed by someone else/)
  const ok = await admin.put(path, { data: change, headers: { 'If-Match': `"${row.version}"` } })
  expect(ok.status(), await ok.text()).toBe(200)
  const next = await ok.json()
  expect(next.version).toBeTruthy()
  expect(next.version).not.toBe(row.version)
  const again = await admin.put(path, { data: change, headers: { 'If-Match': `"${row.version}"` } })
  expect(again.status()).toBe(412)                                    // the old copy is old now
  expect((await admin.put(path, { data: change })).status()).toBe(200)   // no If-Match: as before
}

test('departments, contractors, shifts and divisions carry a version; an old copy gets 412', async () => {
  const d = await admin.post('/api/departments', { data: { name: `Versions ${sfx()}` } })
  expect(d.status(), await d.text()).toBe(201)
  const dept = await d.json()
  await expectVersioned(`/api/departments/${dept.id}`, dept, { description: `Changed ${sfx()}` })

  const a = await admin.post('/api/agencies', { data: { name: `Versions Contractor ${sfx()}` } })
  expect(a.status(), await a.text()).toBe(201)
  const agency = await a.json()
  await expectVersioned(`/api/agencies/${agency.id}`, agency, { notes: `Note ${sfx()}` })

  const ents = await (await admin.get('/api/org/entities')).json()
  const ent = ents.find((e) => e.is_default) || ents[0]
  const div = await admin.post(`/api/org/entities/${ent.id}/divisions`, { data: { name: `Versions Div ${sfx()}` } })
  expect(div.status(), await div.text()).toBe(201)
  const division = await div.json()
  await expectVersioned(`/api/org/divisions/${division.id}`, division, { code: sfx().slice(0, 6).toUpperCase() })
  await admin.put(`/api/org/divisions/${division.id}`, { data: { is_active: false } })

  const shifts = await (await admin.get('/api/shifts')).json()
  const list = Array.isArray(shifts) ? shifts : shifts.shifts || shifts.items || []
  expect(list.length).toBeGreaterThan(0)
  expect(list[0].version).toBeTruthy()
})

test('two tabs: a department saved in one tab can\'t be overwritten from the other', async ({ page, loginAs }) => {
  const d = await admin.post('/api/departments', { data: { name: `Two Tabs ${sfx()}` } })
  expect(d.status()).toBe(201)
  const dept = await d.json()
  await loginAs('admin', '/organisation?tab=departments')
  await page.getByTestId(`dept-edit-${dept.id}`).click()
  await expect(page.getByTestId('dept-form')).toBeVisible()
  const other = await admin.put(`/api/departments/${dept.id}`, { data: { description: 'Saved in the other tab' } })
  expect(other.status()).toBe(200)
  await page.getByTestId('dept-description').fill('Saved in this tab')
  await page.getByTestId('dept-save').click()
  await expect(page.getByTestId('dept-form-error')).toContainText('changed by someone else')
  const now = (await (await admin.get('/api/departments?include_inactive=true')).json())
  const rows = Array.isArray(now) ? now : now.departments
  expect(rows.find((x) => x.id === dept.id).description).toBe('Saved in the other tab')
})

test('two tabs: a contractor saved in one tab can\'t be overwritten from the other', async ({ page, loginAs }) => {
  const name = `Two Tabs Contractor ${sfx()}`
  const a = await admin.post('/api/agencies', { data: { name } })
  expect(a.status()).toBe(201)
  const agency = await a.json()
  await loginAs('admin', '/agencies')
  await page.getByRole('button', { name: `Edit ${name}` }).click()
  await expect(page.getByTestId('agency-modal')).toBeVisible()
  expect((await admin.put(`/api/agencies/${agency.id}`, { data: { notes: 'Other tab' } })).status()).toBe(200)
  await page.locator('#ag-notes').fill('This tab')
  await page.getByTestId('agency-modal').locator('button[type="submit"]').click()
  await expect(page.getByTestId('agency-error')).toContainText('changed by someone else')
  const rows = await (await admin.get('/api/agencies')).json()
  expect((Array.isArray(rows) ? rows : rows.agencies).find((x) => x.id === agency.id).notes).toBe('Other tab')
  await admin.put(`/api/agencies/${agency.id}`, { data: { is_active: false } })
})

test('two requests at the same moment: one waiting profile change and one resignation, the other is a 409', async () => {
  const creds = { email: `v41.${sfx()}@company.com`, password: 'Welcome@123' }
  const made = await admin.post('/api/employees', { data: { name: `Versions Worker ${sfx()}`, ...creds, role: 'employee', designation: 'Fitter' } })
  expect(made.ok(), await made.text()).toBeTruthy()
  const worker = await apiAs(creds)
  try {
    const ask = () => worker.post('/api/profile/requests', { multipart: {
      group: 'address', values: JSON.stringify({ line: '7 Station Road', city: 'Pune', state: 'MH', pin: '411001' }) } })
    const asks = await Promise.all([ask(), ask(), ask()])
    const codes = asks.map((r) => r.status()).sort()
    expect(codes.filter((c) => c === 201)).toHaveLength(1)
    expect(codes.filter((c) => c === 409)).toHaveLength(2)
    const no = asks.find((r) => r.status() === 409)
    expect((await no.json()).detail).toMatch(/already waiting for HR/)

    const resign = () => worker.post('/api/exits/resign', { data: { reason: 'Moving to my home town' } })
    const res = await Promise.all([resign(), resign(), resign()])
    const rc = res.map((r) => r.status())
    expect(rc.filter((c) => c === 201)).toHaveLength(1)
    expect(rc.filter((c) => c === 409)).toHaveLength(2)
    expect(rc.some((c) => c >= 500)).toBeFalsy()
    const exit = await res.find((r) => r.status() === 201).json()
    await worker.post(`/api/exits/${exit.id}/withdraw`, { data: { note: 'Test over' } })
  } finally {
    await admin.put(`/api/employees/${worker.user.id}`, { data: { is_active: false } })
  }
})
