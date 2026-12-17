// Phase 11 C: after accepting the offer, the joiner fills in pre-boarding on a phone
// (details with field checks, bank, IDs, nominees, documents, 3 face photos with the
// fake camera, consent) and sends it; HR checks every part, clears the BGV and sends
// the appointment letter, signed for the company first; the joiner signs it -> "Ready to join".
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { request } from '@playwright/test'
import { test, expect, apiAs, FACE_STUB_URL, SIGNATURE, drawSignature, candidateCode, signatoryFor, signAndSendOffer } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const NAME = `Lata ${TAG} More`
const PHOTO = path.join(path.dirname(fileURLToPath(import.meta.url)), 'assets', 'photo.jpg')
let admin, cid, joinPath, msgBefore

test.describe.configure({ mode: 'serial' })

const lastBody = async (event) =>
  (await (await admin.get(`/api/messaging/log?candidate_id=${cid}&event=${event}`)).json())[0].body

async function stubSees(email, score = 0.3) {
  const ctx = await request.newContext({ baseURL: FACE_STUB_URL })
  await ctx.post('/stub/identity', { data: { email, score, liveness: null } })
  await ctx.dispose()
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  msgBefore = (await (await admin.get('/api/messaging/settings')).json()).provider
  await admin.put('/api/messaging/settings', { data: { provider: 'test' } })
  const sites = await (await admin.get('/api/locations')).json()
  const site = (Array.isArray(sites) ? sites : sites.locations)[0]
  const d = new Date(); d.setDate(d.getDate() + 12)
  const c = await (await admin.post('/api/candidates', { data: { name: NAME, phone: `+9196${Math.floor(10_000_000 + Math.random() * 89_999_999)}`,
    location_id: site.id, designation: 'Packer', pay_basis: 'daily', pay_rate: 600, joining_date: d.toISOString().slice(0, 10) } })).json()
  cid = c.id
  const o = await (await admin.post(`/api/candidates/${cid}/offer`, { data: {} })).json()
  const token = (await signAndSendOffer(admin, cid, o.id)).link.split('/').pop()
  const pub = await request.newContext({ baseURL: process.env.E2E_API_URL || 'http://127.0.0.1:8051' })
  await pub.post(`/api/public/offer/${token}/otp`)
  const code = candidateCode(cid)
  const session = (await (await pub.post(`/api/public/offer/${token}/verify`, { data: { code } })).json()).session
  const acc = await pub.post(`/api/public/offer/${token}/accept`, { headers: { 'X-Link-Session': session }, data: { full_name: NAME, drawing: SIGNATURE } })
  expect(acc.ok(), await acc.text()).toBeTruthy()
  await pub.dispose()
  joinPath = new URL((await lastBody('preboarding_link')).split(' ').pop()).pathname
})

test.afterAll(async () => {
  await stubSees(null)
  await admin.post(`/api/candidates/${cid}/drop`, { data: { reason: 'test clean-up' } })
  await admin.put('/api/messaging/settings', { data: { provider: msgBefore || 'test' } })
  await admin.dispose()
})

async function phone(browser) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    permissions: ['camera'] })
  const page = await ctx.newPage()
  page.errors = []
  page.on('pageerror', (e) => page.errors.push(String(e)))
  await page.goto(joinPath)
  await expect(page.getByTestId('join-hello')).toContainText('Lata')
  await page.getByTestId('join-send-code').click()
  await expect(page.getByTestId('join-code-sent')).toBeVisible()
  await page.locator('#join-code').fill(candidateCode(cid))
  await page.getByTestId('join-verify').click()
  await expect(page.getByTestId('join-steps')).toBeVisible()
  return { ctx, page }
}

