// §77 (§66 phase 11): SOP leftovers. A resignation with its signed letter on a phone, HR opens it, replaces it and
// adds one given on paper; HR makes the termination letter and the labour office notice (a draft), keeps a welfare
// amount, sets an early probation reminder; the joiner accepts a policy on the join link (phone) and HR sees it;
// document category settings fill a review date; JD template versions, the JD PDF and a manager's proposals (returned,
// withdrawn, approved from the Inbox link, counted on the Templates tab); an employee applies for an internal job
// (phone), is marked on the pipeline and withdraws; the two-step level and the face match threshold; a privacy
// request from My Privacy through the Inbox to Done. axe on the new screens.
import AxeBuilder from '@axe-core/playwright'
import { request } from '@playwright/test'
import { test, expect, apiAs, apiLogin, candidateCode, signAndSendOffer, useTestMessaging, SIGNATURE } from './fixtures.js'
import { makePdf, openVacancy, closeVacancy } from './recruit.js'

const API_URL = process.env.E2E_API_URL || 'http://127.0.0.1:8051'
const TAG = Math.random().toString(36).slice(2, 7)
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')
let admin, boss, worker, fired, leaver, asker, applicant, entityId, resignId
const S = {}

test.describe.configure({ mode: 'serial' })

const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10) }

