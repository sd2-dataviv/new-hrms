// Roadmap 28 R: e-sign for any document. (1) HR makes an NDA from a starter for Alice with the company signing too;
// Alice signs in My documents → To sign, then the admin; the request is completed and its signed PDF checks intact.
// (2) An uploaded PDF with an outside signer (a phone) and a box on the page; they sign by link and code, then the
// admin. (3) An outside signer declines: the request is declined.
import { test, expect, apiAs, drawSignature, dbValue } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const phone = () => `+9198${Math.floor(10_000_000 + Math.random() * 89_999_999)}`
const OUT = { name: `Vikram ${TAG} Rao`, phone: phone() }
const DECLINER = { name: `Farah ${TAG} Khan`, phone: phone() }
let admin, alice, msgBefore
const made = []
const ids = {}

// A one-page PDF with a line of text (correct cross-reference offsets)
function tinyPdf(text) {
  const stream = `BT /F1 20 Tf 72 760 Td (${text}) Tj ET`
  const objs = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let out = '%PDF-1.4\n'
  const offs = []
  objs.forEach((o, i) => { offs.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n` })
  const xref = out.length
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${offs.map((o) => `${String(o).padStart(10, '0')} 00000 n \n`).join('')}`
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(out, 'latin1')
}

// The sign link sent to an outside signer (its body names the document) and the newest code to their phone
async function linkFor(title) {
  const logs = await (await admin.get('/api/messaging/log?event=sign_request')).json()
  const m = logs.find((l) => l.body.includes(title))?.body.match(/https?:\/\/\S+?\/sign\/[\w-]+/)
  expect(m, `no sign link for ${title}`).toBeTruthy()
  return new URL(m[0]).pathname
}
async function codeFor(to) {
  const body = dbValue(`select body from message_logs where event='sign_code' and right("to", 4)='${to.slice(-4)}' order by id desc limit 1`)
  expect(body, `no code to ${to}`).toBeTruthy()
  return body.slice(0, 6)
}
const signerId = async (id, role) => (await (await admin.get(`/api/agreements/${id}`)).json()).signers.find((s) => s.role === role && s.status !== 'replaced').id

async function signInApp(page, id, who) {
  const sid = await signerId(id, who === 'admin' ? 'company' : 'signer')
  await expect(page.getByTestId('ms-list')).toBeVisible()
  await page.getByTestId(`ms-open-${sid}`).click()
  await expect(page.getByTestId('ms-item')).toBeVisible()
  await expect(page.locator('[data-testid="ms-pages"] img').first()).toBeVisible()
  await expect(page.getByTestId('ag-sign')).toBeDisabled()
  await expect(page.getByTestId('ms-sign-hint')).toContainText('your signature')
  await drawSignature(page)
  await page.getByTestId('ms-name').fill(who === 'admin' ? admin.user.name : alice.user.name)
  await page.getByTestId('ms-agree').check()
  await page.getByTestId('ag-sign').click()
  await expect(page.getByTestId('ms-item-state')).toContainText('You signed')
}

async function codeStep(page, to) {
  await expect(page.getByTestId('sign-otp')).toBeVisible()
  await page.getByTestId('sign-send-code').click()
  await expect(page.getByTestId('sign-code-sent')).toBeVisible()
  await page.locator('#sign-code').fill(await codeFor(to))
  await page.getByTestId('sign-verify').click()
  await expect(page.locator('[data-testid="sign-pages"] img').first()).toBeVisible()
}

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  admin = await apiAs('admin')
  alice = await apiAs('alice')
  msgBefore = (await (await admin.get('/api/messaging/settings')).json()).provider
  await admin.put('/api/messaging/settings', { data: { provider: 'test' } })
})

test.afterAll(async () => {
  for (const id of made) {
    const r = await (await admin.get(`/api/agreements/${id}`)).json()
    if (r.status === 'draft') await admin.delete(`/api/agreements/${id}`)
    else if (['sent', 'partly_signed'].includes(r.status)) await admin.post(`/api/agreements/${id}/cancel`, { data: { reason: 'test clean-up' } })
  }
  await admin.put('/api/messaging/settings', { data: { provider: msgBefore || 'test' } })
  await admin.dispose()
  await alice.dispose()
})

