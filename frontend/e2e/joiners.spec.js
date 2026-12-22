// Phase 11 B: HR adds a joiner (the form warns about a duplicate phone), makes and
// sends the offer; the candidate opens the link on a phone with no login, enters the
// code, reads the letter (page images) and accepts by drawing a signature and typing their name; HR sees it signed.
import { test, expect, apiAs, drawSignature, dbValue, candidateCode, signatoryFor } from './fixtures.js'

const TAG = Math.random().toString(36).slice(2, 7)
const NAME = `Meena ${TAG} Patil`
const PHONE = `98${Math.floor(10_000_000 + Math.random() * 89_999_999)}`
let admin, site, msgBefore, made = [], link

test.describe.configure({ mode: 'serial' })

// 48 A5: choose the signatory on the offer, sign as them, come back
async function signForCompany(page, id) {
  await expect(page.getByTestId('of-send')).toHaveCount(0)
  const sid = await signatoryFor(admin, id)
  await page.reload()
  await page.locator('#of-signatory-pick').selectOption(String(sid))
  await page.getByTestId('of-signatory-ask').click()
  await page.getByTestId('of-signatory-waiting').getByRole('link', { name: 'Read and Sign' }).click()
  await drawSignature(page)
  await page.getByTestId('letter-sign').click()
  await expect(page.getByTestId('letter-done')).toContainText('You signed this letter')
  await page.goto(`/joiners/${id}`)
  await expect(page.getByTestId('of-signatory-signed')).toBeVisible()
}

test.beforeAll(async () => {
  admin = await apiAs('admin')
  msgBefore = (await (await admin.get('/api/messaging/settings')).json()).provider
  await admin.put('/api/messaging/settings', { data: { provider: 'test' } })
  const sites = await (await admin.get('/api/locations')).json()
  site = (Array.isArray(sites) ? sites : sites.locations)[0]
  // someone already on the way in with another number, to trip the duplicate check
  const other = await admin.post('/api/candidates', { data: { name: `Dup ${TAG}`, phone: `+9197${PHONE.slice(2)}`,
    location_id: site.id, designation: 'Helper', pay_basis: 'daily', pay_rate: 500, joining_date: new Date(Date.now() + 200 * 864e5).toISOString().slice(0, 10) } })
  made.push((await other.json()).id)
})

test.afterAll(async () => {
  for (const id of made) await admin.post(`/api/candidates/${id}/drop`, { data: { reason: 'test clean-up' } })
  await admin.put('/api/messaging/settings', { data: { provider: msgBefore || 'test' } })
  await admin.dispose()
})

test('HR adds a joiner, makes and sends the offer', async ({ page, loginAs }) => {
  await loginAs('admin', '/joiners?add=1')
  const form = page.getByTestId('joiner-form')
  await expect(form).toBeVisible()
  await page.locator('#jn-name').fill(NAME)
  await page.locator('#jn-phone').fill(`97${PHONE.slice(2)}`)                     // the duplicate's number
  await expect(page.getByTestId('jn-duplicates')).toContainText(`Dup ${TAG}`)
  await page.locator('#jn-phone').fill(PHONE)
  await expect(page.getByTestId('jn-duplicates')).toBeHidden()
  await page.locator('#jn-site').selectOption(String(site.id))
  await page.locator('#jn-designation').fill('CNC operator')
  await page.locator('#jn-basis').selectOption('daily')
  await page.getByTestId('jn-save').click()
  await expect(page.locator('#jn-rate-error')).toBeVisible()                      // a daily rate is needed
  await page.locator('#jn-rate').fill('720')
  const d = new Date(); d.setDate(d.getDate() + 14)
  await page.locator('#jn-joining').fill(d.toISOString().slice(0, 10))
  await page.getByTestId('jn-save').click()
  await expect(page.getByTestId('joiner-detail')).toBeVisible()
  const id = Number(page.url().match(/joiners\/(\d+)/)[1])
  made.push(id)

  await page.locator('#of-note').fill('Bring your ID card')
  await page.getByTestId('of-make').click()
  await page.getByTestId('of-preview').click()
  await expect(page.getByTestId('offer-preview-frame')).toBeVisible()
  await expect(page.frameLocator('[data-testid="offer-preview-frame"]').locator('body')).toContainText('720 per day')
  await page.getByTestId('offer-preview').getByRole('button', { name: 'Close', exact: true }).click()
  await signForCompany(page, id)
  await page.getByTestId('of-send').click()
  await expect(page.getByTestId('offer-link')).toBeVisible()
  link = await page.locator('#of-link-url').inputValue()
  expect(link).toMatch(/\/offer\/[\w-]{20,}$/)
  await expect(page.getByTestId('offer-message-status')).toContainText(/test/i)
})

