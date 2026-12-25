// §70 (gap analysis phase 4): the hiring manager approves the advert and returns the shortlist; the panel signs one
// joint rating sheet; HR rejects with a coded reason and the regret letter goes; a declined offer goes to the next
// ranked candidate. Carol (a manager) is the hiring manager and the panel.
import { test, expect, apiAs, dbValue } from './fixtures.js'
import { tag, newPhone, dayAfter, freeDay, openVacancy, hrApplicant, CAROL, SITE } from './recruit.js'

test.describe.configure({ mode: 'serial' })

const TAG = tag()
const S = {}
let admin, carol
const made = { vacancies: [], candidates: [] }

test.beforeAll(async () => {
  admin = await apiAs('admin')
  carol = await apiAs('carol')
})

test.afterAll(async () => {
  await admin.put('/api/recruit/settings', { data: { advert_approval: false } }).catch(() => {})
  for (const id of made.candidates) {
    await admin.post(`/api/candidates/${id}/drop`, { data: { reason: `E2E70 tidy ${TAG}` } }).catch(() => {})
  }
  for (const id of made.vacancies) {
    await admin.post(`/api/recruit/vacancies/${id}/status`,
      { data: { status: 'closed', reject_open: true, message: 'Thank you, this job is closed now.' } }).catch(() => {})
  }
  await admin.dispose()
  await carol.dispose()
})

const person = async (name, vacancyId) => {
  const x = await hrApplicant(admin, { name, phone: newPhone(), vacancy_id: vacancyId })
  return { id: x.applicant?.id ?? x.id, app: x.application_id ?? x.application?.id, name }
}

test('advert approval: the job opens only after Carol approves it on To Shortlist', async ({ page, loginAs }) => {
  expect((await admin.put('/api/recruit/settings', { data: { advert_approval: true } })).ok()).toBeTruthy()
  try {
    const res = await admin.post('/api/recruit/vacancies', { data: {
      location_id: SITE, designation: `Fitter ${TAG}`, title: `Fitter ${TAG}`, description: `Fits gearboxes (${TAG}).`,
      hiring_manager_id: CAROL, openings: 1 } })
    expect(res.ok(), await res.text()).toBeTruthy()
    const v = await res.json()
    made.vacancies.push(v.id)
    const open = await admin.post(`/api/recruit/vacancies/${v.id}/status`, { data: { status: 'open' } })
    expect(open.status()).toBe(409)
    expect((await open.json()).code).toBe('advert_not_approved')
    await loginAs('carol', '/hiring/shortlist')
    const card = page.getByTestId('shortlist-advert').filter({ hasText: `Fitter ${TAG}` })
    await expect(card).toBeVisible()
    await card.getByTestId('advert-approve').click()
    await expect(card).toHaveCount(0)
    const again = await admin.post(`/api/recruit/vacancies/${v.id}/status`, { data: { status: 'open' } })
    expect(again.ok(), await again.text()).toBeTruthy()
  } finally {
    await admin.put('/api/recruit/settings', { data: { advert_approval: false } })
  }
})

test('HR sends two applicants to Carol; she shortlists one and rejects one with a reason', async ({ page, loginAs }) => {
  const v = await openVacancy(admin, TAG, {
    hiring_manager_id: CAROL, questions: [],
    rounds: [{ name: 'Panel', kind: 'manager', minutes: 30, mode: 'in_person', interviewer_ids: [CAROL], sheet: 'joint',
      questions: [{ category: 'situational', text: 'A weld cracks at the end of the shift. What do you do?' }] }],
  })
  made.vacancies.push(v.id)
  S.vacancyId = v.id
  S.a = await person(`Anil ${TAG}`, v.id)
  S.b = await person(`Bina ${TAG}`, v.id)
  await loginAs('admin', `/hiring/vacancies/${v.id}`)
  for (const p of [S.a, S.b]) {
    await page.getByTestId('app-card').filter({ hasText: p.name }).getByTestId('app-card-pick').check()
  }
  await page.getByTestId('send-to-manager').click()
  await expect(page.getByTestId('send-to-manager-dialog')).toBeVisible()
  await page.getByTestId('send-to-manager-note').fill(`Both have MIG experience (${TAG})`)
  await page.getByTestId('send-to-manager-ok').click()
  await expect(page.getByTestId('send-to-manager-dialog')).toBeHidden()          // all sent: no "not sent" list
  for (const p of [S.a, S.b]) {
    await expect(page.getByTestId('app-card').filter({ hasText: p.name }).getByTestId('app-card-with-manager')).toBeVisible()
  }
  const queue = await (await carol.get(`/api/recruit/shortlist?vacancy_id=${v.id}`)).json()
  expect(queue.requests.map((r) => r.applicant.name).sort()).toEqual([S.a.name, S.b.name].sort())

  await loginAs('carol', '/hiring/shortlist')
  await page.getByTestId('shortlist-item').filter({ hasText: S.a.name }).getByTestId('shortlist-decide-yes').click()
  await expect(page.getByTestId('shortlist-item').filter({ hasText: S.a.name })).toHaveCount(0)
  await page.getByTestId('shortlist-item').filter({ hasText: S.b.name }).getByTestId('shortlist-decide-no').click()
  await expect(page.getByTestId('shortlist-reject-dialog')).toBeVisible()
  await page.getByTestId('shortlist-reject-code').selectOption('not_shortlisted')
  await page.getByTestId('shortlist-reject-save').click()
  await expect(page.getByTestId('shortlist-item').filter({ hasText: S.b.name })).toHaveCount(0)
  const a = await (await admin.get(`/api/recruit/applications/${S.a.app}`)).json()
  const b = await (await admin.get(`/api/recruit/applications/${S.b.app}`)).json()
  expect([a.stage, b.stage, b.reason_code]).toEqual(['shortlisted', 'rejected', 'not_shortlisted'])
  expect(b.regret_sent_at).toBeNull()                                    // the candidate is not told by the manager
})

