// Forms round: a bad email / phone / PIN code (and a duplicate holiday) is said under its field; nothing is sent.
import { request } from '@playwright/test'
import { test, expect, apiAs, API_URL, SIGNATURE } from './fixtures.js'
import { ENTITY, SITE, tag, newPhone, dayAfter, makePdf, openVacancy, closeVacancy } from './recruit.js'

const TAG = tag()
let admin, vac, agency, agencyToken, driveId
const drafts = []

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  vac = await openVacancy(admin, TAG)
  agency = await (await admin.post('/api/agencies', { data: { name: `Formats Agency ${TAG}` } })).json()
  const link = await admin.post(`/api/recruit/channels/vacancies/${vac.id}/agency-link`, { data: { agency_id: agency.id } })
  expect(link.ok(), await link.text()).toBeTruthy()
  agencyToken = (await link.json()).token
  const drive = await admin.post('/api/recruit/interviews/drives', { data: { location_id: SITE, title: `Formats drive ${TAG}`,
    vacancy_ids: [vac.id], day: dayAfter(3) } })
  expect(drive.ok(), await drive.text()).toBeTruthy()
  driveId = (await drive.json()).id
})

test.afterAll(async () => {
  if (driveId) await admin.put(`/api/recruit/interviews/drives/${driveId}`, { data: { status: 'cancelled' } }).catch(() => {})
  for (const id of drafts) await admin.delete(`/api/agreements/${id}`).catch(() => {})
  if (agency?.id) await admin.put(`/api/agencies/${agency.id}`, { data: { is_active: false } }).catch(() => {})
  await closeVacancy(admin, vac?.id)
  await admin.dispose()
})

// The field is red and read out with its message, the message is under it
async function expectError(page, id, text, msgId = `${id}-error`) {
  const input = page.locator(`#${id}`)
  await expect(input).toHaveAttribute('aria-invalid', 'true')
  await expect(input).toHaveAttribute('aria-describedby', new RegExp(msgId))
  await expect(page.locator(`#${msgId}`)).toBeVisible()
  await expect(page.locator(`#${msgId}`)).toContainText(text)
}
async function expectOk(page, id, msgId = `${id}-error`) {
  await expect(page.locator(`#${id}`)).not.toHaveAttribute('aria-invalid', 'true')
  await expect(page.locator(`#${msgId}`)).toHaveCount(0)
}
// Requests of a method to a path, as they leave the browser
function watch(page, method, path) {
  const seen = []
  page.on('request', (r) => {
    if (r.method() === method && new URL(r.url()).pathname.match(path)) seen.push(r.url())
  })
  return seen
}
const EMAIL = 'Enter a valid email address'
const PHONE = 'Use digits only, 7 to 15'

test('payee: a bad email and phone are said under the fields; fixing clears them', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/payees$/)
  page.on('dialog', (d) => d.accept())
  await loginAs('admin', '/payroll?tab=payees&view=payees')
  await page.getByTestId('payee-new').click()
  await page.locator('#pp-name').fill(`Formats Payee ${TAG}`)
  await page.locator('#pp-email').fill('ravi@nowhere')
  await page.locator('#pp-phone').fill('98ab12')
  await page.getByTestId('payee-save').click()
  await expectError(page, 'pp-email', EMAIL)
  await expectError(page, 'pp-phone', PHONE)
  await expect(page.locator('#pp-email')).toBeFocused()
  await page.locator('#pp-email').fill('ravi@company.com')
  await expectOk(page, 'pp-email')
  await page.locator('#pp-phone').fill('+91 98765 43210')
  await expectOk(page, 'pp-phone')
  expect(posts).toEqual([])
  await page.getByTestId('payee-form').getByRole('button', { name: 'Cancel' }).click()
})