test('HR makes an NDA from a starter for Alice, the company signs too, and sends it', async ({ page, loginAs }) => {
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await loginAs('admin', '/agreements')
  await page.getByTestId('ag-new').click()
  await expect(page.getByTestId('ag-step-document')).toBeVisible()
  await page.locator('#ag-starter').selectOption('nda_employee')
  await page.getByTestId('ag-title').fill(`NDA ${TAG}`)
  await page.getByTestId('ag-document-next').click()

  await expect(page.getByTestId('ag-step-fields')).toBeVisible()
  ids.nda = Number(page.url().match(/agreements\/(\d+)/)[1])
  made.push(ids.nda)
  await page.getByTestId('ag-fields-next').click()
  await expect(page.locator('#ag-f-city-error')).toBeVisible()             // typed fields are needed
  for (const [k, v] of [['years_after', '2'], ['months_after', '12'], ['governing_law', 'India'], ['city', 'Pune']]) await page.locator(`#ag-f-${k}`).fill(v)
  await page.getByTestId('ag-fields-next').click()

  await expect(page.getByTestId('ag-step-signers')).toBeVisible()
  await expect(page.getByTestId('ag-spots')).toContainText('signer 1')
  await expect(page.locator(`#ag-s1-who option[value="${alice.user.id}"]`)).toHaveCount(1)
  await page.locator('#ag-s1-who').selectOption(String(alice.user.id))
  await page.getByTestId('ag-add-company').click()
  await page.locator('#ag-s2-who').selectOption(String(admin.user.id))
  await page.getByTestId('ag-signers-next').click()

  await expect(page.getByTestId('ag-step-preview')).toBeVisible()
  await expect(page.locator('[data-testid="ag-preview-pages"] img').first()).toBeVisible()
  await expect(page.getByTestId('ag-legal')).toContainText('lawyer')
  await page.getByTestId('ag-send').click()
  await expect(page.getByTestId('ag-request-status')).toHaveText('Sent')
  await expect(page.getByTestId(`ag-signer-status-${await signerId(ids.nda, 'signer')}`)).toHaveText('Waiting to sign')
  expect(errors).toEqual([])
})

test('Alice signs it in My documents → To sign', async ({ page, loginAs }) => {
  await loginAs('alice', '/my-documents?tab=sign')
  await expect(page.getByTestId('md-tab-sign')).toHaveAttribute('aria-selected', 'true')
  await signInApp(page, ids.nda, 'alice')
})

test('the admin signs for the company; the request is completed and its signed PDF checks intact', async ({ page, loginAs }) => {
  await loginAs('admin', '/my-documents?tab=sign')
  await signInApp(page, ids.nda, 'admin')
  await expect(page.getByTestId('ms-item-status')).toHaveText('Completed')

  const fin = await admin.get(`/api/agreements/${ids.nda}/final`)
  expect(fin.status()).toBe(200)
  const pdf = await fin.body()
  const check = await (await admin.post('/api/agreements/check', { multipart: { file: { name: 'final.pdf', mimeType: 'application/pdf', buffer: pdf } } })).json()
  expect(check.ours).toBe(true)
  expect(check.intact).toBe(true)

  await page.goto(`/agreements/${ids.nda}`)
  await expect(page.getByTestId('ag-request-status')).toHaveText('Completed')
  await expect(page.getByTestId('ag-final')).toBeVisible()
  await expect(page.getByTestId('ag-event-completed')).toBeVisible()
  await page.locator('#check-pdf-file').setInputFiles({ name: 'final.pdf', mimeType: 'application/pdf', buffer: pdf })
  await expect(page.getByTestId('check-pdf-ours')).toContainText(`NDA ${TAG}`)
  await expect(page.getByTestId('check-pdf-intact')).toBeVisible()
})

