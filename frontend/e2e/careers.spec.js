// Roadmap 29 D: the public careers pages in English, Hindi and Arabic (RTL); Meera (AI label, menu, jobs,
// "talk to a person"), HR taking the chat over in Conversations and the reply reaching the widget; phone layout.
import { test, expect, apiAs } from './fixtures.js'
import { ENTITY, tag, newPhone, openVacancy, closeVacancy, applicantCode, lastLogId, resumeFile, findApplicant } from './recruit.js'

const TAG = tag()
let admin, vac

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  vac = await openVacancy(admin, TAG)
})

test.afterAll(async () => {
  await closeVacancy(admin, vac?.id)
  await admin.dispose()
})

const noSideScroll = async (page) => {
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
}

test('careers page and job page in English, Hindi and Arabic (right to left)', async ({ browser }) => {
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(`/careers/${ENTITY}`)
  await expect(page.locator('h1')).toContainText('Jobs at')
  const card = page.getByTestId('careers-job-card').filter({ hasText: vac.title })
  await expect(card).toBeVisible()
  await expect(card).toContainText('16,000')
  await page.getByTestId('careers-search').fill(TAG)
  await page.getByTestId('careers-search').press('Enter')
  await expect(page.getByTestId('careers-job-card')).toHaveCount(1)

  await page.goto(`/careers/${ENTITY}?lang=hi`)
  await expect(page.locator('h1')).toContainText('में नौकरियाँ')
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi')
  await expect(page.locator('html')).toHaveAttribute('dir', 'ltr')
  await page.getByTestId('careers-job-card').filter({ hasText: vac.title }).click()
  await expect(page.getByTestId('job-detail')).toContainText('अभी आवेदन करें')
  await expect(page.getByTestId('job-detail')).toContainText('क्या आपके पास आईटीआई प्रमाणपत्र है?')
  await expect(page.getByTestId('job-detail')).toContainText('16,000')
  expect(await page.locator('script[type="application/ld+json"][data-careers-jsonld]').count()).toBe(1)

  await page.goto(`/careers/${ENTITY}/jobs/${vac.code}?lang=ar`)
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.locator('html')).toHaveAttribute('lang', 'ar')
  await expect(page.getByTestId('job-detail')).toContainText('قدّم الآن')
  await expect(page.getByTestId('job-detail')).toContainText('هل لديك شهادة')
  // a closed or unknown job says so
  await page.goto(`/careers/${ENTITY}/jobs/V-99999`)
  await expect(page.getByTestId('job-closed')).toBeVisible()
  expect(errors).toEqual([])
  await ctx.close()
})

test('Meera: AI label, the menu, jobs, then a person from HR answers in the widget', async ({ browser, page, loginAs }) => {
  test.setTimeout(120_000)
  const ctx = await browser.newContext()
  const pub = await ctx.newPage()
  await pub.goto(`/careers/${ENTITY}`)
  await pub.getByTestId('careers-chat').click()
  const panel = pub.getByTestId('meera-panel')
  await expect(panel).toBeVisible()
  await expect(pub.getByTestId('meera-ai-label')).toHaveText('AI assistant')
  await expect(pub.getByTestId('meera-reply').first()).toContainText('AI assistant')       // she says so first
  await expect(pub.getByTestId('meera-option').filter({ hasText: 'Find jobs' })).toBeVisible()
  await pub.getByTestId('meera-option').filter({ hasText: 'Find jobs' }).click()
  await expect(pub.getByTestId('meera-job').first()).toBeVisible()
  // asked in words
  const replies = await pub.getByTestId('meera-reply').count()
  await pub.getByTestId('meera-input').fill(`Any welder jobs? ${TAG}`)
  await pub.getByTestId('meera-send').click()
  await expect(pub.getByTestId('meera-reply')).toHaveCount(replies + 1, { timeout: 45_000 })
  await expect(pub.getByTestId('meera-job').filter({ hasText: vac.title }).last()).toBeVisible()
  // a person
  await pub.getByTestId('meera-person').click()
  await expect(pub.getByTestId('meera-handover')).toBeVisible()
  const ask = `Please call me, ${TAG}`
  await pub.getByTestId('meera-input').fill(ask)
  await pub.getByTestId('meera-send').click()
  await expect(pub.getByTestId('meera-mine').filter({ hasText: ask })).toBeVisible()

  // HR's inbox
  await loginAs('admin', '/hiring/conversations')
  await expect(page.getByTestId('conversations-page')).toBeVisible()
  await page.getByTestId('conv-needs-filter').check()
  const row = page.getByTestId('conv-thread-row').filter({ hasText: ask })
  await expect(row).toBeVisible({ timeout: 20_000 })
  await expect(row.getByTestId('conv-needs-hr')).toBeVisible()
  await row.click()
  const thread = page.getByTestId('conv-thread')
  await expect(thread).toBeVisible()
  await expect(thread.getByTestId('conv-message').filter({ hasText: ask })).toBeVisible()
  if (await page.getByTestId('conv-takeover').isVisible()) await page.getByTestId('conv-takeover').click()
  await expect(page.getByTestId('conv-handback')).toBeVisible()
  const answer = `Hello, this is HR (${TAG}). We will call you today.`
  await page.getByTestId('conv-text').fill(answer)
  await page.getByTestId('conv-send').click()
  await expect(thread.getByTestId('conv-message').filter({ hasText: answer })).toBeVisible()

  // the widget polls (every 20 s) and shows HR's reply
  await expect(pub.getByTestId('meera-reply').filter({ hasText: answer })).toBeVisible({ timeout: 45_000 })
  await ctx.close()
})