async function person(role, extra = {}) {
  const email = `p11.${role}.${TAG}.${Math.random().toString(36).slice(2, 5)}@company.com`
  const r = await admin.post('/api/employees', { data: { name: `P11 ${role} ${TAG} ${Math.random().toString(36).slice(2, 4)}`,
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

async function phone(browser) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  return { ctx, page: await ctx.newPage() }
}

const noSideScroll = async (page) => expect(await page.evaluate(() =>
  document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1)

test.beforeAll(async () => {
  admin = await apiAs('admin')
  boss = await person('manager')
  worker = await person('employee', { reporting_manager_id: boss.id })
  fired = await person('employee', { reporting_manager_id: boss.id })
  leaver = await person('employee', { reporting_manager_id: boss.id })
  asker = await person('employee')
  applicant = await person('employee', { reporting_manager_id: boss.id, phone: `+9198${Math.floor(10_000_000 + Math.random() * 89_999_999)}` })
  entityId = (await (await admin.get('/api/org/entities')).json())[0].id
})

test.afterAll(async () => {
  if (S.tpl) {
    for (const p of (await (await admin.get('/api/recruit/template-proposals?status=pending')).json()).filter((x) => x.template_id === S.tpl.id)) {
      await admin.post(`/api/recruit/template-proposals/${p.id}/return`, { data: { note: 'E2E tidy' } }).catch(() => {})
    }
    await admin.post(`/api/recruit/templates/${S.tpl.id}/archive`).catch(() => {})
  }
  if (S.vac) await closeVacancy(admin, S.vac.id)
  await admin.put('/api/recruit/settings', { data: { internal_tell_manager: false } }).catch(() => {})
  await admin.dispose()
})

// ─────────────────────────────────────────────────────────────── offboarding

test('an employee resigns on a phone with the signed letter, and HR opens it', async ({ browser, page, loginAs }) => {
  const { ctx, page: mobile } = await phone(browser)
  await signIn(mobile, worker.creds, '/my-exit')
  await mobile.locator('#rs-reason-code').selectOption('better_pay')
  await mobile.locator('#rs-reason').fill(`Moving to another city ${TAG}`)
  await mobile.locator('#rs-last-day').fill(day(40))
  await mobile.getByTestId('p11-rs-letter').setInputFiles({ name: 'letter.png', mimeType: 'image/png', buffer: PNG })
  await expect(mobile.getByTestId('p11-rs-letter-name')).toContainText('letter.png')
  await mobile.getByTestId('rs-continue').click()
  await expect(mobile.getByTestId('p11-rs-confirm-letter')).toBeVisible()
  await mobile.getByTestId('rs-send').click()
  await expect(mobile.getByTestId('p11-my-letter-name')).toContainText('letter.png')
  await noSideScroll(mobile)
  await ctx.close()
  const me = await apiAs(worker.creds)
  resignId = (await (await me.get('/api/exits/me')).json()).exit.id
  await me.dispose()

  await loginAs('admin', `/exits/${resignId}`)
  await expect(page.getByTestId('exit-detail')).toBeVisible()
  await expect(page.getByTestId('p11-ex-resign-letter-name')).toContainText('letter.png')
  const seen = page.waitForResponse((r) => r.url().includes(`/api/exits/${resignId}/resignation-letter`) && r.request().method() === 'GET')
  await page.getByTestId('p11-ex-resign-letter-view').click()
  expect((await seen).status()).toBe(200)
  await expect(page.getByTestId('receipt-close')).toHaveAccessibleName('Close the file')
})

test('HR replaces the signed letter, and adds the one a person gave on paper', async ({ page, loginAs }) => {
  await loginAs('admin', `/exits/${resignId}`)
  const box = page.getByTestId('p11-ex-resign-letter')
  await expect(box.getByTestId('p11-ex-resign-letter-name')).toHaveText('letter.png')
  await box.getByTestId('p11-ex-resign-letter-add').setInputFiles({ name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('not a letter') })
  await expect(page.locator('#p11-ex-resign-letter-add-error')).toContainText('A photo (JPG, PNG, WebP) or a PDF')
  await box.getByTestId('p11-ex-resign-letter-add').setInputFiles({ name: 'signed.pdf', mimeType: 'application/pdf', buffer: makePdf([`I resign ${TAG}`]) })
  const ask = page.getByTestId('p11-ex-resign-replace-confirm')
  await expect(ask).toContainText('letter.png')                                          // names the letter it deletes
  await ask.getByTestId('p11-ex-resign-replace-confirm-ok').click()
  await expect(ask).toBeHidden()
  await expect(page.getByText('Resignation letter replaced')).toBeVisible()
  await expect(box.getByTestId('p11-ex-resign-letter-name')).toHaveText('signed.pdf')
  await expect(page.locator('#p11-ex-resign-letter-add-error')).toHaveCount(0)
  expect((await (await admin.get(`/api/exits/${resignId}`)).json()).resignation_file.name).toBe('signed.pdf')

  const quitter = await person('employee', { reporting_manager_id: boss.id })
  const me = await apiAs(quitter.creds)
  const r = await me.post('/api/exits/resign', { data: { reason_code: 'family', requested_last_day: day(45) } })
  expect(r.status(), await r.text()).toBe(201)
  const id = (await r.json()).id
  await me.dispose()
  await page.goto(`/exits/${id}`)
  await expect(page.getByTestId('p11-ex-resign-letter-none')).toBeVisible()
  await page.getByTestId('p11-ex-resign-letter-add').setInputFiles({ name: 'paper.png', mimeType: 'image/png', buffer: PNG })
  await expect(page.getByText('Resignation letter added')).toBeVisible()
  await expect(page.getByTestId('p11-ex-resign-letter-name')).toHaveText('paper.png')
  await expect(page.getByTestId('p11-ex-resign-replace-confirm')).toHaveCount(0)        // nothing replaced: no question
  expect((await (await admin.get(`/api/exits/${id}`)).json()).resignation_file.name).toBe('paper.png')
})

test('HR makes the termination letter and the labour office notice, a draft for HR', async ({ page, loginAs }) => {
  const t = await admin.post('/api/exits', { data: { employee_id: fired.id, kind: 'termination', reason: `Policy breach ${TAG}`,
    last_day: day(5) } })
  expect(t.status(), await t.text()).toBe(201)
  const termId = (await t.json()).id
  await loginAs('admin', `/exits/${termId}`)
  await page.getByTestId('p11-ex-letter-make-termination').click()
  await expect(page.getByTestId('ex-letter-termination')).toBeVisible()

  const r = await admin.post('/api/exits', { data: { employee_id: leaver.id, kind: 'redundancy', reason: `Line closed ${TAG}`,
    last_day: day(30) } })
  expect(r.status(), await r.text()).toBe(201)
  const redId = (await r.json()).id
  await page.goto(`/exits/${redId}`)
  await page.getByTestId('p11-ex-letter-make-labour_notice').click()
  await expect(page.getByTestId('ex-letter-labour_notice')).toContainText(/draft/i)
  const docId = (await (await admin.get(`/api/exits/${redId}`)).json()).letters.labour_notice
  expect((await admin.post(`/api/documents/${docId}/publish`)).status()).toBe(409)          // never to the person
})

test('Exit Settings keep a welfare amount per company', async ({ page, loginAs }) => {
  await loginAs('admin', '/exits')
  await page.getByTestId('ex-settings-open').click()
  const box = page.getByTestId(`p11-ex-welfare-${entityId}`)
  await box.fill('25000')
  await page.getByTestId('ex-settings-save').click()
  await expect.poll(async () => (await (await admin.get('/api/exits/settings')).json()).welfare_amounts[String(entityId)])
    .toBe(25000)
  await page.reload()
  await page.getByTestId('ex-settings-open').click()
  await expect(page.getByTestId(`p11-ex-welfare-${entityId}`)).toHaveValue('25000')
  await admin.put('/api/exits/settings', { data: { welfare_amounts: { [String(entityId)]: 0 } } })        // back to off
})

test('the probation rules keep an early reminder', async ({ page, loginAs }) => {
  await loginAs('admin', '/organisation?tab=probation')
  const id = `pol-${entityId}`
  await page.getByTestId(`${id}-edit`).click()
  await page.getByTestId(`p11-${id}-early-reminder`).fill('14')
  await page.getByTestId(`${id}-save`).click()
  await expect(page.getByTestId(id)).toContainText('14 days before the decision')
  await page.getByTestId(`${id}-edit`).click()                                        // back to off
  await page.getByTestId(`p11-${id}-early-reminder`).fill('0')
  await page.getByTestId(`${id}-save`).click()
  await expect(page.getByTestId(id)).not.toContainText('days before the decision')
})

// ─────────────────────────────────────────────────────────────── onboarding and records

test('the joiner accepts a policy on the join link on a phone, and HR sees it', async ({ browser, page, loginAs }) => {
  const made = await admin.post('/api/hr-policies', { data: { policy_name: `Safety shoes ${TAG}`, category: 'conduct',
    description: 'Wear safety shoes on the shop floor at all times.' } })
  expect(made.ok(), await made.text()).toBeTruthy()
  const pid = (await made.json()).id
  expect((await admin.post(`/api/vault/policies/${pid}/publish`, { data: { require_ack: true } })).status()).toBe(200)
  const msgBefore = await useTestMessaging()
  const sites = await (await admin.get('/api/locations')).json()
  const site = (Array.isArray(sites) ? sites : sites.locations)[0]
  const name = `Joiner ${TAG} Patil`
  const c = await (await admin.post('/api/candidates', { data: { name, phone: `+9196${Math.floor(10_000_000 + Math.random() * 89_999_999)}`,
    location_id: site.id, designation: 'Packer', pay_basis: 'daily', pay_rate: 600, joining_date: day(12) } })).json()
  try {
    const o = await (await admin.post(`/api/candidates/${c.id}/offer`, { data: {} })).json()
    const token = (await signAndSendOffer(admin, c.id, o.id)).link.split('/').pop()
    const pub = await request.newContext({ baseURL: API_URL })
    await pub.post(`/api/public/offer/${token}/otp`)
    const session = (await (await pub.post(`/api/public/offer/${token}/verify`, { data: { code: candidateCode(c.id) } })).json()).session
    const acc = await pub.post(`/api/public/offer/${token}/accept`, { headers: { 'X-Link-Session': session },
      data: { full_name: name, drawing: SIGNATURE } })
    expect(acc.ok(), await acc.text()).toBeTruthy()
    await pub.dispose()
    const log = await (await admin.get(`/api/messaging/log?candidate_id=${c.id}&event=preboarding_link`)).json()
    const joinPath = new URL(log[0].body.split(' ').pop()).pathname

    const { ctx, page: mobile } = await phone(browser)
    await mobile.goto(joinPath)
    await mobile.getByTestId('join-send-code').click()
    await mobile.locator('#join-code').fill(candidateCode(c.id))
    await mobile.getByTestId('join-verify').click()
    await expect(mobile.getByTestId('join-steps')).toBeVisible()
    await expect(mobile.getByTestId('p11-join-policies')).toBeVisible()
    await mobile.getByTestId('p11-join-policies-open').click()
    await expect(mobile.getByTestId('p11-join-policies-screen')).toBeVisible()
    await expect(mobile.getByTestId(`p11-join-policy-text-${pid}`)).toContainText('safety shoes')
    await axe(mobile)
    await mobile.getByTestId(`p11-join-policy-accept-${pid}`).click()
    await expect(mobile.getByTestId(`p11-join-policy-accepted-${pid}`)).toBeVisible()
    await noSideScroll(mobile)
    await ctx.close()

    await loginAs('admin', `/joiners/${c.id}`)
    await expect(page.getByTestId('p11-pb-policies-count')).toContainText(/\d+ of \d+/)
    await page.getByTestId('p11-pb-policies-toggle').click()
    await expect(page.getByTestId(`p11-pb-policy-${pid}`)).not.toContainText('Not accepted yet')
  } finally {
    await admin.post(`/api/candidates/${c.id}/drop`, { data: { reason: 'test clean-up' } })
    await admin.delete(`/api/hr-policies/${pid}`)
    await useTestMessaging(msgBefore || 'test')
  }
})

test('a document category with a review interval dates new documents; the review chip shows', async ({ page, loginAs }) => {
  await loginAs('admin', '/documents/check')
  await page.getByTestId('p11-dc-cat-settings').click()
  await expect(page.getByTestId('p11-dc-cat-dialog')).toBeVisible()
  await axe(page)
  await page.getByTestId('p11-dc-cat-months-other').fill('12')
  await page.getByTestId('p11-dc-cat-save').click()
  await expect(page.getByTestId('p11-dc-cat-dialog')).toBeHidden()
  try {
    const add = await admin.post(`/api/org/employees/${worker.id}/documents`, { data: { kind: 'police_verification', number: `PV-${TAG}` } })
    expect(add.status(), await add.text()).toBe(201)
    const year = new Date(); year.setFullYear(year.getFullYear() + 1)
    expect((await add.json()).review_date.slice(0, 4)).toBe(String(year.getFullYear()))
    const soon = await admin.post(`/api/org/employees/${worker.id}/documents`, { data: { kind: 'medical_fitness', number: `MF-${TAG}`,
      review_date: day(10) } })
    expect((await soon.json()).review_state).toBe('due')
  } finally {
    await admin.put('/api/vault/category-settings', { data: { settings: { other: { review_months: 0 } } } })
  }
})

// ─────────────────────────────────────────────────────────────── hiring

test('HR: a change keeps a version with its note, an old one is restored, a JD PDF is attached, viewed and removed', async ({ page, loginAs }) => {
  const res = await admin.post('/api/recruit/templates', { data: { name: `Fitter P11 ${TAG}`, designation: `Fitter ${TAG}`,
    description: `Fits gearboxes (${TAG}).`, experience_min: 1, skills: [{ name: 'Fitting', weight: 3, keywords: [] }], questions: [] } })
  expect(res.ok(), await res.text()).toBeTruthy()
  S.tpl = await res.json()
  const name = S.tpl.name
  await loginAs('admin', '/hiring/templates')
  const row = page.getByTestId('template-row').filter({ hasText: name })
  await expect(row.getByTestId('p11-template-version')).toHaveText('Version 1')
  await page.getByRole('button', { name: `Edit ${name}` }).click()
  await page.locator('#tf-description').fill(`Fits and aligns gearboxes (${TAG}).`)
  await page.getByTestId('p11-template-version-note').fill('Alignment added')
  await page.getByTestId('template-save').click()
  await expect(row.getByTestId('p11-template-version')).toHaveText('Version 2')
  await row.getByTestId('p11-template-expand').click()
  await expect(page.getByTestId('p11-template-text')).toContainText('Fits and aligns gearboxes')

  await row.getByTestId('p11-template-versions').click()
  const versions = page.getByTestId('p11-versions-dialog')
  await expect(versions.getByTestId('p11-version-row')).toHaveCount(2)
  const top = versions.getByTestId('p11-version-row').first()
  await expect(top.getByTestId('p11-version-current')).toBeVisible()
  await expect(top).toContainText('Alignment added')
  await axe(page)
  await versions.getByTestId('p11-version-row').nth(1).getByTestId('p11-version-restore').click()
  await page.getByTestId('p11-restore-confirm-ok').click()
  await expect(versions.getByTestId('p11-version-row')).toHaveCount(3)
  await expect(versions.getByTestId('p11-version-row').first()).toContainText('Restored from version 1')
  await page.keyboard.press('Escape')
  await expect(row.getByTestId('p11-template-version')).toHaveText('Version 3')
  const t = (await (await admin.get('/api/recruit/templates?active=true')).json()).find((x) => x.id === S.tpl.id)
  expect(t.description).toBe(`Fits gearboxes (${TAG}).`)

  await row.getByTestId('p11-template-jd').click()
  const jd = page.getByTestId('p11-jd-dialog')
  await expect(jd.getByTestId('p11-jd-none')).toBeVisible()
  await jd.getByTestId('p11-jd-upload').setInputFiles({ name: 'jd.txt', mimeType: 'text/plain', buffer: Buffer.from('not a pdf') })
  await expect(jd.getByTestId('p11-jd-error')).toContainText('A PDF')
  await jd.getByTestId('p11-jd-upload').setInputFiles({ name: 'jd.pdf', mimeType: 'application/pdf', buffer: makePdf([`Fitter JD ${TAG}`]) })
  await expect(jd.getByTestId('p11-jd-current')).toContainText('jd.pdf')
  await jd.getByTestId('p11-jd-view').click()
  await expect(page.getByTestId('file-viewer').locator('iframe')).toBeVisible()
  await page.keyboard.press('Escape')
  await jd.getByTestId('p11-jd-remove').click()
  await page.getByTestId('p11-jd-remove-confirm-ok').click()
  await expect(jd.getByTestId('p11-jd-none')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(row.getByTestId('p11-template-version')).toHaveText('Version 5')
})

test('a manager proposes; HR returns it with a comment; a withdrawn one goes; HR approves the next from the Inbox link', async ({ page, browser }) => {
  const mgr = await apiAs(boss.creds)
  await signIn(page, boss.creds, '/hiring/templates')
  await expect(page.getByTestId('hiring-tab-templates')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('template-new')).toHaveCount(0)                         // read only for managers
  const row = page.getByTestId('template-row').filter({ hasText: S.tpl.name })
  await expect(row.getByRole('button', { name: `Edit ${S.tpl.name}` })).toHaveCount(0)
  await row.getByTestId('p11-template-propose').click()
  const dlg = page.getByTestId('p11-propose-dialog')
  await dlg.getByTestId('p11-propose-send').click()
  await expect(dlg.getByTestId('p11-propose-error')).toContainText('Nothing is different')
  await dlg.locator('#pp-education').fill('ITI Fitter')
  await dlg.getByTestId('p11-propose-note').fill('The new line needs ITI')
  await axe(page)
  await dlg.getByTestId('p11-propose-send').click()
  await expect(dlg).toBeHidden()
  const mine = page.getByTestId('p11-my-proposal-row').filter({ hasText: 'Education' })
  await expect(mine.first().getByTestId('p11-my-proposal-status')).toHaveText('Waiting for HR')
  const p1 = (await (await mgr.get('/api/recruit/template-proposals?status=pending')).json()).find((x) => x.template_id === S.tpl.id)
  expect(p1.changes).toEqual({ education: 'ITI Fitter' })                               // only what differs is sent

  const hrCtx = await browser.newContext()
  const hr = await hrCtx.newPage()
  await signIn(hr, 'admin', '/inbox')
  await expect(hr.getByTestId('inbox-filter-jd_proposal')).toBeVisible()
  await hr.goto(`/hiring/templates?proposal=${p1.id}`)
  const pd = hr.getByTestId('p11-proposal-dialog')
  await expect(pd.getByTestId('p11-proposal-change-education')).toContainText('ITI Fitter')
  await pd.getByTestId('p11-proposal-return').click()
  await expect(pd.locator('#p11-pd-note')).toHaveAttribute('aria-invalid', 'true')     // a return needs a comment
  await pd.getByTestId('p11-proposal-note').fill('Say which ITI trade')
  await pd.getByTestId('p11-proposal-return').click()
  await expect(pd).toBeHidden()
  await expect(hr).not.toHaveURL(/proposal=/)

  await page.reload()
  const returned = page.getByTestId('p11-my-proposal-row').filter({ hasText: 'Say which ITI trade' })
  await expect(returned.getByTestId('p11-my-proposal-status')).toHaveText('Returned')

  const p2 = await (await mgr.post(`/api/recruit/templates/${S.tpl.id}/proposals`, { data: { changes: { experience_min: 2 }, note: 'two years' } })).json()
  await page.reload()
  const second = page.getByTestId('p11-my-proposal-row').filter({ hasText: 'Experience' }).first()
  await second.getByTestId('p11-my-proposal-withdraw').click()
  await page.getByTestId('p11-withdraw-confirm-ok').click()
  await expect(second.getByTestId('p11-my-proposal-status')).toHaveText('Withdrawn')

  const p3 = await (await mgr.post(`/api/recruit/templates/${S.tpl.id}/proposals`, { data: { changes: { education: 'ITI Fitter (2 years)' } } })).json()
  expect(p3.id).toBeGreaterThan(p2.id)
  await hr.goto(`/hiring/templates?proposal=${p3.id}`)
  await pd.getByTestId('p11-proposal-approve').click()
  await expect(pd).toBeHidden()
  const t = (await (await admin.get('/api/recruit/templates?active=true')).json()).find((x) => x.id === S.tpl.id)
  expect(t.education).toBe('ITI Fitter (2 years)')
  await hrCtx.close()
  await mgr.dispose()
  await page.reload()
  await expect(page.getByTestId('p11-my-proposal-row').filter({ hasText: `version ${t.version}` }).getByTestId('p11-my-proposal-status'))
    .toHaveText('Approved')
})

test('the Templates tab counts the proposals waiting for HR; the manager who proposed sees no count', async ({ page, loginAs, browser }) => {
  const mgr = await apiAs(boss.creds)
  const made = await mgr.post(`/api/recruit/templates/${S.tpl.id}/proposals`, { data: { changes: { experience_min: 3 }, note: `Badge ${TAG}` } })
  expect(made.status(), await made.text()).toBe(201)
  const p = await made.json()
  await mgr.dispose()
  const ctx = await browser.newContext()
  const theirs = await ctx.newPage()
  await signIn(theirs, boss.creds, '/hiring/templates')
  await expect(theirs.getByTestId('p11-my-proposals')).toBeVisible()
  await expect(theirs.getByTestId('templates-tab-badge')).toHaveCount(0)
  await ctx.close()

  const waiting = (await (await admin.get('/api/recruit/template-proposals?status=pending')).json())
    .filter((x) => x.proposed_by_id !== admin.user.id).length                            // HR's own wait for another HR
  await loginAs('admin', '/hiring/vacancies')
  const badge = page.getByTestId('templates-tab-badge')
  await expect(badge).toContainText(`(${waiting} waiting for you)`)
  await page.goto(`/hiring/templates?proposal=${p.id}`)
  const pd = page.getByTestId('p11-proposal-dialog')
  await pd.getByTestId('p11-proposal-note').fill('Keep one year for now')
  await pd.getByTestId('p11-proposal-return').click()
  await expect(pd).toBeHidden()
  if (waiting > 1) await expect(badge).toContainText(`(${waiting - 1} waiting for you)`)
  else await expect(badge).toHaveCount(0)
})

test('Hiring Settings keep the internal applicant switch', async ({ page, loginAs }) => {
  await loginAs('admin', '/hiring/settings')
  const sw = page.getByTestId('p11-hs-internal-tell-manager')
  await expect(sw).toHaveAttribute('aria-checked', 'false')
  await sw.click()
  await page.getByTestId('hs-save').click()
  await expect(page.getByText('Hiring settings saved')).toBeVisible()
  expect((await (await admin.get('/api/recruit/settings')).json()).internal_tell_manager).toBe(true)
  await page.reload()
  await expect(page.getByTestId('p11-hs-internal-tell-manager')).toHaveAttribute('aria-checked', 'true')
})

test('an employee applies for an internal job on a phone in Arabic; HR sees Internal Applicant; they withdraw', async ({ browser }) => {
  S.vac = await openVacancy(admin, `P11${TAG}`)
  const { ctx, page } = await phone(browser)
  await signIn(page, applicant.creds, '/jobs', 'ar')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  const job = page.getByTestId('ref-job').filter({ hasText: S.vac.title })
  await job.getByTestId('p11-job-apply').click()
  const dlg = page.getByTestId('p11-apply-dialog')
  await dlg.getByTestId('p11-apply-note').fill(`I run the MIG line (${TAG})`)
  await axe(page)
  await dlg.getByTestId('p11-apply-send').click()
  await expect(dlg).toBeHidden()
  await expect(job.getByTestId('p11-job-applied')).toBeVisible()
  await expect(job.getByTestId('p11-job-apply')).toHaveCount(0)
  const row = page.getByTestId('p11-my-application-row').filter({ hasText: S.vac.title })
  await expect(row.getByTestId('p11-my-application-stage')).toBeVisible()
  await noSideScroll(page)
  const me = await apiAs(applicant.creds)
  const again = await me.post(`/api/recruit/channels/internal-jobs/${S.vac.id}/apply`, { multipart: { note: 'again' } })
  expect(again.status()).toBe(409)
  expect((await again.json()).code).toBe('already_applied')
  const app = (await (await me.get('/api/recruit/channels/internal-applications/mine')).json()).find((x) => x.vacancy_id === S.vac.id)
  await me.dispose()

  const detail = await (await admin.get(`/api/recruit/applications/${app.id}`)).json()
  const hrCtx = await browser.newContext()
  const hr = await hrCtx.newPage()
  await signIn(hr, 'admin', `/hiring/applicants/${detail.applicant.id}`)
  await expect(hr.getByTestId('p11-applicant-internal')).toHaveText('Internal Applicant')
  await expect(hr.getByTestId('p11-applicant-internal-job')).toContainText(boss.name)
  await hr.goto(`/hiring/vacancies/${S.vac.id}`)
  await expect(hr.getByTestId(`pipe-internal-${app.id}`)).toHaveText('Internal Applicant')
  await hrCtx.close()

  await row.getByTestId('p11-app-withdraw').click()
  await page.getByTestId('p11-app-withdraw-confirm-ok').click()
  await expect(row.getByTestId('p11-app-withdraw')).toHaveCount(0)
  await ctx.close()
  const after = await apiAs(applicant.creds)
  expect((await (await after.get('/api/recruit/channels/internal-applications/mine')).json()).find((x) => x.id === app.id).closed).toBe(true)
  await after.dispose()
})

test('@mobile the Apply dialog fits a phone and its buttons are big enough to tap', async ({ page }) => {
  const v = await openVacancy(admin, `P11M${TAG}`)
  try {
    await signIn(page, asker.creds, '/jobs')
    const job = page.getByTestId('ref-job').filter({ hasText: v.title })
    await job.getByTestId('p11-job-apply').click()
    const dlg = page.getByTestId('p11-apply-dialog')
    await expect(dlg).toBeVisible()
    const width = await page.evaluate(() => document.documentElement.clientWidth)
    expect((await dlg.boundingBox()).width).toBeLessThanOrEqual(width)
    expect((await dlg.getByTestId('p11-apply-send').boundingBox()).height).toBeGreaterThanOrEqual(44)
    expect(await page.evaluate(() => document.scrollingElement.scrollTop)).toBe(0)       // the window does not scroll
    await page.keyboard.press('Escape')
    await expect(dlg).toBeHidden()
  } finally {
    await closeVacancy(admin, v.id)
  }
})

// ─────────────────────────────────────────────────────────────── platform

test('HR picks who needs two-step sign-in and the face match threshold', async ({ page, loginAs }) => {
  const before = await (await admin.get('/api/security/policy')).json()
  const face = await (await admin.get('/api/face/settings')).json()
  try {
    await loginAs('admin', '/security')
    await page.getByTestId('p11-sec-policy-mfa-for').selectOption('hr_managers')
    await page.getByTestId('sec-policy-save').click()
    await expect.poll(async () => (await (await admin.get('/api/security/policy')).json()).mfa_required_for).toBe('hr_managers')
    await page.goto('/face-attendance')
    await page.getByTestId('p11-face-match-threshold').fill('0.5')
    await page.getByTestId('p11-face-match-save').click()
    await expect.poll(async () => (await (await admin.get('/api/face/settings')).json()).match_threshold).toBe(0.5)
  } finally {
    await admin.put('/api/security/policy', { data: { mfa_required_for: before.mfa_required_for || 'hr' } })
    await admin.put('/api/face/settings', { data: { match_threshold: face.match_threshold ?? 0.45 } })
  }
})

test('an employee files a privacy request; HR opens it from the Inbox and closes it', async ({ page, loginAs, browser }) => {
  const ctx = await browser.newContext()
  const mine = await ctx.newPage()
  await signIn(mine, asker.creds, '/privacy')
  await mine.getByTestId('p11-pv-request-new').click()
  await mine.getByTestId('p11-pv-kind-correction').click()
  await mine.getByTestId('p11-pv-request-details').fill(`My father's name is spelt wrong ${TAG}`)
  await mine.getByTestId('p11-pv-request-send').click()
  await expect(mine.getByTestId('p11-pv-request-list')).toContainText(/Waiting for HR/i)
  await axe(mine)
  const own = await apiAs(asker.creds)
  const rid = (await (await own.get('/api/privacy/me/requests')).json())[0].id
  await own.dispose()

  await loginAs('admin', '/inbox')
  await page.getByTestId('inbox-filter-privacy_request').click()
  await page.getByRole('link', { name: new RegExp(asker.name) }).first().click()
  await expect(page).toHaveURL(new RegExp(`tab=requests.*id=${rid}`))
  await expect(page.getByTestId('p11-pa-request-dialog')).toBeVisible()
  await page.getByTestId('p11-pa-request-start').click()
  await page.getByTestId('p11-pa-act-start-save').click()
  await expect(page.getByTestId('p11-pa-detail-status')).toContainText(/In Progress/i)
  await page.getByTestId('p11-pa-request-done').click()
  await page.getByTestId('p11-pa-act-note').fill('ok')
  await page.getByTestId('p11-pa-act-done-save').click()
  await expect(page.getByTestId('p11-pa-act-note')).toHaveAttribute('aria-invalid', 'true')          // too short
  await page.getByTestId('p11-pa-act-note').fill("Corrected the father's name in the profile")
  await page.getByTestId('p11-pa-act-done-save').click()
  await expect(page.getByTestId('p11-pa-detail-status')).toContainText(/Done/i)
  await axe(page)

  await mine.reload()
  await expect(mine.getByTestId(`p11-pv-request-status-${rid}`)).toContainText(/Done/i)
  await ctx.close()
})