test('the candidate accepts on a phone, with the code, a drawn signature and their typed name', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(new URL(link).pathname)
  await expect(page.getByTestId('offer-hello')).toContainText('Meena')
  await page.getByTestId('offer-send-code').click()
  await expect(page.getByTestId('offer-code-sent')).toBeVisible()
  const cid = made[made.length - 1]
  const code = candidateCode(cid)
  await page.locator('#offer-code').fill(code === '000000' ? '111111' : '000000')
  await page.getByTestId('offer-verify').click()
  await expect(page.getByTestId('offer-code-field-error')).toContainText(/tries left/)
  await page.locator('#offer-code').fill(code)
  await page.getByTestId('offer-verify').click()
  await expect(page.getByTestId('offer-letter')).toBeVisible()
  await expect(page.getByTestId('offer-summary-pay')).toContainText('720')
  await expect(page.locator('[data-testid="offer-letter"] img').first()).toBeVisible()
  await page.locator('#offer-name').fill('Meena')
  await page.locator('#offer-agree').check()
  await expect(page.getByTestId('offer-accept')).toBeDisabled()
  await drawSignature(page)
  await page.getByTestId('offer-accept').click()
  await expect(page.getByTestId('offer-name-error')).toBeVisible()
  await page.locator('#offer-name').fill(NAME.toLowerCase())
  await page.getByTestId('offer-accept').click()
  await expect(page.getByTestId('offer-accepted')).toBeVisible()
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(wide).toBeLessThanOrEqual(1)
  expect(errors).toEqual([])
  await ctx.close()
})

test('HR sees the offer signed', async ({ page, loginAs }) => {
  const id = made[made.length - 1]
  await loginAs('admin', `/joiners/${id}`)
  await expect(page.getByTestId('offer-status-badge')).toContainText(/Accepted/i)
  await expect(page.getByTestId('offer-signed')).toContainText(NAME.toLowerCase())
  await expect(page.getByTestId('of-pdf')).toBeVisible()
  const bad = await (await apiAs('admin')).get('/api/public/offer/not-a-real-token')
  expect(bad.status()).toBe(404)
})

test('round 3: the answer is due by the joining day at the latest; a passed joining day is refused', async ({ page, loginAs }) => {
  const day = (n) => new Date(Date.now() + 5.5 * 3600e3 + n * 864e5).toISOString().slice(0, 10)     // at the site (India)
  const add = async (name, phone) => {
    const r = await admin.post('/api/candidates', { data: { name, phone, location_id: site.id, designation: 'Helper',
      pay_basis: 'daily', pay_rate: 500, joining_date: day(1) } })
    expect(r.status(), await r.text()).toBe(201)
    const c = await r.json()
    made.push(c.id)
    return c
  }
  const soon = await add(`Soon ${TAG}`, `+9196${PHONE.slice(2)}`)
  await loginAs('admin', `/joiners/${soon.id}`)
  await expect(page.getByTestId('of-form')).toContainText('The answer is due by the joining day at the latest')
  await page.locator('#of-days').fill('7')
  await page.getByTestId('of-make').click()
  await expect(page.getByTestId('offer-status')).toContainText('Valid until')
  const offer = (await (await admin.get(`/api/candidates/${soon.id}`)).json()).offers.at(-1)
  const end = new Date(offer.expires_at.endsWith('Z') ? offer.expires_at : `${offer.expires_at}Z`)
  expect(new Date(end.getTime() + 5.5 * 3600e3).toISOString().slice(0, 16)).toBe(`${day(1)}T23:59`)   // not 7 days on
  await signForCompany(page, soon.id)
  await page.getByTestId('of-send').click()
  await expect(page.getByTestId('offer-link')).toContainText('The link works until')
  await page.screenshot({ path: test.info().outputPath('offer-until.png') })

  const late = await add(`Late ${TAG}`, `+9195${PHONE.slice(2)}`)
  dbValue(`update candidates set joining_date = current_date - 1 where id = ${late.id}`)
  await page.goto(`/joiners/${late.id}`)
  await page.getByTestId('of-make').click()
  await expect(page.getByTestId('of-make-error')).toContainText('has passed')
})
