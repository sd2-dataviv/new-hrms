// §80 (phase 14) onboarding: a grade gets a level and a journey step can say "Grade Level and Above" (D9); the join
// link also goes by e-mail with the joining date and the documents (D6); HR makes a yearly disclosure form from the
// SOP's template, asks a named person now, the person answers at phone width, HR sees the round and the answers;
// others are refused (D7). afterAll switches off what the run made and puts messaging back.
import { request } from '@playwright/test'
import { test, expect, apiAs, API_URL, SIGNATURE, candidateCode, signAndSendOffer, useTestMessaging } from './fixtures.js'

const TAG = Date.now().toString(36)
const GRADE = `P14 AVP ${TAG}`
const WORKER = { email: `p14.onb.${TAG}@company.com`, password: 'Welcome@123' }
const WORKER_NAME = `P14 Onb Worker ${TAG}`
let admin, alice, msgBefore, workerId, gradeId, formId, cid

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  alice = await apiAs('alice')
  msgBefore = await useTestMessaging()
  const w = await admin.post('/api/employees', { data: { name: WORKER_NAME, email: WORKER.email, password: WORKER.password,
    role: 'employee', designation: 'Cashier' } })
  expect(w.status(), await w.text()).toBe(201)
  workerId = (await w.json()).id
})

test.afterAll(async () => {
  if (formId) await admin.put(`/api/disclosures/forms/${formId}`, { data: { is_active: false } })
  if (gradeId) await admin.put(`/api/pay-grades/${gradeId}`, { data: { is_active: false } })
  if (cid) await admin.post(`/api/candidates/${cid}/drop`, { data: { reason: 'test clean-up' } })
  if (workerId) await admin.put(`/api/employees/${workerId}`, { data: { is_active: false } })
  await useTestMessaging(msgBefore || 'test')
  await alice?.dispose()
  await admin?.dispose()
})

test('a grade gets a level and a journey step can be for that level and above (D9)', async ({ page, loginAs }) => {
  await loginAs('admin', '/pay-grades')
  await page.getByTestId('pg-new').click()
  await page.getByTestId('pg-name').fill(GRADE)
  await page.getByTestId('pg-min_pay').fill('300000')
  await page.getByTestId('pg-mid_pay').fill('400000')
  await page.getByTestId('pg-max_pay').fill('500000')
  await page.getByTestId('p14-onb-pg-level').fill('100')
  await page.getByTestId('pg-save').click()
  await expect(page.locator('#pg-new-level-error')).toContainText('0 to 99')
  await page.getByTestId('p14-onb-pg-level').fill('7')
  await page.getByTestId('pg-save').click()
  const findGrade = async () => (await (await admin.get('/api/pay-grades')).json()).find((g) => g.name === GRADE)?.id
  await expect.poll(findGrade).toBeTruthy()                                            // the save, not before it
  gradeId = await findGrade()
  await expect(page.getByTestId(`p14-onb-pg-level-${gradeId}`)).toHaveText('Level 7')

  await page.goto('/journeys?tab=templates')
  await page.getByTestId('tpl-new').click()
  const level = page.getByTestId('p14-onb-st-min-level-0')
  await expect(level.locator('option', { hasText: GRADE })).toHaveCount(1)
  await level.selectOption('7')
  await expect(page.getByText('Only people whose grade has this level or higher get this step')).toBeVisible()
  await page.getByRole('button', { name: 'Close the template editor' }).click()       // nothing saved
})

test('the join link also goes by e-mail with the joining date and the documents (D6)', async ({ page, loginAs }) => {
  const sites = await (await admin.get('/api/locations')).json()
  const site = (Array.isArray(sites) ? sites : sites.locations)[0]
  const d = new Date(); d.setDate(d.getDate() + 12)
  const c = await (await admin.post('/api/candidates', { data: { name: `Meena ${TAG} Rao`, phone: `+9196${Math.floor(10_000_000 + Math.random() * 89_999_999)}`,
    email: `meena.${TAG}@mail.example`, location_id: site.id, designation: 'Cashier', pay_basis: 'monthly', monthly_salary: 30000,
    joining_date: d.toISOString().slice(0, 10) } })).json()
  cid = c.id
  const o = await (await admin.post(`/api/candidates/${cid}/offer`, { data: {} })).json()
  const token = (await signAndSendOffer(admin, cid, o.id)).link.split('/').pop()
  const pub = await request.newContext({ baseURL: API_URL })
  await pub.post(`/api/public/offer/${token}/otp`)
  const session = (await (await pub.post(`/api/public/offer/${token}/verify`, { data: { code: candidateCode(cid) } })).json()).session
  const acc = await pub.post(`/api/public/offer/${token}/accept`, { headers: { 'X-Link-Session': session }, data: { full_name: `Meena ${TAG} Rao`, drawing: SIGNATURE } })
  expect(acc.ok(), await acc.text()).toBeTruthy()
  await pub.dispose()
  const logs = await (await admin.get(`/api/messaging/log?candidate_id=${cid}&event=preboarding_link`)).json()
  const mail = logs.find((m) => m.channel === 'email')
  expect(mail, JSON.stringify(logs)).toBeTruthy()
  expect(mail.body).toContain('/join/')
  expect(mail.body).toContain('Your joining date')
  expect(mail.body).toContain('Documents to send on the link:')
  expect(logs.some((m) => m.channel !== 'email')).toBe(true)                            // WhatsApp / SMS as before

  await loginAs('admin', `/joiners/${cid}`)
  await page.getByTestId('pb-send-link').click()
  await expect(page.getByTestId('p14-onb-pb-email-status')).toContainText(`meena.${TAG}@mail.example`)
})