test('Carol fills the joint rating sheet and signs it: final for a one-person panel', async ({ page, loginAs }) => {
  const res = await admin.post('/api/recruit/interviews', { data: {
    application_id: S.a.app, round_no: 1, starts_at: `${freeDay()}T10:00`, interviewer_ids: [CAROL], notify: false } })
  expect(res.ok(), await res.text()).toBeTruthy()
  const iv = await res.json()
  dbValue(`UPDATE interviews SET starts_at = (now() at time zone 'utc') - interval '1 hour' WHERE id = ${Number(iv.id)}`)
  await loginAs('carol', `/my-interviews/${iv.id}/sheet`)
  for (let i = 0; i < 12; i++) {
    await page.getByTestId(`sheet-score-${i}`).getByText('4', { exact: true }).click()
  }
  await page.getByTestId('sheet-recommendation').getByText('Yes', { exact: true }).click()
  await expect(page.getByTestId('sheet-total')).toContainText('48')
  await page.getByTestId('sheet-save').click()
  await expect(page.getByTestId('sheet-sign')).toBeEnabled()
  await page.getByTestId('sheet-sign').click()
  await expect(page.getByTestId('sheet-final')).toBeVisible()
  const sheet = await (await carol.get(`/api/recruit/interviews/${iv.id}/sheet`)).json()
  expect([sheet.status, sheet.total, sheet.max_total, sheet.band]).toEqual(['final', 48, 60, 'Exceptional'])
})

test('HR rejects with a coded reason and the regret letter goes once', async ({ page, loginAs }) => {
  const c = await person(`Chetan ${TAG}`, S.vacancyId)
  await loginAs('admin', `/hiring/applicants/${c.id}?application=${c.app}`)
  const detail = page.getByTestId(`application-detail-${c.app}`)
  const toggle = page.getByTestId('applicant-application').first().getByRole('button', { name: /(Show|Hide) the application/ })
  await expect(toggle).toBeVisible()                                     // its state is known at once; the detail loads after
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click()
  await expect(detail).toBeVisible()
  await detail.getByTestId('application-reject').click()
  await expect(page.getByTestId('reject-dialog')).toBeVisible()
  await page.getByTestId('reject-save').click()
  await expect(page.getByTestId('reject-dialog')).toBeVisible()                 // no reason chosen: refused
  await page.getByTestId('reject-code').selectOption('requirements')
  await expect(page.getByTestId('reject-tell')).toBeChecked()
  await page.getByTestId('reject-save').click()
  await expect(page.getByTestId('reject-dialog')).toBeHidden()
  await expect(detail.getByTestId('application-regret')).toContainText('Regret letter sent')
  const app = await (await admin.get(`/api/recruit/applications/${c.app}`)).json()
  expect([app.stage, app.reason_code, !!app.regret_sent_at]).toEqual(['rejected', 'requirements', true])
})

test('a declined offer goes to the 2nd choice with the same terms', async ({ page, loginAs }) => {
  const d = await person(`Divya ${TAG}`, S.vacancyId)
  const sel = await admin.post(`/api/recruit/interviews/applications/${S.a.app}/select`, { data: {
    joining_date: dayAfter(30), pay_basis: 'monthly', monthly_salary: 20500 } })
  expect(sel.ok(), await sel.text()).toBeTruthy()
  const first = (await sel.json()).candidate
  made.candidates.push(first.id)
  const rank = await admin.post(`/api/recruit/interviews/applications/${d.app}/reserve`, { data: { rank: 2 } })
  expect(rank.ok(), await rank.text()).toBeTruthy()
  dbValue(`UPDATE candidates SET status = 'declined' WHERE id = ${Number(first.id)}`)
  await loginAs('admin', `/joiners/${first.id}`)
  await expect(page.getByTestId('next-choice')).toContainText(d.name)
  await page.getByTestId('offer-next').click()
  await expect(page).not.toHaveURL(new RegExp(`/joiners/${first.id}$`))
  const nextId = Number(page.url().match(/joiners\/(\d+)/)[1])
  made.candidates.push(nextId)
  const next = await (await admin.get(`/api/candidates/${nextId}`)).json()
  expect([next.name, next.monthly_salary]).toEqual([d.name, 20500])
  const old = await (await admin.get(`/api/candidates/${first.id}`)).json()
  expect([old.status, old.drop_reason]).toEqual(['dropped', 'Declined the offer'])
})
