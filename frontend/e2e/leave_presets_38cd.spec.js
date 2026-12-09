// 38 C+D: HR adds the UAE maternity preset, an employee asks for it with a delivery date (calendar days, 45/15 pay
// split), the gender warning goes to HR who approves with a reason, Hajj is refused the second time, and a type
// hidden from the team shows "On Leave" to a colleague on the Team Calendar.
import { test, expect, apiAs } from './fixtures.js'

const tag = Math.random().toString(36).slice(2, 7)
const TAG = `LP ${tag}`
const PW = 'Welcome@123'
const HIDDEN = `medical_${tag}`
const creds = (who) => ({ email: `lp.${who}.${tag}@company.com`, password: PW })
let admin, uae, ksa, uaeSite, ksaSite, boss, mariam, omar, nadia, carol, haji
let maternity, hajj, omarLeave
const people = []

test.describe.configure({ mode: 'serial' })

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const plus = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x }
const nextMonday = (weeks = 0) => {
  const d = new Date(); d.setDate(d.getDate() + 1)
  while (d.getDay() !== 1) d.setDate(d.getDate() + 1)
  return plus(d, 7 * weeks)
}
async function expectFieldError(page, id, text) {
  await expect(page.locator(`#${id}`)).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator(`#${id}-error`)).toContainText(text)
}
async function addEntity(name, country) {
  const r = await admin.post('/api/org/entities', { data: { name, country } })
  expect(r.status(), await r.text()).toBeLessThan(300)
  const e = (await (await admin.get('/api/org/entities')).json()).find((x) => x.name === name)
  const site = await (await admin.post('/api/locations', { data: { name: `${name} site`, timezone: e.timezone, entity_id: e.id } })).json()
  return [e, site]
}
async function addPerson(who, { gender, ...extra } = {}) {
  const r = await admin.post('/api/employees', { data: { name: `${who} ${tag}`, ...creds(who.toLowerCase()), role: 'employee',
    designation: 'Operator', ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  const e = await r.json()
  people.push(e)
  if (gender) {                                   // HR sets it on the profile (28 J)
    const u = await admin.put(`/api/employees/${e.id}`, { data: { gender } })
    expect(u.ok(), await u.text()).toBeTruthy()
  }
  return e
}
async function presetCode(key, entityId) {
  const all = await (await admin.get('/api/leaves/types/presets')).json()
  return all.presets.find((p) => p.key === key).added.find((a) => a.entity_id === entityId && a.active)?.code
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  ;[uae, uaeSite] = await addEntity(`${TAG} Dubai`, 'AE')
  ;[ksa, ksaSite] = await addEntity(`${TAG} Riyadh`, 'SA')
  boss = await addPerson('Boss', { role: 'manager', designation: 'Supervisor', location_id: uaeSite.id })
  const team = { reporting_manager_id: boss.id, location_id: uaeSite.id, join_date: '2022-01-03' }
  mariam = await addPerson('Mariam', { ...team, gender: 'female' })
  omar = await addPerson('Omar', { ...team, gender: 'male' })
  nadia = await addPerson('Nadia', { ...team, gender: 'female' })
  carol = await addPerson('Carol', { ...team, gender: 'female' })
  haji = await addPerson('Haji', { location_id: ksaSite.id, join_date: '2020-01-01', gender: 'male' })
  const r = await admin.post(`/api/leaves/types/presets/hajj_sa`, { data: { entity_id: ksa.id } })
  expect(r.status(), await r.text()).toBe(201)
  hajj = (await r.json()).code
  const h = await admin.post('/api/leaves/types', { data: { code: HIDDEN, names: { en: `Medical Leave ${tag}` }, kind: 'yearly',
    days: 10, entity_id: uae.id, hide_from_team: true } })
  expect(h.status(), await h.text()).toBe(201)
})

test.afterAll(async () => {
  for (const code of [maternity, hajj, HIDDEN].filter(Boolean)) await admin.delete(`/api/leaves/types/${code}`)
  for (const e of people.reverse()) {
    if ((await admin.delete(`/api/employees/${e.id}`)).status() !== 204) await admin.put(`/api/employees/${e.id}`, { data: { is_active: false } })
  }
  for (const e of [uae, ksa].filter(Boolean)) await admin.put(`/api/org/entities/${e.id}`, { data: { is_active: false } })
  await admin.dispose()
})

test('HR adds the UAE maternity preset for the Dubai company in one click', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves?tab=types')
  await page.getByTestId('lt-presets-toggle').click()
  const panel = page.getByTestId('lt-presets')
  await expect(panel).toContainText('Statutory Presets')
  await page.locator('#lt-presets-entity').selectOption({ label: `${TAG} Dubai` })
  await expect(page.getByTestId('lt-presets-IN')).toHaveCount(0)
  await expect(page.getByTestId('lt-presets-SA')).toHaveCount(0)
  const card = page.getByTestId('lt-preset-maternity_ae')
  await expect(card).toContainText('Maternity Leave')
  await expect(card).toContainText('45 days at full pay')
  await expect(card).toContainText('then half pay')
  await expect(page.getByTestId('lt-preset-advisor-maternity_ae')).toContainText('Confirm With Your Advisor')
  await page.getByTestId('lt-preset-add-maternity_ae').click()
  await expect(page.getByText('Maternity Leave added: confirm the rules with your advisor')).toBeVisible()
  await expect(page.getByTestId('lt-preset-added-maternity_ae')).toBeVisible()

  maternity = await presetCode('maternity_ae', uae.id)
  expect(maternity).toBeTruthy()
  const row = page.getByTestId(`lt-row-${maternity}`)
  for (const text of ['Maternity Leave', 'Confirm With Your Advisor', `${TAG} Dubai`]) await expect(row).toContainText(text)

  // the form says it came from a preset and shows the rules HR can change
  await page.getByTestId(`lt-row-${maternity}`).getByTestId(`lt-edit-${maternity}`).click()
  await expect(page.getByTestId('lt-advisor-note')).toBeVisible()
  await expect(page.locator('#lt-gender')).toHaveValue('female')
  await expect(page.locator('#lt-event')).toHaveValue('delivery')
  await page.locator('#lt-min_service_days').fill('0')
  await page.getByTestId('lt-save').click()
  await expectFieldError(page, 'lt-min_service_days', 'A whole number from 1 to 3650')
  page.once('dialog', (d) => d.accept())
  await page.getByTestId('lt-cancel').click()

  // a second time for the same company: refused
  const again = await admin.post('/api/leaves/types/presets/maternity_ae', { data: { entity_id: uae.id } })
  expect(again.status()).toBe(409)
})

test('an employee asks with a delivery date and sees calendar days and the 45/15 pay split', async ({ page, loginAs }) => {
  await loginAs(creds('mariam'), '/leaves?tab=request')
  await page.locator('#leave-type').selectOption(maternity)
  const rules = page.getByTestId('leave-type-rules')
  for (const text of ['up to 60 days at a time', 'calendar days', '45 days at full pay', 'then half pay', 'for women']) {
    await expect(rules).toContainText(text)
  }
  await expect(page.getByTestId('leave-type-calendar')).toBeVisible()
  await expect(page.locator('#leave-duration')).toHaveCount(0)
  const start = nextMonday(2)
  await page.locator('#leave-start').fill(iso(start))
  await page.locator('#leave-end').fill(iso(plus(start, 59)))
  await page.getByRole('button', { name: /Submit/ }).click()
  await expectFieldError(page, 'leave-event', 'Give the Delivery Date')

  await page.locator('#leave-event').fill(iso(plus(start, 14)))
  const split = page.getByTestId('leave-pay-split')
  for (const text of ['60 day(s)', '45 days at full pay', '15 days at half pay']) await expect(split).toContainText(text)
  await page.getByRole('button', { name: /Submit/ }).click()
  await expect(page.getByText('Leave request submitted!')).toBeVisible()

  const me = await apiAs(creds('mariam'))
  const req = (await (await me.get(`/api/leaves/history/${mariam.id}`)).json()).find((r) => r.leave_type === maternity)
  expect(req.days_requested).toBe(60)
  expect(req.event_date).toBe(iso(plus(start, 14)))
  await me.dispose()
  await page.getByTestId('leave-tab-history').click()
  await expect(page.getByTestId(`leave-event-${req.id}`)).toContainText(`Delivery Date: ${iso(plus(start, 14))}`)
})

test('the gender warning goes to HR, who approves with a logged reason', async ({ page, loginAs }) => {
  await loginAs(creds('omar'), '/leaves?tab=request')
  await page.locator('#leave-type').selectOption(maternity)
  await expect(page.getByTestId('leave-elig-gender')).toContainText('This leave type is for women: HR checks the request')
  const start = nextMonday(3)
  await page.locator('#leave-event').fill(iso(start))
  await page.locator('#leave-start').fill(iso(start))
  await page.locator('#leave-end').fill(iso(plus(start, 9)))
  await page.getByRole('button', { name: /Submit/ }).click()
  await expect(page.getByText('Leave request submitted!')).toBeVisible()

  const me = await apiAs(creds('omar'))
  omarLeave = (await (await me.get(`/api/leaves/history/${omar.id}`)).json()).find((r) => r.leave_type === maternity)
  expect(omarLeave.eligibility.warnings[0].check).toBe('gender')
  await me.dispose()
  const mgr = await apiAs(creds('boss'))
  expect((await mgr.put(`/api/leaves/${omarLeave.id}/approve`, { data: {} })).ok()).toBeTruthy()
  await mgr.dispose()

  // HR filing past it needs the reason too
  const filed = await admin.post('/api/leaves/request', { data: { employee_id: omar.id, leave_type: maternity,
    start_date: iso(plus(start, 28)), end_date: iso(plus(start, 29)), event_date: iso(start) } })
  expect(filed.status()).toBe(422)
  expect(JSON.stringify(await filed.json())).toContain('override_reason')

  await loginAs('admin', '/leaves?tab=pending')
  const row = page.locator('tr', { hasText: `Omar ${tag}` })
  await expect(row.getByTestId(`pending-warn-${omarLeave.id}`)).toContainText('Check')
  await expect(row).toContainText('This leave type is for women')
  await row.getByTestId(`leave-approve-${omarLeave.id}`).click()
  await row.getByTestId(`leave-approve-confirm-${omarLeave.id}`).click()
  await expectFieldError(page, `leave-approve-why-${omarLeave.id}`, 'Give a reason of at least 5 characters')
  await row.getByTestId(`leave-approve-why-${omarLeave.id}`).fill('Profile gender is wrong; checked with Omar')
  await row.getByTestId(`leave-approve-confirm-${omarLeave.id}`).click()
  await expect(page.getByText('Approved', { exact: true })).toBeVisible()

  const after = (await (await admin.get(`/api/leaves/history/${omar.id}`)).json()).find((r) => r.id === omarLeave.id)
  expect(after.status).toBe('approved')
  expect(after.eligibility.override.reason).toBe('Profile gender is wrong; checked with Omar')
})

test('Hajj is once in service: the second request is refused', async ({ page, loginAs }) => {
  const me = await apiAs(creds('haji'))
  const first = nextMonday(4)
  const r = await me.post('/api/leaves/request', { data: { leave_type: hajj, start_date: iso(first), end_date: iso(plus(first, 14)) } })
  expect(r.status(), await r.text()).toBe(201)
  const req = await r.json()
  expect(req.days_requested).toBe(15)
  expect((await admin.put(`/api/leaves/${req.id}/approve`, { data: {} })).ok()).toBeTruthy()
  await me.dispose()

  await loginAs(creds('haji'), '/leaves?tab=request')
  await page.locator('#leave-type').selectOption(hajj)
  await expect(page.getByTestId('leave-type-rules')).toContainText('once in service')
  await expect(page.getByTestId('leave-elig-times')).toContainText('Already taken as often as allowed in service')
  const later = nextMonday(10)
  await page.locator('#leave-start').fill(iso(later))
  await page.locator('#leave-end').fill(iso(plus(later, 9)))
  await page.getByRole('button', { name: /Submit/ }).click()
  await expectFieldError(page, 'leave-type', 'once in service')
})

test('a type hidden from the team shows On Leave to a colleague on the Team Calendar', async ({ page, loginAs }) => {
  const day = nextMonday(1)
  const me = await apiAs(creds('nadia'))
  const r = await me.post('/api/leaves/request', { data: { leave_type: HIDDEN, start_date: iso(day), end_date: iso(day), reason: 'Private' } })
  expect(r.status(), await r.text()).toBe(201)
  const req = await r.json()
  await me.dispose()
  const mgr = await apiAs(creds('boss'))
  expect((await mgr.put(`/api/leaves/${req.id}/approve`, { data: {} })).ok()).toBeTruthy()
  await mgr.dispose()

  const now = new Date()
  const ahead = (day.getFullYear() - now.getFullYear()) * 12 + day.getMonth() - now.getMonth()
  const open = async () => {
    await page.getByTestId('leave-tab-team').click()
    await expect(page.getByTestId('leave-team-calendar')).toBeVisible()
    for (let i = 0; i < ahead; i++) await page.getByTestId('leave-team-next').click()
  }

  await loginAs(creds('carol'), '/leaves')
  await open()
  const item = page.getByTestId(`leave-team-${req.id}`)
  await expect(item).toContainText(`Nadia ${tag}`)
  await expect(page.getByTestId(`leave-team-type-${req.id}`)).toHaveText('On Leave')
  await expect(page.getByTestId('leave-team-calendar')).not.toContainText('Medical Leave')
  await expect(page.getByTestId('leave-team-calendar')).not.toContainText('Private')

  await loginAs(creds('boss'), '/leaves')
  await open()
  await expect(page.getByTestId(`leave-team-type-${req.id}`)).toContainText(`Medical Leave ${tag}`)
})
