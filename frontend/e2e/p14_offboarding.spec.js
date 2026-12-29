// §80 (phase 14): the SOP's offboarding details. HR sets the SOP's exit interview form and the counselling text in
// Exit Settings; a redundancy: counselling shared when it opens, the manager's meeting then HR's, the pension notice
// with the statement due, the separation checklist sent for signature, the fixed asset notice for Finance; the person
// on a phone (also in Arabic) sees the meetings, the counselling and the checklist, and fills the six-section form;
// an absence alert needs the manager's and the next of kin's confirmation before the exit; a death's F&F split among
// the nominees and the notice shown. axe on the new screens. Shared settings are put back in afterAll.
import AxeBuilder from '@axe-core/playwright'
import { test, expect, apiAs, apiLogin, dbValue } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
let admin, boss, worker, absent, gone, saved, redundancyId

test.describe.configure({ mode: 'serial' })

const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10) }

async function person(role, extra = {}) {
  const email = `p14.${role}.${TAG}.${Math.random().toString(36).slice(2, 5)}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `P14 ${role} ${TAG} ${Math.random().toString(36).slice(2, 4)}`,
    email, password: 'Welcome@123', role, designation: 'QA', monthly_salary: 30000, ...extra } })
  expect(r.status(), await r.text()).toBe(201)
  return { ...(await r.json()), creds: { email, password: 'Welcome@123' } }
}

async function signIn(page, creds, path, lang) {
  const s = await apiLogin(creds)
  await page.addInitScript(({ s, lang }) => {
    localStorage.setItem('token', s.token); localStorage.setItem('refresh_token', s.refresh)
    localStorage.setItem('user', JSON.stringify(s.user))
    if (lang) localStorage.setItem('lang', lang)
  }, { s, lang })
  await page.goto(path)
}

async function axe(page) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

const noSideScroll = async (page) => expect(await page.evaluate(() =>
  document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1)

test.beforeAll(async () => {
  admin = await apiAs('admin')
  saved = await (await admin.get('/api/exits/settings')).json()
  boss = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
  absent = await person('employee', { reporting_manager_id: boss.id })
  gone = await person('employee', { reporting_manager_id: boss.id })
})

test.afterAll(async () => {
  if (saved) {
    await admin.put('/api/exits/settings', { data: {
      interview_form: saved.interview_form || {}, counselling_text: saved.counselling?.text || '',
      pension_statement_days: saved.pension_statement_days ?? 5,
    } }).catch(() => {})
  }
  await admin.dispose()
})

test('HR sets the SOP exit interview form and the counselling text in Exit Settings', async ({ page, loginAs }) => {
  await loginAs('admin', '/exits')
  await page.getByTestId('ex-settings-open').click()
  await expect(page.getByTestId('p14-exit-settings')).toBeVisible()
  await page.getByTestId('p14-exit-settings-own').check()
  await page.getByTestId('p14-exit-settings-sop').click()
  await expect(page.getByTestId('p14-exit-form-section-5')).toBeVisible()
  await expect(page.getByTestId('p14-exit-form-1-title')).toHaveValue('The Job')
  await page.getByTestId('p14-exit-counselling-text').fill(`Counselling line ${TAG}: call 555-0100. Financial advice on request.`)
  await page.getByTestId('p14-exit-statement-days').fill('5')
  await axe(page)
  await page.getByTestId('p14-exit-settings-save').click()
  await expect(page.getByTestId('p14-exit-settings-saved')).toContainText('6 sections')
  const s = await (await admin.get('/api/exits/settings')).json()
  expect(s.interview_form.sections.map((x) => x.title)).toEqual(['Reasons for Leaving', 'The Job', 'Remuneration and Benefits',
    'The Company', 'Supervisor / Manager', 'Senior Management'])
  expect(s.counselling.text).toContain(TAG)
})

test('a redundancy: counselling shared, the manager then HR, the pension notice, the checklist, the asset notice', async ({ page, loginAs }) => {
  const r = await admin.post('/api/exits', { data: { employee_id: worker.id, kind: 'redundancy', reason: `Role closed ${TAG}`,
    last_day: day(40) } })
  expect(r.status(), await r.text()).toBe(201)
  redundancyId = (await r.json()).id
  await loginAs('admin', `/exits/${redundancyId}`)
  await expect(page.getByTestId('p14-exit-counselling-shared')).toBeVisible()
  await expect(page.getByTestId('p14-exit-meeting-hr-blocked')).toBeVisible()
  await page.getByTestId('p14-exit-meeting-manager-at').fill(`${day(2)}T10:00`)
  await page.getByTestId('p14-exit-meeting-manager-place').fill(`Manager's cabin ${TAG}`)
  await page.getByTestId('p14-exit-meeting-manager-send').click()
  await expect(page.getByTestId('p14-exit-meeting-manager-sent')).toContainText('Invite sent')
  await page.getByTestId('p14-exit-meeting-hr-at').fill(`${day(2)}T09:00`)               // before the manager's: refused
  await page.getByTestId('p14-exit-meeting-hr-send').click()
  await expect(page.locator('#p14-exit-meeting-hr-at-error')).toBeVisible()
  await page.getByTestId('p14-exit-meeting-hr-at').fill(`${day(3)}T11:00`)
  await page.getByTestId('p14-exit-meeting-hr-place').fill('HR Room 2')
  await page.getByTestId('p14-exit-meeting-hr-send').click()
  await expect(page.getByTestId('p14-exit-meeting-hr-sent')).toContainText('Invite sent')

  await page.getByTestId('p14-exit-pension-type').selectOption('redundancy')
  await page.getByTestId('p14-exit-pension-plan').fill(`PL-${TAG}`)
  await page.getByTestId('p14-exit-pension-make').click()
  await expect(page.getByTestId('p14-exit-pension-due')).toContainText('working days')
  const x = await (await admin.get(`/api/exits/${redundancyId}`)).json()
  expect(x.pension.type).toBe('redundancy')
  const j = await (await admin.get(`/api/journeys/${x.journey_id}`)).json()
  expect(j.tasks.find((t) => t.title === "Pension administrator's statement received").due_date).toBe(x.pension.statement_due)
  const titles = j.tasks.map((t) => t.title)
  for (const t of ['Collect the toll pass', 'Collect the name badge', 'Health card kept or destroyed',
    'Cancel or transfer home security and vehicle tracking', 'Redundancy meeting with the manager', 'Redundancy meeting with HR']) {
    expect(titles).toContain(t)
  }

  await page.getByTestId('p14-exit-checklist-send').click()
  await expect(page.getByTestId('p14-exit-checklist-state')).toContainText('Waiting for their signature')
  await page.getByTestId('p14-exit-fixed-asset-make').click()
  await expect(page.getByTestId('p14-exit-fixed-asset-made')).toBeVisible()
  await axe(page)
})

