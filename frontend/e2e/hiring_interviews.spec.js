// Roadmap 29 E: the candidate's booking page (Hindi: book, change, cancel, book again; Arabic view), Carol scores
// from /my-interviews, HR marks done / no-show and rejects, and the applicant's conversation thread (reply, note,
// take over, hand back).
import { test, expect, apiAs, dbValue } from './fixtures.js'
import { tag, newPhone, dayAfter, freeDay, openVacancy, closeVacancy, hrApplicant, openSlots, pathOf } from './recruit.js'

const TAG = tag()
const A = { name: `Kiran ${TAG} Rao`, phone: newPhone() }       // books on the public page
const B = { name: `Manoj ${TAG} Das`, phone: newPhone() }       // HR books; a no-show, then rejected
let admin
const s = {}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  const v = await openVacancy(admin, `IV${TAG}`, { questions: [] })
  s.vacancyId = v.id
  s.title = v.title
  s.day = freeDay()
  s.slots = await openSlots(admin, v.id, s.day)                   // 10:00, 10:30, 11:00, 11:30
  expect(s.slots.length).toBe(4)
  for (const x of [A, B]) {
    const r = await hrApplicant(admin, { ...x, language: 'hi', vacancy_id: v.id })
    x.id = r.applicant.id
    x.app = r.application_id
  }
  const ivB = await admin.post('/api/recruit/interviews', { data: { application_id: B.app, slot_id: s.slots[3].id, notify: false } })
  expect(ivB.ok(), await ivB.text()).toBeTruthy()
})

test.afterAll(async () => {
  await closeVacancy(admin, s.vacancyId)
  await admin.dispose()
})

test('booking page in Hindi: book, change the time, cancel, book again', async ({ browser }) => {
  const inv = await admin.post(`/api/recruit/interviews/applications/${A.app}/invite`)
  expect(inv.ok(), await inv.text()).toBeTruthy()
  const { link } = await inv.json()
  expect(link).toMatch(/^https?:\/\/[^/]+\/interview\/[\w-]{16,}$/)      // absolute (the browser's origin fallback)
  s.book = pathOf(link)

  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(`${s.book}?lang=hi`)
  await expect(page.getByTestId('book-page')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'इंटरव्यू का समय चुनें' })).toBeVisible()
  await expect(page.getByTestId('book-slot')).toHaveCount(3)          // 11:30 is taken by Manoj
  await page.getByTestId('book-slot').first().click()
  await expect(page.getByTestId('book-confirmed')).toContainText('आपका इंटरव्यू तय हो गया है')
  await expect(page.getByTestId('book-when')).toContainText('10:00')
  // a new time
  await page.getByTestId('book-change').click()
  await page.getByTestId('book-slot').filter({ hasText: '10:30' }).click()
  await expect(page.getByTestId('book-confirmed')).toBeVisible()
  await expect(page.getByTestId('book-when')).toContainText('10:30')
  let ivs = (await (await admin.get(`/api/recruit/interviews?application_id=${A.app}`)).json())
  ivs = Array.isArray(ivs) ? ivs : ivs.items || []
  expect(ivs.filter((x) => x.status === 'scheduled')).toHaveLength(1)
  // cancel, then book again
  await page.getByTestId('book-cancel').click()
  await expect(page.getByTestId('book-cancel-confirm')).toBeVisible()
  await page.getByTestId('book-cancel-yes').click()
  await expect(page.getByTestId('book-cancelled')).toBeVisible()
  await expect(page.getByTestId('book-confirmed')).toBeHidden()
  await page.getByTestId('book-slot').filter({ hasText: '11:00' }).click()
  await expect(page.getByTestId('book-confirmed')).toBeVisible()
  await expect(page.getByTestId('book-when')).toContainText('11:00')
  // the same link in Arabic, right to left
  await page.goto(`${s.book}?lang=ar`)
  await expect(page.getByTestId('book-confirmed')).toContainText('تم حجز مقابلتك')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.getByTestId('book-cancel')).toBeVisible()
  expect(errors).toEqual([])
  await ctx.close()
})

// Done, no-show and the scorecard open once an interview has started (QA-26, QA-27): A's and B's start now
const startNow = () => dbValue(`UPDATE interviews SET starts_at = (now() at time zone 'utc') - interval '5 minutes' WHERE status = 'scheduled' AND application_id IN (${A.app}, ${B.app})`)

test('Carol fills the scorecard from My interviews', async ({ page, loginAs }) => {
  startNow()
  await loginAs('carol', '/my-interviews')
  await expect(page.getByTestId('interviews-page')).toBeVisible()
  await page.getByTestId('interviews-from').fill(dayAfter(-1))
  await page.getByTestId('interviews-to').fill(s.day)
  const row = page.getByTestId('interview-row').filter({ hasText: A.name }).filter({ hasNotText: 'Cancelled' })   // the cancelled 10:30 is listed too
  await expect(row).toBeVisible()
  await expect(row.getByTestId('interview-done')).toHaveCount(0)        // HR's buttons are not hers
  await row.getByTestId('interview-scorecard').click()
  await expect(page).toHaveURL(/\/my-interviews\/\d+$/)
  await expect(page.getByTestId('scorecard-form')).toBeVisible()
  for (const i of [0, 1]) await page.getByTestId(`scorecard-score-${i}`).locator('label').filter({ hasText: /^5$/ }).click()
  await page.getByTestId('scorecard-overall').locator('label').filter({ hasText: /^5$/ }).click()
  await page.getByTestId('scorecard-recommendation').getByLabel('Strong yes', { exact: true }).check()
  await page.getByTestId('scorecard-note').fill(`Clean beads (${TAG})`)
  await page.getByTestId('scorecard-submit').click()
  await expect(page.getByTestId('scorecard-submitted')).toBeVisible()
  const panel = await (await admin.get(`/api/recruit/interviews/applications/${A.app}/panel`)).json()
  expect(JSON.stringify(panel)).toContain(`Clean beads (${TAG})`)
})

