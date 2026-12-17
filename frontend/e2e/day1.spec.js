// Phase 11 D: Day 1 in the browser. HR sets up a company's employee code series
// (the form checks the prefix and shows the next code), sees the Day-1 card on a
// joiner who is not ready yet (Hire now waits; Postpone checks the day and the
// reason, then moves it) and rejects a leave with a reason the employee then sees.
// The hire itself (from a fully pre-boarded joiner) is in tests/test_hiring_api.py.
import { test, expect, apiAs, SIGNATURE, candidateCode, signAndSendOffer } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const PREFIX = `E${TAG.replace(/[^a-z0-9]/g, '').slice(0, 5).toUpperCase()}`
let admin, alice, site, entityId, before, joiner, leaveId, msgBefore

test.describe.configure({ mode: 'serial' })

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d }

test.beforeAll(async () => {
  admin = await apiAs('admin')
  alice = await apiAs('alice')
  msgBefore = (await (await admin.get('/api/messaging/settings')).json()).provider
  await admin.put('/api/messaging/settings', { data: { provider: 'test' } })
  const sites = await (await admin.get('/api/locations')).json()
  site = (Array.isArray(sites) ? sites : sites.locations)[0]
  const ents = await (await admin.get('/api/org/entities')).json()
  entityId = site.entity_id || ents.find((e) => e.is_default)?.id || ents[0].id
  before = (await (await admin.get('/api/hiring/code-series')).json()).find((s) => s.entity_id === entityId)
  const c = await admin.post('/api/candidates', { data: { name: `Day One ${TAG}`, phone: `+9196${Math.floor(10_000_000 + Math.random() * 89_999_999)}`,
    location_id: site.id, designation: 'Helper', pay_basis: 'daily', pay_rate: 520, joining_date: iso(inDays(12)) } })
  joiner = await c.json()
  // accepted through the candidate's own link (offer -> code -> typed name), so the Day-1 card shows
  const o = await (await admin.post(`/api/candidates/${joiner.id}/offer`, { data: {} })).json()
  const token = (await signAndSendOffer(admin, joiner.id, o.id)).link.split('/').pop()
  await admin.post(`/api/public/offer/${token}/otp`)
  const code = candidateCode(joiner.id)
  const session = (await (await admin.post(`/api/public/offer/${token}/verify`, { data: { code } })).json()).session
  const acc = await admin.post(`/api/public/offer/${token}/accept`, { headers: { 'X-Link-Session': session }, data: { full_name: joiner.name, drawing: SIGNATURE } })
  expect(acc.ok()).toBeTruthy()
  // a free working day: alice has other specs' leaves in this window, so retry on a clash
  // (leave is counted only in years whose holidays are set up: stay in this year when it has days left)
  const left = Math.round((new Date(new Date().getFullYear(), 11, 31) - new Date()) / 86400000)
  for (let i = 0; i < 40 && !leaveId; i++) {
    const day = left > 3 ? inDays(2 + (i % (left - 1))) : inDays(60 + Math.floor(Math.random() * 200))
    if (day.getDay() === 0 || day.getDay() === 6) continue
    const l = await alice.post('/api/leaves/request', { data: { leave_type: 'casual', start_date: iso(day), end_date: iso(day), reason: `Wedding ${TAG}` } })
    if (l.status() === 201) leaveId = (await l.json()).id
  }
  expect(leaveId).toBeTruthy()
})

test.afterAll(async () => {
  if (before?.set) {
    await admin.put(`/api/hiring/code-series/${entityId}`, { data: { prefix: before.prefix, with_year: before.with_year, digits: before.digits, is_active: before.is_active } })
  } else {
    await admin.put(`/api/hiring/code-series/${entityId}`, { data: { prefix: PREFIX, is_active: false } })
  }
  if (joiner?.id) await admin.post(`/api/candidates/${joiner.id}/drop`, { data: { reason: 'test clean-up' } })
  await admin.put('/api/messaging/settings', { data: { provider: msgBefore || 'test' } })
  await admin.dispose()
  await alice.dispose()
})

test('HR sets up the employee code series', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation?tab=entities')
  const box = page.getByTestId(`code-series-${entityId}`)
  await expect(box).toBeVisible()
  await box.getByTestId(`cs-${entityId}-edit`).click()
  const form = page.getByTestId(`cs-${entityId}-form`)
  await form.locator(`#cs-${entityId}-prefix`).fill('P N!')
  await form.getByTestId(`cs-${entityId}-save`).click()
  await expect(form.locator(`#cs-${entityId}-prefix-error`)).toContainText('Letters and digits only')
  await form.locator(`#cs-${entityId}-prefix`).fill(PREFIX)
  await form.locator(`#cs-${entityId}-next`).fill('7')
  await form.locator(`#cs-${entityId}-on`).check()                                // a series that was off is switched on
  await expect(form).toContainText(`${PREFIX}-${new Date().getFullYear()}-0007`)
  await form.getByTestId(`cs-${entityId}-save`).click()
  await expect(form).toBeHidden()
  await expect(box).toContainText(`${PREFIX}-${new Date().getFullYear()}-0007`)
})

test('the Day-1 card waits for pre-boarding and Postpone checks the day', async ({ page, loginAs }) => {
  await loginAs('admin', `/joiners/${joiner.id}`)
  const card = page.getByTestId('d1-card')
  await expect(card).toBeVisible()
  await expect(page.getByTestId('d1-check')).toContainText('Still to do')
  await expect(page.getByTestId('d1-hire')).toBeDisabled()                       // not ready: Hire now waits
  await page.getByTestId('d1-postpone').click()
  const form = page.getByTestId('d1-postpone-form')
  await page.getByTestId('d1-postpone-save').click()
  await expect(form.locator('#d1-day-error')).toContainText('Choose the new joining day')
  await expect(form.locator('#d1-reason-error')).toContainText('Say why')
  const later = iso(inDays(30))
  await form.locator('#d1-day').fill(later)
  await form.locator('#d1-reason').fill('Notice period at the old job')
  await page.getByTestId('d1-postpone-save').click()
  await expect(form).toBeHidden()
  const now = await (await admin.get(`/api/candidates/${joiner.id}`)).json()
  expect(now.joining_date).toBe(later)
})

test('HR rejects a leave with a reason; the employee sees it', async ({ page, loginAs }) => {
  await loginAs('admin', '/leaves')
  await page.getByTestId(`leave-reject-open-${leaveId}`).click()
  const form = page.getByTestId(`leave-reject-form-${leaveId}`)
  await form.locator(`#leave-reject-note-in-${leaveId}`).fill('Stock count that week')
  await form.getByTestId(`leave-reject-confirm-${leaveId}`).click()
  await expect(page.getByTestId(`leave-reject-form-${leaveId}`)).toHaveCount(0)
  await loginAs('alice', '/leaves')
  await page.getByRole('button', { name: 'My History' }).click()
  await expect(page.getByTestId(`leave-reject-note-${leaveId}`)).toContainText('Stock count that week')
})