test('agency link (public): a bad phone and email are said under the fields, nothing is sent', async ({ page }) => {
  const posts = watch(page, 'POST', /^\/api\/public\/hiring\/agency\//)
  await page.goto(`/hiring/agency/${agencyToken}`)
  await expect(page.getByTestId('agency-submit')).toBeVisible()
  await page.getByTestId('agency-name').fill(`Mohan ${TAG} Lal`)
  await page.getByTestId('agency-phone').fill('98330-abc-03')
  await page.locator('#ag-email').fill('mohan@example')
  await page.getByTestId('agency-consent').check()
  await page.getByTestId('agency-send').click()
  await expectError(page, 'ag-phone', PHONE)
  await expectError(page, 'ag-email', EMAIL)
  await expect(page.locator('#ag-phone')).toBeFocused()
  await page.getByTestId('agency-phone').fill(newPhone())
  await expectOk(page, 'ag-phone')
  await page.locator('#ag-email').fill('mohan@example.com')
  await expectOk(page, 'ag-email')
  expect(posts).toEqual([])
})

test('careers apply: a bad phone and email are said under the fields; no code and no application is sent', async ({ page }) => {
  const posts = watch(page, 'POST', /^\/api\/public\/careers\//)
  await page.goto(`/careers/${ENTITY}/jobs/${vac.code}`)
  await expect(page.getByTestId('job-apply-form')).toBeVisible()
  await page.getByTestId('apply-name').fill(`Asha ${TAG} Patil`)
  await page.getByTestId('apply-phone').fill('98765abc12')
  await page.locator('#apply-email').fill('asha@nowhere')
  await page.getByTestId('apply-submit').click()
  await expectError(page, 'apply-phone', PHONE, 'apply-phone-msg')
  await expectError(page, 'apply-email', EMAIL, 'apply-email-msg')
  await expect(page.locator('#apply-phone')).toBeFocused()
  await page.getByTestId('apply-phone').fill(newPhone())
  await expectOk(page, 'apply-phone', 'apply-phone-msg')
  await page.locator('#apply-email').fill('asha@example.com')
  await expectOk(page, 'apply-email', 'apply-email-msg')
  expect(posts).toEqual([])
})

test('refer a friend: a bad phone and email are said under the fields, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/recruit\/channels\/referrals$/)
  await loginAs('alice', '/jobs')
  const job = page.getByTestId('ref-job').filter({ hasText: vac.title })
  await job.getByTestId('ref-open-form').click()
  await job.getByTestId('ref-name').fill(`Kiran ${TAG} More`)
  await job.getByTestId('ref-phone').fill('98ab12345')
  await page.locator(`#ref-${vac.id}-email`).fill('kiran@nowhere')
  await job.getByTestId('ref-send').click()
  await expectError(page, `ref-${vac.id}-phone`, PHONE)
  await expectError(page, `ref-${vac.id}-email`, EMAIL)
  await expect(page.locator(`#ref-${vac.id}-phone`)).toBeFocused()
  await job.getByTestId('ref-phone').fill(newPhone())
  await expectOk(page, `ref-${vac.id}-phone`)
  await page.locator(`#ref-${vac.id}-email`).fill('kiran@example.com')
  await expectOk(page, `ref-${vac.id}-email`)
  expect(posts).toEqual([])
})

test('sign in: an email-like ID must be a valid email; an employee code is not checked', async ({ page }) => {
  const posts = watch(page, 'POST', /^\/api\/auth\/login$/)
  await page.goto('/login')
  const passwordTab = page.getByTestId('signin-tab-password')
  if (await passwordTab.isVisible().catch(() => false)) await passwordTab.click()
  await page.locator('#email').fill('someone@company')
  await page.locator('#password').fill('not-the-password')
  await page.locator('#password').press('Enter')
  await expectError(page, 'email', EMAIL)
  await expect(page.locator('#email')).toBeFocused()
  await page.locator('#email').fill('someone@company.com')
  await expectOk(page, 'email')
  expect(posts).toEqual([])
})

test('create account: a bad email and phone are said under the fields; no code is sent', async ({ page }) => {
  const cfg = await (await admin.get('/api/auth/portal-config')).json()
  test.skip(!cfg.allow_signup, 'self sign-up is off on this stack')
  const posts = watch(page, 'POST', /^\/api\/auth\/register/)
  await page.goto('/login')
  await page.getByRole('tab', { name: /Create account|Request access/i }).click()
  await page.locator('#su-name').fill(`Formats Joiner ${TAG}`)
  await page.getByTestId('signup-email').fill('joiner@company')
  await page.locator('#su-password').fill(`Joiner-${TAG}-2026`)
  await page.locator('#su-confirm').fill(`Joiner-${TAG}-2026`)
  await page.getByTestId('signup-phone').fill('98ab76')
  await page.getByTestId('signup-send-code').click()
  await expectError(page, 'su-email', EMAIL)
  await expectError(page, 'su-phone', PHONE)
  await expect(page.getByTestId('signup-email')).toBeFocused()
  await page.getByTestId('signup-email').fill('joiner@company.com')
  await expectOk(page, 'su-email')
  await page.getByTestId('signup-phone').fill('+919876543210')
  await expectOk(page, 'su-phone')
  expect(posts).toEqual([])
})

test('system console sign-in: a bad email is said under the field, nothing is sent', async ({ page }) => {
  const posts = watch(page, 'POST', /^\/api\/system\/auth\/login$/)
  await page.goto('/system/login')
  await page.getByTestId('sys-email').fill('root@company')
  await page.getByTestId('sys-password').fill('not-the-password')
  await page.getByTestId('sys-signin').click()
  await expectError(page, 'sys-email', EMAIL)
  await expect(page.getByTestId('sys-email')).toBeFocused()
  await page.getByTestId('sys-email').fill('root@company.com')
  await expectOk(page, 'sys-email')
  expect(posts).toEqual([])
})

test('my profile: a new phone in the wrong format is said under the field, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/profile\/requests$/)
  await loginAs('alice', '/my-profile')
  await page.getByTestId('pf-change-phone').click()
  await page.locator('#pf-phone-phone').fill('call 98765')
  await page.getByTestId('pf-send-phone').click()
  await expectError(page, 'pf-phone-phone', PHONE)
  await expect(page.locator('#pf-phone-phone')).toBeFocused()
  await page.locator('#pf-phone-phone').fill('+919812345678')
  await expectOk(page, 'pf-phone-phone')
  expect(posts).toEqual([])
})

