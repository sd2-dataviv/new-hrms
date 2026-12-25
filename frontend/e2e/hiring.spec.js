// Roadmap 29: HR makes a vacancy in the form, opens and posts it (manual kit with a tracked link); a candidate
// applies on the careers page with a phone code and a resume; HR shortlists, opens interview times, sends the
// booking link; the candidate books; HR scores the interview and selects (a joiner); reports; agency link.
import { test, expect, apiAs, dbValue } from './fixtures.js'
import { ENTITY, CAROL, tag, newPhone, dayAfter, resumeFile, closeVacancy, freeDay, applicantCode, lastLogId, pathOf } from './recruit.js'

const TAG = tag()
const TITLE = `CNC Operator ${TAG}`
const NAME = `Ravi ${TAG} Kumar`
const PHONE = newPhone()
const EMAIL = `ravi.${TAG}@example.com`
let admin
const s = {}                                    // what the steps pass on: vacancy, applicant, links

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const m = await (await admin.get('/api/messaging/settings')).json()
  expect(m.provider).toBe('test')
})

test.afterAll(async () => {
  await closeVacancy(admin, s.vacancyId)
  if (s.candidateId) await admin.post(`/api/candidates/${s.candidateId}/drop`, { data: { reason: 'test clean-up' } }).catch(() => {})
  await admin.dispose()
})

test('HR: the vacancies list loads and a vacancy is made in the form', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring')
  await expect(page).toHaveURL(/\/hiring\/vacancies$/)
  await expect(page.getByTestId('hiring-tab-vacancies')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('vacancy-table').or(page.getByTestId('vacancy-empty'))).toBeVisible()
  await page.getByTestId('vacancy-new').click()
  const form = page.getByTestId('vacancy-form')
  await expect(form).toBeVisible()
  await page.locator('#vf-location_id').selectOption('1')
  await page.locator('#vf-designation').fill('CNC Operator')
  await page.locator('#vf-title').fill(TITLE)
  await page.locator('#vf-openings').fill('2')                           // one is selected below; the agency still sees it open
  await page.locator('#vf-description').fill(`Run Fanuc CNC lathes on the A shift (${TAG}).`)
  await page.locator('#vf-pay_basis').selectOption('monthly')
  await page.locator('#vf-pay_min').fill('18000')
  await page.locator('#vf-pay_target').fill('22000')
  await page.locator('#vf-pay_max').fill('25000')
  await expect(page.getByTestId('vacancy-pay-preview')).toContainText('nothing about pay')
  await page.getByTestId('vacancy-disclosure-range').check()
  await expect(page.getByTestId('vacancy-pay-preview')).toContainText('Pay ₹18,000 to ₹25,000 a month')
  // a knock-out question
  await page.getByTestId('question-add').click()
  await page.locator('#vf-q-0-text').fill('Do you have an ITI certificate?')
  await page.getByTestId('question-0-ko').check()
  await expect(page.locator('#vf-q-0-ko-value')).toHaveValue('yes')
  // a skill
  await page.getByTestId('skill-add').click()
  await page.locator('#vf-sk-0-name').fill('CNC operation')
  await page.locator('#vf-sk-0-kw').fill('Fanuc, VMC')
  // a round with an interviewer
  await page.getByTestId('round-add').click()
  await page.locator('#vf-rd-0-name').fill('Trade test')
  await page.locator('#vf-rd-0-kind').selectOption('trade_test')
  await page.locator('#vf-rd-0-people').selectOption(String(CAROL))
  await expect(page.getByRole('list', { name: 'Interviewers: chosen' })).toContainText('Carol')
  await page.locator('#vf-rd-0-card').fill('Reads a drawing\nSafety habits')
  await page.getByTestId('vacancy-save').click()

  await expect(page.getByTestId('vacancy-page')).toBeVisible()
  s.vacancyId = Number(page.url().match(/vacancies\/(\d+)/)[1])
  await expect(page.getByTestId('vacancy-status')).toContainText(/draft/i)
  await expect(page.getByTestId('vacancy-page')).toContainText('1 question (1 knock-out), 1 skills, 1 rounds')
  await expect(page.getByTestId('vacancy-page')).toContainText('₹18,000')
  await page.getByTestId('vacancy-status-open').click()
  await expect(page.getByTestId('vacancy-status')).toContainText(/open/i)
  // the pipeline, empty
  await expect(page.getByTestId('pipeline-board')).toBeVisible()
  await expect(page.getByTestId('pipeline-col-applied')).toBeVisible()
  const v = await (await admin.get(`/api/recruit/vacancies/${s.vacancyId}`)).json()
  s.code = v.code
  expect(v.questions[0].knockout).toBeTruthy()
  expect(v.rounds[0].interviewer_ids).toEqual([CAROL])
})