test('the person sees the meetings, the counselling and the checklist on a phone, and fills the form', async ({ browser }) => {
  for (const lang of ['ar', null]) {                          // Arabic first: the English run sends the form
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
    const page = await ctx.newPage()
    await signIn(page, worker.creds, '/my-exit', lang)
    await expect(page.getByTestId('p14-exit-my-meeting-manager')).toContainText(`Manager's cabin ${TAG}`)
    await expect(page.getByTestId('p14-exit-my-meeting-hr')).toContainText('HR Room 2')
    await expect(page.getByTestId('p14-exit-my-counselling-text')).toContainText('555-0100')
    await expect(page.getByTestId('p14-exit-my-checklist')).toBeVisible()
    await expect(page.getByTestId('p14-exit-iv-job')).toBeVisible()
    if (lang === 'ar') await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
    await noSideScroll(page)
    await axe(page)
    if (!lang) {
      await page.getByTestId('p14-exit-iv-reasons-opt-0').check()
      await page.locator('label[for="p14-exit-iv-job-0-3"]').click()              // the styled radio's label
      await expect(page.getByTestId('p14-exit-iv-job-0-4')).toBeChecked()
      await page.getByTestId('p14-exit-iv-job-comments').fill('More training would help')
      await page.getByTestId('iv-send').click()
      await expect(page.getByTestId('iv-thanks')).toBeVisible()
    }
    await ctx.close()
  }
  const x = await (await admin.get(`/api/exits/${redundancyId}`)).json()
  expect(x.interview.answers.job.ratings['0']).toBe(4)
  expect(x.interview.answers.reasons.choices).toEqual(['Higher salary'])
})