test('official accounts: a bad email domain is said under the field, nothing is saved', async ({ page, loginAs }) => {
  const puts = watch(page, 'PUT', /^\/api\/security\/accounts$/)
  await loginAs('admin', '/security')
  await page.getByTestId('sec-accounts-domains').fill('dataviv.in, dataviv')
  await page.getByTestId('sec-accounts-save').click()
  await expectError(page, 'sec-accounts-domains', 'Not a domain: dataviv')
  await expect(page.getByTestId('sec-accounts-domains')).toBeFocused()
  await page.getByTestId('sec-accounts-domains').fill('dataviv.in, dataviv.ae')
  await expectOk(page, 'sec-accounts-domains')
  expect(puts).toEqual([])
})

test('e-sign: an outside signer with a bad phone is said under the field; the signers are not saved', async ({ page, loginAs }) => {
  const puts = watch(page, 'PUT', /^\/api\/agreements\/\d+$/)
  await loginAs('admin', '/agreements/new')
  await page.getByTestId('ag-src-pdf').check()
  await page.locator('#ag-file').setInputFiles({ name: `formats-${TAG}.pdf`, mimeType: 'application/pdf', buffer: makePdf([`Formats ${TAG}`]) })
  await page.getByTestId('ag-title').fill(`Formats ${TAG}`)
  await page.locator('#ag-kind-new').selectOption('service_agreement')
  await page.getByTestId('ag-document-next').click()
  await expect(page.getByTestId('ag-step-signers')).toBeVisible()
  drafts.push(Number(page.url().match(/agreements\/(\d+)/)[1]))
  await page.locator('#ag-s1-party').selectOption('outside')
  await page.locator('#ag-s1-name').fill(`Anita ${TAG} Desai`)
  await page.locator('#ag-s1-phone').fill('98ab76')
  await page.getByTestId('ag-signers-next').click()
  await expectError(page, 'ag-s1-phone', PHONE)
  await expect(page.locator('#ag-s1-phone')).toBeFocused()
  await page.locator('#ag-s1-phone').fill('+91 98765 43210')
  await expectOk(page, 'ag-s1-phone')
  expect(puts).toEqual([])
})