test('HR: "Where it is posted": post on WhatsApp gives a kit with a tracked link', async ({ page, loginAs }) => {
  await loginAs('admin', `/hiring/vacancies/${s.vacancyId}`)
  const posts = page.getByTestId('vacancy-posts')
  await expect(posts).toBeVisible()
  await expect(page.getByTestId('vacancy-post')).toBeEnabled()
  await page.getByTestId('vacancy-post').click()
  const dlg = page.getByTestId('post-dialog')
  await expect(dlg).toBeVisible()
  await page.getByTestId('post-channel-whatsapp').check()
  await page.getByTestId('post-submit').click()
  await expect(page.getByTestId('post-result')).toBeVisible()
  await page.getByTestId('post-result-kit').click()
  const kit = page.getByTestId('kit-dialog')
  await expect(kit).toBeVisible()
  const link = await page.getByTestId('kit-link').inputValue()
  expect(link).toMatch(/^https?:\/\//)                                   // absolute: the browser's origin when PUBLIC_APP_URL is empty
  expect(link).toContain(`/careers/${ENTITY}/jobs/${s.code}`)
  expect(link).toContain('src=whatsapp')
  await expect(page.getByTestId('kit-text-en')).toContainText(TITLE)
  s.kitLink = link
})

test('a candidate applies on the careers page with a phone code and a resume', async ({ browser }) => {
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(`/careers/${ENTITY}`)
  const card = page.getByTestId('careers-job-card').filter({ hasText: TITLE })
  await expect(card).toBeVisible()
  await card.click()
  await expect(page.getByTestId('job-detail')).toContainText(TITLE)
  await expect(page.getByTestId('job-detail')).toContainText('18,000')
  const ld = await page.locator('script[type="application/ld+json"][data-careers-jsonld]').textContent()
  const json = JSON.parse(ld)
  expect(json['@type']).toBe('JobPosting')
  expect(json.title).toBe(TITLE)
  // the tracked link from the kit keeps ?src=whatsapp
  await page.goto(pathOf(s.kitLink))
  await expect(page.getByTestId('job-apply-form')).toBeVisible()
  await page.getByTestId('apply-name').fill(NAME)
  await page.getByTestId('apply-phone').fill(PHONE)
  const before = await lastLogId(admin)
  await page.getByTestId('apply-send-code').click()
  await expect(page.getByTestId('apply-code')).toBeVisible()
  const code = await applicantCode(admin, PHONE, before)
  await page.getByTestId('apply-code').fill(code)
  await expect(page.getByTestId('apply-code-ok')).toBeVisible()
  await page.locator('fieldset[id^="apply-q-"]').getByText('Yes', { exact: true }).click()
  await page.getByTestId('apply-resume').setInputFiles(resumeFile(`ravi-${TAG}.pdf`, [
    'Curriculum', `Email: ${EMAIL}`, 'CNC operator with 6 years of experience', 'Fanuc and VMC machines', 'ITI Fitter',
  ]))
  await expect(page.getByRole('button', { name: /remove/i })).toBeVisible()
  await page.getByTestId('apply-submit').click()
  await expect(page.getByTestId('apply-consent')).toHaveAttribute('aria-invalid', 'true')   // consent first
  await page.getByTestId('apply-consent').check()
  await page.getByTestId('apply-pool').check()
  await page.getByTestId('apply-submit').click()
  await expect(page.getByTestId('apply-success')).toBeVisible({ timeout: 45_000 })
  await page.getByTestId('apply-status-link').click()
  await expect(page).toHaveURL(/\/careers\/link\//)
  s.statusPath = new URL(page.url()).pathname
  await expect(page.getByTestId('status-application')).toContainText(TITLE)
  expect(errors).toEqual([])
  await ctx.close()
})

test('HR: the applicant shows in the pipeline with parsed fields and the resume; shortlisted and told', async ({ page, loginAs }) => {
  await loginAs('admin', `/hiring/vacancies/${s.vacancyId}`)
  const card = page.getByTestId('app-card').filter({ hasText: NAME })
  await expect(card).toBeVisible()
  await expect(card).toContainText('WhatsApp')                          // the source from ?src=whatsapp
  await card.getByRole('link', { name: NAME, exact: true }).click()
  await expect(page.getByTestId('applicant-page')).toBeVisible()
  s.applicantId = Number(page.url().match(/applicants\/(\d+)/)[1])
  s.applicationId = Number(new URL(page.url()).searchParams.get('application'))
  await expect(page.getByTestId('applicant-file-preview')).toContainText(`ravi-${TAG}.pdf`)
  // the resume is read in the background (the local AI model, or patterns if it is down)
  await expect.poll(async () => (await (await admin.get(`/api/recruit/applicants/${s.applicantId}`)).json()).parse_status,
    { timeout: 90_000, intervals: [2000] }).not.toBe('none')
  await page.reload()
  await expect(page.getByTestId('applicant-parse-status')).toContainText(/Read: to check|Checked/)
  await expect(page.locator('#apf-email')).toHaveValue(EMAIL)              // filled from the resume
  await expect(page.locator('#apf-experience_years')).toHaveValue(/^6(\.0)?$/)
  await expect(page.getByTestId('applicant-consent')).toContainText('agreed')
  // the application's detail and the move
  const row = page.getByTestId('applicant-application').first()
  const detail = page.getByTestId(`application-detail-${s.applicationId}`)
  const toggle = row.getByRole('button', { name: /(Show|Hide) the application/ })     // its state is known at once;
  await expect(toggle).toBeVisible()                                                     // the detail loads after it
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click()
  await expect(detail).toBeVisible()
  await expect(row).toContainText('HR review')                          // §70: a passed screening is Screened (HR review)
  const told = async () => (await (await admin.get('/api/messaging/log?event=hr_message')).json())
    .filter((m) => String(m.to).endsWith(PHONE.slice(-4))).length
  const move = async (stage, tell) => {
    await detail.getByTestId('application-move').click()
    await expect(page.getByTestId('move-dialog')).toBeVisible()
    await page.getByTestId(`move-to-${stage}`).check()
    if (tell) await page.getByTestId('move-tell').check()
    await page.getByTestId('move-save').click()
    await expect(page.getByTestId('move-dialog')).toBeHidden()
  }
  await move('on_hold', false)
  await expect(row).toContainText('On hold')
  const before = await told()
  await move('shortlisted', true)
  await expect(row).toContainText('Shortlisted')
  await expect.poll(told).toBe(before + 1)
})

// careers.rescore after the background resume read (the score stayed 0 before)
test('the match score counts the resume read in the background', async ({ page, loginAs }) => {
  await loginAs('admin', `/hiring/applicants/${s.applicantId}?application=${s.applicationId}`)
  const app = await (await admin.get(`/api/recruit/applications/${s.applicationId}`)).json()
  expect(app.score).toBeGreaterThan(0)                                   // "Fanuc" and "VMC" are in the resume
  await expect(page.getByTestId(`application-detail-${s.applicationId}`)).toContainText('✓ CNC operation')
})

test('HR: interview times in bulk, then the booking link is sent', async ({ page, loginAs }) => {
  s.day = freeDay()
  await loginAs('admin', `/hiring/interviews/slots?vacancy=${s.vacancyId}`)
  await expect(page.getByTestId('slots-page')).toBeVisible()
  await expect(page.getByTestId('slots-round')).toContainText('Trade test')
  await page.getByTestId('slots-bulk-day').fill(s.day)
  await page.locator('#bs-from').fill('10:00')
  await page.locator('#bs-to').fill('11:00')
  await page.locator('#bs-minutes').fill('30')
  await page.getByLabel('Skip weekly offs and holidays').uncheck()
  await page.getByTestId('slots-bulk-save').click()
  await expect(page.getByTestId('slot-row')).toHaveCount(2)
  await expect(page.getByTestId('slot-row').first()).toContainText('10:00')

  await page.goto(`/hiring/applicants/${s.applicantId}?application=${s.applicationId}`)
  const detail = page.getByTestId(`application-detail-${s.applicationId}`)
  await expect(detail).toBeVisible()
  await detail.getByTestId('application-invite').click()
  const link = page.getByTestId('application-invite-link')
  await expect(link).toBeVisible()
  s.bookUrl = (await link.locator('.font-mono').textContent()).trim()
  expect(s.bookUrl).toMatch(/\/interview\/[\w-]{16,}$/)
})

test('the candidate books a time on the public booking page', async ({ browser }) => {
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  await page.goto(pathOf(s.bookUrl))
  await expect(page.getByTestId('book-page')).toBeVisible()
  await expect(page.getByTestId('book-page')).toContainText(TITLE)
  await page.getByTestId('book-slot').first().click()
  await expect(page.getByTestId('book-confirmed')).toBeVisible()
  await expect(page.getByTestId('book-when')).toContainText('10:00')
  // the status link shows the interview too
  await page.goto(s.statusPath)
  await expect(page.getByTestId('status-interview')).toBeVisible()
  await ctx.close()
})

test('HR: the agenda shows the interview; the scorecard is submitted; the panel shows the scores', async ({ page, loginAs }) => {
  // the scorecard opens once the interview has started (QA-27): it starts now
  dbValue(`UPDATE interviews SET starts_at = (now() at time zone 'utc') - interval '5 minutes' WHERE status = 'scheduled' AND application_id = ${s.applicationId}`)
  await loginAs('admin', '/hiring/interviews')
  await expect(page.getByTestId('interviews-page')).toBeVisible()
  await page.getByTestId('interviews-from').fill(dayAfter(-1))
  await page.getByTestId('interviews-to').fill(s.day)
  const row = page.getByTestId('interview-row').filter({ hasText: NAME })
  await expect(row).toBeVisible()
  await row.getByTestId('interview-scorecard').click()
  await expect(page.getByTestId('scorecard-form')).toBeVisible()
  for (const i of [0, 1]) await page.getByTestId(`scorecard-score-${i}`).locator('label').filter({ hasText: /^4$/ }).click()
  await page.getByTestId('scorecard-overall').locator('label').filter({ hasText: /^4$/ }).click()
  await page.getByTestId('scorecard-recommendation').getByLabel('Yes', { exact: true }).check()
  await page.getByTestId('scorecard-note').fill(`Steady hands (${TAG})`)
  await page.getByTestId('scorecard-submit').click()
  await expect(page.getByTestId('scorecard-submitted')).toBeVisible()

  await page.goto(`/hiring/applicants/${s.applicantId}?application=${s.applicationId}`)
  const panel = page.getByTestId('interview-panel')
  await expect(panel).toBeVisible()
  await expect(page.getByTestId('panel-overall')).toContainText('4')
  await expect(page.getByTestId('panel-table')).toContainText('Reads a drawing')
})

test('HR: Select makes a joiner, and the link opens it', async ({ page, loginAs }) => {
  await loginAs('admin', `/hiring/applicants/${s.applicantId}?application=${s.applicationId}`)
  const detail = page.getByTestId(`application-detail-${s.applicationId}`)
  await expect(detail).toBeVisible()
  await detail.getByTestId('application-select').click()
  const dlg = page.getByTestId('select-dialog')
  await expect(dlg).toBeVisible()
  await expect(page.getByTestId('select-band')).toContainText('₹18,000')
  await page.getByTestId('select-joining').fill(dayAfter(21))
  await expect(page.getByTestId('select-pay')).toHaveValue('22000')
  await page.getByTestId('select-save').click()
  await expect(page.getByTestId('select-done')).toBeVisible()
  const href = await page.getByTestId('select-open-joiner').getAttribute('href')
  s.candidateId = Number(href.match(/joiners\/(\d+)/)[1])
  await page.getByTestId('select-open-joiner').click()
  await expect(page).toHaveURL(new RegExp(`/joiners/${s.candidateId}$`))
  await expect(page.getByTestId('joiner-detail')).toContainText(NAME)
})

test('HR: reports show the funnel and give a CSV', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/reports')
  await expect(page.getByTestId('reports-page')).toBeVisible()
  await page.getByTestId('report-vacancy').selectOption(String(s.vacancyId))
  await expect(page.getByTestId('funnel-applied')).toContainText('1')
  await expect(page.getByTestId('funnel-selected')).toContainText('1')
  const [dl] = await Promise.all([page.waitForEvent('download'), page.getByTestId('report-csv-funnel').click()])
  expect(dl.suggestedFilename()).toMatch(/\.csv$/)
  const text = await (await dl.createReadStream()).toArray().then((b) => Buffer.concat(b).toString('utf8'))
  expect(text.split('\n').length).toBeGreaterThan(1)
})

test('HR makes an agency link; the agency submits a candidate on the public page', async ({ page, loginAs, browser }) => {
  await loginAs('admin', `/hiring/vacancies/${s.vacancyId}`)
  await page.getByTestId('agency-link-open').click()
  await expect(page.getByTestId('agency-link-dialog')).toBeVisible()
  await page.getByTestId('agency-link-agency').selectOption({ index: 1 })
  await page.getByTestId('agency-link-make').click()
  const url = await page.getByTestId('agency-link-url').inputValue()
  expect(url).toMatch(/\/hiring\/agency\/[\w-]{16,}$/)

  const ctx = await browser.newContext()
  const pub = await ctx.newPage()
  await pub.goto(pathOf(url))
  await expect(pub.getByTestId('agency-page')).toContainText(TITLE)
  const who = `Suresh ${TAG} Patil`
  await pub.getByTestId('agency-name').fill(who)
  await pub.getByTestId('agency-phone').fill(newPhone())
  await pub.getByTestId('agency-resume').setInputFiles(resumeFile(`suresh-${TAG}.pdf`, ['Curriculum', 'Welder, 4 years']))
  await pub.getByTestId('agency-consent').check()
  await pub.getByTestId('agency-send').click()
  await expect(pub.getByTestId('agency-done')).toBeVisible()
  await expect(pub.getByTestId('agency-submission').filter({ hasText: who })).toBeVisible()
  await ctx.close()

  const pipe = await (await admin.get(`/api/recruit/vacancies/${s.vacancyId}/pipeline`)).json()
  const all = Object.values(pipe.stages).flat()
  expect(all.some((c) => c.name === who && c.source === 'agency')).toBeTruthy()
})