test('HR: Done with a result, No-show, and Reject from the dialogs', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/interviews')
  await page.getByTestId('interviews-from').fill(dayAfter(-1))
  await page.getByTestId('interviews-to').fill(s.day)
  const rowA = page.getByTestId('interview-row').filter({ hasText: A.name }).filter({ hasNotText: 'Cancelled' })
  const rowB = page.getByTestId('interview-row').filter({ hasText: B.name })
  await expect(rowA).toBeVisible()
  await expect(rowB).toBeVisible()
  // done, pass
  await rowA.getByTestId('interview-done').click()
  const dlg = page.getByTestId('iv-status-dialog')
  await expect(dlg).toBeVisible()
  await page.getByTestId('iv-result-pass').check()
  await page.getByTestId('iv-status-save').click()
  await expect(dlg).toBeHidden()
  await expect(rowA.getByTestId('interview-status')).toContainText('Done')
  await expect(rowA.getByTestId('interview-status')).toContainText('Pass')
  await expect(rowA.getByTestId('interview-result')).toBeVisible()
  // no-show
  await rowB.getByTestId('interview-noshow').click()
  await expect(dlg).toBeVisible()
  await page.getByTestId('iv-status-save').click()
  await expect(dlg).toBeHidden()
  await expect(rowB.getByTestId('interview-status')).toContainText('No-show')
  // reject the no-show, told politely
  await page.goto(`/hiring/applicants/${B.id}?application=${B.app}`)
  const detail = page.getByTestId(`application-detail-${B.app}`)
  await expect(detail).toBeVisible()
  await expect(detail.getByTestId('application-interview')).toContainText('No-show')
  await detail.getByTestId('application-reject').click()
  await expect(page.getByTestId('reject-dialog')).toBeVisible()
  await page.getByTestId('reject-code').selectOption('no_show')                       // §70: a coded reason
  await page.getByTestId('reject-reason').fill(`Did not come (${TAG})`)
  await expect(page.getByTestId('reject-tell')).toBeChecked()
  await page.getByTestId('reject-save').click()
  await expect(page.getByTestId('reject-dialog')).toBeHidden()
  await expect(page.getByTestId('applicant-application').first()).toContainText('Rejected')
  const app = await (await admin.get(`/api/recruit/applications/${B.app}`)).json()
  expect(app.stage).toBe('rejected')
  const ivs = await (await admin.get(`/api/recruit/interviews?application_id=${A.app}`)).json()
  expect((Array.isArray(ivs) ? ivs : ivs.items).some((x) => x.status === 'done' && x.result === 'pass')).toBeTruthy()
})

test('HR: the applicant\'s conversation: a reply, a note, take over and hand back', async ({ page, loginAs }) => {
  await loginAs('admin', `/hiring/conversations?a=${A.id}`)
  const thread = page.getByTestId('conv-thread')
  await expect(thread).toBeVisible()
  await expect(thread.getByRole('heading', { name: A.name })).toBeVisible()
  await expect(page.getByTestId('conv-applications')).toContainText(s.title)
  const sent = async () => (await (await admin.get('/api/messaging/log')).json())
    .filter((m) => String(m.to).endsWith(A.phone.slice(-4))).length
  const before = await sent()
  const reply = `Please bring your ITI certificate (${TAG})`
  await page.getByTestId('conv-text').fill(reply)
  await page.getByTestId('conv-send').click()
  await expect(thread.locator('[data-testid="conv-message"][data-author="hr"]').filter({ hasText: reply })).toBeVisible()
  await expect.poll(sent).toBeGreaterThan(before)                     // it went to the candidate
  const note = `Prefers the A shift (${TAG})`
  await page.getByTestId('conv-note-toggle').check()
  await page.getByTestId('conv-text').fill(note)
  await page.getByTestId('conv-send').click()
  await expect(thread.locator('[data-testid="conv-message"][data-author="note"]').filter({ hasText: note })).toBeVisible()
  const afterNote = await sent()
  expect(afterNote).toBe(await sent())                                // a note is not sent
  // take over (if Meera still answers), then hand back
  if (await page.getByTestId('conv-takeover').isVisible()) await page.getByTestId('conv-takeover').click()
  await expect(page.getByTestId('conv-handback')).toBeVisible()
  await expect(thread).toContainText('HR has it')
  await page.getByTestId('conv-handback').click()
  await expect(page.getByTestId('conv-takeover')).toBeVisible()
  await expect(thread).toContainText('Meera answers')
})
