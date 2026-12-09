// QA sweep, hiring screens: an interview before it starts (no Done / No-show, a read-only scorecard), the date limits
// on Reschedule, Select, walk-in drives, requisitions and joiners, a stale vacancy edit, terms locked after acceptance.
import { test, expect, apiAs, dbValue } from './fixtures.js'
import { SITE, tag, newPhone, dayAfter, freeDay, openVacancy, closeVacancy, hrApplicant, openSlots } from './recruit.js'

const TAG = tag()
const NAME = `Sweep ${TAG} Rao`
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const fromToday = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d) }
let admin
const s = {}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  s.v = await openVacancy(admin, `SW${TAG}`, { questions: [] })
  s.day = freeDay()
  s.slots = await openSlots(admin, s.v.id, s.day)
  const p = await hrApplicant(admin, { name: NAME, phone: newPhone(), vacancy_id: s.v.id })
  s.applicant = p.applicant.id
  s.app = p.application_id
  const iv = await admin.post('/api/recruit/interviews', { data: { application_id: s.app, slot_id: s.slots[0].id, notify: false } })
  expect(iv.ok(), await iv.text()).toBeTruthy()
  s.iv = (await iv.json()).id
})

test.afterAll(async () => {
  await closeVacancy(admin, s.v?.id)
  await admin.dispose()
})

async function agendaRow(page) {
  await page.getByTestId('interviews-from').fill(s.day)
  await page.getByTestId('interviews-to').fill(s.day)
  const row = page.getByTestId('interview-row').filter({ hasText: NAME })
  await expect(row).toBeVisible()
  return row
}

test('an interview that has not started has no Done or No-show, and its scorecard is read-only', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/interviews')
  const row = await agendaRow(page)
  await expect(row.getByTestId('interview-done')).toHaveCount(0)
  await expect(row.getByTestId('interview-noshow')).toHaveCount(0)
  await expect(row.getByTestId('interview-reschedule')).toBeVisible()
  // the server says the same to a caller that skips the screen
  const r = await admin.post(`/api/recruit/interviews/${s.iv}/status`, { data: { status: 'done', result: 'pass' } })
  expect(r.status(), await r.text()).toBe(409)
  await row.getByTestId('interview-scorecard').click()
  await expect(page.getByTestId('scorecard-not-started')).toBeVisible()
  await expect(page.getByTestId('scorecard-readonly')).toBeVisible()
  await expect(page.getByTestId('scorecard-submit')).toHaveCount(0)
  await expect(page.getByTestId('scorecard-save')).toHaveCount(0)
})

test('Reschedule: the typed time is between today and a year ahead', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/interviews')
  const row = await agendaRow(page)
  await row.getByTestId('interview-reschedule').click()
  const dlg = page.getByTestId('reschedule-dialog')
  await expect(dlg).toBeVisible()
  await page.getByTestId('resched-way-time').check()
  const at = page.getByTestId('reschedule-at')
  await expect(at).toHaveAttribute('min', `${fromToday(0)}T00:00`)
  await expect(at).toHaveAttribute('max', `${fromToday(366)}T23:59`)
  await at.fill(`${fromToday(400)}T10:00`)
  await page.getByTestId('reschedule-save').click()
  await expect(page.locator('#rs-at')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#rs-at-error')).toContainText('within the next year')
  await expect(dlg).toBeVisible()
})

test('Select: a joining day more than a year ahead is refused under the field', async ({ page, loginAs }) => {
  await loginAs('admin', `/hiring/applicants/${s.applicant}?application=${s.app}`)
  await page.getByTestId(`application-detail-${s.app}`).getByTestId('application-select').click()
  await expect(page.getByTestId('select-dialog')).toBeVisible()
  await expect(page.getByTestId('select-joining')).toHaveAttribute('max', fromToday(366))
  await page.getByTestId('select-joining').fill(fromToday(400))
  await page.getByTestId('select-save').click()
  await expect(page.locator('#sel-joining_date')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#sel-joining_date-error')).toContainText('within the next year')
  await expect(page.getByTestId('select-done')).toHaveCount(0)
  const raw = await admin.post(`/api/recruit/interviews/applications/${s.app}/select`, {
    data: { joining_date: fromToday(400), pay_basis: 'monthly', monthly_salary: 19000 } })
  expect(raw.status(), await raw.text()).toBe(422)
  expect((await raw.json()).detail[0].loc.at(-1)).toBe('joining_date')
})

test('walk-in drive: a day in the past or more than a year ahead is refused', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/drives')
  await page.getByTestId('drive-new').click()
  await expect(page.getByTestId('drive-dialog')).toBeVisible()
  await page.getByTestId('drive-site').selectOption(String(SITE))
  await page.getByTestId('drive-title').fill(`Sweep drive ${TAG}`)
  const day = page.getByTestId('drive-day')
  await expect(day).toHaveAttribute('max', fromToday(366))
  for (const [n, text] of [[-1, 'today or a later day'], [400, 'within the next year']]) {
    await day.fill(fromToday(n))
    await page.getByTestId('drive-save').click()
    await expect(page.locator('#dr-day')).toHaveAttribute('aria-invalid', 'true')
    await expect(page.locator('#dr-day-error')).toContainText(text)
  }
  await expect(page.getByTestId('drive-dialog')).toBeVisible()
  const raw = await admin.post('/api/recruit/interviews/drives', { data: { location_id: SITE, title: `Sweep ${TAG}`, day: fromToday(-1) } })
  expect(raw.status()).toBe(422)
})