test('agency (HR): a bad phone is said under the field, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/agencies$/)
  page.on('dialog', (d) => d.accept())
  await loginAs('admin', '/agencies')
  await page.getByRole('button', { name: 'New Agency' }).first().click()
  const modal = page.getByTestId('agency-modal')
  await page.locator('#ag-name').fill(`Formats HR Agency ${TAG}`)
  await page.locator('#ag-phone').fill('call me')
  await modal.locator('button[type="submit"]').click()
  await expectError(page, 'ag-phone', PHONE)
  await expect(page.locator('#ag-phone')).toBeFocused()
  await page.locator('#ag-phone').fill('020 2612 3456')
  await expectOk(page, 'ag-phone')
  expect(posts).toEqual([])
  await modal.getByRole('button', { name: 'Close' }).click()
})

test('add applicant: a phone with letters is said under the field, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/recruit\/applicants$/)
  page.on('dialog', (d) => d.accept())
  await loginAs('admin', '/hiring/vacancies')
  await page.getByTestId('applicant-add').click()
  await page.locator('#add-name').fill(`Formats Applicant ${TAG}`)
  await page.getByTestId('add-phone').fill('98ab7654')
  await page.getByTestId('add-save').click()
  await expectError(page, 'add-phone', PHONE)
  await expect(page.locator('#add-phone')).toBeFocused()
  await page.getByTestId('add-phone').fill(newPhone())
  await expectOk(page, 'add-phone')
  expect(posts).toEqual([])
})

test('walk-in token: a phone with letters is said under the field, no token is given', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /\/drives\/\d+\/tokens$/)
  await loginAs('admin', `/hiring/drives/${driveId}`)
  await page.getByTestId('drive-issue').click()
  await expect(page.getByTestId('token-dialog')).toBeVisible()
  await page.getByTestId('token-way-new').check()
  await page.getByTestId('token-name').fill(`Walkin ${TAG} Shinde`)
  await page.getByTestId('token-phone').fill('98ab76543')
  await page.getByTestId('token-consent').check()
  await page.getByTestId('token-save').click()
  await expectError(page, 'tk-phone', PHONE)
  await expect(page.locator('#tk-phone')).toBeFocused()
  await page.getByTestId('token-phone').fill(newPhone())
  await expectOk(page, 'tk-phone')
  expect(posts).toEqual([])
})

test('add a joiner: a phone with letters is said under the field, nothing is sent', async ({ page, loginAs }) => {
  const posts = watch(page, 'POST', /^\/api\/candidates$/)
  await loginAs('admin', '/joiners?add=1')
  await expect(page.getByTestId('joiner-form')).toBeVisible()
  await page.locator('#jn-name').fill(`Formats Joiner ${TAG}`)
  await page.locator('#jn-phone').fill('98765abc12')
  await page.getByTestId('jn-save').click()
  await expectError(page, 'jn-phone', PHONE)
  await page.locator('#jn-phone').fill(`+91${newPhone()}`)
  await expectOk(page, 'jn-phone')
  expect(posts).toEqual([])
})