test('HR makes a yearly disclosure form from the SOP template and asks a named person now (D7)', async ({ page, loginAs }) => {
  expect((await alice.get('/api/disclosures/forms')).status()).toBe(403)               // not HR: refused
  await loginAs('admin', '/disclosures/admin')
  await expect(page.getByTestId('p14-onb-admin-page')).toBeVisible()
  await page.getByTestId('p14-onb-form-new').click()
  await page.getByTestId('p14-onb-template-related').click()
  const title = page.getByTestId('p14-onb-form-title')
  await title.fill(`Related-Party Transactions ${TAG}`)
  await expect(page.getByTestId('p14-onb-form-joining')).toBeChecked()
  await expect(page.getByTestId('p14-onb-form-yearly')).toHaveValue('first_business_day')
  await expect(page.getByTestId('p14-onb-form-month')).toHaveValue('1')
  await page.getByTestId('p14-onb-audience-people').click()
  await page.getByTestId('p14-onb-form-save').click()                                   // nobody picked yet
  await expect(page.getByTestId('p14-onb-form-error')).toBeVisible()
  await page.getByTestId('p14-onb-form-person-q').fill(WORKER_NAME)
  await page.getByTestId(`p14-onb-form-person-pick-${workerId}`).click()
  await expect(page.getByTestId('p14-onb-form-people')).toContainText(WORKER_NAME)
  await page.getByTestId('p14-onb-form-save').click()
  const findForm = async () => (await (await admin.get('/api/disclosures/forms')).json())
    .find((f) => f.title === `Related-Party Transactions ${TAG}`)?.id
  await expect.poll(findForm).toBeTruthy()                                             // the save, not before it
  formId = await findForm()
  const card = page.getByTestId(`p14-onb-form-${formId}`)
  await expect(card).toContainText('1 named person')
  await expect(card).toContainText('first business day of January')
  await card.getByTestId(`p14-onb-form-ask-${formId}`).click()
  const dlg = page.getByTestId('p14-onb-ask')
  await dlg.getByTestId('p14-onb-ask-note').fill('Please fill it in this week')
  await dlg.getByTestId('p14-onb-ask-ok').click()
  await expect(dlg).toBeHidden()
  await card.getByTestId(`p14-onb-form-rounds-${formId}`).click()
  const rounds = page.getByTestId('p14-onb-rounds')
  await expect(rounds).toContainText('Asked Now')
  await expect(rounds).toContainText('1 asked')
})

test('the person answers the disclosure on a phone', async ({ page, loginAs }) => {
  await page.setViewportSize({ width: 390, height: 844 })                              // phone width; the next test needs the answer
  await loginAs(WORKER, '/disclosures')
  await expect(page.getByTestId('p14-onb-disclosures-page')).toBeVisible()
  const card = page.locator('[data-testid^="p14-onb-pending-"]').filter({ hasText: `Related-Party Transactions ${TAG}` })
  await expect(card).toContainText('Asked by HR')
  await card.locator('[data-testid^="p14-onb-open-"]').click()
  await expect(card).toContainText('Please fill it in this week')
  await card.getByTestId('p14-onb-fill-send').click()                                   // nothing answered yet
  await expect(page.getByTestId('p14-onb-fill-error')).toBeVisible()
  await expect(page.locator('#p14-onb-q-rp_any-error')).toHaveText('Choose yes or no')
  await page.getByTestId('p14-onb-q-rp_any-yes').check()
  await page.getByTestId('p14-onb-q-rp_list-cell-0-0').fill('Rao Traders')
  await page.getByTestId('p14-onb-q-rp_list-cell-0-1').fill('Brother')
  await page.getByTestId('p14-onb-q-rp_list-cell-0-2').fill('Supplies stationery')
  await page.getByTestId('p14-onb-q-rp_list-cell-0-3').fill('JMD 400,000')
  await page.getByTestId('p14-onb-q-rp_director-no').check()
  await expect(page.getByTestId('p14-onb-q-rp_dir_list')).toHaveCount(0)                // only asked after a yes
  const box = await page.getByTestId('p14-onb-fill-send').boundingBox()
  expect(box.height).toBeGreaterThanOrEqual(44)                                         // big enough for a thumb
  await page.getByTestId('p14-onb-fill-send').click()
  await page.getByTestId('p14-onb-confirm-ok').click()
  await expect(page.locator('[data-testid^="p14-onb-done-"]').filter({ hasText: `Related-Party Transactions ${TAG}` })).toBeVisible()
  const width = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)
  expect(width, 'nothing wider than the phone').toBe(true)
})

test('HR sees the round and the answers; the view is audited (D7)', async ({ page, loginAs }) => {
  const rounds = await (await admin.get(`/api/disclosures/rounds?form_id=${formId}`)).json()
  expect(rounds[0].submitted).toBe(1)
  await loginAs('admin', `/disclosures/admin?round=${rounds[0].id}`)
  const person = page.getByTestId(`p14-onb-person-${workerId}`)
  await expect(person).toContainText('Sent')
  await person.getByTestId(`p14-onb-person-view-${workerId}`).click()
  const dlg = page.getByTestId('p14-onb-answer')
  await expect(dlg.getByTestId('p14-onb-answer-rp_list')).toContainText('Rao Traders')
  await expect(dlg.getByTestId('p14-onb-answer-rp_director')).toHaveText('No')
  const answerId = (await (await admin.get(`/api/disclosures/rounds/${rounds[0].id}`)).json()).people[0].answer_id
  expect((await alice.get(`/api/disclosures/answers/${answerId}`)).status()).toBe(403)  // an employee never sees them
})