test('HR uploads a PDF for someone outside, places a box and sends it', async ({ page, loginAs }) => {
  await loginAs('admin', '/agreements/new')
  await page.getByTestId('ag-src-pdf').check()
  await page.locator('#ag-file').setInputFiles({ name: `service-${TAG}.pdf`, mimeType: 'application/pdf', buffer: tinyPdf(`Service agreement ${TAG}`) })
  await page.getByTestId('ag-title').fill(`Service agreement ${TAG}`)
  await page.locator('#ag-kind-new').selectOption('service_agreement')
  await page.getByTestId('ag-document-next').click()

  await expect(page.getByTestId('ag-step-signers')).toBeVisible()
  ids.pdf = Number(page.url().match(/agreements\/(\d+)/)[1])
  made.push(ids.pdf)
  await page.locator('#ag-s1-party').selectOption('outside')
  await page.locator('#ag-s1-name').fill(OUT.name)
  await page.locator('#ag-s1-phone').fill(OUT.phone)
  await page.getByTestId('ag-add-company').click()
  await page.locator('#ag-s2-who').selectOption(String(admin.user.id))
  await page.getByTestId('ag-signers-next').click()

  await expect(page.getByTestId('ag-step-boxes')).toBeVisible()
  const area = page.getByTestId('ag-page-area-0')
  await expect(area.locator('img')).toBeVisible()
  await area.click({ position: { x: 160, y: 300 } })
  await expect(page.getByTestId('ag-box-1-0')).toBeVisible()
  await expect(page.getByTestId('ag-box-signer-1')).toContainText('(1)')
  await page.getByTestId('ag-boxes-next').click()

  await expect(page.getByTestId('ag-step-preview')).toBeVisible()
  await page.getByTestId('ag-send').click()
  await expect(page.getByTestId('ag-request-status')).toHaveText('Sent')
  const r = await (await admin.get(`/api/agreements/${ids.pdf}`)).json()
  expect(r.signers[0].boxes).toHaveLength(1)
})

test('the outside signer signs by link and code, then the admin; completed', async ({ browser, page, loginAs }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const phonePage = await ctx.newPage()
  const errors = []
  phonePage.on('pageerror', (e) => errors.push(String(e)))
  await phonePage.goto(await linkFor(`Service agreement ${TAG}`))
  await expect(phonePage.getByTestId('sign-hello')).toContainText('Vikram')
  await codeStep(phonePage, OUT.phone)
  await expect(phonePage.getByTestId('sign-submit')).toBeDisabled()
  await expect(phonePage.getByTestId('sign-hint')).toBeVisible()
  await drawSignature(phonePage)
  await phonePage.locator('#sign-name').fill(OUT.name.toLowerCase())
  await phonePage.locator('#sign-agree').check()
  await phonePage.getByTestId('sign-submit').click()
  await expect(phonePage.getByTestId('sign-done')).toBeVisible()
  const wide = await phonePage.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  expect(errors).toEqual([])
  await ctx.close()

  await loginAs('admin', '/my-documents?tab=sign')
  await signInApp(page, ids.pdf, 'admin')
  await page.goto(`/agreements/${ids.pdf}`)
  await expect(page.getByTestId('ag-request-status')).toHaveText('Completed')
})

test('an outside signer declines: the request is declined', async ({ browser }) => {
  const up = await admin.post('/api/agreements/pdf', { multipart: {
    file: { name: 'contract.pdf', mimeType: 'application/pdf', buffer: tinyPdf(`Contract ${TAG}`) }, title: `Contract ${TAG}`, kind: 'contract' } })
  expect(up.status(), await up.text()).toBe(201)
  ids.dec = (await up.json()).id
  made.push(ids.dec)
  const put = await admin.put(`/api/agreements/${ids.dec}`, { data: { signers: [{ party: 'outside', role: 'signer', ...DECLINER, language: 'en' }] } })
  expect(put.status(), await put.text()).toBe(200)
  const sent = await admin.post(`/api/agreements/${ids.dec}/send`)
  expect(sent.status(), await sent.text()).toBe(200)

  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  await page.goto(await linkFor(`Contract ${TAG}`))
  await codeStep(page, DECLINER.phone)
  await page.getByTestId('sign-decline-open').click()
  await page.locator('#sign-decline-reason').fill('The payment terms are wrong')
  await page.getByTestId('sign-decline').click()
  await expect(page.getByTestId('sign-decline-confirm')).toBeVisible()
  await page.getByTestId('sign-decline-yes').click()
  await expect(page.getByTestId('sign-declined')).toBeVisible()
  await ctx.close()

  const r = await (await admin.get(`/api/agreements/${ids.dec}`)).json()
  expect(r.status).toBe('declined')
  expect(r.signers[0].decline_reason).toContain('payment terms')
  const gone = await admin.get('/api/public/sign/not-a-real-token')
  expect(gone.status()).toBe(404)
})