test('HR reads the form answers on the exit', async ({ page, loginAs }) => {
  await loginAs('admin', `/exits/${redundancyId}`)
  await expect(page.getByTestId('p14-exit-iv-section-job')).toContainText('Strongly Agree')
  await expect(page.getByTestId('p14-exit-iv-section-job')).toContainText('More training would help')
})

test('an absence alert needs the manager and the next of kin before the exit starts', async ({ page, loginAs }) => {
  const aid = dbValue(`insert into exit_alerts (employee_id, kind, on_date, days, status, created_at)
    values (${absent.id}, 'abandonment', current_date - 6, 4, 'open', now()) returning id`).split('\n')[0]
  await loginAs('admin', '/exits?tab=alerts')
  await expect(page.getByTestId(`alert-row-${aid}`)).toBeVisible()
  await expect(page.getByTestId(`alert-start-${aid}`)).toBeDisabled()
  await expect(page.getByTestId(`p14-exit-start-hint-${aid}`)).toBeVisible()
  await page.getByTestId(`p14-exit-confirm-manager-${aid}`).click()
  await expect(page.getByTestId('p14-exit-confirm-name')).toHaveValue(boss.name)
  await page.getByTestId('p14-exit-confirm-how').selectOption('in_person')
  await axe(page)
  await page.getByTestId('p14-exit-confirm-save').click()
  await expect(page.getByTestId(`p14-exit-confirm-manager-${aid}-done`)).toContainText('In person')
  await page.getByTestId(`p14-exit-confirm-kin-${aid}`).click()
  await page.getByTestId('p14-exit-confirm-name').fill(`Kin ${TAG}`)
  await page.getByTestId('p14-exit-confirm-relation').fill('Brother')
  await page.getByTestId('p14-exit-confirm-save').click()
  await expect(page.getByTestId(`p14-exit-confirm-kin-${aid}-done`)).toContainText(`Kin ${TAG}`)
  await page.getByTestId(`alert-start-${aid}`).click()
  await page.getByTestId('alert-start-confirm-ok').click()
  await expect(page).toHaveURL(/\/exits\/\d+$/)
  await expect(page.getByTestId('p14-exit-abandon-confirms')).toContainText(`Kin ${TAG}`)
  await expect(page.getByTestId('p14-exit-email')).toBeVisible()
})

test("a death's F&F is split among the nominees and the notice is shown", async ({ page, loginAs }) => {
  const r = await admin.post('/api/exits', { data: { employee_id: gone.id, kind: 'death', last_day: day(-1) } })
  expect(r.status(), await r.text()).toBe(201)
  const id = (await r.json()).id
  const made = await admin.post(`/api/exits/${id}/settlement`, { data: { override: 'The family asked to settle now' } })
  expect(made.status(), await made.text()).toBe(201)
  await loginAs('admin', `/exits/${id}`)
  await page.getByTestId('p14-exit-split-edit').click()
  await page.getByTestId('p14-exit-split-name-0').fill(`Nominee A ${TAG}`)
  await page.getByTestId('p14-exit-split-share-0').fill('60')
  await page.getByTestId('p14-exit-split-add').click()
  await page.getByTestId('p14-exit-split-name-1').fill(`Nominee B ${TAG}`)
  await page.getByTestId('p14-exit-split-share-1').fill('30')
  await page.getByTestId('p14-exit-split-save').click()
  await expect(page.getByTestId('p14-exit-split-error')).toContainText('100 %')               // 90 %: refused here
  await page.getByTestId('p14-exit-split-share-1').fill('40')
  await page.getByTestId('p14-exit-split-save').click()
  await expect(page.getByTestId('p14-exit-split-line-1')).toContainText(`Nominee B ${TAG}`)
  await axe(page)
  await page.getByTestId('p14-exit-notice-show').click()
  await expect(page.getByTestId('p14-exit-notice-state')).toBeVisible()
  const x = await (await admin.get(`/api/exits/${id}`)).json()
  expect(x.notice_emailed).toBeTruthy()
})