test('requisition: Needed By is not in the past and at most 2 years ahead', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/requisitions')
  await page.getByTestId('req-new').click()
  await expect(page.getByTestId('req-form')).toBeVisible()
  await page.locator('#rq-location_id').selectOption(String(SITE))
  await page.locator('#rq-designation').fill(`Fitter ${TAG}`)
  await expect(page.locator('#rq-needed_by')).toHaveAttribute('max', fromToday(731))
  for (const [n, text] of [[-1, 'today or a later day'], [800, 'within the next 2 years']]) {
    await page.locator('#rq-needed_by').fill(fromToday(n))
    await page.getByTestId('req-save').click()
    await expect(page.locator('#rq-needed_by')).toHaveAttribute('aria-invalid', 'true')
    await expect(page.locator('#rq-needed_by-error')).toContainText(text)
  }
  await expect(page.getByTestId('req-form')).toBeVisible()
})

test('Add a Joiner: a joining day more than a year ahead is refused', async ({ page, loginAs }) => {
  await loginAs('admin', '/joiners?add=1')
  await expect(page.locator('#jn-joining')).toHaveAttribute('max', fromToday(366))
  await page.locator('#jn-joining').fill(fromToday(400))
  await page.getByTestId('jn-save').click()
  await expect(page.locator('#jn-joining')).toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator('#jn-joining-error')).toContainText('within the next year')
})

test('a vacancy changed by someone else after it was opened is not overwritten', async ({ page, loginAs }) => {
  await loginAs('admin', `/hiring/vacancies/${s.v.id}/edit`)
  await expect(page.getByTestId('vacancy-form')).toBeVisible()
  const other = await admin.put(`/api/recruit/vacancies/${s.v.id}`, { data: { openings: 3 } })
  expect(other.ok(), await other.text()).toBeTruthy()
  await page.locator('#vf-title').fill(`Welder SW${TAG} (night)`)
  await page.getByTestId('vacancy-save').click()
  await expect(page.getByTestId('vacancy-form-error')).toContainText('changed by someone else')
  const v = await (await admin.get(`/api/recruit/vacancies/${s.v.id}`)).json()
  expect(v.openings).toBe(3)
  expect(v.title).not.toContain('(night)')
})

test('a joiner who accepted keeps the accepted terms; notes can still change', async () => {
  const sites = await (await admin.get('/api/locations')).json()
  const site = (Array.isArray(sites) ? sites : sites.locations)[0]
  const c = await (await admin.post('/api/candidates', { data: { name: `Locked ${TAG} Joshi`, phone: `+9197${newPhone().slice(2)}`,
    location_id: site.id, designation: 'Helper', pay_basis: 'daily', pay_rate: 500, joining_date: fromToday(20) } })).json()
  expect(c.id).toBeTruthy()
  expect((await admin.put(`/api/candidates/${c.id}`, { data: { name: '   ' } })).status()).toBe(422)
  dbValue(`UPDATE candidates SET status = 'accepted' WHERE id = ${c.id}`)
  const r = await admin.put(`/api/candidates/${c.id}`, { data: { pay_rate: 900 } })
  expect(r.status(), await r.text()).toBe(409)
  expect((await admin.put(`/api/candidates/${c.id}`, { data: { notes: `Bring the ID (${TAG})` } })).ok()).toBeTruthy()
  await admin.post(`/api/candidates/${c.id}/drop`, { data: { reason: 'Sweep test' } })
})
