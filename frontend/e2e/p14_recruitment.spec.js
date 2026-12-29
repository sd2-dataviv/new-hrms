// §80 (phase 14), recruitment: named posting channels with a 7-day run (D1), the panel's "Not Confirmed" and the
// notice warning when HR schedules (D2), a yes / no hire question (D3), the regret letters' signatory with their
// saved signature (D4) and the selection call (D5). Every shared Hiring Setting it changes is put back in afterAll.
import { test, expect, apiAs, dbValue, drawSignature } from './fixtures.js'
import { CAROL, closeVacancy, dayAfter, freeDay, hrApplicant, newPhone, openVacancy, tag } from './recruit.js'

test.describe.configure({ mode: 'serial' })

const R = tag()
const CHANNEL = `Sunday Gleaner ${R}`
const KEEP = ['posting_channels', 'hire_question', 'panel_confirm_days', 'candidate_confirm_days', 'form_due_days', 'booking_notice_hours']
let admin, me, orig, vacancy, person
const made = { candidates: [] }

// A time this many hours ahead at the site, as the datetime-local field takes it
const siteTime = (hours, tz) => new Intl.DateTimeFormat('sv-SE', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
  .format(new Date(Date.now() + hours * 3_600_000)).replace(' ', 'T')

test.beforeAll(async () => {
  admin = await apiAs('admin')
  me = (await (await admin.get('/api/auth/me')).json()).id
  orig = await (await admin.get('/api/recruit/settings')).json()
  vacancy = await openVacancy(admin, R)
  const x = await hrApplicant(admin, { name: `Priya ${R}`, phone: newPhone(), vacancy_id: vacancy.id })
  person = { id: x.applicant?.id ?? x.id, app: x.application_id ?? x.application?.id }
})

test.afterAll(async () => {
  const back = Object.fromEntries(KEEP.map((k) => [k, orig[k]]))
  if (!orig.regret_signatory) await admin.delete('/api/recruit/regret-signature').catch(() => {})
  back.regret_signatory = orig.regret_signatory ? { person_id: orig.regret_signatory.person_id, title: orig.regret_signatory.title } : { person_id: null }
  await admin.put('/api/recruit/settings', { data: back }).catch(() => {})
  for (const id of made.candidates) await admin.post(`/api/candidates/${id}/drop`, { data: { reason: `E2E80 tidy ${R}` } }).catch(() => {})
  await closeVacancy(admin, vacancy?.id)
  await admin.dispose()
})

test('Hiring Settings: a named channel, the follow-ups, yes / no and the regret signatory with their signature', async ({ page, loginAs }) => {
  test.skip(!!orig.regret_signatory, 'this stack already has a regret signatory: not replaced')
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/hiring/settings')
  await expect(page.getByTestId('hiring-settings')).toBeVisible()
  const n = await page.locator('[data-testid^="p14-rec-channel-name-"]').count()
  await page.getByTestId('p14-rec-channel-add').click()
  await page.getByTestId(`p14-rec-channel-name-${n}`).fill(CHANNEL)
  await page.getByTestId(`p14-rec-channel-kind-${n}`).selectOption('newspaper')
  await page.getByTestId(`p14-rec-channel-days-${n}`).fill('7')
  await page.getByTestId('p14-rec-panel-confirm-days').fill('2')
  await page.getByTestId('p14-rec-hire-yes_no').check()
  await page.getByTestId('p14-rec-signer').selectOption(String(me))
  await page.getByTestId('p14-rec-signer-title').fill('HR Manager')
  await page.getByTestId('hs-save').click()
  await expect(page.getByTestId('p14-rec-signature-status')).toContainText('Draw your signature')
  const saved = await (await admin.get('/api/recruit/settings')).json()
  expect(saved.posting_channels).toContainEqual({ name: CHANNEL, kind: 'newspaper', run_days: 7 })
  expect([saved.hire_question, saved.panel_confirm_days, saved.regret_signatory.person_id, saved.regret_signatory.title])
    .toEqual(['yes_no', 2, me, 'HR Manager'])
  await page.getByTestId('p14-rec-signature-save').click()
  await expect(page.getByTestId('p14-rec-signature')).toContainText('Sign in the box')            // nothing drawn
  await drawSignature(page, 'p14-rec-signature-pad')
  await page.getByTestId('p14-rec-signature-save').click()
  await expect(page.getByTestId('p14-rec-signature-status')).toContainText('Signature saved')
  expect((await (await admin.get('/api/recruit/settings')).json()).regret_signatory.has_signature).toBe(true)
  expect(errors).toEqual([])
})

test('the vacancy goes on the named channel for 7 days, with its own kit', async ({ page, loginAs }) => {
  const have = (await (await admin.get('/api/recruit/settings')).json()).posting_channels || []
  if (!have.some((c) => c.name === CHANNEL)) {
    const r = await admin.put('/api/recruit/settings', { data: { posting_channels: [...have, { name: CHANNEL, kind: 'newspaper', run_days: 7 }] } })
    expect(r.ok(), await r.text()).toBeTruthy()
  }
  await loginAs('admin', `/hiring/vacancies/${vacancy.id}`)
  await page.getByTestId('vacancy-post').click()
  const dialog = page.getByTestId('post-dialog')
  await dialog.getByTestId('p14-rec-post-named').getByText(CHANNEL, { exact: true }).click()
  await dialog.getByTestId('post-submit').click()
  const result = dialog.getByTestId('post-result').filter({ hasText: CHANNEL })
  await expect(result.getByTestId('p14-rec-post-result-run')).toBeVisible()
  await result.getByTestId('post-result-kit').click()
  await expect(page.getByTestId('kit-link')).toHaveValue(/src=post-/)                 // an input: its value
  await page.getByTestId('kit-dialog').getByRole('button', { name: /close/i }).first().click()
  await dialog.getByRole('button', { name: 'Done' }).click()
  const row = page.locator(`[data-testid="post-row"][data-name="${CHANNEL}"]`)
  await expect(row).toContainText('Newspaper')
  await expect(row.getByTestId('post-run')).toBeVisible()
  const posts = (await (await admin.get(`/api/recruit/channels/vacancies/${vacancy.id}/posts`)).json()).posts
  const p = posts.find((x) => x.channel_name === CHANNEL)
  expect([p.channel, p.status, p.runs_to]).toEqual(['other', 'manual', dayAfter(6)])
})

test('HR scheduling inside the notice is warned, goes ahead with a reason; the panel shows Not Confirmed', async ({ page, loginAs }) => {
  expect((await admin.put('/api/recruit/settings', { data: { booking_notice_hours: 48, panel_confirm_days: 2 } })).ok()).toBeTruthy()
  const tz = (await (await admin.get(`/api/recruit/vacancies/${vacancy.id}`)).json()).timezone || 'Asia/Kolkata'
  await loginAs('admin', `/hiring/applicants/${person.id}?application=${person.app}`)
  const detail = page.getByTestId(`application-detail-${person.app}`)
  const toggle = page.getByTestId('applicant-application').first().getByRole('button', { name: /(Show|Hide) the application/ })
  await expect(toggle).toBeVisible()
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click()
  await detail.getByTestId('application-schedule').click()
  const dialog = page.getByTestId('schedule-dialog')
  await dialog.getByTestId('schedule-way-time').check()
  await dialog.getByTestId('schedule-at').fill(siteTime(20 + Math.random() * 3, tz))          // a free minute for Carol
  await dialog.getByTestId('schedule-save').click()
  await expect(dialog.getByTestId('p14-rec-notice-warning')).toContainText('minimum notice is 48 hours')
  await expect(dialog.getByTestId('schedule-save')).toHaveText('Schedule Anyway')
  await dialog.getByTestId('schedule-save').click()
  await expect(dialog.getByTestId('p14-rec-notice-warning')).toContainText('Say why to go ahead')
  await dialog.getByTestId('p14-rec-notice-reason').fill('The candidate agreed by phone')
  await dialog.getByTestId('schedule-save').click()
  await expect(dialog).toBeHidden()
  const iv = (await (await admin.get(`/api/recruit/interviews?application_id=${person.app}`)).json())[0]
  expect(iv.status).toBe('scheduled')
  let logged = null
  try { logged = dbValue(`select details->>'reason' from audit_logs where action = 'interview_short_notice' and resource_id = '${Number(iv.id)}' limit 1`) } catch { /* no db access */ }
  if (logged !== null) expect(logged).toContain('agreed by phone')
  // a reply-by that has passed with no answer from Carol
  try { dbValue(`UPDATE interviews SET created_at = (now() at time zone 'utc') - interval '3 days', panel_replies = NULL WHERE id = ${Number(iv.id)}`) } catch { test.skip(true, 'needs the e2e database') }
  await page.reload()
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click()
  await expect(detail.getByTestId('p14-rec-not-confirmed')).toContainText('Not Confirmed')
  const view = (await (await admin.get(`/api/recruit/interviews?application_id=${person.app}`)).json())[0]
  expect(view.not_confirmed).toContain(CAROL)
})

test('with yes / no set, the scorecard offers only Yes and No', async ({ page, loginAs }) => {
  expect((await admin.put('/api/recruit/settings', { data: { hire_question: 'yes_no' } })).ok()).toBeTruthy()
  const ivs = await (await admin.get(`/api/recruit/interviews?application_id=${person.app}`)).json()
  let iv = ivs.find((x) => x.status === 'scheduled')
  if (!iv) {
    const r = await admin.post('/api/recruit/interviews', { data: { application_id: person.app, round_no: 1, starts_at: `${freeDay()}T10:00`, interviewer_ids: [CAROL], notify: false } })
    expect(r.ok(), await r.text()).toBeTruthy()
    iv = await r.json()
  }
  try { dbValue(`UPDATE interviews SET starts_at = (now() at time zone 'utc') - interval '1 hour' WHERE id = ${Number(iv.id)}`) } catch { test.skip(true, 'needs the e2e database') }
  await loginAs('admin', `/hiring/interviews/${iv.id}`)
  const recs = page.getByTestId('scorecard-recommendation')
  await expect(recs).toHaveAttribute('data-choices', 'yes no')
  await expect(recs.getByRole('radio')).toHaveCount(2)
  await expect(recs).not.toContainText('Strong')
})

test('HR records the call to the selected applicant; it shows before the offer', async ({ page, loginAs }) => {
  const sel = await admin.post(`/api/recruit/interviews/applications/${person.app}/select`, { data: { joining_date: dayAfter(30), pay_basis: 'monthly', monthly_salary: 19000 } })
  expect(sel.ok(), await sel.text()).toBeTruthy()
  made.candidates.push((await sel.json()).candidate.id)
  await loginAs('admin', `/hiring/applicants/${person.id}?application=${person.app}`)
  const detail = page.getByTestId(`application-detail-${person.app}`)
  const toggle = page.getByTestId('applicant-application').first().getByRole('button', { name: /(Show|Hide) the application/ })
  await expect(toggle).toBeVisible()
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click()
  await detail.getByTestId('p14-rec-call-open').click()
  const dialog = page.getByTestId('p14-rec-call-dialog')
  await dialog.getByTestId('p14-rec-call-save').click()
  await expect(dialog).toContainText('Say what feedback was given')
  await dialog.getByTestId('p14-rec-call-feedback').fill(`Told them the panel liked their welding (${R})`)
  await dialog.getByTestId('p14-rec-call-save').click()
  await expect(dialog).toBeHidden()
  await expect(detail.getByTestId('p14-rec-call-line')).toContainText(`liked their welding (${R})`)
  const app = await (await admin.get(`/api/recruit/applications/${person.app}`)).json()
  expect([app.selection_call.by, app.selection_call.on]).toEqual([me, new Date().toLocaleDateString('sv-SE')])
})

test('the new Hiring Settings fit a phone @mobile', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/settings')
  await expect(page.getByTestId('p14-rec-channels')).toBeVisible()
  await expect(page.getByTestId('p14-rec-follow')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy()
})
