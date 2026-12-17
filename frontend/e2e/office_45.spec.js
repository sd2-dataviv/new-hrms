// 45: an office site punches with a button (no camera), HR marks an unpaid absence.
// A new office site and a new employee there are made for this file and retired afterwards.
import { test, expect, apiAs, apiLogin } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
let admin, site, worker, creds

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const s = await admin.post('/api/locations', { data: { name: `QA Office ${tag}`, timezone: 'Asia/Kolkata', punch_method: 'button' } })
  expect(s.status(), await s.text()).toBe(201)
  site = await s.json()
  creds = { email: `office.${tag}@company.com`, password: 'Welcome@123' }
  const w = await admin.post('/api/employees', { data: {
    name: `Office Staff ${tag}`, ...creds, role: 'employee', designation: 'Engineer', location_id: site.id } })
  expect(w.status(), await w.text()).toBe(201)
  worker = await w.json()
})

test.afterAll(async () => {
  if (worker && (await admin.delete(`/api/employees/${worker.id}`)).status() !== 204) {
    await admin.put(`/api/employees/${worker.id}`, { data: { is_active: false } })
  }
  if (site) await admin.put(`/api/locations/${site.id}`, { data: { is_active: false } })
  await admin.dispose()
})

async function openPunch(page) {
  const s = await apiLogin(creds)
  await page.addInitScript((s) => {
    localStorage.setItem('token', s.token)
    localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
  }, s)
  await page.goto('/punch')
  await expect(page.getByTestId('punch-state')).toBeVisible()
}

const button = (page, name) => page.getByRole('button', { name, exact: true })

test('an office site punches in and out with a button, no camera', async ({ page }) => {
  expect(site.punch_method).toBe('button')
  await openPunch(page)
  await expect(page.locator('video')).toHaveCount(0)
  await expect(page.getByText(/HR sees punches made away from the office network/)).toBeVisible()
  await button(page, 'Punch In').click()
  await expect(page.getByText(/^Punch in at \d\d:\d\d$/)).toBeVisible()
  await expect(page.getByTestId('punch-state')).toContainText('You are punched in since')
  await button(page, 'Punch Out').click()
  await expect(page.getByTestId('punch-state')).toHaveText('You are punched out')
  await expect(page.getByTestId('punch-timeline').getByRole('listitem')).toHaveCount(2)
})

test('a face site refuses the button punch; "both" shows the switch', async ({ page }) => {
  const u = await admin.put(`/api/locations/${site.id}`, { data: { punch_method: 'face' } })
  expect(u.status(), await u.text()).toBe(200)
  const me = await apiAs(creds)
  const r = await me.post('/api/face/punch', { data: { kind: 'in' } })
  expect(r.status()).toBe(403)
  await me.dispose()
  await admin.put(`/api/locations/${site.id}`, { data: { punch_method: 'both', office_ips: ['10.0.0.0/24'] } })
  await openPunch(page)
  await expect(page.getByTestId('punch-mode')).toBeVisible()
  await expect(page.locator('video')).toHaveCount(0)
  await page.getByTestId('punch-mode').getByRole('button', { name: 'Face' }).click()
  await expect(page.locator('video')).toHaveCount(1)
})

test('HR marks a day unpaid: an approved Unpaid Leave, the employee is told', async () => {
  const day = new Date(Date.now() - 86_400_000).toLocaleDateString('en-CA')
  const bad = await admin.post('/api/leaves/unpaid-absence', { data: { employee_id: worker.id, start_date: day, end_date: day, reason: '' } })
  expect(bad.status()).toBe(422)
  const r = await admin.post('/api/leaves/unpaid-absence', { data: {
    employee_id: worker.id, start_date: day, end_date: day, reason: 'Not at work, no leave applied' } })
  if (r.status() === 400 && /No working days/.test(await r.text())) return      // yesterday was a weekly off
  expect(r.status(), await r.text()).toBe(201)
  const leave = await r.json()
  expect([leave.status, leave.leave_type]).toEqual(['approved', 'unpaid'])
  const me = await apiAs(creds)
  const notes = await (await me.get('/api/notifications/me')).json()
  expect(JSON.stringify(notes)).toContain('Unpaid absence marked')
  const alice = await apiAs('alice')
  expect((await alice.post('/api/leaves/unpaid-absence', { data: {
    employee_id: worker.id, start_date: day, end_date: day, reason: 'nope nope' } })).status()).toBe(403)
  await alice.dispose(); await me.dispose()
})

test('on a phone: big Punch In / Out buttons, no camera, nothing wider than the screen @mobile', async ({ page }) => {
  await openPunch(page)
  await expect(page.locator('video')).toHaveCount(0)
  const inBtn = button(page, 'Punch In')
  await expect(inBtn).toBeInViewport()
  expect((await inBtn.boundingBox()).height).toBeGreaterThanOrEqual(44)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true)
  await inBtn.click()
  await expect(page.getByTestId('punch-state')).toContainText('You are punched in since')
  await button(page, 'Punch Out').click()
  await expect(page.getByTestId('punch-state')).toHaveText('You are punched out')
})