test('holiday: a day that is a holiday already is said under the Date, not only as a form message', async ({ page, loginAs }) => {
  const day = `${new Date().getFullYear() + 1}-08-15`
  const msg = `${day} is already a holiday (Independence Day)`
  await page.route((url) => /^\/api\/holidays$/.test(new URL(url).pathname), (route) => (route.request().method() !== 'POST' ? route.continue()
    : route.fulfill({ status: 400, contentType: 'application/problem+json',
      body: JSON.stringify({ type: '/errors/bad_request', title: 'Bad Request', status: 400, code: 'bad_request', detail: msg, request_id: 'ff-ref' }) })))
  await loginAs('admin', '/attendance')
  await page.getByRole('button', { name: 'Holidays', exact: true }).click()
  const dlg = page.getByRole('dialog', { name: 'Holidays' })
  await page.locator('#hol-date').fill(day)
  await page.locator('#hol-name').fill(`Formats Holiday ${TAG}`)
  await dlg.locator('form').getByRole('button', { name: 'Add', exact: true }).click()
  await expectError(page, 'hol-date', 'is already a holiday')
  await expect(page.locator('#hol-date')).toBeFocused()
  await expect(page.getByText(msg)).toHaveCount(1)                       // under the Date only: no form message, no toast
  await page.locator('#hol-date').fill(`${new Date().getFullYear() + 1}-08-16`)
  await expectOk(page, 'hol-date')
})

test.describe('pre-boarding link', () => {
  const NAME = `Lata ${TAG} Formats`
  let cid, joinPath, msgBefore
  const lastBody = async (event) => (await (await admin.get(`/api/messaging/log?candidate_id=${cid}&event=${event}`)).json())[0].body

  test.beforeAll(async () => {
    msgBefore = (await (await admin.get('/api/messaging/settings')).json()).provider
    await admin.put('/api/messaging/settings', { data: { provider: 'test' } })
    const d = new Date(); d.setDate(d.getDate() + 12)
    const c = await (await admin.post('/api/candidates', { data: { name: NAME, phone: `+9196${Math.floor(10_000_000 + Math.random() * 89_999_999)}`,
      location_id: SITE, designation: 'Packer', pay_basis: 'daily', pay_rate: 600, joining_date: d.toISOString().slice(0, 10) } })).json()
    cid = c.id
    const o = await (await admin.post(`/api/candidates/${cid}/offer`, { data: {} })).json()
    const token = (await (await admin.post(`/api/offers/${o.id}/send`)).json()).link.split('/').pop()
    const pub = await request.newContext({ baseURL: API_URL })
    await pub.post(`/api/public/offer/${token}/otp`)
    const code = (await lastBody('candidate_otp')).slice(0, 6)
    const session = (await (await pub.post(`/api/public/offer/${token}/verify`, { data: { code } })).json()).session
    const acc = await pub.post(`/api/public/offer/${token}/accept`, { headers: { 'X-Link-Session': session }, data: { full_name: NAME, drawing: SIGNATURE } })
    expect(acc.ok(), await acc.text()).toBeTruthy()
    await pub.dispose()
    joinPath = new URL((await lastBody('preboarding_link')).split(' ').pop()).pathname
  })

  test.afterAll(async () => {
    if (cid) await admin.post(`/api/candidates/${cid}/drop`, { data: { reason: 'test clean-up' } }).catch(() => {})
    await admin.put('/api/messaging/settings', { data: { provider: msgBefore || 'test' } })
  })

  test('a short PIN code and a phone with letters are said under the fields; the section is not sent', async ({ page }) => {
    const puts = watch(page, 'PUT', /\/sections\/personal$/)
    await page.goto(joinPath)
    await page.getByTestId('join-send-code').click()
    await expect(page.getByTestId('join-code-sent')).toBeVisible()
    await page.locator('#join-code').fill((await lastBody('candidate_otp')).slice(0, 6))
    await page.getByTestId('join-verify').click()
    await expect(page.getByTestId('join-steps')).toBeVisible()
    await page.getByTestId('join-step-personal').click()
    await page.locator('#jp-postal_code').fill('4110')
    await page.locator('#jp-emergency_phone').fill('call me 12')
    await page.getByTestId('join-save-personal').click()
    await expectError(page, 'jp-postal_code', 'PIN code is 6 digits')
    await expectError(page, 'jp-emergency_phone', PHONE)
    await expect(page.locator('#jp-postal_code')).toBeFocused()
    await page.locator('#jp-postal_code').fill('411037')
    await expectOk(page, 'jp-postal_code')
    await page.locator('#jp-emergency_phone').fill('+919822223333')
    await expectOk(page, 'jp-emergency_phone')
    expect(puts).toEqual([])
  })
})