test('Meera takes an application in the chat: consent, phone code, resume, the screening question, pay', async ({ browser }) => {
  test.setTimeout(180_000)
  const name = `Sunil ${TAG.replace(/\d/g, (d) => 'abcdefghij'[d])} Pawar`     // Meera takes no digits in a name
  const phone = newPhone()
  const ctx = await browser.newContext()
  const pub = await ctx.newPage()
  await pub.goto(`/careers/${ENTITY}`)
  await pub.getByTestId('careers-chat').click()
  await expect(pub.getByTestId('meera-panel')).toBeVisible()
  await expect(pub.getByTestId('meera-option').first()).toBeVisible()
  const replies = pub.getByTestId('meera-reply')
  const option = (label) => pub.getByTestId('meera-option').filter({ hasText: new RegExp(`^${label}$`) })
  const said = (text) => expect(replies.filter({ hasText: text }).last()).toBeVisible({ timeout: 45_000 })
  const type = async (text) => {
    await pub.getByTestId('meera-input').fill(text)
    await pub.getByTestId('meera-send').click()
  }
  await type(`Tell me about ${vac.code}`)
  await expect(option('Apply for this job')).toBeVisible({ timeout: 45_000 })
  await option('Apply for this job').click()
  await said('Do you agree?')
  await option('I agree').click()
  await said('Your full name, please.')
  await type(name)
  await said('Your mobile number, please.')
  const before = await lastLogId(admin)
  await type(phone)
  await said('I sent a 6-digit code')
  await type(await applicantCode(admin, phone, before))
  await said('May we contact you about other jobs')
  await option('Yes').click()
  await said('send it with the attach button')
  await expect(pub.getByTestId('meera-upload')).toBeVisible()
  await pub.locator('#meera-file').setInputFiles(resumeFile(`sunil-${TAG}.pdf`, ['Curriculum', name, 'MIG welder, 7 years', 'ITI Welder']))
  await said('Thank you, I got your resume.')
  await expect(pub.getByTestId('meera-upload')).toBeHidden()
  await said('Do you have an ITI certificate?')
  await option('Yes').click()
  await said('What pay do you expect')
  await type('19000')
  await said(/Thank you, Sunil\. (Your answers fit|Our HR team will look)/)
  await expect(pub.getByTestId('meera-error')).toHaveCount(0)
  await ctx.close()

  const a = await findApplicant(admin, name)
  expect(a, 'the applicant is made').toBeTruthy()
  const full = await (await admin.get(`/api/recruit/applicants/${a.id}`)).json()
  expect(full.source).toBe('meera')
  expect(full.phone_verified_at).toBeTruthy()
  expect(full.pool_consent).toBe(true)
  expect(full.files.some((f) => f.kind === 'resume')).toBeTruthy()
  const app = full.applications.find((x) => x.vacancy_id === vac.id)
  expect(app).toBeTruthy()
  const detail = await (await admin.get(`/api/recruit/applications/${app.id}`)).json()
  expect(detail.answers.find((x) => x.kind === 'yes_no')?.answer).toBe('yes')
  expect(Number(detail.expected_pay ?? full.expected_pay)).toBe(19000)
})

test('@mobile the apply form is filled and sent on a phone', async ({ page }) => {
  const name = `Ajay ${TAG} Mobile`
  const phone = newPhone()
  await page.goto(`/careers/${ENTITY}/jobs/${vac.code}`)
  await expect(page.getByTestId('job-apply-form')).toBeVisible()
  await page.getByTestId('apply-name').fill(name)
  await page.getByTestId('apply-phone').fill(phone)
  const before = await lastLogId(admin)
  await page.getByTestId('apply-send-code').tap()
  await expect(page.getByTestId('apply-code')).toBeVisible()
  await page.getByTestId('apply-code').fill(await applicantCode(admin, phone, before))
  await expect(page.getByTestId('apply-code-ok')).toBeVisible()
  await page.locator('fieldset[id^="apply-q-"]').getByText('Yes', { exact: true }).tap()
  await page.getByTestId('apply-resume').setInputFiles(resumeFile(`ajay-${TAG}.pdf`, ['Curriculum', name, 'Welder, 3 years']))
  await page.getByTestId('apply-consent').check()
  await noSideScroll(page)
  await page.getByTestId('apply-submit').tap()
  await expect(page.getByTestId('apply-success')).toBeVisible({ timeout: 45_000 })
  await noSideScroll(page)
  await page.getByTestId('apply-status-link').tap()
  await expect(page.getByTestId('status-application')).toContainText(vac.title)
  await noSideScroll(page)
  const a = await findApplicant(admin, name)
  expect(a, 'the applicant is made').toBeTruthy()
})

test('@mobile careers list, job page and Meera fit a phone', async ({ page }) => {
  await page.goto(`/careers/${ENTITY}`)
  const card = page.getByTestId('careers-job-card').filter({ hasText: vac.title })
  await expect(card).toBeVisible()
  await noSideScroll(page)
  await card.click()
  await expect(page.getByTestId('job-apply-form')).toBeVisible()
  await noSideScroll(page)
  await page.getByTestId('meera-open').click()
  const panel = page.getByTestId('meera-panel')
  await expect(panel).toBeVisible()
  const box = await panel.boundingBox()
  const vp = page.viewportSize()
  expect(box.width).toBeGreaterThanOrEqual(vp.width - 1)                // full screen on a phone
  await expect(page.getByTestId('meera-option').first()).toBeVisible()
})

test('@mobile Arabic job page on a phone is right to left and fits', async ({ page }) => {
  await page.goto(`/careers/${ENTITY}/jobs/${vac.code}?lang=ar`)
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.getByTestId('job-apply-form')).toBeVisible()
  await noSideScroll(page)
})
