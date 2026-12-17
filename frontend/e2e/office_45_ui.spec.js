// 45 screens: a company's own Admin edits it, a fixed-pay month, Mark Unpaid, site punch settings, the tax note.
// A company "QA Office Co …" with its own site, an employee and a scoped Admin are made here and retired after.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const CO = `QA Office Co ${tag}`
const SITE = `QA Office Site ${tag}`
const iso = (d) => d.toLocaleDateString('en-CA')
const today = new Date()
const firstOfMonth = iso(new Date(today.getFullYear(), today.getMonth(), 1))
const yesterday = iso(new Date(Date.now() - 86_400_000))
let admin, ent, site, staff, staffCreds, hr, hrCreds

test.describe.configure({ mode: 'serial' })

async function signIn(page, creds, path) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token)
    localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto(path)
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  let r = await admin.post('/api/org/entities', { data: { name: CO, country: 'IN', weekend_days: [6], pay_mode: 'fixed', go_live: firstOfMonth } })
  expect(r.status(), await r.text()).toBe(201)
  ent = await r.json()
  r = await admin.post('/api/locations', { data: { name: SITE, timezone: 'Asia/Kolkata', entity_id: ent.id, punch_method: 'button' } })
  expect(r.status(), await r.text()).toBe(201)
  site = await r.json()
  staffCreds = { email: `qa.staff.${tag}@company.com`, password: 'Welcome@123' }
  r = await admin.post('/api/employees', { data: { name: `Qa Staff ${tag}`, ...staffCreds, role: 'employee', designation: 'Engineer',
    location_id: site.id, join_date: '2026-04-01', monthly_salary: 30000 } })
  expect(r.status(), await r.text()).toBe(201)
  staff = await r.json()
  hrCreds = { email: `qa.hr.${tag}@company.com`, password: 'Welcome@123' }
  r = await admin.post('/api/employees', { data: { name: `Qa Hr ${tag}`, ...hrCreds, role: 'admin', designation: 'HR', location_id: site.id } })
  expect(r.status(), await r.text()).toBe(201)
  hr = await r.json()
  r = await admin.put(`/api/org/hr-access/${hr.id}`, { data: { scopes: [{ entity_id: ent.id }] } })
  expect(r.status(), await r.text()).toBe(200)
})

test.afterAll(async () => {
  for (const p of [staff, hr]) {
    if (p && (await admin.delete(`/api/employees/${p.id}`)).status() !== 204) await admin.put(`/api/employees/${p.id}`, { data: { is_active: false } })
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  if (ent) await admin.put(`/api/org/entities/${ent.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('a fixed-pay month pays in full without punches; days before go-live are paid', async () => {
  const r = await admin.post(`/api/payroll/compute/${staff.id}/10/2026`)
  expect(r.status(), await r.text()).toBeLessThan(300)
  const rec = await r.json()
  const x = rec.record || rec
  expect([x.paid_days, x.lop_days]).toEqual([31, 0])
  const st = await (await admin.get('/api/attendance/daily-punches', { params: { date: yesterday, q: staff.name, page: 1 } })).json()
  const row = st.punches.find((p) => p.employee_id === staff.id)
  expect(['no_punch', 'weekend', 'holiday', 'before_go_live']).toContain(row.status)
})

test("the company's own Admin edits weekend and salary settings, not the name", async ({ page }) => {
  await signIn(page, hrCreds, '/organisation')
  await page.getByRole('button', { name: `Edit ${CO}` }).click()
  const modal = page.getByTestId('entity-modal')
  await expect(modal.locator('#en-name')).toBeDisabled()
  await expect(modal.locator('#en-currency')).toBeDisabled()
  await modal.getByRole('group', { name: 'Weekend days' }).getByRole('button', { name: 'Sat' }).click()
  await modal.getByTestId('en-pay-attendance').check()
  await modal.getByRole('button', { name: /^Save/ }).click()
  await expect(page.getByText(/saved/i).first()).toBeVisible()
  const e = (await (await admin.get('/api/org/entities')).json()).find((x) => x.id === ent.id)
  expect(e.weekend_days.sort()).toEqual([5, 6])
  expect(e.pay_mode).toBe('attendance')
  await admin.put(`/api/org/entities/${ent.id}`, { data: { pay_mode: 'fixed', weekend_days: [6] } })
})

test('HR marks a No Punch day unpaid from the Attendance day list', async ({ page }) => {
  const st = await (await admin.get('/api/attendance/daily-punches', { params: { date: yesterday, q: staff.name, page: 1 } })).json()
  test.skip(st.punches.find((p) => p.employee_id === staff.id)?.status !== 'no_punch', 'yesterday was not a working day')
  await signIn(page, 'admin', `/attendance?date=${yesterday}`)
  await page.getByTestId('att-search').fill(staff.name)
  await page.getByTestId(`unpaid-${staff.id}`).first().click()
  const m = page.getByTestId('unpaid-modal')
  await m.getByTestId('ua-save').click()
  await expect(m.getByText('Write why (the employee sees it)')).toBeVisible()
  await m.getByTestId('ua-reason').fill('Not at work, no leave applied')
  await m.getByTestId('ua-save').click()
  await expect(page.getByText(/Marked unpaid: 1 day\(s\)/)).toBeVisible()
  await expect(m).toHaveCount(0)
  const after = await (await admin.get('/api/attendance/daily-punches', { params: { date: yesterday, q: staff.name, page: 1 } })).json()
  expect(after.punches.find((p) => p.employee_id === staff.id).status).toBe('unpaid_leave')
})

test('HR sets how a site punches and its office network', async ({ page }) => {
  await signIn(page, 'admin', '/attendance')
  await page.getByRole('button', { name: 'Locations' }).click()
  await page.getByRole('button', { name: `Geofence for ${SITE}` }).click()
  await expect(page.getByTestId('gf-method')).toHaveValue('button')
  await page.getByTestId('gf-method').selectOption('both')
  await page.getByTestId('gf-ips').fill('999.1.1.1/99x')
  await page.getByRole('button', { name: 'Save Geofence' }).click()
  await expect(page.locator('#gf-ips-error')).toContainText('not an IP address')
  await page.getByTestId('gf-ips').fill('49.207.1.10\n10.0.0.0/24')
  await page.getByRole('button', { name: 'Save Geofence' }).click()
  await expect(page.getByText('Geofence saved')).toBeVisible()
  await expect(page.getByTestId(`loc-punch-${site.id}`)).toHaveText('Punch: Button or Face')
  const l = (await (await admin.get('/api/locations')).json()).find((x) => x.id === site.id)
  expect([l.punch_method, l.office_ips]).toEqual(['both', ['49.207.1.10', '10.0.0.0/24']])
})

test("the employee's tax page names the earlier pay not entered", async ({ page }) => {
  test.skip(today.getMonth() === 3, 'go-live in April: no earlier month')
  await signIn(page, staffCreds, '/tax')
  await expect(page.getByTestId('tax-earlier-missing')).toBeVisible()
  await expect(page.getByTestId('tax-earlier-missing')).toContainText('not entered yet')
})