test('the joiner fills in everything on a phone and sends it to HR', async ({ browser }) => {
  const { ctx, page } = await phone(browser)
  await page.getByTestId('join-step-personal').click()
  const fill = async (pairs) => { for (const [id, v] of pairs) await page.locator(id).fill(v) }
  await fill([['#jp-name_as_id', NAME], ['#jp-dob', '1999-07-15'], ['#jp-father_or_spouse', 'Ramesh More'],
    ['#jp-address', '22 Market Yard, Gultekdi'], ['#jp-city', 'Pune'], ['#jp-state', 'Maharashtra'],
    ['#jp-postal_code', '4110'], ['#jp-emergency_name', 'Ramesh More'], ['#jp-emergency_relation', 'Father'],
    ['#jp-emergency_phone', '+919822223333']])
  await page.locator('#jp-gender').selectOption('female')
  await page.getByTestId('join-save-personal').click()
  await expect(page.locator('#jp-postal_code-error')).toContainText('6 digits')       // the server's check, inline
  await page.locator('#jp-postal_code').fill('411037')
  await page.getByTestId('join-save-personal').click()
  await expect(page.getByTestId('join-section-bank')).toBeVisible()                  // saved: on to the next

  await fill([['#jb-holder', NAME], ['#jb-account_number', '30012345678'], ['#jb-account_number_again', '30012345678'],
    ['#jb-ifsc', 'sbin0004567'], ['#jb-bank_name', 'SBI']])
  await page.getByTestId('join-save-bank').click()
  await expect(page.getByTestId('join-section-ids')).toBeVisible()
  await fill([['#ji-pan', 'abcpm4321q'], ['#ji-aadhaar_last4', '7788']])
  await page.getByTestId('join-save-ids').click()
  await expect(page.getByTestId('join-section-nominees')).toBeVisible()
  await fill([['#jn-name-0', 'Ramesh More'], ['#jn-relation-0', 'Father'], ['#jn-share-0', '100']])
  await page.getByTestId('join-save-nominees').click()
  await expect(page.getByTestId('join-section-documents')).toBeVisible()
  for (const kind of ['photo', 'pan_card', 'aadhaar_masked']) {
    await page.locator(`#jd-file-${kind}`).setInputFiles(PHOTO)
    await expect(page.getByTestId(`jd-file-name-${kind}`)).toBeVisible()
  }
  await page.getByTestId('join-next-documents').click()
  await expect(page.getByTestId('join-section-faces')).toBeVisible()
  await stubSees(`nobody.${TAG}@x.test`, 0.3)
  for (const slot of [1, 2, 3]) {
    const start = page.getByTestId(`jf-start-${slot}`)
    if (await start.isVisible()) await start.click()
    await page.locator(`#jf-take-${slot}`).click()                                  // the fake camera
    await expect(page.getByTestId(`jf-check-${slot}`)).toContainText(/Good photo/i, { timeout: 20000 })
  }
  await page.getByTestId('join-next-faces').click()
  await expect(page.getByTestId('join-section-consent')).toBeVisible()
  await page.locator('#jc-accept').check()
  await page.getByTestId('jc-agree').click()
  await expect(page.getByTestId('join-review')).toBeVisible({ timeout: 15000 })   // the last step leads to the review
  await page.getByTestId('join-submit').click()
  await expect(page.getByTestId('join-submitted')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  expect(page.errors).toEqual([])
  await ctx.close()
})

test('HR checks it all, clears the BGV and sends the appointment letter', async ({ page, loginAs }) => {
  await loginAs('admin', `/joiners/${cid}`)
  const card = page.getByTestId('preboarding-card')
  await expect(card).toBeVisible()
  await expect(page.getByTestId('pb-values-bank')).toContainText('•')                // numbers masked
  for (const key of ['personal', 'bank', 'ids', 'nominees', 'documents', 'faces', 'consent']) {
    await page.getByTestId(`pb-verify-${key}`).click()
    await expect(page.getByTestId(`pb-state-${key}`)).toContainText(/Checked|Verified/i)
  }
  await page.locator('#pb-bgv-status').selectOption('clear')
  await page.locator('#pb-bgv-note').fill('Police verification done')
  await page.getByTestId('pb-bgv-save').click()
  await expect(page.getByTestId('pb-ready-bgv')).toBeVisible()
  // 48 A5: the authorised signatory signs before the letter can go
  await expect(page.getByTestId('pb-appointment-send')).toHaveCount(0)
  await signatoryFor(admin, cid)
  await page.reload()
  await page.locator('#pb-signatory-pick').selectOption({ index: 1 })
  await page.getByTestId('pb-signatory-ask').click()
  await page.getByTestId('pb-signatory-waiting').getByRole('link', { name: 'Read and Sign' }).click()
  await expect(page.getByTestId('letter-frame')).toBeVisible()
  await page.getByTestId('letter-sign').click()
  await expect(page.locator('#letter-signature-error')).toContainText('Sign in the box')
  await drawSignature(page)
  await page.getByTestId('letter-sign').click()
  await expect(page.getByTestId('letter-done')).toContainText('You signed this letter')
  await page.goto(`/joiners/${cid}`)
  await page.getByTestId('pb-appointment-send').click()
  await expect(page.getByTestId('pb-appointment-status')).toContainText(/sent/i)
})

test('the joiner signs the appointment letter and is ready to join', async ({ browser, page, loginAs }) => {
  const { ctx, page: p } = await phone(browser)
  await expect(p.getByTestId('join-appointment-banner')).toBeVisible()
  await p.getByTestId('join-appointment-open').click()
  await expect(p.getByTestId('join-appointment-letter')).toBeVisible()
  await expect(p.locator('[data-testid="join-appointment-letter"] img').first()).toBeVisible()
  await expect(p.getByTestId('join-appointment-sign')).toBeDisabled()
  await drawSignature(p)
  await p.locator('#ja-name').fill(NAME)
  await p.locator('#ja-agree').check()
  await p.getByTestId('join-appointment-sign').click()
  await expect(p.getByTestId('join-appointment-signed')).toBeVisible()
  await ctx.close()

  await loginAs('admin', `/joiners/${cid}`)
  await expect(page.getByTestId('pb-countersign')).toHaveCount(0)
  await expect(page.getByTestId('pb-ready')).toBeVisible()
  expect((await (await admin.get(`/api/candidates/${cid}`)).json()).status).toBe('ready')
})
